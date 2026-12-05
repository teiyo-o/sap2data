"""Match header labels, document types and nearby values."""

import difflib
import re
from dataclasses import dataclass
from statistics import median

from .. import labels
from ..labels import fold
from ..layout import Cell
from .columns import plain
from .constants import AMOUNTS, CURRENCIES
from .roles import rowFits
from .values import WEEKDAY

@dataclass
class Found:
    value: object
    rank: float
    page: int
    way: int = 0

_TITLE_NUMBER = re.compile(r"(?=\S*\d)[A-Za-z0-9][\w/.\-]*$")
_MARKED_NUMBER = re.compile(r"(?:#|n[°º]\.?|n[or](?=[.\s])\.?)\s*((?=\S*\d)[A-Za-z0-9][\w/.\-]*)", re.I)

def isNumber(token, values):
    """Is this word an amount, and not a part of a label, such as "21)" or a rate?"""
    return bool(re.search(r"\d[.,](?:\d\d|-|–)", token)) and values.number(token) is not None

def segments(row, values):
    """A row as [([parts of the label], [amounts])], so that several totals can stand in one row."""
    result, label, numbers = [], [], []
    for cell in row.cells:
        words = re.sub(
            r"(?<=\d) (?=\d{3}(?!\d))",
            "\0",
            re.sub(r"(?<=[a-z)])(?=[$€£]\s?\d)|(?<=\bHT)(?=\d)|(?<=\bTTC)(?=\d)", " ", cell.text),
        ).split()
        whole = values.number(cell.text) is not None
        part = []
        for n, word in enumerate(words):
            word = word.replace("\0", " ")
            rate = word.endswith(("%", "%)", "%:")) or n + 1 < len(words) and words[n + 1].startswith("%")
            if (
                not rate
                and not re.fullmatch(r"\d{8,}", word)
                and (whole and re.search(r"\d", word) or isNumber(word, values))
            ):
                if part:
                    label.append(" ".join(part))
                    part = []

                number = values.number(cell.text if whole else word)
                if number is not None:
                    numbers.append(number)

                if whole:
                    break
            else:
                if numbers and (labels.ideas(word)[0] or labels.ideas(word)[1]):
                    result.append((label, numbers))
                    label, numbers = [], []

                if not whole:
                    part.append(word)

        if part:
            label.append(" ".join(part))

    if label or numbers:
        result.append((label, numbers))

    return result

def meaning(parts):
    """amountLabel() of a label in several cells. Cells on its left can belong to something else."""
    if (
        len(parts) > 1
        and labels.amountLabel(parts[-1])
        and not set(labels.ideas(" ".join(parts[:-1]))[0])
        - {"payment", "text", "number", "account", "delivery", "customer", "date"}
    ):
        parts = parts[-1:]  # "Payment details | Net total": a text beside the totals

    for n in range(len(parts)):
        if found := labels.amountLabel(" ".join(parts[n:])):
            return found[0], found[1] + 0.1 * n

    return None

def isTotal(row, values):
    """Does this row print a net, tax or gross total, or the headings of them, or the total quantity or weight?"""
    if any(re.fullmatch(r"\d[\d.,' ]*\s*[x×]\s*\d[\d.,' ]*\D{0,4}", c.text) for c in row.cells[1:-1]):
        return False  # "Filet net 50 cm | 297 x 0,00 | 0,00" is an item

    for cell in row.cells if len(row.cells) <= 3 else []:
        found, unknown = labels.ideas(re.sub(r"[\d.,:' ]+$", "", cell.text))
        if (
            set(found) & {"total", "amount", "gross"}
            and re.search(r"\b(?:rate|taux|cours|exchange|change)\b", fold(cell.text))
            and set(re.findall(r"\b[A-Z]{3}\b", cell.text)) & CURRENCIES
        ):
            return True  # "Total in USD at a rate of 1.0835"

        if not unknown and {"total"} < set(found) <= {"total", "quantity", "weight", "stock"}:
            return True

    *others, last = row.cells
    if (
        len(others) > 1
        and re.search(r"[.,](?:\d\d|-)", last.text)
        and values.number(last.text) is not None
        and not re.fullmatch(r"[\d.\s]+", others[0].text)
    ):
        name = labels.amountLabel(others[-1].text)  # "Northbank | Total net | 1,234.00": something else stands beside the totals
        if name and name[0] in AMOUNTS and not labels.ideas(others[-1].text)[1]:
            return True

    found = segments(row, values)
    if not any(numbers for _, numbers in found):
        known = sum(labels.amountLabel(c.text) is not None for c in row.cells)
        return known > 1 and known > 0.5 * len(row.cells)

    if (
        sum(bool(numbers and meaning(label)) for label, numbers in found) > 1
        or len(row.cells) == 1
        and meaning(found[0][0])
    ):
        return True

    label, numbers = found[0]
    text = " ".join(label)
    return bool(label) and labels.ideas(text)[1] == 0 and labels.amountLabel(text) is not None

def findAmounts(blocks, values, currency=None):
    """{field or kind of amount: [Found]}, from the labels beside, above or before the amounts."""
    result = {}

    def foreign(text):  # "Total in USD at a rate of 1.0835", when the document is in EUR
        return currency and any(c != currency for c in re.findall(r"\b[A-Z]{3}\b", text) if c in CURRENCIES)

    def add(name, numbers, rank, page, way):
        for n, number in enumerate(reversed(numbers)):  # behind a rate or a base, the last number is the amount
            result.setdefault(name, []).append(Found(number, rank + 0.6 * min(n, 1), page, way))

    for page, rows in blocks:
        for index, row in enumerate(rows):
            parts = segments(row, values)
            words = [c.text for c in row.cells]
            if (
                index + 1 < len(rows)
                and len(row.cells) == len(rows[index + 1].cells) > 1
                and all(values.number(c.text) is not None for c in rows[index + 1].cells)
            ):
                bare = [
                    re.sub(r"(?:\b[x×*]\s*)?-?\d[\d.,']*(?:\s\d{3}[\d.,']*)*\s*%?", " ", t).strip()
                    for t in words
                ]
                if sum(labels.amountLabel(t) is not None for t in bare) > 1:
                    words, parts = bare, []  # headings above their amounts, such as "VAT 19 % x 642.54"

            for label, numbers in parts:
                if numbers and (name := meaning(label)) and not foreign(" ".join(label)):
                    add(name[0], numbers, name[1], page, 0)

            if any(numbers for _, numbers in parts):
                if (
                    len(parts) == 2
                    and not parts[0][0]
                    and len(parts[0][1]) == 1
                    and not parts[1][1]
                    and (name := meaning(parts[1][0]))
                ):
                    add(name[0], parts[0][1], name[1] + 0.3, page, 3)  # the label stands behind the amount

                continue

            for cell, text in zip(row.cells, words):
                if not (name := labels.amountLabel(text)) or foreign(text):
                    continue

                # The value can stand a little higher or lower than its label, or below it
                level = [
                    r
                    for r in rows[max(0, index - 1):index + 2]
                    if r is not row and abs(r.top + r.bottom - row.top - row.bottom) < 1.3 * row.height
                ]
                beside = [
                    n
                    for r in level
                    for c in r.cells
                    if c.x0 > cell.x1 and (n := values.number(c.text)) is not None
                ]
                if beside and len(row.cells) == 1:
                    add(name[0], beside[:1], name[1], page, 1)
                    continue

                for below in rows[index + 1:index + 3]:
                    if below.top - row.bottom > 2.2 * row.height:
                        break

                    under = [
                        c
                        for c in below.cells
                        if c.x0 < cell.x1
                        and cell.x0 < c.x1
                        or abs(c.x0 - cell.x0) < row.height
                        or abs(c.x1 - cell.x1) < row.height
                    ]
                    numbers = [n for c in under if (n := values.number(c.text)) is not None]
                    if numbers and rowFits(below, values):
                        break  # the heading of a column

                    if numbers:
                        add(name[0], numbers[-1:], name[1], page, 2)
                        break

                    if under:
                        break

    return {name: sorted(found, key=lambda f: f.rank) for name, found in result.items()}

def _likeVendor(label):
    """Is there a word in it that is almost "fournisseur" or "supplier", as in "Comptefoumisseur"?"""
    letters = plain(label).replace("rn", "m")  # OCR mixes these up
    return any(
        difflib.SequenceMatcher(None, word, letters[n:n + size]).ratio() >= 0.8
        for word in ("foumisseur", "supplier")
        for size in (len(word) - 1, len(word), len(word) + 1)
        for n in range(max(1, len(letters) - size + 1))
    )

def labelPairs(text, values):
    """[(label, what follows it)] in one cell: "No. 123 Date 1.2.2026" has two. What follows is empty if the value stands elsewhere."""
    text = spread(text)
    name = lambda words: re.sub(
        r"^[\s:#–-]+$", "", " ".join(words).strip(" :-–")
    )  # "Invoice #" keeps its mark, and a lone "#" is no label
    words = [(m[0], m.start()) for m in re.finditer(r"\S+", text)]
    result, label = [], []
    for n, (word, at) in enumerate(words):
        if re.fullmatch(r"[._·]{2,}", word):  # the dots between a label and its value
            continue

        value = (
            re.search(r"\d", word)
            and not word.endswith("%")
            or WEEKDAY.match(fold(text[at:]))
            or word.strip(".,:;") in CURRENCIES
            or n + 1 < len(words)
            and re.match(r"\d", words[n + 1][0])
            and fold(word).strip(".,")[:3] in labels.MONTHS
            and labels.ideas(word)[1]
        )
        if value:
            if label:
                result.append((name(label), text[at:]))

            label = []
        elif word.endswith(":") or word == ":":
            label.append(word.rstrip(":"))
            rest = text[at + len(word):].strip()
            if any(label):
                result.append((" ".join(filter(None, label)), rest))

            label = []
        else:
            label.append(word)

    if label and not result:
        result.append((name(label), ""))

    return result

def isColumn(rows, index, cell, check):
    """Is this label the heading of a column, with a value of the same kind in two rows below it?"""
    hits, last = 0, rows[index]
    for row in rows[index + 1:index + 4]:
        if row.top - last.bottom > 1.2 * row.height or len(row.cells) < 2:
            break

        under = [c for c in row.cells if c.x0 < cell.x1 and cell.x0 < c.x1]
        if len(rows[index].cells) < 3 or not any(check(c.text, False) is not None for c in under):
            break  # the next row of labels

        hits += 1
        last = row

    return hits > 1

def findLabelled(blocks, values, rankOf, check):
    """[Found] for a field: the values in the same cell as a label with this meaning, else to the right, else directly below."""
    found = []
    for page, rows in blocks:
        for index, row in enumerate(rows):
            for number, cell in enumerate(row.cells):
                for label, rest in labelPairs(cell.text, values):
                    rank = rankOf(label)
                    if rank is None:
                        continue

                    if rest:
                        if (value := check(rest, True)) is not None:
                            found.append(Found(value, rank, page, 0))

                        continue

                    beside = row.cells[number + 1:number + 2]
                    if not beside:  # the value can stand a little higher or lower than its label
                        level = [
                            r
                            for r in rows[max(0, index - 1):index + 2]
                            if r is not row
                            and abs(r.top + r.bottom - row.top - row.bottom) < 1.3 * row.height
                        ]
                        middle = lambda c: median(w.mid for w in c.words)
                        beside = sorted(
                            (c for r in level for c in r.cells if c.x0 > cell.x1),
                            key=lambda c: (round(abs(middle(c) - middle(cell)), 1), c.x0),
                        )[:1]
                        after = [
                            c
                            for r in level
                            for c in r.cells
                            if beside and any(o is beside[0] for o in r.cells) and c.x0 > beside[0].x1
                        ][:1]
                    else:
                        after = row.cells[number + 2:number + 3]

                    if (
                        after
                        and not re.search(r"\d", beside[0].text)
                        and labels.ideas(beside[0].text)[0]
                        and labels.ideas(beside[0].text)[1] == 0
                        and rankOf(f"{label} {beside[0].text.strip(' :')}") is not None
                    ):
                        beside = after  # "Your vendor", "no. with us:" and "4711": the label takes two cells

                    if (
                        beside
                        and (
                            more := [
                                (name, value)
                                for name, value in labelPairs(beside[0].text, values)[:1]
                                if value and name and labels.ideas(name)[1] == 0
                            ]
                        )
                        and rankOf(f"{label} {more[0][0]}") is not None
                    ):
                        if ((value := check(more[0][1], True)) is not None):  # "Your vendor no." and "with us 4711": the label goes on in the next cell
                            found.append(Found(value, rank, page, 1))
                            continue

                    if beside and (value := check(beside[0].text.lstrip(" :"), False)) is not None:
                        found.append(Found(value, rank, page, 1))
                        continue

                    for below in rows[index + 1:index + 3]:
                        if below.top - row.bottom > 2.2 * row.height:
                            break

                        under = [
                            c
                            for c in below.cells
                            if c.x0 < cell.x1
                            and cell.x0 < c.x1
                            or abs(c.x0 - cell.x0) < row.height
                            or abs(c.x1 - cell.x1) < row.height
                        ]
                        if under:
                            if _MARKED_NUMBER.fullmatch(under[0].text) and hasOwnLabel(
                                below, next(n for n, c in enumerate(below.cells) if c is under[0])
                            ):
                                break  # "Customer | # 4711"

                            if (
                                rowFits(below, values) is None
                                and not isColumn(rows, index, cell, check)
                                and (value := check(under[0].text, False)) is not None
                            ):  # not the heading of a column
                                found.append(Found(value, rank, page, 2))

                            break

    return sorted(found, key=lambda f: f.rank)

def findInSentences(blocks, values, rankOf, check):
    """[Found] for a value inside a sentence: "This is our invoice no. 4711 for you"."""
    found = []
    for page, rows in blocks:
        for row in rows:
            for cell in row.cells:
                words = spread(cell.text).split()
                for n, word in enumerate(words):
                    if (n < 2 or not re.search(r"\d", word) or (value := check(" ".join(words[n:]), True)) is None):
                        continue

                    ranks = [
                        rank
                        for size in range(1, 6)
                        if n - size >= 0 and (rank := rankOf(" ".join(words[n - size:n]))) is not None
                    ]
                    if ranks and min(ranks) <= 0.5:
                        found.append(Found(value, 2.5, page, 0))

    return found

def findPlaceAndDate(blocks, values):
    """The date of a letter: "Kassel, den 3. März 2026", or a date that stands alone near the top. Only if there is just one."""
    found, labelled = {}, False
    for at, (page, rows) in enumerate(blocks[:2]):
        if at and (found or len(blocks[0][1]) > 14):
            break  # the second page counts only behind a short letter

        for index, row in enumerate(rows[:max(20, len(rows) // 2)]):
            for number, cell in enumerate(row.cells):
                above = [
                    c.text
                    for r in rows[max(0, index - 1):index]
                    if row.top - r.bottom < 1.5 * row.height
                    for c in r.cells
                    if c.x0 < cell.x1 and cell.x0 < c.x1
                ]
                if any(
                    {"date", "due", "delivery", "payment"} & set(labels.ideas(t)[0])
                    and not re.search(r"\d", t)
                    for t in above
                ):
                    continue  # it has a label of its own, which means something else

                if (
                    len(row.cells) > 1
                    and above
                    and index
                    and len(rows[index - 1].cells) > 1
                    and not re.search(r"\d", above[-1])
                    and values.date(cell.text)
                ):
                    labelled = True  # one of several labels with their values below them, but nobody knows what this one means
                    continue

                match = re.fullmatch(
                    r"(?:[A-ZÀ-Ý][^\d:,]{1,30},\s*(?:(?i:den|le|a|il|the|al)\s+)?|(?i:le|the)\s*)?(.*\d.*)",
                    cell.text,
                )
                if match and (day := values.date(match[1])) and re.fullmatch(r"\S+(?:\s\S+){0,4}", match[1]):
                    placed = "," in cell.text[:match.start(1)]
                    if placed or number == 0:
                        found.setdefault(placed, []).append(Found(day, 4 if placed else 5, page))

    best = found.get(True) or (found.get(False) if not labelled else None) or []
    return best if len({f.value[0] for f in best}) == 1 else []

def spread(text):
    """ "Invoice #4711" and "No.4711" with a space between the mark and the number."""
    text = re.sub(r"\s*#\s*(?=[A-Za-z]{0,5}[-/]?\d)", " # ", text).strip()
    text = re.sub(r"(?<=[a-zé])(?=N(?:(?:[or]\.|[°º])\s?\S*\d|\s\d{3}))", " ", text)  # OCR: "InvoiceNo.4711"
    text = re.sub(
        r"\b((?i:document|facture|invoice|bill|num|number|num[ée]ro)[.:]?)(?=[A-Z]{0,4}[-/]?\d{2})",
        r"\1 ",
        text,
    )
    text = re.sub(r"(?<![^\W\d])(n\.)(?=\d{3})", r"\1 ", text, flags=re.I)  # OCR: "Facture n.4711", "Invoice number4711"
    return re.sub(r"(?<![^\W\d])(n[°º]\.?|n[or]\.)(?=\S*\d)", r"\1 ", text, flags=re.I)

def hasOwnLabel(row, at):
    """Does a label stand close before this cell, such as "Customer" before "# 4711"?"""
    return (
        at > 0
        and bool(re.search(r"[^\W\d]", row.cells[at - 1].text))
        and row.cells[at].x0 - row.cells[at - 1].x1 < 4 * row.height
    )

def numberBelow(rows, index, title):
    """ "# 36258" close below the title, with nothing else that says what it is: the number of the document. None if there are two."""
    found = set()
    for n, row in enumerate(rows[index + 1:], index + 1):
        if row.top - rows[index].bottom > 3 * max(w.height for w in title.words):
            break

        for at, cell in enumerate(row.cells):
            if (
                (cell.x0 < title.x1 and title.x0 < cell.x1)
                and (match := _MARKED_NUMBER.fullmatch(cell.text))
                and not hasOwnLabel(row, at)
            ):
                over = (
                    [c.text for c in rows[n - 1].cells if c.x0 < cell.x1 and cell.x0 < c.x1]
                    if n - 1 > index
                    else []
                )
                if any(
                    re.search(r"[^\W\d]{2}", t) and not re.search(r"\d", t) and labels.titleLabel(t) is None
                    for t in over
                ):
                    continue  # "Customer" stands above it

                found.add(match[1])

    return found.pop() if len(found) == 1 else None

def findType(pages):
    """(type, "OTHER" or None, number) from the title: the largest text that is only the name of a kind of document, and maybe its number."""
    found = []
    usual = median([w.height for p in pages[:2] for r in p.rows for c in r.cells for w in c.words] or [1])
    for page in pages[:2]:
        for index, row in enumerate(page.rows):
            if sum(labels.columnLabel(c.text) is not None for c in row.cells) > 2:
                continue  # the heading of a table

            whole = (
                [Cell(row.text, row.cells[0].x0, row.cells[-1].x1, [w for c in row.cells for w in c.words])]
                if 1 < len(row.cells) <= 3
                else []
            )
            for cell in row.cells + whole:
                words = spread(cell.text).split()
                rest = words[-1] if len(words) > 1 and _TITLE_NUMBER.match(words[-1]) else None
                name = " ".join(words[:-1] if rest else words).strip(" :#.-")
                if not name or re.search(r"\d", name) or len(words) > 7:
                    continue

                height = max(w.height for w in cell.words)
                if cell.text.rstrip().endswith(":") and height <= 1.2 * usual:
                    continue  # "Bill to:"

                kind = labels.titleLabel(name)
                if not kind and rest:
                    kind = labels.titleLabel(
                        re.sub(r"\s*(?:n\W{0,2}[ro]?|nr|no|num|number|nummer|#)\W*$", "", name, flags=re.I)
                    )

                if rest and re.search(r"(?:#|\bn[°ºor]\.?)\W*$", " ".join(words[:-1]), re.I):
                    rest = f"#{rest}"  # it is marked as a number, so it can be short

                sure = labels.ideas(name)[1] == 0
                if kind == "OTHER":  # "Delivery note 8046501052" in small letters is a reference
                    sure = height > 1.15 * usual or len(row.cells) == 1 and not rest and ":" not in cell.text

                if kind and (sure or height > 1.2 * usual):
                    found.append(
                        (
                            round(height * (1 if not rest else 0.8) * (1 if sure else 0.7), 1),
                            -page.number,
                            -row.top,
                            kind,
                            rest
                            or (f"#{number}" if (number := numberBelow(page.rows, index, cell)) else None),
                        )
                    )

    if not found:
        return None, None

    best = max(found, key=lambda f: f[:3])
    bill = max(
        (f for f in found if f[3] == "INVOICE" and (f[4] or f[0] > 1.2 * usual)),
        key=lambda f: f[:3],
        default=None,
    )
    if best[3] == "PURCHASE_ORDER" and bill and best[0] <= 1.25 * usual:
        return bill[3:]  # "Purchase order R43787" in the usual size, on a bill: the order that it is for

    return best[3:]

def findBoth(blocks, values, kind):
    """Values of labels such as "Number / Date"."""
    for number, rows in blocks:
        for index, row in enumerate(rows):
            for n, cell in enumerate(row.cells):
                match = re.match(r"([^/\d]{1,30})/\s*([^\W\d]+)", cell.text)
                if (
                    not match
                    or labels.numberLabel(match[1], kind) is None
                    or labels.dateLabel(match[2]) is None
                ):
                    continue

                places = [cell.text[match.end():].lstrip(" :"), *(c.text for c in row.cells[n + 1:n + 2])]
                places += [
                    c.text
                    for below in rows[index + 1:index + 2]
                    for c in below.cells
                    if c.x0 < cell.x1 and cell.x0 < c.x1
                ]
                for text in places:
                    pairs = [
                        (values.id(text[:m.start()]), values.date(text[m.end():].strip()))
                        for m in re.finditer("/", text)
                    ]
                    if pair := next((p for p in pairs if all(p)), None):
                        yield Found(pair[0], 0, number), Found(pair[1], 0, number)
                        break

def identifier(values):
    def check(text, inline):
        text = re.sub(
            r"^(?:#|n[°º]\.?|n[or]\.)\s*(?=\S*\d)", "", text.strip(), flags=re.I
        )  # "Invoice: #4711"
        if (match := re.fullmatch(r"([\w/.-]*\d)((?: \d{2,6}){1,4})", text.strip())) and values.date(
            text
        ) is None:  # "8999 3998": all of it is the number
            return text.strip() if values.id(match[1]) or re.fullmatch(r"\d{2}", match[1]) else None

        text = text.split()[0] if inline and text.split() else re.split(r"\s+/\s+", text)[0]
        return values.id(text)

    return check

def findNumber(blocks, values, kind, titled=None, others=()):
    """The number of the document, or None. others: numbers of articles, which can have a label such as "Code", too."""
    check = identifier(values)
    for one in (
        [kind]
        if kind in ("INVOICE", "PURCHASE_ORDER", "PAYMENT_ADVICE")
        else ["INVOICE", "PURCHASE_ORDER"]
        if kind != "STOCK_LIST"
        else []
    ):
        rankOf = lambda text: labels.numberLabel(text, one)
        found = [f for f in findLabelled(blocks, values, rankOf, check)] + [
            f for f, _ in findBoth(blocks, values, one)
        ]
        if titled and (
            number := values.id(titled.lstrip("#"))
            or titled.startswith("#")
            and re.fullmatch(r"#(\d{1,2})", titled)
            and titled[1:]
        ):  # a marked number can be short: "# 58"
            found.append(Found(number, 1.8, 1))

        found += findInSentences(blocks, values, rankOf, check)
        found = [f for f in found if f.value not in others]
        if not found:  # "Invoice no. 58": so short a number needs a label that leaves no doubt
            found = [
                f
                for f in findLabelled(
                    blocks,
                    values,
                    lambda text: 0 if rankOf(text) == 0 else None,
                    lambda text, inline: (re.fullmatch(r"#?\s*(\d{1,2})", text.strip()) or [None, None])[1],
                )
            ]

        if found:
            return min(found, key=lambda f: f.rank).value

    return None
