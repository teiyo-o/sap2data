import re
from collections import Counter
from ..labels import fold
from .constants import MONTHS, OTHER_WORDS, OUR_WORDS
from .fields import findAmounts, findNumber, findType
from .tables import Table
from .values import Values

def withoutCopies(pages):
    """The pages without those that print an earlier page once more, such as "Original" and "Copy"."""
    kept = []
    for page in pages:
        rows = Counter(r.text for r in page.rows)
        for old in kept:
            before = Counter(r.text for r in old.rows)
            changed = [*(rows - before)]
            same_head = len({r.text for r in page.rows[:5]} & {r.text for r in old.rows[:5]}) >= 3
            if len(page.rows) > 5 and same_head and len(changed) <= 0.1 * len(page.rows) + 2 and (2 * len(page.rows) > len(old.rows) or sum(len(re.findall(r"\d[.,]\d\d(?!\d)", t)) > 1 for t in rows) >= 1) and not any(re.search(r"\d[.,]\d\d(?!\d)|\d{4}", t) for t in changed):
                old.notes.append(f"Page {page.number} is a copy of page {old.number} and was left out")
                break
        else:
            kept.append(page)
    return kept

def splitDocuments(pages):
    """A file can hold several documents. A new one starts on a page with a title and a number of its own, or where the pages are counted from 1 again."""
    pages = withoutCopies(pages)
    parts, values = [], Values([c.text for p in pages for r in p.rows for c in r.cells])
    known = None
    for page in pages:
        kind, titled = findType([page])
        blocks = [(page.number, Table(values).read(page))]
        number = findNumber(blocks, values, kind, titled) if kind else None
        counter = next((m for r in page.rows for c in r.cells if (m := re.fullmatch(r"\W*(?:page|p|sheet|feuille)\W*(\d+)(?:\W*(?:of|sur|de|/)\W*(\d+))?\W*", fold(c.text)))), None)
        first = counter and counter[1] == "1"
        ends = {name for name in findAmounts(blocks, values) if name in ("gross_total", "paid")}
        new = bool(parts) and kind is not None and (
            number is not None and known and known["number"] is not None and number != known["number"]
            or first or not counter and number is None and known["number"] is None and known["ends"] and ends)
        if not parts or new:
            parts.append([])
            known = {"number": number, "ends": ends}
        elif known["number"] is None:
            known = {"number": number, "ends": ends or known["ends"]}
        parts[-1].append(page)
    return parts

def readTwice(header, items, doubts, values):
    """The texts of the result that OCR read in two different ways. Amounts are not among them, because the math checks them."""
    if not doubts:
        return []
    seen = {}
    for word, other in doubts:
        seen.setdefault(word.strip(".,:;()").lower(), other)

    def doubt(text):
        parts = [w.strip(".,:;()").lower() for w in str(text).split()]
        return next((seen[w] for w in parts if w in seen), None) or next((o for w, o in seen.items() if len(w) > 4 and any(w in p or len(p) > 4 and p in w for p in parts)), None)
    found = [f"{name} ({header[name]} or {other})" for name in ("document_number", "vendor_id") if header.get(name) and (other := doubt(header[name]))]
    if day := header.get("document_date"):
        if any((d := values.date(w)) and d[0] == day for w in seen) or any(day[:4] in w or w.isalpha() and MONTHS.get(w[:4]) == int(day[5:7]) for w in seen):
            found.append("document_date")
    priced = [i.addsUp() for i in items]
    for n, item in enumerate(items, 1):
        for name in ("item_no", "material", "description", "unit", "reference", *(("quantity",) if not priced[n - 1] else ())):
            text = getattr(item, name)
            if text is not None and (doubt(text) if name != "quantity" else any(values.number(w) == text for w in seen)):
                found.append(f"{name} of item {n}")
    return found

def above(blocks, table):
    """The rows before the first item. Below the items, a "Date" can belong to a payment."""
    first = next((line.row for line in table.lines if line.row), None)
    if first is None:
        return []
    result = []
    for number, rows in blocks:
        if any(first is row for row in table.starts.get(number, ())):
            return [*result, (number, [row for row in rows if row.top < first.top])]
        result.append((number, rows))
    return []

def foreign(texts):
    """Is this another language? Its words would be guessed, so the result can never be VALID."""
    words = re.findall(r"[a-z]+", " ".join(map(fold, texts)))
    other, ours = (sum(w in some for w in words) for some in (OTHER_WORDS, OUR_WORDS))
    return other >= 3 and other > ours
