"""Read consecutive rows into line items across page boundaries."""

import re
from itertools import permutations
from statistics import median

from .. import labels
from ..labels import fold
from ..schemas import TOLERANCE, LineItem
from .columns import (
    Column,
    Line,
    byWords,
    countsUp,
    findHead,
    fit,
    hintRows,
    isCount,
    isNote,
    settle,
    splitHeading,
    splitQuantity,
    withLineNumber,
    withMaterial,
    withUnit,
)
from .constants import CARRY, NUMERIC
from .fields import Found, isTotal, meaning, segments
from .roles import (
    WHICH,
    discountInPercent,
    findRoles,
    fixQuantity,
    mathRows,
    rowFits,
    unknownColumns,
    wholeAndBroken,
    withDiscounts,
)
from .values import TO_READER

class Table:
    """Collects the items of all pages."""

    def __init__(self, values, two=False):
        """two: a table can have only two columns, the names and their amounts."""
        self.values, self.columns, self.upper, self.lines, self.open, self.two = (
            values,
            None,
            None,
            [],
            False,
            two,
        )
        self.unknown = set()  # what stands in columns that nobody understood
        self.starts = {}  # {page: rows of its items}
        self.recap = {}  # {name of an amount: Found}, from a table that sums up the taxes
        self.steps = []  # how far below an item its further lines stand
        self.titles = []  # texts below an item that could be the title of the items after them
        self.below = []  # where the texts below the names start
        self.over = []  # the same, but above the item that they were added to
        self.above = set()  # what is printed above the headings: a later page can begin with it, too

    def _isSummary(self, rows, index, columns):
        """ "Amount paid | Payment document | Date" with one row of values, above the real table."""
        if {c.name for c in columns} & {"quantity", "unit_price", "description"} or index + 2 >= len(rows):
            return False

        if len(rows[index + 1].cells) == len(rows[index].cells) and re.search(r"\d", rows[index + 1].text):
            return False  # it has a second row

        for later in range(index + 1, min(index + 14, len(rows))):
            score, found, _ = findHead(rows, later, self.values)
            if score and {"line_total", "reference"} & {c.name for c in found}:
                return True

        return False

    def read(self, page):
        """Take the items from one page. Returns the rows that do not belong to the table."""
        rows, outside, index, waiting, self.summed, self.doubted, self.scanned = (
            page.rows,
            [],
            0,
            [],
            False,
            {word for word, _ in page.doubts},
            page.scanned,
        )
        last = None  # the last row that belongs to an item: only what follows closely can belong to it, too
        while index < len(rows):
            row = rows[index]
            if size := self._sumOfTaxes(rows, index, page.number):
                self._attach(waiting, None, last, row)
                self.open, waiting, last = False, [], None
                index += size
                outside.append(rows[index - 1])
                continue

            if levels := twoLevels(rows, index, self.values):
                self._attach(waiting, None, last, row)
                (self.upper, self.columns), self.open, waiting, last = levels, True, [], None
                index += 2
                continue

            score, columns, size = findHead(rows, index, self.values, self.two)
            # A later row can be the better start, when a line above the heading looks like a part of it
            if score and not any(findHead(rows, index + n, self.values)[0] > score for n in range(1, size)):
                if not self.lines and self._isSummary(rows, index + size, columns):
                    outside += rows[index:index + size + 1]
                    index += size + 1
                    continue

                self.above |= (
                    {fold(c.text) for r in rows[:index] for c in r.cells if len(c.text) > 3}
                    if not self.starts.get(page.number)
                    else set()
                )
                if (
                    last or not self.lines or self.upper
                ):  # at the top of a page, above the headings that are printed again, stand the name and the number of the bill
                    self._attach(waiting, None, last, row)

                columns = withLineNumber(
                    withUnit(columns, rows[index + size:index + size + 4], self.values),
                    rows[index + size:index + size + 6],
                    self.columns,
                )
                self.columns, self.upper, self.open, waiting, last = (
                    withMaterial(columns, rows[index + size:index + size + 6], rows[index:index + size]),
                    None,
                    True,
                    [],
                    None,
                )
                index += size
                continue

            index += 1
            if not self.open and not (self.lines and self._goesOn(row)):
                outside.append(row)
                continue

            self.open = True
            if CARRY.match(re.sub(r"\W+", " ", fold(row.cells[0].text)).strip()):
                continue

            texts, places = fit(row, self.columns, self.values)
            if self._soFar(row):
                self._attach(waiting, None, last, row)
                self.open = not (self.two and len(self.columns) == 2)  # with only names and amounts, nothing would tell a tax from an item
                waiting, last, self.summed = ([], None, True)  # what follows does not belong to the item above it
                outside.append(row)
                continue

            if (
                isTotal(row, self.values)
                and not self._goesOn(row)
                and not self._chargeAsItem(row, texts, places)
                or self._sumsUp(row)
                or self._isRate(row)
            ):
                self._attach(waiting, None, last, row)
                self.open, waiting, last = False, [], None
                outside.append(row)
                continue

            # Below the sum of the items, and without a column that is known to be the total, only the math tells an item from the footer
            footer = self.summed and "line_total" not in {c.name for c in self.columns} and not self._goesOn(row)
            if self._isItem(texts) and not footer:
                line = Line(texts, row, self.columns, places)
                if self.upper:
                    waiting = self._joinLevels(line, waiting, last)

                self._attach(waiting, (row, line), last)
                self.lines.append(line)
                self.starts.setdefault(page.number, []).append(row)
                last, waiting, self.summed = row, [], False
            else:
                if page.scanned and not re.search(r"[^\W\d]{2}|\d{2}", row.text):
                    self.unknown.add(
                        f'"{row.text[:10]}" between the items is what is left of a text that was hard to read'
                    )

                if not self.summed:
                    waiting.append((row, texts))

                outside.append(row)

        self._attach(waiting, None, last)
        return outside

    def _sumOfTaxes(self, rows, index, page):
        """How many rows a table takes that sums up the taxes below the items. Only if one of its rows prints the sum of the items, a tax, and both together."""
        start = index
        while (
            index < min(start + 2, len(rows) - 1)
            and len(rows[index].cells) < 3
            and not re.search(r"\d", rows[index].text)
            and re.search(r"\b(?:summary|recap\w*|tax\w*|vat|tva)\b", fold(rows[index].text))
        ):
            index += 1  # the title of this table

        text = " ".join(c.text for c in rows[index].cells)
        found = labels.ideas(text)[0]
        if (
            not self.lines
            or len(rows[index].cells) < 3
            or found.count("tax") < 2
            and not ({"tax", "gross"} <= set(found) and set(found) & {"base", "net", "without"})
            or set(found) & {"quantity", "price", "text"}
            or re.search(r"\d[.,]\d\d", text)
        ):
            return 0

        settle(self.lines, self.values)
        sums = {
            round(sum(self.values.number(line.texts[c]) or 0 for line in self.lines if c < len(line.texts)), 2)
            for c, column in enumerate(self.lines[-1].columns or self.columns)
            if column.name in (None, "line_total")
        } - {0}
        index += hintRows(rows, index)
        first = True
        for size, row in enumerate(rows[index + 1:index + 20], index - start + 2):
            numbers = [n for cell in row.cells if (n := self.values.number(cell.text)) is not None]
            if len(numbers) < 2:
                if len(row.cells) == 1 and re.fullmatch(r"\d{1,2}(?:[.,]\d{1,3})?\s?%", row.text):
                    first = False
                    continue  # a rate that no item has

                return 0

            if (
                re.match(r"\W*total", fold(row.cells[0].text))
                or labels.ideas(row.cells[0].text) == (["total"], 0)
            ) and len(numbers) == 2:  # only the tax, and the sum with it
                for net in (
                    s
                    for s in sums
                    if abs(s + min(numbers) - max(numbers)) <= 0.005 and 0 < min(numbers) < 0.4 * s
                ):
                    self.recap = {
                        "net_total": Found(net, -1, page),
                        "tax_amount": Found(min(numbers), -1, page),
                        "gross_total": Found(max(numbers), -1, page),
                    }
                    return size

            if first:
                first = False
                continue  # a table of one row is the totals themselves

            for net in (s for s in sums if any(abs(n - s) <= 0.005 for n in numbers)):
                taxes = {
                    t
                    for t in numbers
                    for both in numbers
                    if 0 < t < 0.4 * net and abs(net + t - both) <= 0.005
                }
                if len(taxes) == 1:
                    self.recap = {"net_total": Found(net, -1, page), "tax_amount": Found(taxes.pop(), -1, page)}
                    return size

        return 0

    def _goesOn(self, row):
        """Is this row an item for sure, because its amounts fit together? A subtotal does not end a table then."""
        if sum(bool(numbers and meaning(label)) for label, numbers in segments(row, self.values)) > 1:
            return False  # several totals in one row

        texts = fit(row, self.columns, self.values)[0]
        if not self._isItem(texts):
            return False

        if rowFits(row, self.values) is not None:
            return True

        places = [next((n for n, c in enumerate(self.columns) if c.name == name), None) for name in NUMERIC]  # the total can stand before the price
        if None not in places and mathRows([Line(texts)], self.columns, places, self.values) == 1:
            return True

        same = [line for line in self.lines if line.columns is self.columns]  # "Ordered" is not the quantity if "Delivered" fits in all lines before
        roles = findRoles(self.columns, same, self.values) if len(same) > 1 else {}
        places = [roles.get(name) for name in NUMERIC]
        return (
            None not in places
            and mathRows(same + [Line(texts)], self.columns, places, self.values) == len(same) + 1
        )

    def _joinLevels(self, line, waiting, last):
        """The first line of an item stands above its amounts. Returns the other waiting rows."""
        best = None
        for n, (row, _) in enumerate(waiting):
            texts, _ = fit(row, self.upper, self.values)
            if not best or sum(map(bool, texts)) > sum(map(bool, best[1])):
                best = n, texts

        if best:
            line.columns, line.row, line.texts = self.upper + self.columns, None, best[1] + line.texts
            waiting = [
                (row, fit(row, self.upper, self.values)[0] + [""] * len(self.columns))
                for n, (row, _) in enumerate(waiting)
                if n != best[0]
            ]

        return waiting

    def _soFar(self, row):
        """Is this row only a word and the sum of the items so far, such as "Transport 1,234.00" at the end of a page?"""
        c = next((n for n, column in enumerate(self.columns) if column.name == "line_total"), len(self.columns) - 1)
        known = self.columns[c].name in (None, "line_total")
        c += len(self.upper or ())  # the names of these items stand a line above their amounts
        if (
            not known
            or len(row.cells) != 2
            or len(self.lines) < 2
            or any(line.columns is not None and len(line.columns) <= c for line in self.lines)
            or isTotal(row, self.values)
        ):
            return False

        amount = self.values.number(row.cells[1].text)
        return (
            amount is not None
            and abs(
                sum(self.values.number(line.texts[c]) or 0 for line in self.lines if c < len(line.texts))
                - amount
            )
            <= TOLERANCE
        )

    def _chargeAsItem(self, row, texts, places):
        """ "Insurance 198.00" in a table with only names and amounts, exactly below the other names: an item, although it could be the name of a charge."""
        if (
            self.summed
            or [c.name for c in self.columns] != ["description", "line_total"]
            or len(row.cells) != 2
            or not all(texts)
        ):
            return False

        label = labels.amountLabel(row.cells[0].text)
        above = [
            line.row.cells[0].x0 for line in self.lines if line.columns is self.columns and line.row
        ] or [self.columns[0].x0]
        return (
            bool(label)
            and label[0] == "charge"
            and abs(row.cells[0].x0 - above[-1]) < 0.3 * row.height
            and self.values.number(row.cells[1].text) is not None
        )

    def _isRate(self, row):
        """Is this "19.00 | 1,000.00 | 190.00", a rate, a base and a tax, in a small table below the items?"""
        if not self.lines or self.columns is self.lines[-1].columns or len(row.cells) != 3:
            return False

        places = [next((n for n, c in enumerate(self.columns) if c.name == name), None) for name in NUMERIC]
        if (
            self.upper
            and None not in places
            and mathRows([Line(fit(row, self.columns, self.values)[0])], self.columns, places, self.values)
            == 1
        ):
            return False  # "3 | 10.00 | 30.00" is an item, although 3 is 10 % of 30, too

        numbers = sorted(self.values.number(c.text.replace("%", "")) or 0 for c in row.cells)
        return any(
            0 < rate < 35 and base > 0 and abs(base * rate / 100 - tax) <= TOLERANCE
            for rate, base, tax in permutations(numbers)
        )

    def _sumsUp(self, row):
        """Does this row print the sum of all items so far, beside another amount? Then it is the totals, whatever its labels say."""
        if not self.lines or self.columns is not self.lines[-1].columns:
            return False

        c = next((n for n, column in enumerate(self.columns) if column.name == "line_total"), len(self.columns) - 1)
        amounts = [n for cell in row.cells if (n := self.values.number(cell.text)) is not None]
        if (self.columns[c].name not in (None, "line_total") or len(amounts) < 2 or len(amounts) < len(row.cells)):
            return False

        total = sum(self.values.number(line.texts[c]) or 0 for line in self.lines)
        return any(abs(total - n) <= TOLERANCE for n in amounts)

    def _isItem(self, texts):
        numbers = {
            c.name
            for c, t in zip(self.columns, texts)
            if t
            and c.name in NUMERIC
            and (self.values.number(t) is not None or c.name == "quantity" and splitQuantity(t, self.values)[1])
        }
        have = {c.name for c in self.columns}
        if "line_total" in have:
            total = next(t for c, t in zip(self.columns, texts) if c.name == "line_total")
            if "line_total" not in numbers or len([t for t in texts if t]) < min(3, len(texts)):
                return False

            if re.search(r"[.,](?:\d\d|-)", total):
                return True

            # A total without cents: be sure that this is not the footer of the page
            places = [next((n for n, c in enumerate(self.columns) if c.name == name), None) for name in NUMERIC]
            return len(numbers) >= max(2, len(have & set(NUMERIC))) and (
                None in places
                or mathRows([Line(texts)], self.columns, places, self.values) == 1
                or any(
                    line.columns is self.columns and re.fullmatch(r"\D*[\d\s]+\D*", line.texts[places[2]])
                    for line in self.lines
                )
            )

        return len(numbers) >= max(1, min(2, len(have & set(NUMERIC))))

    def _textOnly(self, row):
        """Can this row be more text of an item? Not if one of its cells reaches over several other columns, or if a column of numbers gets text."""
        for cell in row.cells:
            if sum(c.x0 < cell.x1 and cell.x0 < c.x1 for c in self.columns) > 2:
                return False

        return True

    def _attach(self, waiting, following, last, end=None):
        """Rows without amounts are more text of the item before or after them. The widest space tells where one item ends. end: the row that ends the table."""
        if not self.upper:
            stop = next((n for n, (row, _) in enumerate(waiting) if not self._textOnly(row)), None)
            if stop is not None and not following:
                row, above = waiting[stop][0], waiting[stop - 1][0] if stop else last
                if (
                    last
                    and len(row.cells) == 1
                    and (row.top + row.bottom - above.top - above.bottom) / 2 < 1.5 * row.height
                    and not TO_READER.search(fold(row.text))
                    and not isNote(row.text)
                ):
                    if any(abs(x - row.cells[0].x0) < 0.4 * row.height for x in self.below):
                        stop += 1  # it starts exactly below the texts that belong to the items before, however wide it is
                    elif self.scanned:
                        self.unknown.add(f'"{row.text[:40]}" could belong to the item above it')

                waiting = waiting[:stop]

        waiting = self._withoutTitles(waiting, following)
        if self.lines and not last and not self.upper:
            waiting = self._withoutPageHeader(waiting)

        if not waiting:
            return

        chain = ([last] if last else []) + [row for row, _ in waiting] + ([following[0]] if following else [])
        spaces = [(b.top + b.bottom) / 2 - (a.top + a.bottom) / 2 for a, b in zip(chain, chain[1:])]
        if last and following:
            cut = max(range(len(spaces)), key=lambda n: (round(spaces[n] / max(spaces), 1), n))
            if (
                self.lines
                and not self.upper
                and min(spaces) > 0.8 * max(spaces)
                and all(
                    any(
                        t
                        and c < min(len(self.lines[-1].texts), len(following[1].texts))
                        and self.lines[-1].texts[c]
                        and following[1].texts[c]
                        for c, t in enumerate(texts)
                    )
                    for _, texts in waiting
                )
            ):
                cut = len(waiting)  # as far from both of them, and both have a name already: the rest of the item above
                if not isNote(waiting[0][0].text) and self._hadRoom(waiting[0][0]):
                    self.titles.append(waiting[0][0].text[:40])
        elif last:
            cut = next(
                (n for n, s in enumerate(spaces) if s > 1.7 * waiting[0][0].height), len(waiting)
            ) or self._furtherDown(waiting, spaces, last, end)
        else:  # the top of a page: text that starts closer than a line above the amounts belongs to them
            far = (
                following and self.steps and spaces[-1] > 1.05 * median(self.steps)
            )  # further than such lines stand from their items. On a scan, a text looks higher than its line is
            cut = 0 if following and spaces[-1] < waiting[-1][0].height and not far else len(waiting)

        if last and following:
            self.steps += spaces[:cut]

        for n, (row, texts) in enumerate(waiting):
            if (
                last
                and following
                and 0 < n < cut
                and len(row.cells) == 1
                and row.text[0].isupper()
                and len(row.text.split()) < 7
                and not isNote(row.text)
                and (self.scanned or spaces[n] > 1.2 * spaces[n - 1] and spaces[n + 1] > 1.2 * spaces[n - 1])
            ):
                self.unknown.add(
                    f'"{row.text[:40]}" could be a title, or belong to the item above it'
                )  # further down than the line of details above it

            if (
                not last
                and following
                and len(row.cells) > 1
                and any(w.text in self.doubted for c in row.cells for w in c.words)
            ):
                self.unknown.add(
                    f'"{row.text[:40]}" stands between the headings and the first item, and was hard to read'
                )

            if (
                self.scanned
                and (last or following)
                and len(row.cells) > 1
                and any(re.fullmatch(r"[1Il|]", c.text) for c in row.cells[1:])
                and re.search(r"[^\W\d]{3}", row.text)
            ):
                self.unknown.add(f'"{row.text[:40]}" was hard to read')  # pieces of drawn lines look like letters

            if (
                self.scanned
                and (last or following)
                and not re.search(r"\d", row.text)
                and any(b.x0 - a.x1 < row.height for a, b in zip(row.cells, row.cells[1:]))
            ):
                self.unknown.add(
                    f'"{row.text[:40]}" reaches over several columns, and could be a title'
                )  # "Main wo" and "rk", cut where a column starts

            if (
                last
                and following
                and n >= cut
                and len(row.cells) == 1
                and row.text[0].isupper()
                and len(row.text.split()) < 7
                and not re.search(r"\d", row.text)
                and self._hasName(following[1])
            ):
                self.over.append(row.text[:40])

            texts = self._belowItsColumn(
                row, texts, self.lines[-1] if n < cut and self.lines else following[1] if following else None
            )
            if n < cut and self.lines:
                self.lines[-1].extra.append((1, texts))
                self.below.append(row.cells[0].x0)
            elif n >= cut and following:
                following[1].extra.append((0, texts))

    def _withoutTitles(self, waiting, following):
        """ "Electrical work" on a line of its own that starts further left than all the items: the title of a part of the table, and no text of an item."""
        lefts = [
            row.cells[0].x0
            for row in [
                *(line.row for line in self.lines if line.columns is self.columns),
                following[0] if following else None,
            ]
            if row
        ]
        if self.upper or len(lefts) < 2:
            return waiting

        c = next((n for n, column in enumerate(self.columns) if column.name == "description"), 0)
        names = [
            line.places[c][0]
            for line in self.lines
            if c and line.columns is self.columns and line.places and c < len(line.places) and line.places[c]
        ]
        rest = []
        for row, texts in waiting:
            x, title = (
                row.cells[0].x0,
                len(row.cells) == 1 and row.text[0].isupper() and len(row.text.split()) < 7,
            )
            if title and x < min(lefts) - 0.4 * row.height:
                continue

            if (
                title
                and names
                and x < min(names) - row.height
                and re.match(r"[^\W\d]{3}", row.text)
                and not isNote(row.text)
            ):  # below the numbers or codes that stand before the names
                if all(column.name in ("item_no", "quantity", "unit") for column in self.columns[:c]):
                    continue

                self.unknown.add(f'"{row.text[:40]}" could be a title, or belong to the item above it')

            rest.append((row, texts))

        return rest

    def _withoutPageHeader(self, waiting):
        """The first texts of a later page: its header, or the rest of the last item of the page before."""
        header = [
            n
            for n, (row, _) in enumerate(waiting)
            if labels.titleLabel(row.text)
            or any(fold(c.text) in self.above or re.search(r"\bpage\W{0,3}\d", fold(c.text)) for c in row.cells)
        ]
        rest = waiting[header[-1] + 1:] if header else waiting
        names = [(c.x0, row.height) for line in self.lines if (row := line.row) for c in row.cells]
        if rest and not all(any(abs(row.cells[0].x0 - x) < 0.4 * height for x, height in names) for row, _ in rest):
            self.unknown.add(f'"{rest[0][0].text[:40]}" could belong to the item on the page before')

        return rest

    def _hasName(self, line):
        c = next((n for n, column in enumerate(self.columns) if column.name == "description"), None)
        return c is not None and c < len(line.texts) and bool(re.search(r"[^\W\d]{3}", line.texts[c]))

    def _hadRoom(self, row):
        """Would the first word of this row have fitted into the line above it? Then the text did not go on here because the column was full."""
        above = self.lines[-1].row
        if above is None or len(row.cells) != 1 or not row.cells[0].words or not row.text[0].isupper():
            return False

        cell = next((c for c in above.cells if c.x0 < row.cells[0].x1 and row.cells[0].x0 < c.x1), None)
        widest = max(
            (
                c.x1
                for line in self.lines
                if line.row
                for c in line.row.cells
                if cell and abs(c.x0 - cell.x0) < row.height
            ),
            default=0,
        )
        beside = min(
            (c.x0 for line in self.lines if line.row for c in line.row.cells if cell and c.x0 > widest),
            default=0,
        )
        widest = max(widest, beside - row.height)
        word = row.cells[0].words[0]
        return cell is not None and cell.x1 + word.x1 - word.x0 + 0.5 * row.height < widest

    def _belowItsColumn(self, row, texts, line):
        """A long line of text reaches over the columns beside it. It belongs to the column where it starts."""
        if (
            self.upper
            or line is None
            or not line.places
            or len(row.cells) != 1
            or not re.search(r"[^\W\d]{3}", row.text)
            or len(texts) != len(self.columns)
            or len(line.places) != len(texts)
        ):
            return texts

        names = [c.name for c in self.columns]
        if "description" in names and texts[names.index("description")] == row.text:
            return texts

        goods = ("description",) if "description" in names else ("material", "item_no", None)
        c = next(
            (
                c
                for c, place in enumerate(line.places)
                if place and names[c] in goods and abs(place[0] - row.cells[0].x0) < 0.4 * row.height
            ),
            None,
        )
        return texts if c is None else [row.text if n == c else "" for n in range(len(texts))]

    def _furtherDown(self, waiting, spaces, last, end):
        """How many lines belong to the last item, when they stand further below it than usual: as far as below the items before it."""
        row = waiting[0][0]
        if (
            len(row.cells) != 1
            or spaces[0] > 2.6 * row.height
            or re.search(r"[.!:]$", row.text)
            or TO_READER.search(fold(row.text))
            or not any(
                abs(c.x0 - row.cells[0].x0) < 0.3 * row.height
                and len(c.text) > 3
                and not (self.values.number(c.text) is not None and re.search(r"[.,]\d", c.text))
                for c in last.cells
            )
        ):
            return 0

        if self.steps:
            return next((n for n, s in enumerate(spaces) if s > max(self.steps) + 0.2 * row.height), len(waiting))

        if len(self.lines) > 1:
            return 0  # the other items have no such line

        after = waiting[1][0] if len(waiting) > 1 else end
        if after is None or after.top - row.top >= 1.7 * (row.top - last.top):
            return 1

        self.unknown.add(f'"{row.text[:40]}" could belong to the item above it')
        return 0

    def items(self):
        """The items of all tables. Lines below headings of another order have columns of their own."""
        groups = {}
        if not all(line.extra for line in self.lines):  # if every item has such a line, it is no title
            self.unknown |= {f'"{text}" could be a title, or belong to the item above it' for text in self.titles}

        if self.over and sum(any(place == 0 for place, _ in line.extra) for line in self.lines) <= 0.5 * len(
            self.lines
        ):
            self.unknown |= {f'"{text}" could be a title, or belong to the item below it' for text in self.over}

        for line in self.lines:
            columns = line.columns or self.columns
            groups.setdefault(tuple(c.name for c in columns), (columns, []))[1].append(line)

        found = {
            id(line): item
            for columns, lines in groups.values()
            for line, item in zip(lines, self._items(columns, lines))
        }
        return [found[id(line)] for line in self.lines]

    def _items(self, columns, lines):
        settle(lines, self.values)
        columns = withDiscounts(columns, lines, self.values)
        roles = findRoles(columns, lines, self.values)
        percent = discountInPercent(columns, lines, roles, self.values)
        self.unknown |= unknownColumns(columns, lines, roles, self.values)
        if (
            {"quantity", "unit_price"} <= roles.keys()
            and columns[roles["quantity"]].name in (None, "price_per")
            and columns[roles["unit_price"]].name in (None, "price_per")
        ):
            if not wholeAndBroken(
                [(line.texts[roles["quantity"]], line.texts[roles["unit_price"]]) for line in lines],
                self.values,
            ):
                self.unknown.add(WHICH)  # 778 x 19 is the same as 19 x 778

        result = []
        named = (roles.get("material", roles.get("item_no")) if "description" not in roles else None)  # the name can stand below the code
        for line in lines:
            item = {}
            if named is not None and (
                below := [
                    t[named]
                    for side, t in line.extra
                    if side
                    and named < len(t)
                    and re.search(r"[^\W\d]{3}", t[named])
                    and not isNote(t[named])
                ]
            ):
                item["description"] = " ".join(below)

            for name, c in roles.items():
                if name == "date":
                    if day := self.values.date(line.texts[c]):
                        item["reference_date"] = day[0]

                    continue

                parts = [line.texts[c]]
                if name == "description":
                    above, below = (
                        [
                            t[c]
                            for side, t in line.extra
                            if side == want and c < len(t) and t[c] and not isNote(t[c])
                        ]
                        for want in (0, 1)
                    )
                    parts = [*above, *parts, *below]

                text = " ".join(p for p in parts if p).strip()
                if not text:
                    continue

                if name in ("quantity", "price_per"):
                    number, unit = splitQuantity(text, self.values)
                    item[name] = number
                    if unit:
                        item.setdefault("unit", unit)
                elif name == "discount":
                    number = self.values.number(text.replace("%", ""))
                    item["discount_percent" if percent or "%" in text else "discount"] = (
                        None if number is None else abs(number)
                    )
                elif name in NUMERIC:
                    item[name] = self.values.number(text)
                elif name == "unit" and (self.values.currency(text) or text == "f" and self.values.pounds):  # a sign, which OCR takes for an "f"
                    continue
                elif name == "unit":
                    item[name] = (splitQuantity(text, self.values)[1] or text)  # "7 PC": the number belongs to the column before it
                else:
                    item[name] = text

            if line.cut is not None:
                item["discount"] = line.cut

            fixQuantity(item, line, roles, self.values)
            result.append(LineItem(**item))

        sides = [{side for side, _ in line.extra} for line in lines]
        if sum(1 in s for s in sides) > 0.5 * len(lines):  # the text stands below the items
            for n, (before, line) in enumerate(zip(sides, lines[1:]), 1):
                if 1 not in before and any(
                    side == 0
                    and any(t and c < len(line.texts) and line.texts[c] for c, t in enumerate(texts))
                    for side, texts in line.extra
                ):  # it has a name already
                    self.unknown.add(f"the text between item {n} and item {n + 1} could belong to either of them")

        if "item_no" not in roles and len(result) > 1:  # "1 Hydraulic hose", "2 Paint": the number of the line is stuck to the text
            name = next(
                (
                    n
                    for n in ("material", "description")
                    if all(re.match(r"\d{1,5}(?:\.\d{1,3})? \S", getattr(i, n) or "") for i in result)
                ),
                None,
            )
            if name:
                starts = [getattr(i, name).split(" ", 1) for i in result]
                counted = [tuple(map(int, s[0].split("."))) for s in starts]
                if all(a < b for a, b in zip(counted, counted[1:])) and (
                    isCount([c[-1] for c in counted]) or countsUp(counted)
                ):
                    for item, (number, rest) in zip(result, starts):
                        item.item_no = number
                        setattr(item, name, rest)

        both = [re.fullmatch(r"(\d{1,5}(?:\.\d{1,3})?) (\S*\d\S*)", i.material or "") for i in result]
        if (
            "item_no" not in roles
            and both
            and all(m and len(m[2]) >= 5 for m in both)
            and (
                isCount([int(m[1].split(".")[-1]) for m in both])
                or countsUp([tuple(map(int, m[1].split("."))) for m in both])
            )
        ):  # a scan can bring two columns together
            for item, match in zip(result, both):
                item.item_no, item.material = match.groups()

        return result

def twoLevels(rows, index, values):
    """Headings in two lines where every item takes two lines, too: (columns above, columns below), or None."""
    if index + 3 >= len(rows):
        return None

    levels = []
    for row in rows[index:index + 2]:
        columns = []
        for cell in row.cells:
            parts, length = splitHeading(cell.text)
            if not parts:
                columns = byWords([row])
                break

            columns += [
                Column(
                    name,
                    cell.x0 + (cell.x1 - cell.x0) * a / length,
                    cell.x0 + (cell.x1 - cell.x0) * b / length,
                    cell.text,
                )
                for name, a, b in parts
            ]

        if any(c.name is None for c in columns):
            return None

        levels.append(columns)

    upper, lower = ({c.name for c in level} - {"other"} for level in levels)
    if (
        upper & (set(NUMERIC) | lower)
        or not upper & {"material", "description"}
        or "line_total" not in lower
        or len(lower & set(NUMERIC)) < 2
    ):
        return None

    table = Table(values)
    table.columns = levels[1]
    first, second = (table._isItem(fit(row, levels[1], values)[0]) for row in rows[index + 2:index + 4])
    return levels if second and not first else None
