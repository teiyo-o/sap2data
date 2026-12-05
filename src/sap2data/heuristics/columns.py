"""Locate column headings and assign cells to columns."""

import re
from dataclasses import dataclass, field
from statistics import median

from .. import labels
from ..labels import fold
from .constants import CURRENCIES, EXTRA, HEADING, NOTES, NUMERIC

@dataclass
class Column:
    name: (str | None)  # a field of LineItem, "other" for a known heading that nobody asked for, None for an unknown one
    x0: float
    x1: float
    heading: str = ""

@dataclass
class Line:
    """One item of the table while it is read: the text of every column."""

    texts: list
    row: object = None
    columns: list = None
    places: list = None
    extra: list = field(default_factory=list)
    cut: float = None  # all discounts of the line together, as an amount

def isNote(text):
    """Is this line below an item no part of its description, such as "Delivery date: 1.2.2026" or "Serial no.: 4711"?"""
    if NOTES.match(fold(text)):
        return True

    match = re.match(r"([^:\d]{2,40}):?\s+\S*\d", text)
    found, unknown = labels.ideas(match[1]) if match else ((), 1)
    return not unknown and bool({"serial", "delivery"} & set(found))

def plain(text):
    return re.sub(r"[^a-z0-9#]", "", fold(text))

def splitHeading(text):
    """The headings in a text, if it consists of known headings only: [(name, start, end)] in characters of plain(text)."""
    text = re.sub(r"\((?:[A-Za-z]{3}|[€£$])\)|\b(?:in )?(?:EUR|USD|GBP|CAD|CHF)\b", "", text)
    text = re.sub(r"(?<=\s)[1Il|](?=\s)", " ", text)  # on a scan, the line between two headings
    letters = plain(text)
    if re.search(r"\s/\s", text) and (name := labels.columnLabel(text)):
        return [(name, 0, len(letters))], len(letters)

    best = {0: []}
    for end in range(1, len(letters) + 1):
        for start in range(max(0, end - 24), end):
            name = HEADING.get(letters[start:end])
            if name and start in best and (end - start > 1 or letters == "#"):
                parts = best[start] + [(name, start, end)]
                if end not in best or len(parts) < len(best[end]):
                    best[end] = parts

    names = [n for n, _, _ in best.get(len(letters), [])] if "/" not in text else []
    # "Line value" is one heading, "Unit price Amount" and "Price per unit Description" are two
    two = len(set(names) & {*NUMERIC, "description"}) > 1 or names == ["unit", "unit_price"]
    if (
        len(names) == 2
        and names[0] == "item_no"
        and names[1] in ("description", *NUMERIC)
        and re.match(r"\W*(?:n[or°º]|pos|#)[.°º]*\s+\w", fold(text))
    ):
        two = True  # "Nr. Quantity": the number of the line, and how many

    if (
        letters
        and not two
        and len(names) != 1
        and not re.search(r"\d\d", text)
        and (name := labels.columnLabel(text))
    ):
        return [(name, 0, len(letters))], len(letters)

    return best.get(len(letters), []) if letters else [], len(letters)

def worth(columns):
    """How much a list of columns looks like the heading of a table."""
    names = [c.name for c in columns if c.name not in (None, "other", "date")]
    return len(set(names)) - 0.3 * (len(names) - len(set(names))) - 0.3 * sum(c.name is None for c in columns)

def byWords(band):
    """The columns of a heading of several lines, when headings beside each other stand so close that they look like one."""
    stacks = []
    for row in band:
        for word in (w for c in row.cells for w in c.words):
            over = [s for s in stacks if word.x0 < s[1] and s[0] < word.x1]
            stacks = [s for s in stacks if s not in over] + [
                [
                    min([word.x0, *(s[0] for s in over)]),
                    max([word.x1, *(s[1] for s in over)]),
                    " ".join([*(s[2] for s in over), word.text]),
                ]
            ]

    if not stacks:
        return []

    stacks.sort()
    height = median(w.height for row in band for c in row.cells for w in c.words)
    apart = [b[0] - a[1] > 0.45 * height for a, b in zip(stacks, stacks[1:])]  # wider than a space inside of a heading
    best = [(0.0, [])]
    for end in range(1, len(stacks) + 1):
        options = []
        for start in range(max(0, end - 4), end):
            text = " ".join(s[2] for s in stacks[start:end])
            parts, _ = splitHeading(text)
            name = parts[0][0] if len(parts) == 1 else None
            if name or end - start == 1:
                options.append(
                    (
                        best[start][0]
                        + (end - start - 0.2 - 1.6 * sum(apart[start:end - 1]) if name else -0.3),
                        [*best[start][1], Column(name, stacks[start][0], stacks[end - 1][1], text)],
                    )
                )

        best.append(max(options, key=lambda o: o[0]))

    columns = []
    for c in best[-1][
        1
    ]:  # "Pieces sold" and "Line comes to" are one heading each, which nobody knows, and no document or item number
        last = columns[-1] if columns else None
        if (
            last
            and c.x0 - last.x1 <= 0.45 * height
            and None in (last.name, c.name)
            and {last.name, c.name} <= {None, "item_no", "reference", "material", "date", "other"}
        ):
            columns[-1] = Column(None, last.x0, c.x1, f"{last.heading} {c.heading}")
        else:
            columns.append(c)

    return columns

def hintRows(rows, index):
    """How many rows below this one only explain or translate its headings: every text in them stands in brackets, such as "(quantity)"."""
    size, open_ = 0, []  # open_: where a bracket goes on in the next line
    for before, row in zip(rows[index:], rows[index + 1:index + 4]):
        over = lambda cell: any(a < cell.x1 and cell.x0 < b for a, b in open_)
        marked = sum(c.text.startswith("(") or c.text.endswith(")") or over(c) for c in row.cells)
        if (
            row.top - before.bottom > 0.9 * before.height
            or marked < len(row.cells)
            and (marked < 3 or marked < 0.75 * len(row.cells) or re.search(r"\d", row.text))
        ):  # OCR can lose a bracket
            break

        open_ = [(c.x0, c.x1) for c in row.cells if not c.text.endswith(")")]
        size += 1

    return 0 if open_ else size

def findHead(rows, index, values, two=False):
    """The columns if the heading of a table starts in this row, and the number of rows it takes: (score, columns, rows). two: "Description" and "Total" are enough."""
    if hints := hintRows(rows, index):
        score, columns, size = findHead([*rows[:index + 1], *rows[index + 1 + hints:]], index, values, two)
        return score, columns, size + hints if size else 0

    best, strange = (0, None, 0), 99
    if len(rows[index].cells) == 1 and " " in rows[index].text and labels.titleLabel(rows[index].text):
        return best

    if len(rows[index].cells) > 1 and all(labels.amountLabel(c.text) for c in rows[index].cells):
        return best  # headings of the totals

    for size in (1, 2, 3):
        band = rows[index:index + size]
        if len(band) < size or any(b.top - a.bottom > 0.9 * a.height for a, b in zip(band, band[1:])):
            break

        if any(values.number(c.text) is not None or re.search(r"\d\d", c.text) for c in band[-1].cells):
            break

        if size > 1 and any(
            len(row.cells) == 1 and len(row.text.split()) > (3 if row.text.rstrip().endswith(":") else 5)
            for row in band
        ):
            break  # a sentence above the table

        if size == 2 and len(band[0].cells) == 1 and len(band[1].cells) > 2:  # "Parts" above "Description | Qty | Price" is the title of the table
            title = band[0].cells[0]
            under = [c for c in band[1].cells if c.x0 < title.x1 and title.x0 < c.x1]
            if len(under) == 1 and len(own := splitHeading(under[0].text)[0]) == 1:
                both, above = splitHeading(f"{title.text} {under[0].text}")[0], splitHeading(title.text)[0]
                if len(both) != 1 and [a[0] for a in above] != [own[0][0]]:
                    break
            elif (
                not under
                and index + 2 < len(rows)
                and len(rows[index + 2].cells) <= len(band[1].cells)
                and {"description", "line_total"}
                <= {p[0][0] for c in band[1].cells if len(p := splitHeading(c.text)[0]) == 1}
            ):
                break  # beside a heading in the middle of its column. The goods below have no cell more than the headings

        if size > 1:
            step, usual = (
                band[-1].top - band[-2].top,
                1.4 * (band[-2].top - band[-3].top) if size > 2 else 1.6 * band[-1].height,
            )
            if step > usual and any(
                unknown or not found for found, unknown in (labels.ideas(c.text) for c in band[-1].cells)
            ):
                break  # further down, and not only words of headings: the first line of an item

        stacks = []
        for row in band:
            for cell in row.cells:
                over = [s for s in stacks if cell.x0 < s[1] and s[0] < cell.x1]
                merged = [
                    min([cell.x0, *(s[0] for s in over)]),
                    max([cell.x1, *(s[1] for s in over)]),
                    " ".join([*(s[2] for s in over), cell.text]),
                    [*(p for s in over for p in s[3]), cell],
                ]
                stacks = [s for s in stacks if s not in over] + [merged]

        columns = []
        for x0, x1, text, pieces in sorted(stacks):
            parts, length = splitHeading(text)
            alone = [splitHeading(p.text)[0] for p in pieces] if len(pieces) > 1 and len(parts) != 1 else []
            if len(pieces) == 3 and sorted(map(len, alone)) == [
                1,
                1,
                2,
            ]:  # OCR brought "HEURES" and "PRIX UNITAIRE" together, but "Hours" and "Rate" stand apart
                single = sorted((p.x0, p.x1, a[0][0], p.text) for p, a in zip(pieces, alone) if len(a) == 1)
                if [name for name, _, _ in next(a for a in alone if len(a) == 2)] == [
                    s[2] for s in single
                ] and single[0][1] < single[1][0]:
                    columns += [Column(name, a, b, heading) for a, b, name, heading in single]
                    continue

            if alone and all(len(p) == 1 for p in alone):  # "HEURES" and below it "Units": one column in two languages
                if (
                    len(
                        same := {p[0][0] for p in alone}
                        - ({"unit"} if any(p[0][0] == "quantity" for p in alone) else set())
                    )
                    == 1
                ):
                    parts = [(same.pop(), 0, length)]

            for name, a, b in parts:
                columns.append(Column(name, x0 + (x1 - x0) * a / length, x0 + (x1 - x0) * b / length, text))

            if not parts:
                columns.append(Column(None, x0, x1, text))

        if any(c.name == "reference" for c in columns):  # "Payable" in a list of invoices. Elsewhere it begins "Payable until" or "Payable to"
            for column in columns:
                if (
                    column.name is None
                    and labels.ideas(column.heading) == (["pay"], 0)
                    and not re.search(r"\b(?:to|by|par)\b", fold(column.heading))
                ):
                    column.name = "line_total"

        unknown = sum(c.name is None for c in columns)
        if best[1] and unknown > strange:
            break  # this line is not a part of the heading

        if unknown:
            words = byWords(band)
            if not any(
                c.name and " / " in c.heading and sum(w.x0 < c.x1 and c.x0 < w.x1 for w in words) > 1
                for c in columns
            ):  # "Item code / Code article" is one heading
                columns = max(columns, words, key=worth)

        if any(c.name == "reference" for c in columns):  # "Our reference" beside the number of the invoice is no material
            for column in columns:
                if column.name == "material" and set(labels.ideas(column.heading)[0]) <= {"reference", "number"}:
                    column.name = "other"

        units = [c for c in columns if c.name == "unit"]
        if len(units) == 2 and not any(c.name == "quantity" for c in columns):  # "Units" is a quantity beside "UM"
            for column in units:
                if re.match(r"units|unites", fold(column.heading)):
                    column.name = "quantity"
                    break

        if not any(c.name == "quantity" for c in columns) and any(
            c.name in ("unit_price", "line_total") for c in columns
        ):
            for column in columns:
                if column.name == "reference" and re.fullmatch(r"\W*pieces\W*", fold(column.heading)):
                    column.name = "quantity"  # "Pièces" beside a price: how many, and no document

        prices = [c for c in columns if c.name == "unit_price"]
        if (
            len(prices) == 2
            and not any(c.name == "line_total" for c in columns)
            and [
                bool(
                    {"unit", "unitary"} & set(labels.ideas(c.heading)[0])
                    or re.match(r"\W*p\W{0,2}u\b", fold(c.heading))
                )
                for c in prices
            ]
            == [True, False]
        ):
            prices[1].name = "line_total"  # "PU HT" and then "Prix HT"

        known = {c.name for c in columns} - {None, "other", "date"}
        score, before, strange = worth(columns), strange, sum(c.name is None for c in columns)
        if size > 1 and strange <= before and best[1]:
            score = max(score, best[0])  # every word of the next line belongs to a heading

        if (
            score > best[0] - 0.01
            and known & set(NUMERIC)
            and known & {"description", "material", "quantity", "unit_price", "reference"}
            and (
                len(known) >= 3
                or len(columns) >= 3
                and ({"line_total"} < known or {"quantity", "material"} <= known)
                or two
                and size == 1
                and known in ({"description", "line_total"}, {"material", "line_total"})
                and len(columns) == 2
            )
        ):
            best = (score, columns, size)

    if (
        best[2] > 1
        and len((lone := rows[index + best[2] - 1]).cells) == 1
        and lone.text[0].islower()
        and labels.ideas(lone.text)[1] == len(lone.text.split())
    ):
        return (best[0], best[1], best[2] - 1)  # on a later page: the last word of the item before, and no part of the heading above it

    return best

def withUnit(columns, rows, values):
    """OCR can bring two headings together: "Unit List price". If a unit and a price stand below it in every row, these are two columns."""
    for n, column in enumerate(columns):
        if (
            column.name != "unit_price"
            or any(c.name == "unit" for c in columns)
            or not re.match(r"\W*(?:unit|unite|um|uq)\b", fold(column.heading))
        ):
            continue

        below = [[w for c in row.cells for w in c.words if w.x0 < column.x1 and column.x0 < w.x1] for row in rows]
        below = [words for words in below if any(values.number(w.text) is not None for w in words)]
        if below and all(
            len(w) == 2
            and re.fullmatch(r"[^\W\d]{1,5}\.?", w[0].text)
            and w[0].text not in CURRENCIES
            and values.number(w[1].text) is not None
            for w in below
        ):
            cut = (max(w[0].x1 for w in below) + min(w[1].x0 for w in below)) / 2
            return [
                *columns[:n],
                Column("unit", column.x0, cut, column.heading),
                Column("unit_price", cut, column.x1, column.heading),
                *columns[n + 1:],
            ]

    return columns

def withLineNumber(columns, rows, before=()):
    """ "No. Description" can be one text above two columns: the numbers of the lines, 1, 2, 3, and what stands beside them. before: the columns on the last page."""
    goes_on = any(c.name == "item_no" and c.heading == "No." for c in before or ())  # there the numbers do not start with 1
    for n, column in enumerate(columns):
        if column.name not in ("item_no", "material", "description", "reference") or not (
            heading := re.match(
                r"\W*(?:n[or°º]|pos|item|line|ligne|#)\b[.°º]*\s+(\S.*)|\W*[#n][°º]?\s+(\S.*)",
                column.heading,
                re.I,
            )
        ):
            continue

        end = columns[n + 1].x0 if n + 1 < len(columns) else float("inf")
        below = [
            [c for c in row.cells if column.x0 < c.x1 and (c.x0 < min(column.x1, end) or c.x1 <= end)]
            for row in rows
        ]
        below = [
            cells
            for cells in below
            if len(cells) > 1 and re.fullmatch(r"\d{1,4}(?:\.\d{1,3})?", cells[0].text)
        ]
        if not below or any(c.name == "item_no" for c in columns if c is not column):
            continue

        numbers = [tuple(map(int, cells[0].text.split("."))) for cells in below]
        if not countsUp(numbers) and not (goes_on and all(a < b for a, b in zip(numbers, numbers[1:]))):
            continue

        right, left = max(cells[0].x1 for cells in below), min(cells[1].x0 for cells in below)
        if right >= left:
            continue

        rest = heading[1] or heading[2]
        name = (parts[0][0] if len(parts := splitHeading(rest)[0]) == 1 and parts[0][0] != "item_no" else None)  # "No. Item"
        return [
            *columns[:n],
            Column("item_no", min(column.x0, *(cells[0].x0 for cells in below)), right, "No."),
            Column(name, left, max(column.x1, left + 1), rest),
            *columns[n + 1:],
        ]

    return columns

def twoNames(heading):
    """Is this "Material Description", maybe behind "No.", which can stand above one column or above two?"""
    letters, words = plain(heading), heading.split()
    if any(
        HEADING.get(plain(words[n - 1])) in ("material", "reference")
        and [name for name, _, _ in splitHeading(" ".join(words[n:]))[0]] == ["description"]
        for n in range(1, len(words))
    ):
        return True  # "Référence" and "Description de l'article"

    return any(
        HEADING.get(letters[a:b]) in ("material", "reference") and HEADING.get(letters[b:]) == "description"
        for a in range(6)
        if not a or HEADING.get(letters[:a]) == "item_no"
        for b in range(a + 1, len(letters))
    )

def withMaterial(columns, rows, band):
    """ "Material   Description" can be one text above two columns, if a scan brought them together: the wide space is still there, and the names below start where "Description" does."""
    if len(band) != 1 or any(c.name == "material" for c in columns):
        return columns

    words = [w for c in band[0].cells for w in c.words]
    for n, column in enumerate(columns):
        if column.name != "description" or not twoNames(column.heading):
            continue

        at = next(
            (
                k
                for k in range(1, len(words))
                if HEADING.get(plain(words[k].text)) == "description"
                and words[k].x1 > column.x0
                and words[k].x0 < column.x1
                and any(
                    HEADING.get(plain(" ".join(w.text for w in words[i:k]))) == "material"
                    for i in range(max(0, k - 3), k)
                )
            ),
            None,
        )
        if at is None or words[at].x0 - words[at - 1].x1 <= 0.45 * words[at].height:
            continue

        start, height, codes = words[at].x0, words[at].height, []
        end = columns[n + 1].x0 if n + 1 < len(columns) else float("inf")
        for row in rows:
            mine = [
                w
                for c in row.cells
                for w in c.words
                if w.x0 > column.x0 - 0.5 * height and w.x0 < min(end, max(column.x1, start + 1))
            ]
            before = [w for w in mine if w.x0 < start - 0.6 * height]
            if len(row.cells) < 3 or not before:
                continue  # more text of an item

            if (
                len(before) != 1
                or not re.search(r"\d", before[0].text)
                or len(before[0].text) < 4
                or len(mine) < 2
                or abs(mine[1].x0 - start) > 0.8 * height
            ):
                break

            codes.append(before[0])
        else:
            if codes:
                right = min(max(w.x1 for w in codes), start - 0.1 * height)
                return [
                    *columns[:n],
                    Column("material", min(column.x0, *(w.x0 for w in codes)), right, "Material"),
                    Column("description", start, max(column.x1, start + 1), words[at].text),
                    *columns[n + 1:],
                ]

    return columns

def fit(row, columns, values):
    """Give every word of a row to a column, from left to right, and return the text of each column and its place.

    A group of words costs its distance to the column. Splitting words that stand together, and text in a column of numbers, costs more.
    """
    words = [(w, n) for n, cell in enumerate(row.cells) for w in cell.words]
    height = median(w.height for w, _ in words) or 1
    count = len(words)
    named = any(c.name == "description" for c in columns)

    def cost(a, b, column):
        x0, x1 = words[a][0].x0, max(w.x1 for w, _ in words[a:b])
        far = max(0.0, column.x0 - x1, x0 - column.x1) / height
        text = " ".join(w.text for w, _ in words[a:b])
        # Prefer the column that covers more of the words, when they reach over two of them
        middle = abs((x0 + x1) / 2 - min(max((x0 + x1) / 2, column.x0), column.x1)) / height * 0.05
        # A text that also stands below the heading of another column is likely to be two texts
        both = sum(min(x1, o.x1) - max(x0, o.x0) > 0.5 * (o.x1 - o.x0) for o in columns if o is not column)
        edge = (0.02 * min(abs(x0 - column.x0), abs(x1 - column.x1)) / height)  # if all else is equal, a text starts or ends where its column does
        price = (1.5 * both * (far == 0) + min(far, 2 + 0.15 * far) + middle + edge)  # headings and values of a wide column can stand far apart
        if column.name in NUMERIC and values.number(text) is None:
            unit = splitQuantity(text, values)[1] if column.name == "quantity" else None
            price += 4 if not unit else 0 if unit.isupper() and len(unit) <= 3 else 0.5

        if column.name in EXTRA and splitQuantity(text.replace("%", ""), values)[0] is None:
            price += 4

        if column.name in ("description", "unit") and values.number(text) is not None:
            price += 2

        if column.name == "item_no" and named and re.search(r"[^\W\d]{3}", text):
            price += 2  # the heading of the names can stand far to the right of them

        return price

    skipped = [0.0]  # an empty column of numbers is a sign of a wrong match
    for column in columns:
        skipped.append(skipped[-1] + (3.0 if column.name in NUMERIC else 0.0))

    # best[i][c]: the cheapest way to place the first i words, with the last of them in column c
    infinite = float("inf")
    best = [[(infinite, None)] * len(columns) for _ in range(count + 1)]
    for end in range(1, count + 1):
        for start in range(end - 1, -1, -1):
            if end - start > 1 and words[start][1] != words[start + 1][1]:
                break  # a group never reaches over two cells

            # Two words are more likely to be one text than a number and a word
            split = (
                0.0
                if not start or words[start - 1][1] != words[start][1]
                else 1.0
                if re.search(r"\d", words[start - 1][0].text + words[start][0].text)
                else 2.5
            )
            for c, column in enumerate(columns):
                price = cost(start, end, column) + split
                if start == 0:
                    options = [(skipped[c], None)]
                else:
                    options = [
                        (
                            best[start][p][0]
                            + (skipped[c] - skipped[p + 1] if p < c else 6 if column.name in NUMERIC else 0.3),
                            (start, p),
                        )
                        for p in range(c + 1)
                    ]

                before, link = min(options, key=lambda o: o[0])
                if before + price < best[end][c][0]:
                    best[end][c] = (before + price, (start, link[1] if link else None))

    texts, places, c, end = (
        [[] for _ in columns],
        [[] for _ in columns],
        min(range(len(columns)), key=lambda n: best[count][n][0] + skipped[-1] - skipped[n + 1]),
        count,
    )
    while end:
        start, previous = best[end][c][1]
        texts[c].insert(0, " ".join(w.text for w, _ in words[start:end]))
        places[c] += [words[start][0].x0, words[end - 1][0].x1]
        end, c = start, previous

    return [" ".join(t) for t in texts], [(min(p), max(p)) if p else None for p in places]

def settle(lines, values):
    """Read the items again, now that it is known where the values of each column usually stand, and not only its heading."""
    for columns in {id(line.columns): line.columns for line in lines if line.row}.values():
        mine = [line for line in lines if line.columns is columns and line.row]
        wide = []
        for c, column in enumerate(columns):
            places = [line.places[c] for line in mine if line.places[c]]
            if len(places) * 2 > len(mine):
                column = Column(
                    column.name,
                    min(column.x0, median(p[0] for p in places)),
                    max(column.x1, median(p[1] for p in places)),
                    column.heading,
                )

            wide.append(column)

        for line in mine:
            line.texts, _ = fit(line.row, wide, values)

def splitQuantity(text, values):
    """'1.200 KG' -> (1200.0, 'KG')"""
    if (number := values.number(text)) is not None:
        return number, None

    match = re.fullmatch(r"(-?\d[\d.,' ]*?)\s*[±|/]?\s*([A-Za-zé]{1,5}\.?)", text.strip())
    if match and (number := values.number(match[1])) is not None:
        return number, match[2] if match[2] not in ("x", "X") else None  # "5 x 12.00"

    return None, None

def isCount(numbers):
    """Are these the numbers of lines, 1, 2, 3 or 10, 20, 30? "156 797" and "632 737" begin with something else."""
    steps = {b - a for a, b in zip(numbers, numbers[1:])}
    return (
        numbers[0] in (1, 10)
        if not steps
        else len(steps) == 1 and 0 < min(steps) <= 100 and numbers[0] in (1, *steps)
    )

def countsUp(numbers):
    """The same for (1,), (2,), (3,) and also for (1, 1), (1, 2), (2, 1), which are printed as 1.1, 1.2, 2.1."""
    if all(len(n) == 1 for n in numbers):
        return isCount([n[0] for n in numbers])

    groups = {}
    for number in numbers:
        groups.setdefault(number[0], []).append(number[-1])

    return (
        all(len(n) == 2 for n in numbers)
        and numbers == sorted(numbers)
        and isCount([*groups])
        and all(map(isCount, groups.values()))
    )
