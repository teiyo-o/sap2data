"""Separate documents and check pages for missing or duplicated content."""

import re
from collections import Counter
from itertools import permutations

from ..labels import fold
from .constants import MONTHS, OTHER_WORDS, OUR_WORDS
from .fields import findAmounts, findNumber, findType
from .tables import Table
from .values import readValues

def withoutCopies(pages):
    """The pages without those that print an earlier page once more, such as "Original" and "Copy"."""
    kept = []
    for page in pages:
        rows = Counter(r.text for r in page.rows)
        for old in kept:
            before = Counter(r.text for r in old.rows)
            changed = [*(rows - before)]
            same_head = len({r.text for r in page.rows[:5]} & {r.text for r in old.rows[:5]}) >= 3
            if (
                len(page.rows) > 5
                and same_head
                and len(changed) <= 0.1 * len(page.rows) + 2
                and (
                    2 * len(page.rows) > len(old.rows)
                    or sum(len(re.findall(r"\d[.,]\d\d(?!\d)", t)) > 1 for t in rows) >= 1
                )
                and not any(re.search(r"\d[.,]\d\d(?!\d)|\d{4}", t) for t in changed)
            ):
                old.notes.append(f"Page {page.number} is a copy of page {old.number} and was left out")
                break
        else:
            kept.append(page)

    return kept

def splitDocuments(pages):
    """A file can hold several documents. A new one starts on a page with a title and a number of its own, or where the pages are counted from 1 again."""
    pages = withoutCopies(pages)
    parts, values = [], readValues(pages)
    known = None
    for page in pages:
        kind, titled = findType([page])
        blocks = [(page.number, Table(values).read(page))]
        number = findNumber(blocks, values, kind, titled) if kind else None
        counter = next(
            (
                m
                for r in page.rows
                for c in r.cells
                if (
                    m := re.fullmatch(
                        r"\W*(?:page|p|sheet|feuille)\W*(\d+)(?:\W*(?:of|sur|de|/)\W*(\d+))?\W*", fold(c.text)
                    )
                )
            ),
            None,
        )
        first = counter and counter[1] == "1"
        ends = {name for name in findAmounts(blocks, values) if name in ("gross_total", "paid")}
        new = (
            bool(parts)
            and kind is not None
            and (
                number is not None
                and known
                and known["number"] is not None
                and number != known["number"]
                or first
                or not counter
                and number is None
                and known["number"] is None
                and known["ends"]
                and ends
            )
        )
        if not parts or new:
            parts.append([])
            known = {"number": number, "ends": ends}
        elif known["number"] is None:
            known = {"number": number, "ends": ends or known["ends"]}

        parts[-1].append(page)

    return parts

def onlyADash(word, other):
    """Do the two readings differ only in the kind of a dash between letters and numbers, as in "Mar 13–Apr 13"? Beside a number it could be a sign, and in a number without letters anything else."""
    if len(word) != len(other) or not re.search(r"[^\W\d_]{3}", word):
        return False

    return all(a == b or n and a in "-–—" and b in "-–—?" for n, (a, b) in enumerate(zip(word, other)))

def readTwice(header, items, doubts, values):
    """The texts of the result that OCR read in two different ways. Amounts are not among them, because the math checks them."""
    if not doubts:
        return []

    seen = {}
    for word, other in doubts:
        seen.setdefault(word.strip(".,:;()").lower(), other)

    def doubt(text):
        parts = [w.strip(".,:;()").lower() for w in str(text).split()]
        return next((seen[w] for w in parts if w in seen), None) or next(
            (o for w, o in seen.items() if len(w) > 4 and any(w in p or len(p) > 4 and p in w for p in parts)),
            None,
        )

    found = [
        f"{name} ({header[name]} or {other})"
        for name in ("document_number", "vendor_id")
        if header.get(name) and (other := doubt(header[name]))
    ]
    if day := header.get("document_date"):
        if any((d := values.date(w)) and d[0] == day for w in seen) or any(
            day[:4] in w or w.isalpha() and MONTHS.get(w[:4]) == int(day[5:7]) for w in seen
        ):
            found.append("document_date")

    priced = [i.addsUp() for i in items]
    lines = [int(i.item_no) if re.fullmatch(r"\d{1,5}", i.item_no or "") else None for i in items]
    counted = (
        len(lines) > 1
        and lines[0] in (1, 10, 100)
        and lines == [lines[0] * n for n in range(1, len(lines) + 1)]
    )  # 1, 2, 3 confirm each other
    for n, item in enumerate(items, 1):
        for name in (
            *(() if counted else ("item_no",)),
            "material",
            "description",
            "unit",
            "reference",
            *(("quantity",) if not priced[n - 1] else ()),
        ):
            text = getattr(item, name)
            if text is not None and (
                doubt(text) if name != "quantity" else any(values.number(w) == text for w in seen)
            ):
                found.append(f"{name} of item {n}")

    return found

def withoutNumber(items):
    """The free items that have no number of their own: those between 1 and 2 show that none was overlooked. With such a line, one at the end can be free, too."""
    lines = [int(i.item_no) if re.fullmatch(r"\d{1,5}", i.item_no or "") else None for i in items]
    count = [n for n in lines if n is not None]
    free = [n for n, item in enumerate(items) if lines[n] is None and not item.item_no and item.line_total == 0]
    if not count or count[0] not in (1, 10, 100) or count != [count[0] * n for n in range(1, len(count) + 1)]:
        return []

    last = max(n for n, number in enumerate(lines) if number is not None)
    return free if any(n < last for n in free) else []

def leftOut(items, pages, columns, values):
    """Words and codes in the row of an item that are in none of its fields: ["material" or "unit" of the wrong column, ...]."""
    squash = lambda text: re.sub(r"[^\w]", "", fold(str(text)))
    rows, found = [row for p in pages for row in p.rows], []
    others = [c for c in columns or [] if c.name in ("other", "date", "reference")]
    for n, item in enumerate(items, 1):
        row = next(
            (
                r
                for r in rows
                if item.line_total is not None
                and any(
                    values.number(t) == item.line_total
                    for c in r.cells
                    for t in (c.text, *(w.text for w in c.words))
                )
                and (not item.description or squash(item.description)[:4] in squash(r.text))
            ),
            None,
        )
        if row is None:
            continue

        rows.remove(row)
        inside = [set(c.text.split()) for c in row.cells]
        name = {w for w in (item.description or "").split() if any(w in cell for cell in inside)}
        if name and not any(name <= cell for cell in inside):
            found.append(f"description of item {n}")  # from two places: a code, a unit or a number of another column came into the name

        if (
            item.quantity is not None
            and item.unit_price is None
            and any(
                re.fullmatch(r"\D{0,4}\d[\d.,' ]*[.,]\d\d\D{0,4}", c.text)
                and not values.date(c.text)
                and values.number(c.text) not in (None, item.line_total, item.quantity)
                for c in row.cells
            )
        ):
            found.append(f"unit_price of item {n}")  # an amount is printed there, but nothing tells what it is

        if (
            item.material
            and sum(
                bool(squash(c.text))
                and squash(c.text) in map(squash, item.material.split())
                or len(c.words) > 1
                and squash(c.text) in squash(item.material)
                for c in row.cells
            )
            > 1
        ):
            found.append(f"material of item {n}")  # from two places

        own = [squash(v) for v in (item.item_no, item.material, item.description, item.unit, item.reference) if v]
        for cell in row.cells:
            if (
                any(c.x0 < cell.x1 and cell.x0 < c.x1 for c in others)
                or values.date(cell.text)
                or values.number(cell.text) is not None
            ):
                continue

            for word in cell.text.split():
                if (
                    re.search(r"[^\W\d]", word)
                    and len(word) < 20
                    and "%" not in word
                    and not values.currency(word)
                    and values.number(word) is None
                    and not any(squash(word) in v for v in own)
                    and not (word == "f" and values.pounds)
                ):
                    found.append(f"the text {word} beside item {n}")

    return found

def listPrices(items, pages, values):
    """Read "77.61 | 15.0 | 65.97" as a price of 77.61 less 15 %, if the headings did not tell and the math fits."""
    rows = [r for p in pages for r in p.rows]
    for item in items:
        if (
            None in (item.quantity, item.unit_price, item.line_total)
            or item.discount_percent
            or item.discount
            or item.price_per
        ):
            continue

        for row in rows:
            numbers = [
                n
                for c in row.cells
                if (n := values.number(re.sub(r"[$€£%]", "", c.text).strip())) is not None
            ]
            if item.unit_price not in numbers or item.line_total not in numbers:
                continue

            found = {
                (a, b)
                for a, b in permutations(numbers, 2)
                if 0 < b < 100
                and a > item.unit_price
                and (a != item.line_total or numbers.count(a) > 1)
                and abs(a * (1 - b / 100) - item.unit_price) <= 0.0051
            }
            if len(found) == 1:
                price, percent = found.pop()
                if item.model_copy(update={"unit_price": price, "discount_percent": percent}).addsUp():
                    item.unit_price, item.discount_percent = price, percent

            break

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
