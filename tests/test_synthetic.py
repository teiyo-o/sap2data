"""Runs only on tests/samples/ and on layouts that are made here. Never on tests/pdfs/."""
import difflib
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import numpy as np
import pypdfium2
import pytest

from tools.json_to_sqlite import load
from tests.generators.generate_hard import TRICKS, make_hard, mixture
from tests.generators.generate_any import bill as any_layout, wild_bill
from tests.generators.generate_pictures import FORMS, make_photo, make_picture
from tests.generators.generate_templates import LAYOUTS, TEMPLATES
from tests.generators.generate_synthetic import make
from sap2data import ParseError, cli, dollar, exporter, heuristics, labels, llm_fallback, ocr, parse_documents, parse_pdf, router
from sap2data.schemas import LineItem, SapDocument

ROOT = Path(__file__).resolve().parent.parent
DEV = sorted((ROOT / "tests" / "samples").glob("*.pdf"))
HEADER = ("document_number", "document_type", "document_date", "vendor_id", "currency", "net_total", "tax_amount", "gross_total")
MODEL = pytest.mark.skipif(llm_fallback.modelPath() is None, reason="no model file in models/")


def check(document, want, capitals=False):
    """Digital PDFs must be exactly right. On a scan, texts may differ a little ("O" and "0", accents), but never an amount."""
    scanned, got = document.metadata.extraction_tier == "OCR_HEURISTIC", document.model_dump()

    def same(a, b):
        if not scanned or not isinstance(a, str) or not isinstance(b, str):
            return a == b
        a, b = (heuristics.fold(t).replace(" ", "").replace("o", "0") for t in (a, b))
        return difflib.SequenceMatcher(None, a, b).ratio() >= 0.9
    wrong = [(n, want[n], got[n]) for n in HEADER if not same(want[n], got[n])]
    assert not wrong
    assert len(got["items"]) == len(want["items"])
    wrong = [(n, k, a[k], b[k]) for n, (a, b) in enumerate(zip(want["items"], got["items"]), 1) for k in a if not same(a[k], b[k]) and not (capitals and k == "description" and a[k].upper() == b[k])]
    assert not wrong


@pytest.mark.parametrize("pdf", [p for p in DEV if p.stem != "invoice_unusual_labels"], ids=lambda p: p.stem)
def test_dev_set(pdf):
    document = parse_pdf(pdf, use_llm=False)
    check(document, json.loads(pdf.with_suffix(".json").read_text(encoding="utf-8")))
    if any(n.startswith("Not readable on the scan") for n in document.metadata.confidence_notes):  # right, but two readings differ: never VALID
        assert document.metadata.extraction_tier == "OCR_HEURISTIC" and document.metadata.audit_status == "INCOMPLETE"
        return
    assert document.metadata.audit_status == ("MATH_MISMATCH" if "mismatch" in pdf.stem else "VALID")


def test_dev_set_is_there():
    assert len(DEV) >= 6


@pytest.mark.parametrize("seed", range(20_000, 20_040))
def test_layouts_that_were_never_looked_at(seed, tmp_path):
    want = make(tmp_path / "new.pdf", seed)
    check(parse_pdf(tmp_path / "new.pdf", use_llm=False), want)


def check_hard(path, answers, tricks):
    """Every document of the file is exactly right, and none is called VALID that should not be."""
    documents = parse_documents(path, use_llm=False)
    assert len(documents) == len(answers)
    for document, want in zip(documents, answers):
        check(document, want, "capitals" in tricks)
        assert document.other_charges == want["other_charges"] and document.metadata.audit_status == want["status"]


@pytest.mark.parametrize("trick", TRICKS)
def test_every_known_trick(trick, tmp_path):
    for seed in (1, 2):
        check_hard(tmp_path / "a.pdf", make_hard(tmp_path / "a.pdf", 1000 * seed + list(TRICKS).index(trick), [trick]), [trick])


@pytest.mark.parametrize("seed", range(500_000, 500_060))
def test_mixtures_of_tricks(seed, tmp_path):
    check_hard(tmp_path / "a.pdf", make_hard(tmp_path / "a.pdf", seed, mixture(seed, 4)), mixture(seed, 4))


@MODEL
def test_unusual_labels_with_the_model():
    pdf = ROOT / "tests" / "samples" / "invoice_unusual_labels.pdf"
    assert parse_pdf(pdf, use_llm=False).metadata.audit_status == "INCOMPLETE"
    document = parse_pdf(pdf)
    # What only the model says is not proven, so the document cannot be VALID
    assert document.metadata.extraction_tier == "TINY_LLM_FALLBACK" and document.metadata.audit_status == "INCOMPLETE"
    want = json.loads(pdf.with_suffix(".json").read_text(encoding="utf-8"))
    check(document, want | {"vendor_id": document.vendor_id})
    assert document.vendor_id in (None, want["vendor_id"])  # "Our file with you": empty if the model is not sure


@pytest.mark.parametrize("title, kind", [("Credit Memo", "OTHER"), ("Bon de livraison", "OTHER"), ("Note de crédit", "OTHER"), ("Soumission", "OTHER"), ("Quotation", "OTHER"), ("Facture", "INVOICE"), ("Bon de commande", "PURCHASE_ORDER"), ("Hex bolt", None)])
def test_titles(title, kind):
    assert labels.titleLabel(title) == kind


@MODEL
def test_the_model_cannot_hide_a_wrong_total():
    document = parse_pdf(ROOT / "tests" / "samples" / "invoice_math_mismatch.pdf")
    assert document.metadata.audit_status == "MATH_MISMATCH"


def test_an_answer_that_nothing_confirms_is_left_out(monkeypatch):
    """A model that always gives the first answer, whatever the label says, brings no wrong value into the result."""
    def answer(model, text, schema, room):
        return {n: p["enum"][0] for n, p in schema["properties"].items()}
    monkeypatch.setattr(llm_fallback, "load", lambda: object())
    monkeypatch.setattr(llm_fallback, "_ask", answer)
    pdf = ROOT / "tests" / "samples" / "invoice_unusual_labels.pdf"
    after, want = parse_pdf(pdf), json.loads(pdf.with_suffix(".json").read_text(encoding="utf-8"))
    assert all(getattr(after, name) in (None, want[name]) for name in HEADER)
    assert after.metadata.audit_status == "INCOMPLETE"
    pdf = ROOT / "tests" / "samples" / "invoice_math_mismatch.pdf"
    assert parse_pdf(pdf).metadata.audit_status == "MATH_MISMATCH"


def test_the_model_never_gives_a_value(monkeypatch):
    """Whatever the model wants to answer, the grammar offers names of fields and letters only. Without an answer nothing changes."""
    offered = set()

    def answer(model, text, schema, room):
        offered.update(value for p in schema["properties"].values() for value in p["enum"])
        return {}
    monkeypatch.setattr(llm_fallback, "load", lambda: object())
    monkeypatch.setattr(llm_fallback, "_ask", answer)
    pdf = ROOT / "tests" / "samples" / "invoice_unusual_labels.pdf"
    assert parse_pdf(pdf, use_llm=False) == parse_pdf(pdf)
    assert offered and all(value in (*llm_fallback.FIELDS, *llm_fallback.COLUMNS, "none") or len(value) == 1 for value in offered)


def test_nothing_to_ask_loads_no_model(monkeypatch):
    """Without an unknown label the model cannot help, so it is not even loaded."""
    monkeypatch.setattr(llm_fallback, "load", lambda: pytest.fail("the model was loaded"))
    document = parse_pdf(ROOT / "tests" / "samples" / "invoice_math_mismatch.pdf")
    assert document.metadata.audit_status == "MATH_MISMATCH"


def test_the_model_is_not_asked_about_other_languages(monkeypatch):
    """Such a document can never be VALID, so the labels are not guessed."""
    monkeypatch.setattr(llm_fallback, "load", lambda: pytest.fail("the model was loaded"))
    document = parse_pdf(ROOT / "tests" / "samples" / "invoice_unusual_labels.pdf", use_llm=False)
    document.metadata.confidence_notes.append(heuristics.FOREIGN)
    assert llm_fallback.improve(document, []) is document


@pytest.mark.parametrize("label, known", [("Lease", False), ("Contract No.", False), ("Garantie jusqu'au", False), ("Customer mark", False), ("Docket", True), ("Rédigé le", True)])
def test_only_unknown_labels_are_asked_about(label, known):
    value = "2026-03-14" if "Rédigé" in label or "Garantie" in label else "AB-20417"
    row = ocr.groupRows([ocr.Word(f"{label}:", 40, 90, 10, 20), ocr.Word(value, 95, 150, 10, 20)])
    assert bool(llm_fallback._candidates(row, heuristics.Values([value]))) == known


def test_without_a_model_the_rules_still_answer(monkeypatch):
    monkeypatch.setattr(llm_fallback, "modelPath", lambda: None)
    document = parse_pdf(ROOT / "tests" / "samples" / "invoice_unusual_labels.pdf")
    assert document.metadata.audit_status == "INCOMPLETE" and any("no model" in n for n in document.metadata.confidence_notes)


META = {"source_file": "x.pdf", "pages": 1, "extraction_tier": "VECTOR_HEURISTIC"}
FULL = {"document_number": "1", "document_type": "INVOICE", "document_date": "2026-01-31", "currency": "EUR", "items": [{"line_total": 60.0}, {"line_total": 40.0}]}


@pytest.mark.parametrize("totals, status", [
    ({"net_total": 100, "tax_amount": 19, "gross_total": 119}, "VALID"),
    ({"tax_amount": 19, "gross_total": 119.02}, "VALID"),
    ({"tax_amount": 19, "gross_total": 119.03}, "MATH_MISMATCH"),
    ({"gross_total": 119}, "MATH_MISMATCH"),
    ({"net_total": 100}, "VALID"),
    ({}, "INCOMPLETE"),
    ({"gross_total": 100, "document_number": None}, "INCOMPLETE"),
    ({"gross_total": 0, "items": []}, "INCOMPLETE"),
])
def test_audit(totals, status):
    document = SapDocument(**FULL | totals, metadata=META | {"audit_status": "VALID"})  # the claim is ignored
    assert document.metadata.audit_status == status


@pytest.mark.parametrize("bad", [{"document_date": "31.01.2026"}, {"document_date": "2026-02-30"}, {"currency": "euro"}, {"gross_total": float("nan")}, {"document_type": "LETTER"}])
def test_schema_rejects(bad):
    with pytest.raises(ValueError):
        SapDocument(**FULL | bad, metadata=META)


@pytest.mark.parametrize("sample, text, value", [
    ("1.234,56", "1.234,56", 1234.56), ("1,234.56", "1,234.56", 1234.56), ("9,99", "1.234", 1234.0), ("9.99", "1.234", 1.234), ("9.99", "1,234", 1234.0),
    ("9,99", "€ 1 706,12", 1706.12), ("9.99", "100.00-", -100.0), ("9.99", "(12.50)", -12.5), ("9.99", "USD 5.00", 5.0), ("9,99", "10,000", 10.0),
    ("9.99", "1'234.50", 1234.5), ("9.99", "MAT-100", None), ("9.99", "12 PC", None), ("9.99", "1.2.3", None),
])
def test_numbers(sample, text, value):
    assert heuristics.Values([sample]).number(text) == value


@pytest.mark.parametrize("text, value", [
    ("31.01.2026", "2026-01-31"), ("2026-01-31", "2026-01-31"), ("31 January 2026", "2026-01-31"), ("Jan 31, 2026", "2026-01-31"), ("31. März 2026", "2026-03-31"),
    ("3 février 2026", "2026-02-03"), ("1er août 2026", "2026-08-01"), ("31.02.2026", None), ("Net 30", None),
])
def test_dates(text, value):
    found = heuristics.Values([text]).date(text)
    assert (found and found[0]) == value


def test_month_first_is_learned_from_the_document():
    assert heuristics.Values(["01/25/2026"]).date("02/03/2026")[0] == "2026-02-03"
    assert heuristics.Values(["25/01/2026"]).date("02/03/2026")[0] == "2026-03-02"


def test_cli(tmp_path, capsys):
    good, bad = ROOT / "tests" / "samples" / "invoice_en_ruled.pdf", tmp_path / "bad.pdf"
    bad.write_text("not a PDF")
    assert cli.main([str(good), "--no-llm"]) == 0
    assert json.loads(capsys.readouterr().out)["metadata"]["audit_status"] == "VALID"
    assert cli.main([str(good), str(bad), "--no-llm", "--format", "yaml", "--out", str(tmp_path / "out")]) == 1
    assert [p.name for p in (tmp_path / "out").iterdir()] == ["invoice_en_ruled.yaml"] and not capsys.readouterr().out
    assert cli.main([str(tmp_path / "missing.pdf")]) == 1


def test_same_result_twice_and_sqlite(tmp_path):
    pdf = ROOT / "tests" / "samples" / "po_fr_reordered.pdf"
    first, second = (parse_pdf(pdf, use_llm=False) for _ in range(2))
    assert exporter.dumps(first) == exporter.dumps(second)
    file = exporter.write(first, tmp_path)
    assert load([file], tmp_path / "a.db") == load([file], tmp_path / "a.db") == 1  # loading twice changes nothing
    with sqlite3.connect(tmp_path / "a.db") as db:
        assert db.execute("SELECT count(*), round(sum(line_total), 2) FROM items").fetchone() == (len(first.items), first.net_total)


def test_api():
    import threading
    import time
    import urllib.error
    import urllib.request

    import uvicorn

    from sap2data.web.api import app
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=8123, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)

    def post(content, query=""):
        body = b'--x\r\nContent-Disposition: form-data; name="file"; filename="a.pdf"\r\nContent-Type: application/pdf\r\n\r\n' + content + b"\r\n--x--\r\n"
        request = urllib.request.Request(f"http://127.0.0.1:8123/parse?llm=false{query}", body, {"Content-Type": "multipart/form-data; boundary=x"})
        with urllib.request.urlopen(request) as answer:
            return answer.read().decode()
    pdf = (ROOT / "tests" / "samples" / "invoice_en_ruled.pdf").read_bytes()
    meta = json.loads(post(pdf))["metadata"]
    assert meta["source_file"] == "a.pdf" and meta["audit_status"] == "VALID"
    assert "document_number:" in post(pdf, "&format=yaml") and json.loads(post(pdf, "&dollar=USD"))["metadata"]["audit_status"] == "VALID"
    with pytest.raises(urllib.error.HTTPError, match="422"):
        post(pdf, "&dollar=EUR")
    with pytest.raises(urllib.error.HTTPError, match="422"):
        post(b"nothing")
    server.should_exit = True


def test_real_documents_stay_out_of_git_and_out_of_the_image():
    assert {"pdfs/", "output/", "/settings.json", "*.gguf"} <= set((ROOT / ".gitignore").read_text().split())
    if (ROOT / ".dockerignore").exists():
        assert {"tests/pdfs", "tests/output", "settings.json"} <= set((ROOT / ".dockerignore").read_text().split())


def test_forbidden_packages_are_not_used():
    loaded = subprocess.run([sys.executable, "-c", "import sys, sap2data.router, sap2data.ocr; sap2data.ocr._ocrEngine(); print(*sys.modules)"], cwd=ROOT, capture_output=True, text=True).stdout.split()
    assert loaded and not {"fitz", "pymupdf", "torch", "tensorflow", "docling", "ollama"} & set(loaded)


def test_password_and_missing_file(tmp_path):
    with pytest.raises(ParseError, match="not found"):
        parse_pdf(tmp_path / "no.pdf")
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(tmp_path / "locked.pdf"), encrypt="secret")
    c.drawString(50, 50, "hidden"); c.save()
    with pytest.raises(ParseError, match="password"):
        parse_pdf(tmp_path / "locked.pdf")


def test_two_bordered_tables_of_different_width():
    head = ["Item", "Description", "Quantity", "Unit Price", "Amount"]
    wide = [head, ["1", "Hex bolt", "2", "5.00", "10.00"], ["2", "Paint", "1", "3.00", "3.00"]]
    narrow = [["Description", "Quantity", "Unit Price", "Amount"], ["Copper wire", "4", "2.50", "10.00"]]
    for grids in ([wide, narrow], [narrow, wide]):
        items = heuristics.itemsFromGrid(grids, heuristics.Values(["10.00"]))
        assert sorted(i.description for i in items) == ["Copper wire", "Hex bolt", "Paint"] and sum(i.line_total for i in items) == 23


def test_one_bad_file_does_not_stop_a_batch(monkeypatch):
    from sap2data import parse_many
    good, normal = ROOT / "tests" / "samples" / "invoice_en_ruled.pdf", heuristics.parse
    monkeypatch.setattr(heuristics, "parse", lambda pages, name: 1 / 0 if name.startswith("po_") else normal(pages, name))
    results = dict(parse_many([good.with_name("po_fr_reordered.pdf"), good], use_llm=False))
    assert isinstance(results[good.with_name("po_fr_reordered.pdf")], ParseError) and results[good].metadata.audit_status == "VALID"


def write_table(path, title, *tables, date="2026-03-14", lines=("Currency: EUR",)):
    """A small PDF: title, header fields and tables with their own columns."""
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path))
    c.setFont("Helvetica-Bold", 16); c.drawString(40, 800, title); c.setFont("Helvetica", 9)
    y = 770
    for line in ("Document Number: 4711-22", f"Document Date: {date}", *lines):
        c.drawString(40, y, line); y -= 14
    for places, rows in tables:
        y -= 20
        for row in rows:
            for x, text in zip(places, row):
                c.drawString(x, y, text)
            y -= 14
    c.drawString(300, y - 20, "Total amount"); c.drawString(450, y - 20, "23.00")
    c.save()


def test_two_tables_with_other_columns(tmp_path):
    first = ([40, 80, 220, 300, 450], [["Item", "Description", "Quantity", "Unit Price", "Amount"], ["1", "Hex bolt", "2", "5.00", "10.00"], ["2", "Paint", "1", "3.00", "3.00"]])
    second = ([40, 180, 300, 450], [["Quantity", "Description", "Unit Price", "Amount"], ["4", "Copper wire", "2.50", "10.00"]])
    for n, tables in enumerate([(first, second), (second, first)]):
        write_table(tmp_path / f"{n}.pdf", "Invoice", *tables)
        document = parse_pdf(tmp_path / f"{n}.pdf", use_llm=False)
        assert {(i.description, i.quantity, i.unit_price, i.line_total) for i in document.items} == {("Hex bolt", 2, 5, 10), ("Paint", 1, 3, 3), ("Copper wire", 4, 2.5, 10)}
        assert document.metadata.audit_status == "VALID"


@pytest.mark.parametrize("text, value", [("Quantité / Quantity", "quantity"), ("Prix unitaire", "unit_price"), ("Code article", "material"), ("Colour", None)])
def test_headings_by_meaning(text, value):
    assert labels.columnLabel(text) == value


@pytest.mark.parametrize("item, fits", [
    ({"quantity": 3, "unit_price": 2.5, "line_total": 7.5}, True), ({"quantity": 3, "unit_price": 2.5, "line_total": 8.5}, False), ({"quantity": 3, "line_total": 7.5}, None),
    ({"quantity": 500, "unit_price": 12, "price_per": 100, "line_total": 60}, True), ({"quantity": 10, "unit_price": 10, "discount_percent": 5, "line_total": 95}, True),
    ({"quantity": 1000, "unit_price": 0.33, "line_total": 333.33}, True), ({"quantity": 1000, "unit_price": 0.3301, "line_total": 333.33}, False),
])
def test_every_line_is_checked(item, fits):
    assert LineItem(**item).addsUp() is fits


def test_a_file_with_several_documents(tmp_path, capsys):
    pdf = tmp_path / "bills.pdf"
    answers = make_hard(pdf, 3, ["several"])
    assert len(answers) > 1
    with pytest.raises(ParseError):
        parse_pdf(pdf, use_llm=False)
    assert cli.main([str(pdf), "--no-llm", "--out", str(tmp_path / "out")]) == 0
    files = sorted((tmp_path / "out").iterdir())
    assert [p.name for p in files] == [f"bills_{n}.json" for n in range(1, len(answers) + 1)]
    assert load(files, tmp_path / "a.db") == len(answers)
    capsys.readouterr()
    assert cli.main([str(pdf), "--no-llm"]) == 0
    assert [d["document_number"] for d in json.loads(capsys.readouterr().out)] == [a["document_number"] for a in answers]


def small_bill(path, sign="", lines=(), **more):
    """An invoice of 23.00 with more lines of text at the top."""
    write_table(path, "Invoice", ([40, 80, 220, 300, 450], [["Item", "Description", "Quantity", "Unit Price", "Amount"], ["1", "Hex bolt", "2", f"{sign}10.00", f"{sign}20.00"], ["2", "Paint", "1", f"{sign}3.00", f"{sign}3.00"]]), lines=lines, **more)
    return parse_pdf(path, use_llm=False)


@pytest.mark.parametrize("lines, currency", [
    ([], None), (["Springfield, IL 62704"], "USD"), (["Montréal QC H2X 1Y4"], "CAD"), (["TPS 123456789 RT0001"], "CAD"), (["GST registration 12345"], None),
    (["Springfield, IL 62704", "Hamilton ON L8P 1A1"], None), (["Dayton, OH 45402", "Sydney, Australia"], None),
])
def test_a_dollar_sign_needs_a_proof(lines, currency, tmp_path):
    document = small_bill(tmp_path / "a.pdf", sign="$", lines=lines)
    assert document.currency == currency and document.metadata.audit_status == ("VALID" if currency else "INCOMPLETE")


@pytest.mark.parametrize("lines, choice, currency", [
    ([], "CAD", "CAD"), ([], "USD", "USD"), ([], None, None),
    (["Springfield, IL 62704"], "CAD", "USD"), (["TPS 123456789 RT0001"], "USD", "CAD"),  # the document itself counts more
    (["Springfield, IL 62704", "Hamilton ON L8P 1A1"], "CAD", None), (["Dayton, OH 45402", "Sydney, Australia"], "USD", None), (["Sydney, Australia"], "USD", None),  # it speaks of two
    (["Ship To:", "12 Lake Road", "Toronto, Canada"], "CAD", "CAD"), (["Ship To:", "12 Lake Road", "Toronto, Canada"], "USD", None),
    (["1 USD = 1.37 CAD"], "CAD", None),
])
def test_the_choice_for_a_lone_dollar_sign(lines, choice, currency, tmp_path):
    small_bill(tmp_path / "a.pdf", sign="$", lines=lines)
    document = parse_pdf(tmp_path / "a.pdf", False, choice)
    assert document.currency == currency and document.metadata.audit_status == ("VALID" if currency else "INCOMPLETE")
    assert any("was chosen in the settings" in n for n in document.metadata.confidence_notes) == (currency is not None and currency == choice)


def test_the_choice_changes_nothing_else(tmp_path):
    for sign, lines, currency in (("€", (), "EUR"), ("", ("GBP",), "GBP"), ("", (), None), ("US$", (), "USD")):
        plain = small_bill(tmp_path / "a.pdf", sign=sign, lines=lines)
        assert plain.currency == currency and parse_pdf(tmp_path / "a.pdf", False, "CAD") == plain
    small_bill(tmp_path / "a.pdf", sign="$", date="05/06/2026")
    unclear = parse_pdf(tmp_path / "a.pdf", False, "USD")  # a choice is no proof of how a date is written
    assert unclear.document_date is None and unclear.metadata.audit_status == "INCOMPLETE"
    with pytest.raises(ValueError):
        parse_pdf(tmp_path / "a.pdf", False, "EUR")


def test_the_choice_can_be_changed_and_taken_back(tmp_path):
    plain = small_bill(tmp_path / "a.pdf", sign="$")
    canadian = dollar.settle(plain, "CAD")
    assert dollar.isOpen(plain) and not dollar.isOpen(canadian) and canadian.metadata.audit_status == "VALID"
    assert dollar.settle(canadian, "USD") == dollar.settle(plain, "USD") and dollar.settle(canadian, None) == plain
    assert dollar.settle(canadian, "CAD") is canadian and plain.currency is None


def test_the_choice_is_kept_for_the_command_line(tmp_path, monkeypatch, capsys):
    pdf, settings = tmp_path / "a.pdf", tmp_path / "settings"
    small_bill(pdf, sign="$")

    def currency(*more):
        assert cli.main([str(pdf), "--no-llm", *more]) == 0
        return json.loads(capsys.readouterr().out)["currency"]
    monkeypatch.delenv("SAP_PARSE_SETTINGS", raising=False)
    monkeypatch.chdir(tmp_path)
    assert dollar._file() == (ROOT if Path(dollar.__file__).resolve().parents[1].name == "src" else tmp_path) / "settings.json"
    monkeypatch.setenv("SAP_PARSE_SETTINGS", str(settings))
    assert currency() is None and not dollar.save("CAD")  # there is no such folder
    settings.mkdir()
    assert dollar.save("CAD") and currency() == "CAD" and currency("--dollar", "USD") == "USD" and currency("--dollar", "none") is None
    for broken in ("", "[]", '{"dollar": "EUR"}', "{}", "null"):
        (settings / "settings.json").write_text(broken)
        assert dollar.read() is None and currency() is None
    assert dollar.save(None) and dollar.read() is None


@pytest.mark.parametrize("date, lines, value", [
    ("05/06/2026", ["CAD"], None), ("05/06/2026", ["CAD", "Printed 25/06/2026"], "2026-06-05"), ("05/06/2026", ["CAD", "Printed 06/25/2026"], "2026-05-06"), ("05/06/2026", ["GBP"], "2026-06-05"),
    ("05/06/2026", ["USD", "Dayton, OH 45402"], "2026-05-06"), ("05/05/2026", ["CAD"], "2026-05-05"), ("2026-05-06", ["CAD"], "2026-05-06"), ("24/05/26", ["CAD"], None), ("26/05/26", ["CAD"], "2026-05-26"),
    ("Mar 12, 2026", ["CAD"], "2026-03-12"), ("mar. 12 mai 2026", ["CAD"], "2026-05-12"),
])
def test_a_date_that_can_be_read_in_two_ways_is_left_out(date, lines, value, tmp_path):
    document = small_bill(tmp_path / "a.pdf", lines=lines, date=date)
    assert document.document_date == value and document.metadata.audit_status == ("VALID" if value else "INCOMPLETE")


def test_other_languages_are_never_valid(tmp_path):
    document = small_bill(tmp_path / "a.pdf", lines=["EUR", "Rechnung für die Lieferung und Montage", "Wir bitten um Zahlung mit Angabe der Nummer", "Menge und Preis sind netto"])
    assert document.metadata.audit_status == "INCOMPLETE" and heuristics.FOREIGN in document.metadata.confidence_notes


def test_two_readings_of_a_scan_must_agree():
    assert ocr.compare(["Invoice", "INV-061679"], "Invoice INV-061679", "InvoiceINV-O61679") == [("INV-061679", "INV-O61679")]
    assert ocr.compare(["Fil", "de", "cuivre"], "Fil de cuivre", "Fildecuivre") == []


@pytest.mark.parametrize("title", ["Delivery Note", "Credit Memo", "Quotation", "Bon de livraison", "Note de crédit", "Devis"])
@pytest.mark.parametrize("llm", [False, pytest.param(True, marks=MODEL)])
def test_other_kinds_of_documents_are_never_valid_invoices(title, llm, tmp_path):
    write_table(tmp_path / "a.pdf", title, ([40, 80, 220, 300, 450], [["Item", "Description", "Quantity", "Unit Price", "Amount"], ["1", "Invoice 4700", "1", "23.00", "23.00"]]))
    document = parse_pdf(tmp_path / "a.pdf", use_llm=llm)
    assert document.document_type == "UNKNOWN" and document.metadata.audit_status == "INCOMPLETE"



def rows_of(*lines):
    """Rows of cells, [(x, text), ...], as they come out of a page."""
    return [row for n, line in enumerate(lines) for row in ocr.groupRows([ocr.Word(t, x, x + 5 * len(t), 14 * n, 14 * n + 9) for x, t in line])]


@pytest.mark.parametrize("label, field", [("Total netGBP", "net_total"), ("Apayer", "gross_total")])
def test_labels_that_ocr_glued_together(label, field):
    assert labels.amountLabel(label)[0] == field
    assert labels.dateLabel("Date démission") is not None


@pytest.mark.parametrize("numbers, right", [([1, 2, 3], True), ([10, 20, 30], True), ([1], True), ([156, 632], False), ([293, 155], False), ([5], False), ([2, 3], False)])
def test_numbers_of_lines(numbers, right):
    assert heuristics.isCount(numbers) == right


def test_a_date_and_a_time_without_a_space():
    assert heuristics.Values(["Total 10,00 €"]).date("11/04/202611:24") == ("2026-04-11", True)
    assert heuristics.Values([]).date("11/04/2026112") is None


@pytest.mark.parametrize("text, sure", [("24/09/26", False), ("19/09/26", True), ("24/09/2026", True)])
def test_a_canadian_date_that_can_begin_with_the_year(text, sure):
    assert heuristics.Values(["Montréal QC H2X 1Y4", "Total 10,00 $", "Devise CAD"]).date(text)[1] == sure


def test_a_grid_of_labels_with_values_below_is_no_table():
    rows = rows_of([(40, "Invoice no."), (200, "Due date"), (380, "Contact")], [(40, "RE-4711"), (200, "26/10/2026"), (380, "Sam Ortega")],
                   [(40, "Your reference"), (200, "Currency"), (380, "Customer no.")], [(40, "1447277"), (200, "GBP"), (380, "457810")])
    assert not heuristics.isColumn(rows, 0, rows[0].cells[0], lambda text, inline: text if any(c.isdigit() for c in text) else None)


def test_a_lone_s_is_a_dollar_only_where_dollars_are_printed():
    assert ocr.readSigns(rows_of([(40, "12.50S")], [(40, "$")]))[0].cells[0].text == "12.50 $"
    assert ocr.readSigns(rows_of([(40, "12.50S")]))[0].cells[0].text == "12.50S"


def test_text_beside_the_totals():
    row = rows_of([(40, "Northbank"), (300, "Total net"), (450, "1,234.00")])[0]
    assert heuristics.isTotal(row, heuristics.Values(["1,234.00"]))
    item = rows_of([(40, "1"), (300, "Total net"), (450, "1,234.00")])[0]
    assert not heuristics.isTotal(item, heuristics.Values(["1,234.00"])) or heuristics.labels.amountLabel("Total net")


def test_the_heading_of_a_column_is_no_label():
    """Below "Date" stand the dates of several payments: none of them is the date of the document."""
    rows = rows_of([(40, "Date"), (120, "Method"), (300, "Amount")], [(40, "17/08/2026"), (120, "Card"), (300, "10.00")], [(40, "19/09/2026"), (120, "Card"), (300, "20.00")])
    values = heuristics.Values(["17/08/2026"])
    assert heuristics.findLabelled([(1, rows)], values, labels.dateLabel, lambda text, inline: values.date(text)) == []


def test_a_sign_of_another_currency_beside_the_amounts():
    assert heuristics.otherMoney("GBP", ["10.00 $", "20.00 $", "5.00 £"], False) == "$"
    assert heuristics.otherMoney("CAD", ["10.00 $", "20.00 $"], False) is None


def test_a_unit_and_a_price_below_one_heading():
    """OCR can bring "Unit" and "List price" together. The rows below show that these are two columns."""
    values = heuristics.Values(["471.39", "346.68"])
    columns = [heuristics.Column("quantity", 40, 60, "Qty"), heuristics.Column("unit_price", 90, 165, "Unit List price")]
    rows = rows_of([(40, "540"), (90, "M"), (130, "471.39")], [(40, "890"), (90, "EA"), (130, "346.68")])
    assert [c.name for c in heuristics.withUnit(columns, rows, values)] == ["quantity", "unit", "unit_price"]
    rows = rows_of([(40, "540"), (90, "CAD"), (130, "471.39")])
    assert heuristics.withUnit(columns, rows, values) == columns


def test_a_times_sign_is_no_unit():
    values = heuristics.Values(["12.50"])
    assert heuristics.splitQuantity("510 x", values) == (510.0, None)
    assert heuristics.splitQuantity("510 KG", values) == (510.0, "KG")


@pytest.mark.parametrize("label", ["Total valueexcluding GSTCAD", "Total hors TPSCAD"])
def test_the_net_total_without_its_spaces(label):
    assert labels.amountLabel(label)[0] == "net_total"


def test_the_total_in_the_first_column():
    values = heuristics.Values(["143,707.63", "421.43"])
    row = rows_of([(40, "143,707.63"), (120, "KG"), (160, "Hex bolt M8"), (300, "421.43"), (400, "341")])[0]
    assert [c.text for c in heuristics.rowFits(row, values)] == ["341", "421.43", "143,707.63"]


class OnePage:
    """A page as it comes out of a PDF, made of [(y, [(x, text), ...]), ...]."""
    def __init__(self, *lines):
        self.rows = [row for y, line in sorted(lines, key=lambda x: x[0]) for row in ocr.groupRows([ocr.Word(t, x, x + 5 * len(t), y, y + 9) for x, t in line])]
        self.number, self.scanned, self.notes, self.grids, self.doubts = 1, False, [], [], []


def shop_bill(*more, place="Springfield, IL 62704", below=None):
    """The bill of a small shop: a marked number below the title, and the goods below "Item"."""
    lines = [(0, [(40, "Harrow & Pike"), (400, "INVOICE")]), (60, [(400, "Date:"), (450, "2026-03-14")]), (75, [(40, place)]), (110, [(40, "Item"), (250, "Quantity"), (350, "Rate"), (450, "Amount")]),
             (130, [(40, "Oak chair"), (250, "2"), (350, "$10.00"), (450, "$20.00")]), *([(147, [(40, below)])] if below else []), (200, [(350, "Total:"), (450, "$20.00")])]
    return heuristics.parse([OnePage(*lines, *more)], "a.pdf")


@pytest.mark.parametrize("line, number", [([(400, "# 36258")], "36258"), ([(400, "#36258")], "36258"), ([(400, "N° 36258")], "36258"), ([(355, "Customer"), (402, "# 36258")], None), ([(40, "# 36258")], None), ([(400, "Store # 36258")], None)])
def test_a_marked_number_counts_only_below_the_title(line, number):
    document = shop_bill((25, line))
    assert document.document_number == number and document.metadata.audit_status == ("VALID" if number else "INCOMPLETE")


@pytest.mark.parametrize("below, name", [("Chairs, Furniture, FUR-CH-4421", "Oak chair Chairs, Furniture, FUR-CH-4421"), ("Thank you for your business", "Oak chair"), ("Goods are not returnable.", "Oak chair")])
def test_a_line_below_the_only_item(below, name):
    item, = shop_bill((25, [(400, "# 36258")]), below=below).items
    assert (item.item_no, item.description) == (None, name)


@pytest.mark.parametrize("first, second, currency", [("Seattle, United", "States", "USD"), ("Springfield, IL", "62704", "USD"), ("Springfield, IL", "62704 Main", None), ("Dubai, United", "Arab Emirates", None), ("Auckland, New", "Zealand", None), ("Toronto, ON", "M5V 2T6", "CAD")])
def test_an_address_on_two_lines(first, second, currency):
    assert shop_bill((84, [(40, second)]), place=first).currency == currency


@pytest.mark.parametrize("label, currency", [("Ship To:", None), ("Livrer à", None), ("Bill To:", "CAD")])
def test_a_delivery_to_canada_does_not_make_the_dollar_canadian(label, currency):
    assert shop_bill((64, [(40, label)]), (86, [(40, "Canada")]), place="Toronto").currency == currency


@pytest.mark.parametrize("codes, field", [(["FUR-CH-4421", "OFF-PA-1002"], "material"), (["1", "2"], "item_no"), (["000010", "000020"], "item_no")])
def test_what_stands_below_item(codes, field):
    values, columns = heuristics.Values([]), [heuristics.Column(n, 40 + 60 * i, 90 + 60 * i, h) for i, (n, h) in enumerate([("item_no", "Item"), ("quantity", "Quantity"), ("unit_price", "Rate"), ("line_total", "Amount")])]
    roles = heuristics.findRoles(columns, [heuristics.Line([code, "2", "10.00", "20.00"]) for code in codes], values)
    assert roles[field] == 0


def test_the_model_is_not_asked_about_a_blank_form(monkeypatch):
    """A date and an amount in one row are no table, and no answer about them could ever be confirmed."""
    monkeypatch.setattr(llm_fallback, "load", lambda: pytest.fail("the model was loaded"))
    page = OnePage((0, [(400, "INVOICE")]), (60, [(350, "Date:"), (430, "Jun 5, 2026")]), (75, [(40, "Bill To:"), (350, "Balance Due:"), (450, "$0.00")]), (110, [(40, "Item"), (150, "Quantity"), (350, "Rate"), (450, "Amount")]), (150, [(350, "Total:"), (450, "$0.00")]))
    document = heuristics.parse([page], "a.pdf")
    assert document.items == [] and document.metadata.audit_status == "INCOMPLETE"
    assert llm_fallback.improve(document, [page]) is document


def test_the_model_stays_loaded_between_two_files(monkeypatch):
    from sap2data import parse_many, router
    seen = []
    monkeypatch.setattr(router, "MAX_WAITING", 1)
    monkeypatch.setattr(llm_fallback, "improve", lambda document, pages: seen.append("asked") or document)
    monkeypatch.setattr(llm_fallback, "unload", lambda: seen.append("unloaded"))
    pdf = ROOT / "tests" / "samples" / "invoice_unusual_labels.pdf"
    list(parse_many([pdf, pdf]))
    assert seen == ["asked", "asked", "unloaded"]


@pytest.mark.parametrize("text, number", [("Invoice #36258", "36258"), ("Invoice#36258", "36258"), ("Invoice No.36258", "36258"), ("Invoice No.INV-083929", "INV-083929"), ("Facture n°36258", "36258"), ("Invoice #58", "58"), ("Invoice # 58", "58"), ("Inv. No. 36258", "36258"),
                                          ("Invoice no: #36258", "36258"), ("Order #36258", None), ("Customer #36258", None), ("PO # 58", None)])
def test_ways_to_write_the_number(text, number):
    assert shop_bill((25, [(400, text)])).document_number == number


def test_an_item_without_a_name_is_not_certain():
    page = OnePage((0, [(40, "Harrow & Pike"), (400, "Invoice #36258")]), (60, [(40, "Date: 2026-03-14")]), (75, [(40, "Currency: USD")]), (110, [(40, "Item"), (250, "Quantity"), (350, "Rate"), (450, "Amount")]),
                   (130, [(40, "1"), (250, "2"), (350, "10.00"), (450, "20.00")]), (200, [(350, "Total:"), (450, "20.00")]))
    document = heuristics.parse([page], "a.pdf")
    assert document.metadata.audit_status == "INCOMPLETE" and any("no name was found" in n for n in document.metadata.confidence_notes)


@pytest.mark.parametrize("heading, numbers, names", [("No. Item code", ("1.1", "1.2"), ["item_no", "material", "line_total"]), ("NO. INVOICE NUMBER", ("1", "2"), ["item_no", "reference", "line_total"]), ("N° Désignation", ("10", "20"), ["item_no", "description", "line_total"]), ("NO. ITEM", ("1", "2"), ["item_no", None, "line_total"]),
                                                    ("NO. INVOICE NUMBER", ("7", "3"), ["reference", "line_total"]), ("INVOICE NUMBER", ("1", "2"), ["reference", "line_total"])])
def test_one_heading_above_the_line_number_and_its_neighbour(heading, numbers, names):
    columns = [heuristics.Column(names[-2] or "item_no", 40, 150, heading), heuristics.Column("line_total", 300, 350, "Amount")]
    rows = rows_of(*([(40, n), (110, "11223344"), (310, "30.00")] for n in numbers))
    assert [c.name for c in heuristics.withLineNumber(columns, rows)] == names


def test_a_pound_sign_is_no_unit():
    """OCR takes a pound sign that stands alone in its column for an f."""
    page = OnePage((0, [(40, "Invoice #36258")]), (30, [(40, "Date: 2026-03-14")]), (110, [(40, "Description"), (200, "Quantity"), (280, "Price"), (350, "Total"), (450, "Unit")]),
                   (130, [(40, "Oak chair"), (200, "2"), (280, "10.00"), (350, "20.00"), (450, "f")]), (200, [(280, "Total amount"), (350, "20.00 £")]))
    item, = heuristics.parse([page], "a.pdf").items
    assert (item.description, item.unit) == ("Oak chair", None)


@pytest.mark.parametrize("above, text, number", [("Customer", "# 36258", None), ("Contract Number", "NFS-223456", None), (None, "NFS-223456", "NFS-223456"), (None, "NR4711", "NR4711"), (None, "No 36258", "36258"), (None, "Nr. 36258", "36258")])
def test_a_code_below_the_title_keeps_its_first_letters(above, text, number):
    """"NFS-223456" begins with an N, which is no mark. And "Customer" above a number says what it is."""
    lines = [(24, [(400, text)])] if not above else [(12, [(400, above)]), (24, [(400, text)])]
    assert shop_bill(*lines).document_number == number


def test_a_letter_needs_one_certain_reading():
    sure, unsure = ("Main-d'œuvre", "Main-d'œuvre"), ("Main-d'œuvre", "Main-d'?uvre")
    assert ocr.doubted(["Main-d'œuvre"], sure, unsure) == ocr.doubted(["Main-d'œuvre"], unsure, sure) == []
    assert [word for word, _ in ocr.doubted(["Main-d'œuvre"], unsure, unsure)] == ["Main-d'œuvre"]
    assert [word for word, _ in ocr.doubted(["Clé"], ("Clé", "Clé"), ("Cle", "Cle"))] == ["Clé"]


@pytest.mark.parametrize("shadow", [0, 0.5])
def test_french_accents_on_a_scan(tmp_path, shadow):
    """Also on a photo with a shadow on one side. There, the dark side was taken for drawn lines, which cut words into pieces."""
    answers = make(tmp_path / "scan.pdf", 30, lang="fr", kind="INVOICE", box="right", totals="all", rows=8, wrap=None, scanned={"angle": 0.7, "shadow": shadow})
    names = [i["description"] for i in answers["items"]]
    assert any("é" in n for n in names)
    document = parse_pdf(tmp_path / "scan.pdf", use_llm=False)
    assert [i.description for i in document.items] == names and document.metadata.audit_status == "VALID"


def test_even_light_leaves_a_normal_scan_alone():
    import numpy as np
    page = np.full((800, 600, 3), 240, np.uint8)
    page[300:310, 100:400] = 20
    assert ocr._evenLight(page) is page
    dark = (page * np.linspace(0.5, 1, 600)[None, :, None]).astype(np.uint8)
    light = ocr._evenLight(dark)
    assert light[100:200].min() > 200 and light[302:308, 110:390].max() < 90


def test_overlooked_text_is_found_and_a_line_is_not():
    page = np.full((400, 1200, 3), 255, np.uint8)
    page[100:104, 50:1100] = 0  # a drawn line
    page[200:224, 60:320, :] = 0  # a word whose letters touch
    page[200:224, 60:320:3, :] = 255
    page[208:212, 60:320, :] = 0
    seen = np.array([[[600, 200], [800, 200], [800, 230], [600, 230]]], np.float32)
    found = ocr._findLone(page, seen)
    assert len(found) == 1 and found[0][:, 0].min() < 70 and found[0][:, 0].max() > 310
    assert ocr._inside(np.array([[62, 205], [90, 205], [90, 220], [62, 220]]), found[0]) and not ocr._inside(seen[0], found[0])


def test_white_text_on_a_dark_band():
    """The background between white letters is no drawn line and no text of its own."""
    import cv2
    page = np.full((400, 1200, 3), 255, np.uint8)
    page[100:148, 50:1100] = (70, 30, 20)
    for n in range(12):
        cv2.putText(page, "Hl", (100 + 40 * n, 134), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2)
    page[110:138, 600:1050] = (70, 30, 20)
    box = np.array([[[95, 108], [590, 108], [590, 140], [95, 140]]], np.float32)
    boxes, cuts = ocr._cutAtLines(page, box)
    assert len(boxes) == 1 and cuts == [] and not len(ocr._findLone(page, box))


@pytest.mark.parametrize("heading, two", [("Material Description", True), ("No. Material Description", True), ("Article Désignation", True), ("Référence Description de l'article", True), ("Description", False), ("No. Description", False), ("Material", False), ("Quantity Description", False)])
def test_headings_that_can_be_two(heading, two):
    assert heuristics.twoNames(heading) is two


def test_codes_and_names_in_one_column_of_a_scan_are_not_certain():
    """If nothing tells whether "Material Description" is one column or two, the result says so."""
    rows = ((0, [(40, "Harrow & Pike"), (400, "Invoice #36258")]), (30, [(40, "Date: 2026-03-14")]), (45, [(40, "Currency: USD")]), (110, [(40, "Material Description"), (250, "Quantity"), (350, "Unit price"), (450, "Amount")]),
            (130, [(40, "A85490 Safety valve"), (250, "2"), (350, "10.00"), (450, "20.00")]), (200, [(350, "Total:"), (450, "20.00")]))
    page = OnePage(*rows)
    assert heuristics.parse([page], "x.pdf").metadata.audit_status == "VALID"
    page.scanned = True
    document = heuristics.parse([page], "x.pdf")
    assert document.metadata.audit_status == "INCOMPLETE" and any("material of item 1" in n for n in document.metadata.confidence_notes)


def letters_at(*places):
    """A white page with dark letters, 10 pixels wide, that begin at these places."""
    import numpy as np
    page = np.full((300, 900, 3), 255, np.uint8)
    for x in places:
        page[105:130, x:x + 10] = 0
    return page


frame = lambda x0, x1: [[x0, 100], [x1, 100], [x1, 135], [x0, 135]]


@pytest.mark.parametrize("first, second", [((95, 175), (152, 330)), ((95, 215), (175, 330)), ((95, 190), (155, 330))])
def test_the_end_of_a_code_is_not_read_twice(first, second):
    """The boxes of a code and of the text beside it overlap: "MX31471" and "1 Poignée". Each letter belongs to one of them."""
    import numpy as np
    page = letters_at(100, 113, 126, 139, 155, 200, 213, 226, 250, 263, 276, 300)
    one, two = ocr._partBoxes(page, np.array([frame(*first), frame(*second)], np.float32)).values()
    assert 165 <= one[:, 0].max() <= two[:, 0].min() <= 200 and one[:, 0].min() == 95 and two[:, 0].max() == 330


def test_a_box_that_ends_inside_a_word_gets_the_rest_of_it():
    """One box holds "Hydraulic hos" and half of the "e", the other one "se"."""
    import numpy as np
    page = letters_at(100, 113, 140, 153, 166, 179)
    box, = ocr._partBoxes(page, np.array([frame(95, 183), frame(164, 198)], np.float32)).values()
    assert (round(float(box[:, 0].min())), round(float(box[:, 0].max()))) == (95, 198)


def test_boxes_that_share_only_white_stay_as_they_are():
    import numpy as np
    page = letters_at(100, 113, 200, 213)
    assert ocr._partBoxes(page, np.array([frame(95, 170), frame(150, 230)], np.float32)) is None
    assert ocr._partBoxes(page, np.array([frame(95, 130), frame(190, 230)], np.float32)) is None


@pytest.mark.parametrize("gap, names", [(True, ["item_no", "material", "description", "line_total"]), (False, ["item_no", "description", "line_total"])])
def test_one_heading_above_codes_and_names(gap, names):
    """A scan can bring the headings "Material" and "Description" together. A wide space between them tells that they are two."""
    from sap2data.ocr import Cell, Word
    at = 110 if gap else 76
    head, = rows_of([(40, "No."), (300, "Amount")])
    words = [Word("Material", 60, 95 if gap else 73, 0, 10), Word("Description", at, at + 40, 0, 10)]
    head.cells.insert(1, Cell("Material Description", 60, at + 40, words))
    rows = []
    for code, name in (("A85490", "Safety valve"), ("1098658", "Bearing 6204")):
        row, = rows_of([(40, "1"), (300, "30.00")])
        first, *more = name.split()
        row.cells.insert(1, Cell(f"{code} {name}", 60, 170, [Word(code, 60, 98, 0, 10), Word(first, 110, 135, 0, 10), Word(more[0], 138, 170, 0, 10)]))
        rows.append(row)
    columns = [heuristics.Column("item_no", 40, 52, "No."), heuristics.Column("description", 60, at + 40, "Material Description"), heuristics.Column("line_total", 300, 330, "Amount")]
    found = heuristics.withMaterial(columns, rows, [head])
    assert [c.name for c in found] == names
    texts, _ = heuristics.fit(rows[1], found, heuristics.Values([]))
    assert texts[1:-1] == (["1098658", "Bearing 6204"] if gap else ["1098658 Bearing 6204"])


@pytest.mark.parametrize("more, number", [("with us 309992", "309992"), ("chez nous 309992", "309992"), ("309992", "309992"), ("Quantity 309992", None)])
def test_the_vendor_number_stands_on_the_nearest_line(more, number):
    """On a crooked scan, a value can stand between two lines, and a label can go on in the next cell."""
    page = OnePage((0, [(40, "Harrow & Pike"), (300, "Invoice no.")]), (6, [(420, "26/84042")]), (13, [(300, "Your vendor no.")]), (17, [(410, more)]), (30, [(300, "Currency"), (420, "USD")]))
    assert heuristics.parse([page], "x.pdf").vendor_id == number


@pytest.mark.parametrize("label, name", [("Sumofitemswithout tax", "net_total"), ("Sumofitems", "net_total"), ("Net valueofall items:", "net_total"), ("Totalofall items", "net_total"), ("Sommedesarticles", "net_total"), ("Allseasonstyres", None)])
def test_labels_of_totals_without_their_spaces(label, name):
    assert (labels.amountLabel(label) or [None])[0] == name


def bent_bill(label, last):
    """A photo of a bent page: the right half of every line stands lower than the left one."""
    page = OnePage((0, [(40, "Harrow & Pike"), (400, "Invoice #36258")]), (30, [(40, "Date: 2026-03-14")]), (45, [(40, "Currency: USD")]), (100, [(40, "Pos"), (90, "Item code"), (180, "Product")]), (107, [(300, "Quantity"), (380, "Unit price"), (460, "Amount")]),
                   (120, [(40, "1"), (90, "A13541"), (180, "Bearing 6204")]), (127, [(300, "2"), (380, "10.00"), (460, "20.00")]), (140, [(40, "2"), (90, "A90825"), (180, "Hex bolt M8")]), (147, [(300, "3"), (380, "10.00"), (460, "30.00")]),
                   (170, [(330, label), (460, last)]), (185, [(330, "VAT 20%:"), (460, "10.00")]), (200, [(330, "Amount to be paid:"), (460, "60.00")]))
    page.scanned = True
    return heuristics.parse([page], "x.pdf")


@pytest.mark.parametrize("label", ["Net value of all items:", "Netvalu ofal itms"])
def test_a_total_is_no_part_of_a_name(label):
    document = bent_bill(label, "50.00")
    assert [(i.material, i.description, i.line_total) for i in document.items] == [("A13541", "Bearing 6204", 20), ("A90825", "Hex bolt M8", 30)]


def test_the_sum_of_the_items_is_no_tax():
    """The label of the net total is hardly readable, and only its last word is known."""
    page = OnePage((0, [(40, "Harrow & Pike"), (400, "Invoice #36258")]), (30, [(40, "Date: 2026-03-14")]), (45, [(40, "Currency: USD")]), (110, [(40, "Description"), (250, "Quantity"), (350, "Unit price"), (450, "Amount")]),
                   (130, [(40, "Oak chair"), (250, "2"), (350, "10.00"), (450, "20.00")]), (160, [(300, "Smofitmswtout tax"), (450, "20.00")]), (175, [(300, "Sales tax 0%"), (450, "0.00")]), (190, [(300, "Total including sales tax"), (450, "20.00")]))
    page.scanned = True
    document = heuristics.parse([page], "x.pdf")
    assert document.net_total == 20 or document.metadata.audit_status != "VALID"


@pytest.mark.parametrize("label, idea", [("Compte foumisseur", "vendor"), ("N° foumisseur", "vendor"), ("Nurnéro de facture", "number"), ("Internal", None)])
def test_letters_that_look_like_others(label, idea):
    """On a blurred scan, "rn" looks like "m"."""
    assert (idea in labels.ideas(label)[0]) if idea else labels.ideas(label)[1] == 1


@pytest.mark.parametrize("height", [9, 13])
def test_a_name_that_goes_on_after_a_page_break(height):
    """Its lines are 12 apart. On a scan, the text looks higher than that."""
    def tall(page):
        for row in page.rows:
            row.bottom = row.top + height
            for word in (w for c in row.cells for w in c.words):
                word.bottom = word.top + height
        return page
    head = (100, [(40, "Item code"), (120, "Description"), (300, "Quantity"), (380, "Unit price"), (460, "Amount")])
    item = lambda y, code, name, n: (y, [(40, code), (120, name), (300, str(n)), (380, "7.00"), (460, f"{7 * n}.00")])
    more = lambda y, text: (y, [(120, text)])
    first = tall(OnePage((0, [(40, "Harrow & Pike"), (400, "Invoice #36258")]), (30, [(40, "Date: 2026-03-14")]), (45, [(40, "Currency: USD")]), head,
                         item(120, "A13541", "Copper wire, long", 2), more(132, "and galvanized,"), more(144, "for kitchens"), item(157, "A90825", "Oak chair, long", 3), more(169, "and painted,")))
    second = tall(OnePage(head, more(120, "for gardens"), item(133, "A77120", "Hex bolt, long", 4), more(145, "and galvanized,"), more(157, "for bridges"), (190, [(380, "Total:"), (460, "63.00")])))
    second.number = 2
    names = [i.description for i in heuristics.parse([first, second], "x.pdf").items]
    assert names == ["Copper wire, long and galvanized, for kitchens", "Oak chair, long and painted, for gardens", "Hex bolt, long and galvanized, for bridges"]


def test_text_at_the_top_of_a_page_without_another_item():
    """The last line of a name, and then the totals: there is no item that follows."""
    head = (100, [(40, "Item code"), (120, "Description"), (300, "Quantity"), (380, "Unit price"), (460, "Amount")])
    first = OnePage((0, [(40, "Harrow & Pike"), (400, "Invoice #36258")]), (30, [(40, "Date: 2026-03-14")]), (45, [(40, "Currency: USD")]), head,
                    (120, [(40, "A13541"), (120, "Copper wire, long"), (300, "2"), (380, "7.00"), (460, "14.00")]), (132, [(120, "and galvanized")]),
                    (145, [(40, "A90825"), (120, "Oak chair, long"), (300, "3"), (380, "7.00"), (460, "21.00")]))
    second = OnePage(head, (120, [(120, "and painted")]), (160, [(380, "Total:"), (460, "35.00")]))
    second.number = 2
    document = heuristics.parse([first, second], "x.pdf")
    assert [i.description for i in document.items] == ["Copper wire, long and galvanized", "Oak chair, long and painted"]


@pytest.mark.parametrize("numbers, right", [("1 2 3", True), ("10 20 30", True), ("1.1 1.2 1.3 2.1", True), ("1.10 1.20 2.10", True), ("1.1 2.1 3.1", True), ("1.2 1.1", False), ("156 797", False), ("1.1 3.7", False), ("1 1.1 2", False)])
def test_numbers_of_lines_count_up(numbers, right):
    assert heuristics.countsUp([tuple(map(int, n.split("."))) for n in numbers.split()]) is right


@pytest.mark.parametrize("total, status", [("Total including 20% VAT1 048.00", "INCOMPLETE"), ("Thank you", "VALID")])
def test_a_gross_total_that_cannot_be_read(total, status):
    """Its label runs into the amount. Then the net total alone proves too little."""
    page = OnePage((0, [(40, "Harrow & Pike"), (400, "Invoice #36258")]), (30, [(40, "Date: 2026-03-14")]), (45, [(40, "Currency: USD")]), (110, [(40, "Item"), (250, "Quantity"), (350, "Rate"), (450, "Amount")]),
                   (130, [(40, "Oak chair"), (250, "2"), (350, "10.00"), (450, "20.00")]), (160, [(350, "Net value of all items:"), (460, "20.00")]), (190, [(300, total)]))
    document = heuristics.parse([page], "x.pdf")
    assert document.net_total == 20 and document.gross_total is None and document.metadata.audit_status == status


def test_a_label_in_two_cells_on_two_lines():
    """A crooked scan: "Your vendor" and "no. with us:" are one label. The number of the customer stands close above it."""
    page = OnePage((0, [(40, "Harrow & Pike"), (300, "Customer")]), (6, [(345, "no.:"), (430, "99353")]), (13, [(300, "Your vendor")]), (18, [(360, "no. with us:"), (430, "516449")]), (31, [(300, "Currency:"), (430, "USD")]))
    assert heuristics.parse([page], "x.pdf").vendor_id == "516449"


def test_a_vendor_label_without_its_number_is_not_certain():
    rows = ((0, [(40, "Harrow & Pike"), (400, "Invoice #36258")]), (30, [(40, "Date: 2026-03-14")]), (45, [(40, "Currency: USD")]), (60, [(40, "Your vendor")]), (110, [(40, "Item"), (250, "Quantity"), (350, "Rate"), (450, "Amount")]),
            (130, [(40, "Oak chair"), (250, "2"), (350, "10.00"), (450, "20.00")]), (200, [(350, "Total:"), (450, "20.00")]))
    page = OnePage(*rows)
    page.scanned = True
    document = heuristics.parse([page], "x.pdf")
    assert document.vendor_id is None and document.metadata.audit_status == "INCOMPLETE" and any("vendor number" in n for n in document.metadata.confidence_notes)


def test_an_item_with_the_word_net_in_its_name_is_no_total():
    rows = rows_of([(40, "Filet net 50 cm"), (360, "297 x 0,00"), (530, "0,00 €")], [(40, "Total net"), (530, "10,00 €")], [(40, "Northbank"), (360, "Total net"), (530, "10,00 €")])
    assert [heuristics.isTotal(r, heuristics.Values(["0,00", "10,00"])) for r in rows] == [False, True, True]


def test_a_free_item_in_a_table_without_headings_does_not_go_unnoticed():
    rows = [(110, [(40, "Oak chair"), (360, "2 x 10.00"), (530, "20.00")]), (124, [(40, "Filet net 50 cm"), (360, "7 x 0.00"), (530, "0.00")]), (138, [(40, "Copper wire"), (360, "3 x 5.00"), (530, "15.00")])]
    page = OnePage((0, [(40, "Harrow & Pike"), (400, "Invoice #36258")]), (30, [(40, "Date: 2026-03-14")]), (45, [(40, "Currency: USD")]), *rows, (170, [(350, "Total:"), (530, "35.00")]))
    document = heuristics.parse([page], "x.pdf")
    assert len(document.items) == 3 or document.metadata.audit_status == "INCOMPLETE"
    assert not heuristics.isFree(rows_of([(40, "GST"), (360, "0.00 x 0.00"), (530, "0.00")])[0], heuristics.Values(["0.00"]))


def test_a_code_in_front_of_a_name_does_not_go_unnoticed():
    """A code in a column of its own that came into the name, on a scan with a broken heading."""
    row, = rows_of([(40, "1"), (70, "A96758"), (130, "Oak chair"), (300, "2"), (350, "10.00"), (450, "20.00")])
    page = type("Page", (), {"rows": [row]})()
    values = heuristics.Values(["10.00", "20.00"])
    item = LineItem(item_no="1", description="A96758 Oak chair", quantity=2, unit_price=10, line_total=20)
    assert heuristics.leftOut([item], [page], [], values) == ["description of item 1"]
    assert heuristics.leftOut([item.model_copy(update={"material": "A96758", "description": "Oak chair"})], [page], [], values) == []


def test_a_number_behind_a_name_does_not_go_unnoticed():
    """The number of pieces that were ordered stands in a column of its own, and came into the name."""
    row, other = rows_of([(40, "1"), (130, "Oak chair"), (260, "259"), (300, "2"), (350, "10.00"), (450, "20.00")], [(40, "1"), (130, "Oak chair 259"), (300, "2"), (350, "10.00"), (450, "20.00")])
    item = LineItem(item_no="1", description="Oak chair 259", quantity=2, unit_price=10, line_total=20)
    for r, want in ((row, ["description of item 1"]), (other, [])):
        assert heuristics.leftOut([item], [type("Page", (), {"rows": [r]})()], [], heuristics.Values(["10.00", "20.00"])) == want


def test_a_unit_in_front_of_a_name_does_not_go_unnoticed():
    """The unit stands behind the price, and came into the name."""
    row, other = rows_of([(40, "20.00"), (130, "2"), (300, "10.00 EA"), (390, "Oak chair")], [(40, "20.00"), (130, "2"), (300, "10.00"), (390, "EA Oak chair")])
    item = LineItem(description="EA Oak chair", quantity=2, unit_price=10, line_total=20)
    for r, want in ((row, ["description of item 1"]), (other, [])):
        assert heuristics.leftOut([item], [type("Page", (), {"rows": [r]})()], [], heuristics.Values(["10.00", "20.00"])) == want


def test_codes_and_names_below_unknown_headings_are_not_certain():
    heads = ((70, "Référence Description de l'article"), (250, "Xyzzy"), (350, "Plugh"), (450, "Quux"))
    item = ((40, "1"), (70, "MX42583 Boulon M8"), (250, "2"), (350, "10.00"), (450, "20.00"))
    page = OnePage((0, [(40, "Harrow & Pike"), (400, "Facture n° 36258")]), (30, [(40, "Date: 24/05/2026")]), (45, [(40, "Devise: EUR")]), (110, [(40, "N°"), *heads]), (130, list(item)), (160, [(350, "Montant à régler:"), (450, "20.00")]))
    page = router.Page(1, True, page.rows)
    document = heuristics.parse([page], "x.pdf")
    assert document.items[0].material == "MX42583" or document.metadata.audit_status == "INCOMPLETE"


def test_two_spellings_of_one_word_on_a_page(monkeypatch):
    """OCR read "Furniture" once as "Fumiture", with both of its readings."""
    import numpy as np
    texts = ["Furniture", "Fumiture", "Copper"]

    class Engine:
        def get_crop_img_list(self, image, boxes):
            return [np.full((20, 100, 3), 255, np.uint8) for _ in boxes]

        def text_cls(self, crops):
            return None, [("0", 1.0)] * len(crops)
    boxes = np.float32([[[50, y], [150, y], [150, y + 20], [50, y + 20]] for y in (50, 100, 150)])
    monkeypatch.setattr(ocr, "_ocrEngine", lambda: Engine())
    monkeypatch.setattr(ocr, "_findLines", lambda engine, image: boxes)
    monkeypatch.setattr(ocr, "_findLone", lambda image, boxes: [])
    monkeypatch.setattr(ocr, "_read", lambda engine, crops: [(t, 0.99, t) for t in texts[:len(crops)]])
    assert ocr._ocrWords(np.full((300, 300, 3), 255, np.uint8))[1] == [("Fumiture", "Furniture")]


@pytest.mark.parametrize("label, sure", [("Comptefoumisseur", False), ("N° foumisscur", False), ("Suppller account", False), ("Payable jusqu'au", True), ("N° client", True), ("Cashier number", True), ("Fournitures", True)])
def test_a_misread_label_of_the_vendor_does_not_go_unnoticed(label, sure):
    page = OnePage((0, [(40, "Harrow & Pike"), (400, "Facture n° 36258")]), (30, [(40, "Date: 24/05/2026")]), (45, [(40, "Devise: EUR")]), (60, [(40, f"{label}: 109656")]),
                   (110, [(40, "Description"), (250, "Quantité"), (350, "Prix unitaire"), (450, "Montant")]), (130, [(40, "Boulon M8"), (250, "2"), (350, "10,00"), (450, "20,00")]), (160, [(350, "Total TTC"), (450, "20,00")]))
    document = heuristics.parse([router.Page(1, True, page.rows)], "x.pdf")
    assert document.metadata.audit_status == ("VALID" if sure else "INCOMPLETE") or document.vendor_id == "109656"


def test_a_word_that_sticks_to_the_document_number():
    page = lambda text: router.Page(1, True, OnePage((0, [(40, text)]), (30, [(40, "Date: 24/05/2026")]), (45, [(40, "Currency: EUR")]), (110, [(40, "Description"), (250, "Quantity"), (350, "Unit price"), (450, "Amount")]),
                                                     (130, [(40, "Oak chair"), (250, "2"), (350, "10.00"), (450, "20.00")]), (160, [(350, "Total"), (450, "20.00")])).rows)
    assert heuristics.parse([page("This is our invoice no. 26/08744foryou.")], "x").metadata.audit_status == "INCOMPLETE"
    assert heuristics.parse([page("This is our invoice no. 26/08744.")], "x").metadata.audit_status == "VALID"


@pytest.mark.parametrize("label", ["Amounttobe paid", "Amount tobepaid", "Amxxnt dxe"])
def test_a_gross_total_that_is_the_net_total_does_not_go_unnoticed(label):
    page = OnePage((0, [(40, "Harrow & Pike"), (400, "Invoice #36258")]), (30, [(40, "Date: 2026-03-14")]), (45, [(40, "Currency: USD")]), (110, [(40, "Description"), (250, "Quantity"), (350, "Unit price"), (450, "Amount")]),
                   (130, [(40, "Oak chair"), (250, "2"), (350, "10.00"), (450, "20.00")]), (160, [(350, "Total net"), (450, "20.00")]), (175, [(350, "Tax (0%)"), (450, "0.00")]), (190, [(350, label), (450, "20.00")]))
    document = heuristics.parse([router.Page(1, True, page.rows)], "x.pdf")
    assert document.gross_total == 20 or document.metadata.audit_status == "INCOMPLETE"


def test_a_list_price_with_a_discount_below_joined_headings():
    row = lambda *texts: rows_of([(x, t) for x, t in zip((40, 100, 250, 330, 400, 450, 500), texts)])[0]
    pages = [router.Page(1, True, [row("1", "Oak chair", "705", "77.61 £", "15.0", "65.97 £", "46,508.85 £"), row("2", "Paint", "2", "9.00", "10.00", "20.00")])]
    values = heuristics.Values(["77.61", "46,508.85", "20.00"])
    items = [LineItem(description="Oak chair", quantity=705, unit_price=65.97, line_total=46508.85), LineItem(description="Paint", quantity=2, unit_price=10, line_total=20)]
    heuristics.listPrices(items, pages, values)
    assert [(i.unit_price, i.discount_percent) for i in items] == [(77.61, 15), (10, None)]


def test_a_dashed_line_is_no_text():
    line = [([[x, 50], [x + 5, 50], [x + 5, 60], [x, 60]], "-", 0.9) for x in range(50, 400, 60)]
    name = [([[50, 70], [150, 70], [150, 80], [50, 80]], "Oak chair", 0.9)]
    rows, _, _ = ocr._asRows(line + name, [], 0, 1.0)
    assert [r.text for r in rows] == ["Oak chair"]


def test_ceuvre_is_no_word():
    class Engine:
        def text_rec(self, crops, return_word_box):
            return [("Main-d'ceuvre", 0.99, [None] * 4 + [[0.99] * 13])], 0
    (text, _, sure), = ocr._read(Engine(), [None])
    assert text == "Main-d'ceuvre" and sure == "Main-d'??uvre"


def test_a_long_label_with_a_letter_too_many():
    assert labels.ideas("Compte foumnisseur:")[0] == labels.ideas("Compte fournisseur:")[0] and labels.ideas("Compte foumnisseur:")[1] == 0
    assert labels.ideas("Fourchette:") == ([], 1)


def scanned_bill(*totals, heads=((250, "Quantity"), (350, "Rate"), (450, "Amount")), item=((40, "Oak chair"), (250, "2"), (350, "10.00"), (450, "20.00"))):
    page = OnePage((0, [(40, "Harrow & Pike"), (400, "Invoice #36258")]), (30, [(40, "Date: 2026-03-14")]), (45, [(40, "Currency: USD")]), (110, [(40, "Item"), *heads]), (130, list(item)), *((160 + 15 * n, [(350, a), (460, b)]) for n, (a, b) in enumerate(totals)))
    page.scanned = True
    return heuristics.parse([page], "x.pdf")


@pytest.mark.parametrize("label, gross", [("Amount to bepaid:", 23), ("Amount tobepaid:", 23), ("Amxxnt tq be:", None)])
def test_a_larger_amount_below_the_net_total_does_not_go_unnoticed(label, gross):
    document = scanned_bill(("Net total:", "20.00"), ("Tax 5 %:", "1.00"), ("PST 10 %:", "2.00"), (label, "23.00"))
    assert document.gross_total == gross and (gross or document.metadata.audit_status != "VALID")


def test_an_amount_that_could_be_the_price_does_not_go_unnoticed():
    """OCR brought the headings of the price and of its base together."""
    heads = ((250, "Quantity"), (350, "Xyzzy"), (450, "Amount"))
    assert scanned_bill(("Total:", "20.00"), heads=heads, item=((40, "Oak chair"), (250, "200"), (350, "10.07"), (450, "20.00"))).metadata.audit_status == "INCOMPLETE"


def test_a_dash_is_no_number_of_a_line():
    head = (110, [(40, "Pos."), (90, "Description"), (250, "Quantity"), (350, "Rate"), (450, "Amount")])
    page = OnePage((0, [(40, "Harrow & Pike"), (400, "Invoice #36258")]), (30, [(40, "Date: 2026-03-14")]), (45, [(40, "Currency: USD")]), head,
                   (130, [(40, "-"), (90, "Oak chair"), (250, "2"), (350, "10.00"), (450, "20.00")]), (145, [(40, "2"), (90, "Oak table"), (250, "1"), (350, "10.00"), (450, "10.00")]), (180, [(350, "Total:"), (460, "30.00")]))
    page.scanned = True
    document = heuristics.parse([page], "x.pdf")
    assert document.items[0].item_no is None and document.metadata.audit_status == "INCOMPLETE" and "item_no of item 1" in str(document.metadata.confidence_notes)


def test_oe_is_read_as_one_letter():
    class Engine:
        def text_rec(self, crops, return_word_box):
            return [("Main-d'œeuvre", 0.9, [0, 0, 0, 0, [0.99] * 13]), ("d'œeuvre", 0.9, [0, 0, 0, 0, [0.99, 0.99, 0.99, 0.5, 0.99, 0.99, 0.99, 0.99]])], 0
    assert ocr._read(Engine(), [1, 2]) == [("Main-d'œuvre", 0.9, "Main-d'œuvre"), ("d'œuvre", 0.9, "d'?uvre")]


def test_text_beside_an_item_that_is_in_no_field():
    page = OnePage((0, [(40, "10 MX12823"), (150, "Copper wire"), (300, "5"), (340, "KG"), (400, "2.00"), (460, "10.00")]))
    item = LineItem(description="Copper wire", quantity=5, unit="KG", unit_price=2, line_total=10)
    assert heuristics.leftOut([item], [page], [], heuristics.Values([])) == ["the text MX12823 beside item 1"]
    assert heuristics.leftOut([item.model_copy(update={"material": "MX12823"})], [page], [], heuristics.Values([])) == []


def test_an_invoice_without_a_title_can_name_an_order():
    page = OnePage((0, [(40, "Harrow & Pike"), (350, "Invoice ID: 4711-88")]), (15, [(350, "Invoice date: 2026-03-14")]), (30, [(350, "Your PO reference: 87112233")]), (45, [(350, "Currency: USD")]),
                   (110, [(40, "Item"), (250, "Quantity"), (350, "Unit price"), (450, "Amount")]), (130, [(40, "Oak chair"), (250, "2"), (350, "10.00"), (450, "20.00")]),
                   (160, [(350, "Subtotal:"), (450, "20.00")]), (175, [(350, "Tax 10 %:"), (450, "2.00")]), (190, [(350, "Total:"), (450, "22.00")]))
    document = heuristics.parse([page], "x.pdf")
    assert (document.document_type, document.document_number, document.gross_total) == ("INVOICE", "4711-88", 22)


def test_numbers_of_lines_that_count_up_confirm_each_other():
    """The "3" that was read in two ways can stand anywhere on the page, such as in a logo."""
    def doubts(*numbers):
        return heuristics.readTwice({}, [LineItem(item_no=n, quantity=1, unit_price=2, line_total=2) for n in numbers], [("3", "nothing")], heuristics.Values([]))
    assert doubts("1", "2", "3") == [] and doubts("1", "3") == ["item_no of item 2"] and doubts("2", "3") == ["item_no of item 2"]


@pytest.mark.parametrize("form", FORMS)
def test_several_discounts_and_price_conditions(form, tmp_path):
    """The forms of generate_pictures.py, as digital PDFs."""
    for seed in range(1, 26):
        pdf, want = FORMS[form](seed)
        (tmp_path / "new.pdf").write_bytes(pdf)
        document = parse_pdf(tmp_path / "new.pdf", use_llm=False)
        check(document, want)
        assert (document.metadata.audit_status, document.other_charges) == (want["status"], want.get("other_charges")), (seed, document.metadata.confidence_notes)


COMMON_LABELS = {  # as they stand on bills in English and French, from general knowledge
    "number": ("Invoice number|Invoice no|Invoice no.|Invoice #|Invoice Nr|Inv #|Inv. no.|Inv no|Invoice ID|Invoice code|Invoice ref|Invoice reference|Invoice ref.|Bill number|Bill no.|Bill #|Billing number|Document number"
        "|Document no.|Doc no.|Doc #|Tax invoice no|Tax invoice number|Sales invoice no.|Reference invoice|Our invoice no|Invoice serial number|Invoice identifier|Number|No.|N°|Numéro|Numéro de facture|No de facture"
        "|N° de facture|N° facture|Facture n°|Facture no|Facture no.|Facture numéro|Facture #|Facture N°|Fact. n°|Fact. no|N° fact.|Num. facture|Num facture|Nº facture|Réf. facture|Référence facture"
        "|Référence de la facture|Référence de facture|Numéro du document|N° de document|N° document|Document n°|Numéro de pièce|N° de pièce|Pièce n°|Identifiant de facture|Identifiant facture|Code facture"
        "|Facture de vente n°|Receipt number|Receipt no.|Reçu n°|Note d'honoraires n°|Statement number|Statement no.|Notre facture n°"),
    "date": ("Invoice date|Date|Date of invoice|Date of issue|Issue date|Issued|Issued on|Issued date|Date issued|Bill date|Billing date|Billed on|Invoiced on|Invoiced|Date invoiced|Document date|Doc date|Doc. date|Tax date"
        "|Tax point|Tax point date|Dated|Invoice issue date|Invoice created|Created on|Creation date|Date created|Date of creation|Date raised|Raised on|Date sent|Sent on|Statement date|Receipt date|Date facture"
        "|Date de facture|Date de la facture|Date facturation|Date de facturation|Date de la facturation|Date d'émission|Date émission|Date d'émission de la facture|Émise le|Émis le|Émission|Facture émise le|Facturé le"
        "|Facture du|Facture datée du|En date du|Le|Date du document|Date document|Date de création|Créée le|Créé le|Date d'établissement|Établie le|Établi le|Fait le|Date d'édition|Éditée le|Édité le|Date pièce"
        "|Date de pièce|Date de la pièce|Date d'envoi|Envoyée le|Datée du|Date du jour|Date du reçu"),
    "not a date of the bill": ("Due date|Payment due|Payment due date|Due by|Due on|Pay by|Payable by|Terms|Delivery date|Ship date|Date shipped|Service date|Date of service|Date of supply|Supply date|Order date|Date of order|Expiry date"
        "|Valid until|Date d'échéance|Échéance|Échéance le|À payer avant le|À régler avant le|Payable avant le|Payable le|Date limite de paiement|Date de paiement prévue|Date de livraison|Date de la prestation"
        "|Date de prestation|Date d'exécution|Date de réalisation|Date de commande|Date de la vente|Date d'expédition|Date de service|Valable jusqu'au|Règlement au|Period|Période|Date of birth"),
    "description": ("Description|Item description|Description of item|Description of items|Description of goods|Description of goods and services|Description of goods/services|Description of services|Description of service"
        "|Description of work|Work description|Work done|Work performed|Work completed|Services|Service|Services rendered|Services provided|Service description|Product description|Product/Service|Product / Service"
        "|Product or service|Product name|Products and services|Product & services|Goods|Goods and services|Goods & Services|Details|Item details|Detail|Particulars|Activity|Task|Tasks|Task description|Job"
        "|Job description|Project|Labour|Labor|Item name|Name|Désignation|Désignations|Désignation des articles|Désignation des produits|Désignation des prestations|Désignation du service|Désignation des marchandises"
        "|Désignation des travaux|Désignation/Description|Libellé|Libellé de l'article|Description de l'article|Description du produit|Description du service|Description des services|Description des travaux"
        "|Description de la prestation|Description des prestations|Descriptif|Détails|Détail|Détail des prestations|Détail de la prestation|Prestation|Prestations|Prestation de service|Prestations de services"
        "|Nature des travaux|Nature de la prestation|Nature des prestations|Nature du service|Nature|Produits et services|Produit/Service|Produit / Service|Produit ou service|Biens et services|Services rendus"
        "|Service rendu|Travaux effectués|Travaux|Travail effectué|Travaux réalisés|Tâche|Tâches|Activité|Intitulé|Objet|Mission|Marchandise|Marchandises|Main-d'œuvre|Main d'oeuvre"),
    "quantity": ("Quantity|Qty|Qty.|QTY|Quant.|Quantities|Units|No. of units|Number of units|Hours|Hrs|Hrs.|Hours worked|No. of hours|Number of hours|Total hours|Billable hours|Days|No. of days|Number of days|Days worked"
        "|Hours/Qty|Qty/Hrs|Qty / Hours|Hrs/Qty|Hours or quantity|Pcs|Count|Units sold|Quantity sold|Quantity ordered|Quantity shipped|Qty shipped|Qty ordered|Quantity delivered|Quantity invoiced|Quantity supplied"
        "|Quantité|Quantités|Qté|Qté.|Qtés|Qte|Quant|Nombre|Nbre|Nb|Nb.|Nbr|Nombre d'heures|Nb d'heures|Nb heures|Nbre d'heures|Heures|Heures travaillées|Heures facturées|Total heures|Jours|Nombre de jours|Nb jours"
        "|Nb de jours|Nbre de jours|Nombre d'unités|Quantité livrée|Quantité facturée|Quantité commandée|Quantité vendue|Qté livrée|Qté facturée|Qté/Heures|Heures/Qté|Durée|Durée (h)|Temps"),
    "unit_price": ("Unit price|Price|Rate|Unit cost|Cost|Price per unit|Price/unit|Price / unit|Price each|Each|Unit rate|Hourly rate|Rate per hour|Rate/hour|Rate/hr|Rate / hr|Hourly price|Price per hour|Daily rate|Day rate"
        "|Rate per day|Cost per unit|Cost per hour|Cost/unit|Item price|Item cost|Unit value|Unit amount|Unit price (excl. tax)|Unit price excl. VAT|Unit price ex. VAT|Price (excl. VAT)|Net price|Net unit price"
        "|List price|Selling price|Sales price|Charge per unit|U. price|U/Price|Prix unitaire|Prix unitaire HT|Prix unitaire (HT)|Prix unitaire H.T.|Prix unit.|Prix unit. HT|Prix Unit HT|P.U.|PU|P.U. HT|PU HT|PU H.T."
        "|P.U.H.T.|PUHT|PU (HT)|Prix|Prix HT|Prix H.T.|Prix à l'unité|Prix par unité|Prix/unité|Prix de l'unité|Prix par heure|Prix horaire|Prix de vente|Prix net|Prix unitaire net|Prix unitaire net HT"
        "|Prix unitaire hors taxe|Prix unitaire hors taxes|Prix unitaire hors TVA|Tarif|Tarifs|Tarif HT|Tarif unitaire|Tarif unitaire HT|Tarif horaire|Tarif journalier|Taux horaire|Taux journalier|Taux/heure"
        "|Coût unitaire|Coût|Coût horaire|Montant unitaire|Montant unitaire HT|Valeur unitaire|TJM"),
    "line_total": ("Total|Amount|Line total|Total price|Total amount|Total cost|Item total|Net amount|Net total|Subtotal|Sub-total|Sub total|Extended price|Extended amount|Extension|Ext. price|Ext. amount|Value|Net value"
        "|Total value|Total net|Amount excl. VAT|Amount (excl. VAT)|Amount ex. VAT|Amount ex VAT|Total excl. tax|Total excl. VAT|Total ex. VAT|Total (excl. VAT)|Line amount|Line price|Amount charged|Amount due"
        "|Total charge|Sum|Total HT|Total H.T.|Total (HT)|Montant|Montant HT|Montant H.T.|Montant (HT)|Montant total|Montant total HT|Montant net|Montant net HT|Total net HT|Total net|Prix total|Prix total HT"
        "|Prix total H.T.|Prix total hors taxes|Total ligne|Total ligne HT|Total de la ligne|Montant ligne|Montant de la ligne|Sous-total|Sous-total HT|Total partiel|Total hors taxe|Total hors taxes|Total hors TVA"
        "|Montant hors taxes|Montant hors taxe|Montant hors TVA|Valeur|Valeur HT|Valeur totale|Coût total|Somme|Prix global|Montant dû|Total général"),
    "discount": ("Discount|Discounts|Disc.|Disc %|Disc. %|Discount %|Discount (%)|Rebate|Allowance|Less|Remise|Remises|Remise %|Remise (%)|% remise|% Rem.|Rem.|Rem %|Rabais|Rabais %|Réduction|Réduction %|Réductions|Taux de remise"
        "|Escompte|Ristourne"),
    "other": ("VAT|VAT %|VAT rate|VAT (%)|Tax|Tax %|Tax rate|Sales tax|GST|GST/HST|HST|TVA|TVA %|TVA (%)|% TVA|Taux TVA|Taux de TVA|Taux de T.V.A.|Taxe|Taxes|TPS|TVQ|TPS/TVQ"),
    "net_total": ("Subtotal|Sub-total|Sub total|Net total|Total net|Net amount|Net|Net value|Total excl. VAT|Total excl. tax|Total ex. VAT|Total ex VAT|Total before tax|Total before taxes|Total before VAT|Amount before tax"
        "|Amount excl. VAT|Amount excluding VAT|Total excluding VAT|Total excluding tax|Total without tax|Total without VAT|Taxable amount|Taxable total|Taxable value|Net invoice amount|Total net amount|Net subtotal"
        "|Subtotal (excl. VAT)|Subtotal excl. tax|Subtotal before tax|Goods total|Total goods|Items total|Total (excl. VAT)|Pre-tax total|Pretax total|Total pre-tax|Invoice subtotal|Total HT|Total H.T.|Total (HT)"
        "|Montant HT|Montant H.T.|Montant total HT|Montant total H.T.|Sous-total|Sous total|Sous-total HT|Sous-total (HT)|Total hors taxe|Total hors taxes|Total hors TVA|Total hors T.V.A.|Montant hors taxes"
        "|Montant hors taxe|Montant hors TVA|Montant total hors taxes|Total net|Total net HT|Montant net|Montant net HT|Net HT|Base HT|Base imposable|Montant imposable|Total avant taxes|Total avant taxe"
        "|Montant avant taxes|Sous-total avant taxes|Prix total HT|Prix total (HT)|Prix total hors taxes|Prix HT|Somme HT|Total partiel|Total des prestations HT|Total marchandises|Total général HT|Total brut HT|Valeur HT"
        "|Total HT net"),
    "tax_amount": ("VAT|VAT 20%|VAT (20%)|VAT @ 20%|VAT amount|Total VAT|VAT total|Tax|Taxes|Tax amount|Total tax|Total taxes|Sales tax|Sales tax (8%)|Sales taxes|Tax due|Tax total|Tax (5%)|Tax 5%|Tax payable|Value added tax|GST"
        "|GST 5%|GST (5%)|HST|HST 13%|HST (13%)|GST/HST|GST / HST|PST|QST|QST (9.975%)|Plus VAT|Plus tax|Add VAT|Add: VAT|Output VAT|Applicable tax|Applicable taxes|Estimated tax|TVA|TVA 20%|TVA 20 %|TVA (20 %)"
        "|TVA à 20 %|T.V.A.|T.V.A. 20 %|Montant TVA|Montant de la TVA|Montant total TVA|Montant total de la TVA|Total TVA|Total de la TVA|Total T.V.A.|Taxe|Taxes|Montant des taxes|Total des taxes|Total taxes"
        "|Taxes applicables|TPS|TPS 5 %|TPS (5 %)|TVQ|TVQ 9,975 %|TVQ (9,975 %)|TVH|TVH 13 %|TPS/TVH|TPS/TVQ|Taxe sur la valeur ajoutée|TVA collectée|Plus TVA|TVA due"),
    "gross_total": ("Total|TOTAL|Grand total|Total due|Amount due|Total amount due|Total amount|Balance due|Total balance due|Amount payable|Total payable|Total to pay|Amount to pay|To pay|Please pay|Pay this amount|You owe"
        "|Amount owed|Amount owing|Total owing|Total owed|Balance owing|Invoice total|Total invoice|Invoice amount|Total invoice amount|Total invoice value|Bill total|Total bill|Final total|Final amount|Final price"
        "|Total price|Total cost|Total incl. VAT|Total incl. tax|Total inc. VAT|Total inc VAT|Total including VAT|Total including tax|Total with tax|Total with VAT|Total after tax|Total after taxes|Total (incl. VAT)"
        "|Total incl VAT|Gross total|Gross amount|Total gross|Net payable|Net amount due|Total due now|Outstanding balance|Amount outstanding|Total outstanding|Sum total|Sum due|Total CAD|Total USD|Total (CAD)"
        "|Total (USD)|Total EUR|Total in GBP|Total TTC|Total T.T.C.|Total (TTC)|Montant TTC|Montant T.T.C.|Montant total TTC|Montant total|Montant dû|Montant total dû|Total dû|Solde dû|Solde à payer|Solde à régler"
        "|Net à payer|Net à payer TTC|Net à payer (TTC)|Net à régler|NET A PAYER|Net a payer|Total à payer|Total à régler|Montant à payer|Montant à régler|Montant net à payer|Somme à payer|Somme due|Somme totale"
        "|Somme totale à payer|À payer|A payer|À régler|Reste à payer|Reste à régler|Reste dû|Total général|Total général TTC|Total de la facture|Total facture|Montant de la facture|Montant facture"
        "|Montant total de la facture|Montant facturé|Total facturé|Total toutes taxes comprises|Total taxes comprises|Total taxes incluses|Total taxe incluse|Total avec taxes|Montant total avec taxes|Total avec TVA"
        "|Total après taxes|Montant final|Total final|Prix total TTC|Prix TTC|Prix total|Grand total TTC|Total EUR|Total en euros|Total (EUR)|Montant exigible|Total exigible|Montant payable|Total payable|Total du"
        "|Montant du"),
}


@pytest.mark.parametrize("name", COMMON_LABELS)
def test_labels_that_many_bills_have(name):
    """Nearly 900 labels, each understood as what it is."""
    def field(label):
        if name == "number":
            return "number" if labels.numberLabel(label, "INVOICE") is not None else None
        if name in ("date", "not a date of the bill"):
            return "date" if labels.dateLabel(label, "INVOICE") is not None else "not a date of the bill"
        if name in ("net_total", "tax_amount", "gross_total"):
            return (labels.amountLabel(label) or (None,))[0]
        return found[0][0] if len(found := heuristics.splitHeading(label)[0]) == 1 else None
    assert [(label, field(label)) for label in COMMON_LABELS[name].split("|") if field(label) != name] == []


@pytest.mark.parametrize("form", LAYOUTS)
def test_more_layouts(form, tmp_path):
    for seed in range(1, 31):
        pdf, want = LAYOUTS[form](seed)
        (tmp_path / "new.pdf").write_bytes(pdf)
        document = parse_pdf(tmp_path / "new.pdf", use_llm=False)
        check(document, want)
        assert (document.metadata.audit_status, document.net_total, document.tax_amount, document.other_charges) == (want["status"], want["net_total"], want["tax_amount"], want["other_charges"]), (seed, document.metadata.confidence_notes)


@pytest.mark.parametrize("make, first", [(make, first) for make in (any_layout, wild_bill) for first in (1, 101, 201)])
def test_layouts_put_together_at_random(make, first, tmp_path):
    """Whatever the layout is: a wrong result is never "VALID", and most of them are right."""
    right = 0
    for seed in range(first, first + 100):
        pdf, want = make(seed)
        (tmp_path / "any.pdf").write_bytes(pdf)
        document = parse_pdf(tmp_path / "any.pdf", use_llm=False)
        if document.metadata.audit_status == "VALID":
            check(document, want)
            assert (document.net_total, document.tax_amount, document.other_charges) == (want["net_total"], want["tax_amount"], want["other_charges"]), seed
            right += 1
    assert right > 80


@pytest.mark.parametrize("seed", [94080, 94013, 94021])
def test_small_print_on_a_faded_page(seed, tmp_path):
    """The whole page is pale, and grey small print even more."""
    pdf, want = wild_bill(seed)
    picture = pypdfium2.PdfDocument(pdf)[0].render(scale=200 / 72).to_pil().convert("L").point(lambda v: 150 + v * 100 // 255)
    picture.convert("RGB").save(tmp_path / "pale.png")
    document = parse_pdf(tmp_path / "pale.png", use_llm=False)
    if document.metadata.audit_status == "VALID":
        check(document, want)
    assert [len((i.description or "").split()) for i in document.items] == [len(i["description"].split()) for i in want["items"]]


def test_the_vat_rate_is_no_discount():
    """97.11 less the 20 % of the VAT column is 77.69: a coincidence, and no list price with a discount."""
    rows = [[(100, "Goods"), (230, "Quantity"), (300, "Unit price"), (370, "VAT rate"), (450, "Amount")], [(100, "Software licence"), (230, "1.25"), (300, "77.69"), (370, "20%"), (450, "97.11")],
            [(100, "Online backup"), (230, "46"), (300, "501.57"), (370, "20%"), (450, "23,072.22")]]
    page = OnePage(*FACTS, *((100 + 20 * n, row) for n, row in enumerate(rows)), (190, [(350, "Net total"), (450, "23,169.33")]), (205, [(350, "VAT 20%"), (450, "4,633.87")]), (220, [(350, "Total"), (450, "27,803.20")]))
    assert [(i.unit_price, i.discount_percent) for i in heuristics.parse([page], "x.pdf").items] == [(77.69, None), (501.57, None)]


def test_a_title_above_the_name_of_the_next_item():
    """A line above an item can be a title or a part of its name. Nothing tells which."""
    page = OnePage(*FACTS, (100, HEAD), goods(120, "Safety valve", 5), goods(140, "Brass hinge", 7), (160, [(100, "Preparation")]), goods(168, "Wood glue", 3), (200, [(350, "Total"), (450, "150.00")]))
    document = heuristics.parse([page], "x.pdf")
    assert document.metadata.audit_status != "VALID" or [i.description for i in document.items] == ["Safety valve", "Brass hinge", "Wood glue"]


@pytest.mark.parametrize("label, value", [("Includes VAT 20%", 20), ("dont TVA 20 %", 20), ("VAT 20% included", 20)])
def test_a_tax_inside_of_the_prices(label, value):
    page = OnePage(*FACTS, (100, HEAD), goods(120, "Safety valve", 5), goods(140, "Brass hinge", 7), (170, [(350, "Total"), (450, "120.00")]), (185, [(330, label), (450, f"{value}.00")]))
    document = heuristics.parse([page], "x.pdf")
    assert (document.metadata.audit_status, document.net_total, document.tax_amount, document.gross_total) == ("VALID", None, value, 120)


def test_a_printed_tax_that_does_not_fit_is_not_ignored():
    page = OnePage(*FACTS, (100, HEAD), goods(120, "Safety valve", 5), goods(140, "Brass hinge", 7), (170, [(350, "Total"), (450, "120.00")]), (185, [(350, "VAT 20%"), (450, "24.00")]))
    assert heuristics.parse([page], "x.pdf").metadata.audit_status != "VALID"


def test_a_text_beside_the_totals():
    page = OnePage(*FACTS, (100, HEAD), goods(120, "Safety valve", 5), (170, [(40, "Payment details"), (350, "Net total"), (450, "50.00")]), (185, [(350, "VAT 20%"), (450, "10.00")]), (200, [(350, "Total"), (450, "60.00")]))
    document = heuristics.parse([page], "x.pdf")
    assert (document.metadata.audit_status, document.net_total, document.tax_amount, document.gross_total) == ("VALID", 50, 10, 60)


@pytest.mark.parametrize("form,seed", [("generator", 3), ("contractor", 4), ("workshop", 5), ("sections", 6), ("deposit", 7)])
def test_photos_of_more_layouts(form, seed, tmp_path):
    """A picture of a bill in one of these layouts."""
    pdf, want = LAYOUTS[form](seed)
    (tmp_path / "bill.pdf").write_bytes(pdf)
    make_photo(tmp_path / "bill.pdf", tmp_path / "bill.jpg", seed, 4032)
    document = parse_pdf(tmp_path / "bill.jpg", use_llm=False)
    check(document, want)
    assert document.metadata.audit_status == want["status"]


HEAD = [(40, "Description"), (250, "Quantity"), (350, "Unit price"), (450, "Amount")]
FACTS = (0, [(40, "Harrow & Pike"), (400, "Invoice #36258")]), (30, [(40, "Date: 2026-03-14")]), (45, [(40, "Currency: EUR")])


def goods(y, name, quantity, x=40):
    return y, [*([(x, name)] if name else []), (250, str(quantity)), (350, "10.00"), (450, f"{quantity * 10}.00")]


@pytest.mark.parametrize("top", [[(0, [(40, "Harrow & Pike"), (400, "Page 2 of 2")])], [(0, [(40, "Harrow & Pike")]), (15, [(40, "Invoice 36258")])], [(0, [(40, "Page 2 / 2")])]])
@pytest.mark.parametrize("again", [True, False])
@pytest.mark.parametrize("items", [True, False])
def test_the_header_of_a_later_page_belongs_to_no_item(top, again, items):
    """With or without the headings printed again, and also when only the totals stand on the last page."""
    one = OnePage(*FACTS, (100, HEAD), goods(120, "Safety valve", 2), goods(140, "Brass hinge", 3))
    two = OnePage(*top, *([(60, HEAD)] if again else []), *([goods(80, "Oak board", 4)] if items else []), (120, [(350, "Total"), (450, "90.00" if items else "50.00")]))
    two.number = 2
    document = heuristics.parse([one, two], "x.pdf")
    assert [i.description for i in document.items] == ["Safety valve", "Brass hinge", *(["Oak board"] if items else [])]


@pytest.mark.parametrize("title, x", [("Electrical work", 30), ("Electrical work", 40)])
def test_the_title_of_a_section_is_never_silently_part_of_a_name(title, x):
    page = OnePage(*FACTS, (100, HEAD), goods(120, "Safety valve", 2), goods(135, "Brass hinge of steel", 3), (150, [(x, title)]), goods(165, "Oak board", 4), (200, [(350, "Total"), (450, "90.00")]))
    document = heuristics.parse([page], "x.pdf")
    if [i.description for i in document.items] != ["Safety valve", "Brass hinge of steel", "Oak board"]:
        assert document.metadata.audit_status != "VALID"
    else:
        assert document.metadata.audit_status == "VALID"


def test_items_without_a_name_beside_others_that_have_one():
    page = OnePage(*FACTS, (100, HEAD), goods(120, "Safety valve", 2), goods(140, "", 3), goods(160, "Oak board", 4), (200, [(350, "Total"), (450, "90.00")]))
    assert heuristics.parse([page], "x.pdf").metadata.audit_status != "VALID"


@pytest.mark.parametrize("x", [40, 235])
def test_the_title_above_a_table_is_no_column(x):
    page = OnePage(*FACTS, (88, [(x, "Parts")]), (100, HEAD), goods(120, "Safety valve", 2), goods(140, "Brass hinge", 3), (200, [(350, "Total"), (450, "50.00")]))
    assert [i.description for i in heuristics.parse([page], "x.pdf").items] == ["Safety valve", "Brass hinge"]


@pytest.mark.parametrize("label", ["Bon de commande", "Purchase order"])
def test_the_order_of_a_bill_is_not_its_title(label):
    """The usual text can be read a little higher than the title is, when that is hardly larger."""
    one = OnePage((0, [(40, "Harrow & Pike"), (300, "Facture B75680" if "commande" in label else "Invoice B75680")]), (16, [(300, "Date"), (400, "23/12/2025")]), (32, [(300, label), (400, "R43787")]), (45, [(40, "Currency: EUR")]),
                  (100, HEAD), goods(120, "Safety valve", 2), goods(140, "Brass hinge", 3), (200, [(350, "Total"), (450, "50.00")]))
    document = heuristics.parse([one], "x.pdf")
    assert (document.document_type, document.document_number) == ("INVOICE", "B75680")


@pytest.mark.parametrize("below, x", [("2 year warranty", 90), ("Electrical work", 40)])
def test_a_line_below_the_name_when_a_number_stands_before_it(below, x):
    """All of it belongs to the name, also the number that it starts with. Below the numbers of the lines, it is a title."""
    row = lambda y, n, name, q: (y, [(40, str(n)), (90, name), (250, str(q)), (350, "10.00"), (450, f"{q * 10}.00")])
    page = OnePage(*FACTS, (100, [(40, "No."), (90, "Description"), (250, "Quantity"), (350, "Unit price"), (450, "Amount")]), row(120, 1, "Safety valve", 2), row(135, 2, "Brass hinge", 3), (150, [(x, below)]), row(165, 3, "Oak board", 4), (200, [(350, "Total"), (450, "90.00")]))
    document = heuristics.parse([page], "x.pdf")
    names = [i.description for i in document.items]
    assert names[0] == "Safety valve" and names[2] == "Oak board" and names[1] in ("Brass hinge", f"Brass hinge {below}") and (x == 90 or names[1] == "Brass hinge")


@pytest.mark.parametrize("text", ["14 days net", "Net 30", "30 jours net", "Tax invoice"])
def test_terms_and_titles_are_no_label_of_an_amount(text):
    assert labels.amountLabel(text) is None


def test_an_insurance_can_be_an_item():
    page = OnePage(*FACTS, (100, [(40, "Description"), (450, "Amount")]), (120, [(40, "Membership"), (450, "20.00")]), (140, [(40, "Insurance"), (450, "30.00")]), (170, [(350, "Total"), (450, "50.00")]))
    document = heuristics.parse([page], "x.pdf")
    assert ([(i.description, i.line_total) for i in document.items], document.other_charges) == ([("Membership", 20), ("Insurance", 30)], None)


@pytest.mark.parametrize("title, kind", [("Facture de solde", "INVOICE"), ("Facture de location", "INVOICE"), ("Freight invoice", "INVOICE"), ("Facture d'acompte", "INVOICE"), ("Note d'honoraires", "INVOICE"), ("Invoice balance", None), ("Lieu de facturation", None)])
def test_titles_of_special_bills(title, kind):
    assert labels.titleLabel(title) == kind


def test_a_name_that_goes_on_below_the_heading_of_the_next_page():
    """The last word of an item is no part of the heading that is printed again above it."""
    heading = [(40, "Item"), (90, "Description del'article"), (250, "Quantité UQ"), (350, "Prix unitaire"), (450, "Montant net")]
    one = OnePage((0, [(40, "Harrow & Pike"), (400, "Invoice #36258")]), (30, [(40, "Date: 2026-03-14")]), (45, [(40, "Currency: EUR")]), (100, heading),
                  (120, [(40, "10"), (90, "Safety valve"), (250, "2 PC"), (350, "10.00"), (450, "20.00")]), (140, [(40, "20"), (90, "Brass hinge,"), (250, "3 PC"), (350, "10.00"), (450, "30.00")]))
    two = OnePage((30, heading), (41, [(90, "varnished")]), (60, [(40, "30"), (90, "Oak board"), (250, "4 PC"), (350, "10.00"), (450, "40.00")]), (90, [(350, "Total"), (450, "90.00")]))
    two.number = 2
    names = [i.description for i in heuristics.parse([one, two], "x.pdf").items]
    assert "varnished" in " ".join(n or "" for n in names)


@pytest.mark.parametrize("label", ["Numéro unique de la facture :", "Numérotation de la facture :", "Unique invoice number:"])
def test_more_labels_of_the_number(label):
    assert labels.numberLabel(label, "INVOICE") == 0


@pytest.mark.parametrize("label", ["Date de délivrance :", "Date of invoice issuance", "Date d'émission de la facture :", "Date de facturation / Date of invoice issuance"])
def test_more_labels_of_the_date(label):
    assert labels.dateLabel(label, "INVOICE") is not None


def test_a_year_that_is_cut_off_is_not_certain():
    """"15/01/20" beside "17/02/2024": the box beside it can hide the rest of the year."""
    def status(day):
        page = lines_of(("Harrow & Pike", "Invoice #1234567"), (f"Date: {day}",), ("Due date: 17/02/2024",), ("Currency: EUR",), ("Description", "Quantity", "Unit price", "Total"), ("Safety valve", "2", "10.00", "20.00"), ("Total", "20.00"))
        page.scanned = True
        return heuristics.parse([page], "x.pdf").metadata
    assert "cut off" in " ".join(status("15/01/20").confidence_notes) and status("15/01/20").audit_status != "VALID"
    assert "cut off" not in " ".join(status("15/01/2020").confidence_notes)


def test_two_headings_that_ocr_brought_together():
    """The second language, one line lower, tells where the columns are."""
    rows = ((0, [(40, "Harrow & Pike"), (400, "Invoice #36258")]), (30, [(40, "Date: 2026-03-14")]), (45, [(40, "Currency: EUR")]), (110, [(40, "DÉSIGNATION"), (250, "HEURES PRIX UNITAIRE (HT)"), (450, "TOTAL (HT)")]), (120, [(40, "Description"), (250, "Hours"), (340, "Rate"), (450, "Total")]),
            (140, [(40, "Safety valve"), (250, "2"), (340, "10.00"), (450, "20.00")]), (160, [(340, "Total HT"), (450, "20.00")]))
    item, = heuristics.parse([OnePage(*rows)], "x.pdf").items
    assert (item.description, item.quantity, item.unit_price, item.line_total) == ("Safety valve", 2, 10, 20)


@pytest.mark.parametrize("form", TEMPLATES)
@pytest.mark.parametrize("words", [2, 3, 5])
def test_templates_with_unusual_words_are_never_wrong(form, words, tmp_path):
    """Not every word is known. But then the result must not be VALID."""
    right = 0
    for seed in range(1, 31):
        pdf, want = TEMPLATES[form](seed, words)
        (tmp_path / "new.pdf").write_bytes(pdf)
        document = parse_pdf(tmp_path / "new.pdf", use_llm=False)
        if document.metadata.audit_status == "VALID":
            check(document, want)
            assert want["status"] == "VALID" and (document.net_total, document.tax_amount) == (want["net_total"], want["tax_amount"]), seed
        right += document.metadata.audit_status == want["status"]
    assert right >= 18


@pytest.mark.parametrize("form", TEMPLATES)
@pytest.mark.parametrize("words", [0, 1, 4])
def test_templates_that_people_fill_in(form, words, tmp_path):
    """The layouts of generate_templates.py, as digital PDFs."""
    for seed in range(1, 26):
        pdf, want = TEMPLATES[form](seed, words)
        (tmp_path / "new.pdf").write_bytes(pdf)
        document = parse_pdf(tmp_path / "new.pdf", use_llm=False)
        check(document, want)
        assert (document.metadata.audit_status, document.net_total, document.tax_amount) == (want["status"], want["net_total"], want["tax_amount"]), (seed, document.metadata.confidence_notes)


@pytest.mark.parametrize("form,seed,long", [("banner", 1, 4032), ("legal", 7, 1600), ("letterhead", 2, 4032), ("freelance", 9, 1600)])
def test_photos_of_these_templates(form, seed, long, tmp_path):
    pdf, want = TEMPLATES[form](seed)
    (tmp_path / "bill.pdf").write_bytes(pdf)
    make_photo(tmp_path / "bill.pdf", tmp_path / "bill.jpg", seed, long)
    document = parse_pdf(tmp_path / "bill.jpg", use_llm=False)
    check(document, want)
    assert document.metadata.audit_status == want["status"]


@pytest.mark.parametrize("form,seed,width", [("tax_summary", 2, 1400), ("tax_summary", 8, 1000), ("conditions", 5, 1000), ("conditions", 1, 1400)])
def test_a_bill_that_is_only_a_picture(form, seed, width, tmp_path):
    want = make_picture(tmp_path / "picture.pdf", form, seed, width)
    document = parse_pdf(tmp_path / "picture.pdf", use_llm=False)
    check(document, want)
    assert (document.metadata.audit_status, document.other_charges) == (want["status"], want["other_charges"])


def bill(folder):
    """(a picture of a made-up bill, the right answers)"""
    import pypdfium2
    answers = make(folder / "bill.pdf", 30, lang="fr", kind="INVOICE", box="right", totals="all", rows=8, wrap=None)
    with pypdfium2.PdfDocument(folder / "bill.pdf") as document:
        return document[0].render(scale=150 / 72).to_pil().convert("RGB"), answers


@pytest.mark.parametrize("form", ["png", "jpg", "turned by the phone", "on its left side", "on its right side", "on its head", "without a background", "16 bits"])
def test_pictures_are_opened_directly(form, tmp_path):
    import numpy as np
    from PIL import Image
    picture, want = bill(tmp_path)
    exif, target = Image.Exif(), tmp_path / ("bill.png" if form != "jpg" else "bill.JPEG")
    if form == "turned by the phone":
        picture, exif[0x0112] = picture.rotate(90, expand=True), 6
    elif form.startswith("on its"):
        picture = picture.rotate({"left": 90, "right": 270, "head": 180}[form.split()[2]], expand=True)
    elif form == "without a background":
        ink = picture.convert("L").point(lambda v: 255 - v)
        picture = Image.new("RGBA", picture.size, (0, 0, 0, 0))
        picture.putalpha(ink)
    elif form == "16 bits":
        picture = Image.fromarray(np.asarray(picture.convert("L")).astype(np.uint16) * 257)
    picture.save(target, "JPEG" if form in ("jpg", "turned by the phone") else "PNG", exif=exif)  # the name ".png" of a JPG does not matter
    document = parse_pdf(target, use_llm=False)
    check(document, want)
    assert document.metadata.extraction_tier == "OCR_HEURISTIC" and document.metadata.source_file == target.name


@pytest.mark.parametrize("seed,name", [(3, "photo.jpg"), (4, "photo.png")])
def test_a_photo_of_paper_on_a_table(seed, name, tmp_path):
    _, want = bill(tmp_path)
    make_photo(tmp_path / "bill.pdf", tmp_path / name, seed)
    check(parse_pdf(tmp_path / name, use_llm=False), want)


def test_pictures_that_cannot_be_read(tmp_path, monkeypatch):
    from PIL import Image
    Image.effect_noise((900, 900), 80).convert("RGB").save(tmp_path / "whole.jpg")
    (tmp_path / "half.jpg").write_bytes((tmp_path / "whole.jpg").read_bytes()[:20000])
    with pytest.raises(ParseError, match="half.jpg is not a readable picture"):
        parse_pdf(tmp_path / "half.jpg")
    (tmp_path / "text.png").write_text("no picture at all")
    with pytest.raises(ParseError, match="not a readable PDF, JPG or PNG"):
        parse_pdf(tmp_path / "text.png")
    monkeypatch.setattr(ocr, "MAX_PICTURE", 500_000)
    with pytest.raises(ParseError, match="too large"):
        parse_pdf(tmp_path / "whole.jpg")


def test_a_very_small_picture_says_so(tmp_path):
    picture, _ = bill(tmp_path)
    picture.resize((picture.width * 400 // picture.height, 400)).save(tmp_path / "small.png")
    assert any("picture is very small" in n for n in parse_pdf(tmp_path / "small.png", use_llm=False).metadata.confidence_notes)


def test_a_form_that_nobody_filled_in_is_not_valid():
    page = OnePage((0, [(40, "Harrow & Pike"), (400, "Invoice #1234567")]), (30, [(40, "Date: 2026-03-14")]), (45, [(40, "Currency: USD")]), (110, [(40, "Description"), (250, "Quantity"), (350, "Unit price"), (450, "Total")]),
                   (130, [(40, "Item Description"), (250, "0"), (350, "0.00"), (450, "0.00")]), (200, [(350, "Total:"), (450, "0.00")]))
    document = heuristics.parse([page], "x.pdf")
    assert document.gross_total == 0 and document.metadata.audit_status == "INCOMPLETE" and any("nobody filled in" in n for n in document.metadata.confidence_notes)


def lines_of(*lines):
    """A page with one text or several cells per line."""
    return OnePage(*((15 * n, [(x, t) for x, t in zip((40, 250, 350, 450) if len(line) != 2 else (40, 450), line)]) for n, line in enumerate(lines)))


def test_a_printed_tax_without_a_final_total_is_not_valid():
    head = (("Harrow & Pike", "Invoice #1234567"), ("Date: 2026-03-14",), ("Currency: USD",), ("Description", "Quantity", "Unit price", "Total"), ("Safety valve", "2", "10.00", "20.00"), ("Net total", "20.00"))
    for tax in ("4.00", "0.00"):
        document = heuristics.parse([lines_of(*head, ("VAT", tax), ("Zorblax", "24.00" if tax == "4.00" else "20.00"))], "x.pdf")
        assert document.gross_total is not None or document.metadata.audit_status == "INCOMPLETE"


def test_a_tax_is_no_item():
    """A table with only names and amounts ends at the sum of its items, whatever its label says."""
    document = heuristics.parse([lines_of(("Harrow & Pike", "Facture #1234567"), ("Date : 2026-03-14",), ("Description", "Montant"), ("Coupe de bois", "20,00 $"), ("Cours de piano", "80,00 $"), ("Total zorblax", "100,00 $"),
                                          ("T.P.S. 830396967 RT0001", "5,00 $"), ("TVQ 9,975 % (9615787510 TQ0001)", "9,98 $"), ("Solde dû", "114,98 $"))], "x.pdf")
    assert [i.description for i in document.items] == ["Coupe de bois", "Cours de piano"] and (document.tax_amount, document.gross_total) == (14.98, 114.98)


def test_quantity_and_price_without_a_clear_heading_are_not_certain():
    """778 x 19 is the same as 19 x 778."""
    head = lambda a, b, x, y: heuristics.parse([lines_of(("Harrow & Pike", "Invoice #1234567"), ("Date: 2026-03-14",), ("Currency: USD",), ("Description", a, b, "Total"), ("Safety valve", x, y, "14782.00"), ("Total", "14782.00"))], "x.pdf")
    assert head("Price each", "Count", "778", "19").items[0].quantity == 19
    assert head("Zorblax", "Quux", "778", "19").metadata.audit_status != "VALID"
    assert head("Zorblax", "Quux", "2274.15", "6.5").metadata.audit_status != "VALID"
    assert head("Zorblax", "Quux", "2,274", "6.5").metadata.audit_status != "VALID"


@pytest.mark.parametrize("text, number", [("Facture n.6070368", "6070368"), ("Invoice number3518582", "3518582"), ("InvoiceNo.6374902", "6374902"), ("Invoice no. Document317", "317"), ("Invoice no. QC8884", "QC8884")])
def test_a_label_that_sticks_to_the_number(text, number):
    page = lines_of(("Harrow & Pike",), (text,), ("Date: 2026-03-14",), ("Currency: USD",), ("Description", "Quantity", "Unit price", "Total"), ("Safety valve", "2", "10.00", "20.00"), ("Total", "20.00"))
    document = heuristics.parse([page], "x.pdf")
    assert document.document_number == number or document.metadata.audit_status != "VALID"


@pytest.mark.parametrize("label, field", [("Solde dû", "gross_total"), ("Balance due", "gross_total"), ("Montant dû", "gross_total"), ("Total inc. VAT", "gross_total"), ("Total partiel", "net_total"), ("Prix HT", "net_total"),
                                          ("TVQ 9,975 % (9615787510 TQ0001)", "tax_amount"), ("Rédaction d'articles", None), ("Balance", None), ("Prix total (HT)", "net_total"), ("Total price", "gross_total"), ("Prix unitaire", None), ("Taxes and final total", "gross_total"), ("T. P . S . 798828353 RT0001", "tax_amount"), ("Livraison :", "charge"), ("Total after tax", "gross_total"), ("Taxes applicables", "tax_amount"), ("TVA non applicable", None)])
def test_more_labels_of_totals(label, field):
    assert (labels.amountLabel(label) or (None,))[0] == field


@pytest.mark.parametrize("label, name", [("Total hors taxes", "line_total"), ("Discount rate", "discount"), ("Taux de remise", "discount"), ("Taux de TVA", "other"), ("Sous-total", "line_total"), ("Produit ou service", "description")])
def test_more_headings(label, name):
    assert [n for n, _, _ in heuristics.splitHeading(label)[0]] == [name]


def test_a_larger_total_with_a_tax_is_not_overlooked():
    """If only the sum of the items is understood, a tax and a total that are printed elsewhere must not go unnoticed."""
    page = OnePage((0, [(40, "Harrow & Pike"), (400, "Invoice #1234567")]), (30, [(40, "Date: 2026-03-14")]), (45, [(40, "Currency: USD")]), (110, [(40, "Description"), (250, "Quantity"), (350, "Unit price"), (450, "Total")]),
                   (130, [(40, "Safety valve"), (250, "2"), (350, "10.00"), (450, "20.00")]), (200, [(350, "Total:"), (450, "20.00")]), (300, [(40, "Zone B"), (350, "3.00"), (450, "23.00")]))
    assert heuristics.parse([page], "x.pdf").metadata.audit_status != "VALID"


@pytest.mark.parametrize("text, value", [("30 AOÛT/AUG 2024", "2024-08-30"), ("13 FÉVR/FEB 2027", "2027-02-13"), ("5 mai / May 2026", "2026-05-05"), ("18th of June 2021", "2021-06-18"), ("18 September , 2024", "2024-09-18"), ("Dec . 19th 2023", "2023-12-19"), ("21stofApril 2027", "2027-04-21"), ("30 AOÛT/SEP 2024", None)])
def test_a_month_in_two_languages(text, value):
    assert (heuristics.Values([]).date(text) or [None])[0] == value


def test_an_empty_picture_is_incomplete(tmp_path):
    from PIL import Image
    Image.new("RGB", (400, 300), "white").save(tmp_path / "white.png")
    document = parse_pdf(tmp_path / "white.png", use_llm=False)
    assert document.metadata.audit_status == "INCOMPLETE" and not document.items


def test_a_folder_with_pictures(tmp_path):
    for name in ("b.PNG", "a.jpg", "c.pdf", "d.jpeg", "notes.txt"):
        (tmp_path / name).write_bytes(b"")
    assert [p.name for p in cli.findFiles([tmp_path])] == ["a.jpg", "b.PNG", "c.pdf", "d.jpeg"]


@pytest.mark.parametrize("word, other, looks, accents, right", [
    ("food", "f?od", [("food", "f?od")] * 3, False, True),
    ("food", "f?od", [("food", "food"), ("food", "food"), ("fond", "fond")], False, False),  # one look sees something else
    ("Boulon", "Bou?on", [("Boulon", "Bou?on")] * 3, True, True),
    ("Téte", "T?te", [("Téte", "T?te")] * 3, True, False),  # "Tête": a lost accent looks the same three times
    ("Boite", "Bo?te", [("Boite", "Bo?te")] * 3, True, False),
    ("Câble", "C?ble", [("Câble", "Câble")] * 3, True, True),  # now every letter is certain
    ("271.45", "271?45", [("271.45", "271?45")] * 3, False, False),  # a point or a comma
    ("MX31471", "MX3?471", [("MX31471", "MX3?471")] * 3, False, True),
    ("26/08744foryou", "26/08744?oryou", [("26/08744 for you", "26/08744 for you")] * 3, False, False),
    ("Tete", "", [], False, False)])
def test_a_closer_look_only_confirms(word, other, looks, accents, right):
    assert ocr.isConfirmed(word, other, looks, accents) is right


@pytest.mark.parametrize("turns", [0, 1, 2, 3])
def test_a_closer_look_finds_the_place_in_the_original(turns):
    """Also if the page was turned to read it, and if the original has twice as many pixels."""
    import numpy as np

    class Engine:
        def get_crop_img_list(self, image, boxes):
            (x0, y0), (x1, y1) = boxes[0].min(axis=0), boxes[0].max(axis=0)
            return [image[round(y0):round(y1), round(x0):round(x1)]]
    original = np.full((800, 1200, 3), 255, np.uint8)
    original[200:240, 300:500] = 0
    shown = np.rot90(original[::2, ::2], turns)
    y, x = np.nonzero(shown[:, :, 0] == 0)
    box = np.float32([[x.min(), y.min()], [x.max() + 1, y.min()], [x.max() + 1, y.max() + 1], [x.min(), y.max() + 1]])
    part = ocr._fromOriginal(Engine(), box, lambda a, b, c, d: original[int(2 * b):int(2 * d), int(2 * a):int(2 * c)], turns, shown.shape)
    assert part.mean() < 20 and sorted(part.shape[:2]) == pytest.approx([40, 200], abs=4)


def test_discounts_count_only_if_every_line_adds_up():
    names = ("quantity", "unit_price", "line_total", "discount", None, "line_total")
    def read(*rows):
        lines = [heuristics.Line(list(r)) for r in rows]
        found = heuristics.withDiscounts([heuristics.Column(n, 50 * k, 50 * k + 40, "x") for k, n in enumerate(names)], lines, heuristics.Values(["12.50"]))
        return [line.cut for line in lines], [c.name for c in found]
    right = ("5", "120.00", "600.00", "13.50", "30.00", "556.50")
    assert read(right, ("5", "0.00", "0.00", "0.00", "0.00", "0.00")) == ([43.5, 0], ["quantity", "unit_price", "other", "other", "other", "line_total"])
    assert read(right, ("5", "10.00", "50.00", "1.00", "0.00", "48.00")) == ([None, None], list(names))


def test_free_items_without_a_number():
    def free(*numbers):
        return heuristics.withoutNumber([LineItem(item_no=n, line_total=0 if n is None else 5) for n in numbers])
    assert free("1", None, "2", None) == [1, 3] and free("1", "2", None) == [] and free("1", None, "3") == []


def test_totals_in_one_row_are_no_summary_of_taxes():
    """The name of the last item stands above them, and is no title."""
    page = OnePage((0, [(40, "Tax Invoice")]), (15, [(40, "Number: 26/86042")]), (30, [(40, "Date: 2026-03-14")]), (45, [(40, "Currency: EUR")]),
                   (100, [(40, "Item"), (250, "Quantity"), (350, "Price"), (450, "Net amount")]), (115, [(40, "1072517"), (250, "2"), (350, "10.00"), (450, "20.00")]), (128, [(40, "Copper wire")]),
                   (150, [(40, "1099279"), (250, "3"), (350, "10.00"), (450, "30.00")]), (163, [(40, "Hydraulic hose")]),
                   (190, [(40, "Total excluding VAT"), (250, "VAT 20% on net value"), (450, "Total payable")]), (202, [(60, "50.00"), (280, "10.00"), (460, "60.00")]))
    document = heuristics.parse([page], "x.pdf")
    assert [i.description for i in document.items] == ["Copper wire", "Hydraulic hose"] and document.gross_total == 60
