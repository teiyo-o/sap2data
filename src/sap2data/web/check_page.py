"""The check page: drop in bills, compare what was read with the original, type the right value, save.

    uvicorn sap2data.web.check_page:app --host 127.0.0.1 --port 8000

For one person on this computer: there is no login, and only pages of this computer are answered.
Files are kept in a temporary folder until the program ends. Results are saved in the folder SAP_PARSE_OUT, and the choice what a lone "$" means in SAP_PARSE_SETTINGS.
"""

import os
import re
import secrets
import tempfile
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Literal

import pypdfium2
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from sap2data import ParseError, dollar as lone_dollar, exporter, ocr, parse_documents
from sap2data.review import ReviewError, review, toSettle

MAX_BYTES = 50 * 1024 * 1024
MAX_KEPT = 200 * 1024 * 1024  # of all files together. The oldest ones go first
MAX_PAGES = 60  # so many pages of a file are shown
PAGE_PIXELS = 1800  # the long side of a page on the screen
HTML = Path(__file__).with_name("check_page.html")
OWN_FILES = "default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"

app = FastAPI(title="sap2data check page", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])  # another website must not reach this one under its own name
one_at_a_time = threading.Lock()  # keeps the memory below the limit
saving = threading.Lock()
choosing = threading.Lock()
choice = {"dollar": lone_dollar.read()}
folder = tempfile.TemporaryDirectory(prefix="sap2data-")
bills = OrderedDict()  # id -> Bill

class Bill:
    def __init__(self, name, size, pages, documents):
        self.name, self.size, self.pages = name, size, pages
        self.documents = documents  # as the program read them. They never change
        self.checked = list(documents)
        self.corrections = [None] * len(documents)  # what the person typed so far
        self.saved = [None] * len(documents)
        self.written = [None] * len(documents)  # the document that is in the saved file

    def asJson(self, key):
        return {
            "id": key,
            "name": self.name,
            "pages": self.pages,
            "documents": [
                {
                    "read": d.model_dump(mode="json"),
                    "checked": c.model_dump(mode="json"),
                    "to_settle": toSettle(d),
                    "corrections": typed,
                    "saved": s.name if s else None,
                    "changed_since": s is not None and c != w,
                    "asks_dollar": lone_dollar.isOpen(d),
                }
                for d, c, typed, s, w in zip(
                    self.documents, self.checked, self.corrections, self.saved, self.written
                )
            ],
        }

    def choose(self, dollar):
        """Read a lone "$" as this dollar. What the person typed stays, and is checked again."""
        for n, document in enumerate(self.documents):
            self.documents[n] = settled = lone_dollar.settle(document, dollar)
            if settled is not document:
                typed = self.corrections[n] or {"header": {}, "items": None, "settled": []}
                self.checked[n] = review(settled, typed["header"], typed["items"], typed["settled"])

class Line(BaseModel):
    was: int | None = None
    changes: dict[str, str] = {}

class Corrections(BaseModel):
    header: dict[str, str] = {}
    items: list[Line] | None = None
    settled: list[str] = []
    save: Literal["json", "yaml"] | None = None

class Settings(BaseModel):
    dollar: Literal["CAD", "USD"] | None

@app.middleware("http")
async def onlyThisPage(request: Request, call_next):
    """A browser lets another website send a form to this address, but not with this header."""
    if request.method == "POST" and request.headers.get("x-sap2data") != "1":
        return Response("Only the check page can do this", 403)

    answer = await call_next(request)
    answer.headers.update(
        {
            "Content-Security-Policy": OWN_FILES,
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Cache-Control": "no-store",
        }
    )
    return answer

@app.get("/")
def page():
    return FileResponse(HTML, media_type="text/html; charset=utf-8")

@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/bills")
def allBills():
    return {
        "can_save": _out() is not None,
        "dollar": choice["dollar"],
        "bills": [bill.asJson(key) for key, bill in list(bills.items())],
    }

@app.post("/settings")
def changeSettings(settings: Settings):
    """Choose what a lone "$" means, also for the bills that are here already. Saved files stay as they are."""
    with choosing:
        choice["dollar"] = settings.dollar
        kept = lone_dollar.save(settings.dollar)
        for bill in list(bills.values()):
            bill.choose(settings.dollar)

    return {**allBills(), "kept": kept}

@app.post("/bills")
async def read(request: Request, name: str, llm: bool = True):
    """The file itself is the body."""
    content = bytearray()
    async for part in request.stream():
        content += part
        if len(content) > MAX_BYTES:
            raise HTTPException(413, "The file is larger than 50 MB")

    return await run_in_threadpool(_read, bytes(content), re.split(r"[\\/]", name)[-1][:200] or "bill", llm)

def _read(content, name, llm):
    key = secrets.token_hex(8)
    path = Path(folder.name) / f"{key}.pdf"  # a picture is known by its content, not by its name
    path.write_bytes(content)
    try:
        with one_at_a_time:
            documents = parse_documents(path, llm, choice["dollar"])
            pages = _show(path, key)
    except ParseError as e:
        _remove(key)
        raise HTTPException(422, str(e).replace(path.name, "This file")) from None
    except Exception:
        _remove(key)
        raise

    path.unlink()  # the pictures of its pages are enough
    for document in documents:
        document.metadata.source_file = name

    size = sum(p.stat().st_size for p in Path(folder.name).glob(f"{key}_*.jpg"))
    with choosing:
        bills[key] = Bill(name, size, pages, documents)
        bills[key].choose(choice["dollar"])  # it can have changed while the file was read

    while len(bills) > 1 and sum(b.size for b in list(bills.values())) > MAX_KEPT:
        _remove(bills.popitem(last=False)[0])

    return bills[key].asJson(key)

def _show(path, key):
    """Save a picture of every page and return their number."""
    from PIL import Image

    def save(picture, number):
        picture.thumbnail((PAGE_PIXELS, PAGE_PIXELS))
        picture.convert("RGB").save(Path(folder.name) / f"{key}_{number}.jpg", quality=82)

    if ocr.isPicture(path):
        save(Image.fromarray(ocr._openPicture(path)[:, :, ::-1]), 1)
        return 1

    pdf = pypdfium2.PdfDocument(path)
    try:
        for index in range(min(len(pdf), MAX_PAGES)):
            page = pdf[index]
            save(page.render(scale=PAGE_PIXELS / max(page.get_size())).to_pil(), index + 1)
            page.close()

        return min(len(pdf), MAX_PAGES)
    finally:
        pdf.close()

def _remove(key):
    for file in Path(folder.name).glob(f"{key}*"):
        file.unlink(missing_ok=True)

def _bill(key):
    if key not in bills:
        raise HTTPException(404, "This file is no longer here. Please drop it in again")

    return bills[key]

@app.get("/bills/{key}/pages/{number}")
def picture(key: str, number: int):
    if not 1 <= number <= _bill(key).pages:
        raise HTTPException(404, "There is no such page")

    return FileResponse(Path(folder.name) / f"{key}_{number}.jpg", media_type="image/jpeg")

@app.post("/bills/{key}/documents/{number}")
def check(key: str, number: int, corrections: Corrections):
    """The document with the corrections, checked again, and saved if that is asked for."""
    with choosing:  # not while the bills change to another dollar
        return _check(key, number, corrections)

def _check(key, number, corrections):
    bill = _bill(key)
    if not 0 <= number < len(bill.documents):
        raise HTTPException(404, "There is no such document")

    items = None if corrections.items is None else [line.model_dump() for line in corrections.items]
    try:
        document = review(bill.documents[number], corrections.header, items, corrections.settled)
    except ReviewError as e:
        raise HTTPException(422, e.problems) from None

    bill.checked[number] = document
    bill.corrections[number] = {
        "header": corrections.header,
        "items": [{"was": n, "changes": {}} for n in range(len(document.items))] if items is None else items,
        "settled": corrections.settled,
    }
    if corrections.save:
        bill.saved[number] = _save(bill, number, document, corrections.save)
        bill.written[number] = document

    return {
        "checked": document.model_dump(mode="json"),
        "saved": bill.saved[number].name if bill.saved[number] else None,
        "changed_since": bill.saved[number] is not None and document != bill.written[number],
    }

@app.get("/bills/{key}/documents/{number}")
def download(key: str, number: int, format: Literal["json", "yaml"] = "json"):
    bill = _bill(key)
    if not 0 <= number < len(bill.documents):
        raise HTTPException(404, "There is no such document")

    return Response(exporter.dumps(bill.checked[number], format), media_type=f"application/{format}")

def _out():
    out = os.environ.get("SAP_PARSE_OUT")
    return Path(out) if out and os.path.isdir(out) and os.access(out, os.W_OK) else None

def _save(bill, number, document, fmt):
    """Write the result. A file that comes from somewhere else is never replaced."""
    if (out := _out()) is None:
        raise HTTPException(409, "There is no folder to save in")

    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", Path(bill.name).stem).strip(" .")[:120] or "bill"
    if re.fullmatch(r"(?i)con|prn|aux|nul|com\d|lpt\d", stem):  # names that Windows keeps for itself
        stem += "_"

    if len(bill.documents) > 1:
        stem += f"_{number + 1}"

    with saving:
        name, n = stem, 2
        while (target := out / f"{name}.{fmt}").exists() and target != bill.saved[number]:
            name, n = f"{stem} ({n})", n + 1

        try:
            return exporter.write(document, out, fmt, name)
        except OSError as e:
            raise HTTPException(500, f"The result could not be saved ({type(e).__name__})") from None
