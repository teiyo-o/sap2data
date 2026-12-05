"""The cascade: text of the PDF or OCR, page by page, then the rules, and the language model only if the rules fail."""

import ctypes
import gc
from dataclasses import dataclass, field
from pathlib import Path

import pdfplumber

from . import dollar as lone_dollar, heuristics, llm_fallback, ocr

MIN_TEXT = 20  # a page with fewer characters is a scan
MAX_WAITING = 100  # documents that are kept until the language model is loaded

class ParseError(Exception):
    """The file cannot be read as a PDF or a picture."""

@dataclass
class Page:
    number: int
    scanned: bool
    rows: list
    grids: list = field(default_factory=list)  # tables with drawn lines: [[text of a cell or None]]
    notes: list = field(default_factory=list)
    doubts: list = field(default_factory=list)  # words that OCR read in two different ways: (word, the other reading)

def readPages(path):
    """Yield the text of one page at a time. No page or picture stays in memory. A photo or a screenshot, JPG or PNG, is one page."""
    path = Path(path)
    if not path.is_file():
        raise ParseError(f"File not found: {path}")

    if ocr.isPicture(path):
        llm_fallback.unload()  # never together with the OCR engine
        try:
            rows, notes, doubts = ocr.readPicture(path)
        except Exception as e:
            raise ParseError(
                f"{path.name} is too large: more than {ocr.MAX_PICTURE // 10**6} million pixels"
                if "pixels" in str(e)
                else f"{path.name} is not a readable picture"
            ) from e

        yield Page(1, True, rows, notes=notes, doubts=doubts)
        return

    try:
        pdf = pdfplumber.open(path)
        count = len(pdf.pages)
    except Exception as e:
        reason = (
            "is password-protected"
            if "password" in (type(e).__name__ + repr(e)).lower()
            else "is not a readable PDF, JPG or PNG"
        )
        raise ParseError(f"{path.name} {reason}") from None

    with pdf:
        for index in range(count):
            page = pdf.pages[index]
            try:
                level = sum(abs(c["matrix"][1]) < 0.1 * abs(c["matrix"][0]) for c in page.chars)
                if len(page.chars) > level > 0.5 * len(page.chars):  # a watermark across the page
                    page = page.filter(
                        lambda o: (o["object_type"] != "char" or abs(o["matrix"][1]) < 0.1 * abs(o["matrix"][0]))
                    )

                text = (page.extract_text() or "").strip()
                if len(text) >= MIN_TEXT and text.count("(cid:") * 8 < 0.2 * len(text):  # "(cid:12)": a letter without meaning
                    found = page.dedupe_chars().extract_words(x_tolerance_ratio=0.15, split_at_punctuation="|")
                    rows = ocr.groupRows(
                        [ocr.Word(w["text"], w["x0"], w["x1"], w["top"], w["bottom"]) for w in found]
                    )
                    content = Page(index + 1, False, rows,
                                   [g for g in page.extract_tables() if g and len(g[0]) > 1])
                else:
                    llm_fallback.unload()  # never together with the OCR engine
                    rows, notes, doubts = ocr.readScan(path, index)
                    content = Page(index + 1, True, rows, notes=notes, doubts=doubts)
            except Exception as e:
                raise ParseError(f"{path.name}: page {index + 1} could not be read ({type(e).__name__})") from e
            finally:
                page.flush_cache()
                page.close()

            yield content

def parse_many(paths, use_llm=True, dollar=None):
    """Yield (path, SapDocument or ParseError) for many PDFs and pictures. A file that holds several documents comes several times in a row.

    Documents that need the language model come last. It is loaded for the first question, and stays until the end or the next scan.
    dollar: "CAD" or "USD", what a lone "$" means if the document does not tell. None: then the currency stays empty.
    """
    lone_dollar.check(dollar)
    waiting = []
    try:
        for path in paths:
            try:
                pages = list(readPages(path))
                heuristics.rebuild(pages)
                found = [
                    (lone_dollar.settle(heuristics.parse(part, Path(path).name), dollar), part)
                    for part in heuristics.splitDocuments(pages)
                ]
            except ParseError as e:
                yield path, e
                continue
            except Exception as e:  # one strange file must not stop a batch
                yield path, ParseError(f"{Path(path).name} could not be understood ({type(e).__name__})")
                continue

            if use_llm and any(
                d.metadata.audit_status != "VALID" and any(p.rows for p in part) for d, part in found
            ):
                waiting.append((path, found))
            else:
                yield from ((path, document) for document, _ in found)

            if len(waiting) >= MAX_WAITING:
                yield from _improve(waiting)
                waiting = []

        yield from _improve(waiting)
    finally:
        finish()

def _improve(waiting):
    if waiting:
        ocr.release()
        freeMemory()

    for path, found in waiting:
        for document, pages in found:
            try:
                if document.metadata.audit_status != "VALID":
                    document = llm_fallback.improve(document, pages)
            except Exception as e:  # the result of the rules is still good to have
                document.metadata.confidence_notes.append(f"Tier 3 failed: {type(e).__name__}")

            yield path, document

def parse_documents(path, use_llm=True, dollar=None):
    """Read one PDF, JPG or PNG and return its documents, a list of SapDocument. For many files use parse_many(), which loads the language model only once."""
    results = [result for _, result in parse_many([path], use_llm, dollar)]
    if isinstance(results[0], ParseError):
        raise results[0]

    return results

def parse_pdf(path, use_llm=True, dollar=None):
    """Read a PDF that holds one document and return a SapDocument."""
    documents = parse_documents(path, use_llm, dollar)
    if len(documents) > 1:
        raise ParseError(f"{Path(path).name} holds {len(documents)} documents: use parse_documents()")

    return documents[0]

def finish():
    """Unload the language model and the OCR engine."""
    llm_fallback.unload()
    ocr.release()
    freeMemory()

def freeMemory():
    gc.collect()
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):  # not Linux
        pass
