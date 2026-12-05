"""The check page: corrections of a person, and the web service behind it. Runs only on tests/samples/."""
import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from sap2data import heuristics, parse_pdf
from sap2data.review import ReviewError, number, review, toSettle
from sap2data.schemas import SapDocument

DEV = Path(__file__).resolve().parent / "samples"
DIGITAL = next(p for p in sorted(DEV.glob("invoice*.pdf")) if "scan" not in p.stem and "mismatch" not in p.stem and "unusual" not in p.stem)


def bill(notes=(), **changes):
    data = {"document_number": "R1", "document_type": "INVOICE", "document_date": "2026-01-20", "currency": "CAD", "net_total": 30.0, "tax_amount": 1.5, "gross_total": 31.5,
            "items": [{"description": "Oak chair", "quantity": 2, "unit_price": 10, "line_total": 20}, {"description": "Paint", "quantity": 1, "unit_price": 10, "line_total": 10}]}
    return SapDocument(**{**data, **changes}, metadata={"source_file": "a.pdf", "pages": 1, "extraction_tier": "OCR_HEURISTIC", "confidence_notes": list(notes)})


@pytest.mark.parametrize("text, want", [("1234.5", 1234.5), ("1 234,50", 1234.5), ("1,234.50", 1234.5), ("1.234,50", 1234.5), ("1'234'567.89", 1234567.89), ("1\u202f234\u00a0567,8 €", 1234567.8), ("1,234,567", 1234567),
                                        ("-3", -3), ("0,125", 0.125), ("12,5", 12.5), ("$ 19.99", 19.99), ("1234,567", 1234.567), ("5 %", 5)])
def test_typed_numbers(text, want):
    assert number(text) == want


@pytest.mark.parametrize("text", ["1,234", "12.345", "abc", "1.2.3", "1,23,456.7", "12-3", "1.", ",5", "1,234.5,6", "--1", "1e5", "nan", "٣", ""])
def test_typed_numbers_that_are_refused(text):
    with pytest.raises(ValueError):
        number(text)


def test_the_math_decides_after_a_correction():
    wrong = bill(gross_total=315.0)
    assert wrong.metadata.audit_status == "MATH_MISMATCH"
    right = review(wrong, {"gross_total": "31,50"})
    assert right.metadata.audit_status == "VALID" and right.gross_total == 31.5
    assert right.metadata.confidence_notes == ["Changed by a person: gross_total (was 315.0)"]
    assert review(bill(), {"gross_total": "32"}).metadata.audit_status == "MATH_MISMATCH"
    assert wrong.gross_total == 315.0 and wrong.metadata.audit_status == "MATH_MISMATCH"  # the original stays


def test_a_doubt_must_be_settled():
    note = "Not readable on the scan: description of item 2"
    unsure = bill([note])
    assert unsure.metadata.audit_status == "INCOMPLETE" and toSettle(unsure) == [note]
    typed = review(unsure, items=[{"was": 0}, {"was": 1, "changes": {"description": "Red paint"}}])
    assert typed.metadata.audit_status == "INCOMPLETE"
    done = review(unsure, items=[{"was": 0}, {"was": 1, "changes": {"description": "Red paint"}}], settled=[note])
    assert done.metadata.audit_status == "VALID" and done.items[1].description == "Red paint"
    assert done.metadata.confidence_notes == [f"Checked by a person: {note}", "Changed by a person: description of item 2 (was Paint)"]
    assert review(bill([note], gross_total=99), settled=[note]).metadata.audit_status == "MATH_MISMATCH"  # nobody can tick away the math


def test_another_language_can_not_be_settled():
    foreign = bill([heuristics.FOREIGN])
    assert toSettle(foreign) == []
    with pytest.raises(ReviewError):
        review(foreign, settled=[heuristics.FOREIGN])


def test_missing_values_stay_missing():
    assert review(bill(document_number=None)).metadata.audit_status == "INCOMPLETE"
    assert review(bill(document_number=None), {"document_number": " 77 "}).document_number == "77"
    assert review(bill(), {"document_number": ""}).metadata.audit_status == "INCOMPLETE"


def test_lines_can_be_added_and_removed():
    short = bill(net_total=35, gross_total=36.5)
    new = {"was": None, "changes": {"description": "Brush", "quantity": "1", "unit_price": "5", "line_total": "5"}}
    more = review(short, items=[{"was": 0}, new, {"was": 1}])
    assert [i.description for i in more.items] == ["Oak chair", "Brush", "Paint"] and more.metadata.audit_status == "VALID"
    assert more.metadata.confidence_notes == ["Changed by a person: item 2 (added)"]
    less = review(bill(), items=[{"was": 0}])
    assert len(less.items) == 1 and less.metadata.audit_status == "MATH_MISMATCH" and "Changed by a person: item 2 of the document (removed)" in less.metadata.confidence_notes


def test_every_unusable_value_is_named():
    with pytest.raises(ReviewError) as error:
        review(bill(), {"net_total": "1,234", "document_date": "20/01/2026", "currency": "dollar", "colour": "red"}, [{"was": 0, "changes": {"quantity": "two"}}, {"was": 1}])
    assert set(error.value.problems) == {"net_total", "document_date", "currency", "colour", "items.0.quantity"}
    for items in ([{"was": 5}], [{"was": 0}, {"was": 0}], [{"was": -1}]):
        with pytest.raises(ReviewError):
            review(bill(), items=items)


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    import uvicorn

    from sap2data.web import check_page
    out = tmp_path_factory.mktemp("out")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("SAP_PARSE_OUT", str(out))
        settings = tmp_path_factory.mktemp("settings")
        patch.setenv("SAP_PARSE_SETTINGS", str(settings))
        server = uvicorn.Server(uvicorn.Config(check_page.app, host="127.0.0.1", port=8124, log_level="error"))
        thread = threading.Thread(target=server.run)
        thread.start()
        while not server.started:
            time.sleep(0.05)

        def ask(path, body=None, **headers):
            """(status, bytes, headers)"""
            body = json.dumps(body).encode() if isinstance(body, dict) else body
            headers = {"X-Sap2data": "1", "Content-Type": "application/json"} | {k.replace("_", "-"): v for k, v in headers.items()}
            try:
                with urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8124" + path, body, headers)) as answer:
                    return answer.status, answer.read(), answer.headers
            except urllib.error.HTTPError as e:
                return e.code, e.read(), e.headers
        ask.out, ask.settings = out, settings
        yield ask
        server.should_exit = True
        thread.join()


def test_a_bill_from_the_drop_to_the_file(page):
    status, body, _ = page("/bills?name=C%3A%5Cbills%5C..%5Cmy%3Abill.pdf&llm=false", DIGITAL.read_bytes())
    answer = json.loads(body)
    assert status == 200 and answer["name"] == "my:bill.pdf" and answer["documents"][0]["read"]["metadata"]["source_file"] == "my:bill.pdf"
    want = parse_pdf(DIGITAL, use_llm=False)
    assert answer["documents"][0]["read"]["gross_total"] == want.gross_total
    status, body, headers = page(f"/bills/{answer['id']}/pages/1")
    assert status == 200 and body.startswith(b"\xff\xd8\xff") and headers["Content-Type"] == "image/jpeg"
    assert page(f"/bills/{answer['id']}/pages/99")[0] == 404

    where = f"/bills/{answer['id']}/documents/0"
    assert json.loads(page(where, {"header": {"gross_total": "1"}})[1])["checked"]["metadata"]["audit_status"] == "MATH_MISMATCH"
    assert json.loads(page("/bills")[1])["bills"][-1]["documents"][0]["corrections"]["header"] == {"gross_total": "1"}  # still there after a reload
    status, body, _ = page(where, {"header": {"gross_total": "1,234"}})
    assert status == 422 and "gross_total" in json.loads(body)["detail"]

    (page.out / "my_bill.json").write_text("of somebody else")
    assert json.loads(page(where, {"header": {"vendor_id": "V-1"}, "save": "json"})[1])["saved"] == "my_bill (2).json"
    assert json.loads(page(where, {"header": {"vendor_id": "V-2"}, "save": "json"})[1])["saved"] == "my_bill (2).json"
    assert (page.out / "my_bill.json").read_text() == "of somebody else"
    assert json.loads((page.out / "my_bill (2).json").read_text(encoding="utf-8"))["vendor_id"] == "V-2"
    assert b"vendor_id: V-2" in page(where + "?format=yaml")[1]


def test_the_choice_for_a_lone_dollar_sign(page, tmp_path):
    from tests.test_synthetic import small_bill
    small_bill(tmp_path / "a.pdf", sign="$")
    content = (tmp_path / "a.pdf").read_bytes()
    choose = lambda value: json.loads(page("/settings", {"dollar": value})[1])
    first, second = (json.loads(page(f"/bills?name={n}.pdf&llm=false", content)[1]) for n in ("one", "two"))
    documents = lambda: {b["name"]: b["documents"][0] for b in json.loads(page("/bills")[1])["bills"]}
    assert first["documents"][0]["asks_dollar"] and documents()["one.pdf"]["checked"]["metadata"]["audit_status"] == "INCOMPLETE"
    where = f"/bills/{second['id']}/documents/0"
    typed = json.loads(page(where, {"header": {"currency": "cad", "vendor_id": "V-1"}, "save": "json"})[1])
    assert typed["checked"]["metadata"]["audit_status"] == "VALID" and not typed["changed_since"]

    answer = choose("USD")
    assert answer["kept"] and answer["dollar"] == "USD" and json.loads((page.settings / "settings.json").read_text()) == {"dollar": "USD"}
    one, two = documents()["one.pdf"], documents()["two.pdf"]
    assert one["checked"]["currency"] == "USD" and one["checked"]["metadata"]["audit_status"] == "VALID" and not one["asks_dollar"]
    assert two["checked"]["currency"] == "CAD" and two["checked"]["vendor_id"] == "V-1"  # what a person typed for this bill counts more
    assert json.loads((page.out / "two.json").read_text(encoding="utf-8"))["currency"] == "CAD"
    assert json.loads(page("/bills?name=three.pdf&llm=false", content)[1])["documents"][0]["read"]["currency"] == "USD"

    page(f"/bills/{first['id']}/documents/0", {"save": "json"})
    choose("CAD")
    one = documents()["one.pdf"]
    assert one["checked"]["currency"] == "CAD" and one["changed_since"]  # the file still says USD, and the page tells so
    assert json.loads((page.out / "one.json").read_text(encoding="utf-8"))["currency"] == "USD"
    choose(None)
    assert documents()["one.pdf"]["checked"]["metadata"]["audit_status"] == "INCOMPLETE" and documents()["two.pdf"]["checked"]["currency"] == "CAD"
    assert page("/settings", {"dollar": "EUR"})[0] == 422 and page("/settings", {"dollar": "CAD"}, X_Sap2data="")[0] == 403


def test_files_that_cannot_be_read(page):
    status, body, _ = page("/bills?name=a.pdf&llm=false", b"no bill at all")
    assert status == 422 and json.loads(body)["detail"] == "This file is not a readable PDF, JPG or PNG"
    assert page("/bills/unknown/documents/0", {})[0] == 404


def test_other_websites_are_kept_out(page):
    assert page("/bills?name=a.pdf", b"x", X_Sap2data="")[0] == 403
    assert page("/bills", Host="evil.example")[0] == 400
    status, body, headers = page("/")
    assert status == 200 and b"innerHTML" not in body and "default-src 'none'" in headers["Content-Security-Policy"]


def test_only_so_many_files_are_kept(page, monkeypatch):
    from sap2data.web import check_page
    monkeypatch.setattr(check_page, "MAX_KEPT", 1)
    last = json.loads(page("/bills?name=last.pdf&llm=false", DIGITAL.read_bytes())[1])
    assert [b["id"] for b in json.loads(page("/bills")[1])["bills"]] == [last["id"]]
    assert {p.name.split("_")[0] for p in Path(check_page.folder.name).iterdir()} == {last["id"]}


def test_the_score_of_checked_bills(tmp_path, capsys):
    import shutil

    from tests.scoring import score_checked
    from sap2data import exporter
    bills, checked = tmp_path / "bills", tmp_path / "checked"
    bills.mkdir()
    names = ("a.pdf", "b.pdf", "c.pdf", "not checked.pdf")
    for name in names:
        shutil.copy(DIGITAL, bills / name)
    for name in names[:3]:
        document = parse_pdf(bills / name, use_llm=False)
        if name == "b.pdf":  # the person found another number in the original
            document = review(document, {"document_number": "77"})
        exporter.write(document, checked, "json")
    assert score_checked.main([str(bills), str(checked), "--no-llm"]) == 1
    printed = capsys.readouterr().out
    assert "b.pdf" not in printed
    result = json.loads(printed)
    assert result == {"bills": 3, "without a checked result": 1, "results": {"right": 2, "WRONG BUT VALID": 1}, "files in which a field differs": {"document_number": 1}}
    with pytest.raises(SystemExit):
        score_checked.main([str(bills), str(checked), "--half", "test", "--names"])
    assert {score_checked.half_of(f"{n}.pdf") for n in range(20)} == {"fix", "test"}


def test_the_page_starts_without_docker(tmp_path):
    """sap-parse --page takes the next free port, answers, saves beside the person, and ends with Ctrl+C."""
    import os, re, signal, socket, subprocess, sys, urllib.request
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        port = busy.getsockname()[1]
        started = subprocess.Popen([sys.executable, "-m", "sap2data.cli", "--page", str(port)], cwd=tmp_path, stderr=subprocess.PIPE, text=True,
                                   env={**{k: v for k, v in os.environ.items() if k != "SAP_PARSE_OUT"}, "BROWSER": "true"})
        try:
            line = next(text for text in started.stderr if "sap2data is on" in text)
            address = re.search(r"http://localhost:(\d+)", line)
            assert int(address[1]) != port and urllib.request.urlopen(f"http://127.0.0.1:{address[1]}/health").status == 200
            assert (tmp_path / "output").is_dir()
            started.send_signal(signal.SIGINT)
            assert started.wait(15) == 0
        finally:
            started.kill()


def test_page_and_files_do_not_mix(capsys):
    from sap2data import cli
    for wrong in ([], ["--page", "8000", "a.pdf"]):
        with pytest.raises(SystemExit):
            cli.main(wrong)


def test_a_model_without_its_package_is_skipped(monkeypatch, tmp_path):
    import sys
    from sap2data import llm_fallback
    monkeypatch.setattr(llm_fallback, "modelPath", lambda: tmp_path / "a.gguf")
    monkeypatch.setattr(llm_fallback, "_model", None)
    monkeypatch.setitem(sys.modules, "llama_cpp", None)
    document = parse_pdf(DEV / "invoice_unusual_labels.pdf")
    assert document.metadata.audit_status == "INCOMPLETE" and any("package is not installed" in n for n in document.metadata.confidence_notes)
