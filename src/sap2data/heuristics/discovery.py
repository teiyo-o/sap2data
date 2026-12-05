"""Recover tables from repeated row patterns or ruled grids."""

import re
from dataclasses import replace

from ..labels import fold
from .columns import Column, Line, byWords, fit, isNote, splitHeading
from .constants import CARRY, CURRENCIES, NUMERIC
from .fields import isTotal
from .roles import WHICH, findRoles, mathRows, rowFits, wholeAndBroken
from .tables import Table

def discover(pages, values, known=()):
    """A table without known headings: rows in which one number times another is a third one, in the same places."""
    hits = []
    for page in pages:
        for row in page.rows:
            if rowFits(row, values) and not isTotal(row, values):
                hits.append((page, row))

    if not hits:
        return None

    # The columns are where the cells of these rows overlap
    spans = []
    for _, row in hits:
        for cell in row.cells:
            over = [s for s in spans if cell.x0 < s[1] and s[0] < cell.x1]
            spans = [s for s in spans if s not in over] + [
                [min([cell.x0, *(s[0] for s in over)]), max([cell.x1, *(s[1] for s in over)])]
            ]

    table = Table(values)
    if not known:  # some of the headings above the first row can be known words
        rows = hits[0][0].rows
        first = next(n for n, row in enumerate(rows) if row is hits[0][1])
        band = [
            row
            for row in rows[max(0, first - 4):first]
            if not re.search(r"\d", row.text) and len(row.cells) > 2
        ]
        known = byWords(band[-1:])
        if not {c.name for c in known} & {"description", "material", *NUMERIC}:  # the boxes with the number and the date
            known = ()

    names = [[c for c in known if c.name and c.x0 < b and a < c.x1] for a, b in sorted(spans)]
    table.columns = [
        Column(n[0].name if len(n) == 1 else None, a, b, n[0].heading if len(n) == 1 else "")
        for n, (a, b) in zip(names, sorted(spans))
    ]
    table.lines = [Line(fit(row, table.columns, values)[0]) for _, row in hits]
    roles = findRoles(table.columns, table.lines, values)

    def right():
        return mathRows(
            table.lines, table.columns, tuple(roles.get(n, 0) for n in NUMERIC), values
        ) >= 0.8 * len(hits)

    if not right():  # "Pieces sold" is no document: only the math counts for columns whose names lead nowhere
        for c in table.columns[1:]:
            c.name = c.name if c.name in ("description", "unit", "discount", *NUMERIC) else None

        roles = findRoles(table.columns, table.lines, values)

    if not right():  # "L'unité vaut" is a price and no unit: forget all names above numbers
        for c, column in enumerate(table.columns):
            if any(
                values.number(cell.text) is not None and cell.x0 < column.x1 and column.x0 < cell.x1
                for _, row in hits
                for cell in row.cells
            ):
                column.name = None

        table.lines = [Line(fit(row, table.columns, values)[0]) for _, row in hits]
        roles = findRoles(table.columns, table.lines, values)

    if not right():
        return withoutColumns(pages, hits, values)

    swapped = not {"quantity", "unit_price"} & {c.name for c in table.columns} and not wholeAndBroken(
        [(line.texts[roles["quantity"]], line.texts[roles["unit_price"]]) for line in table.lines], values
    )
    # With named columns, read the pages again from the first row on, for texts of more than one line
    for name, c in roles.items():
        table.columns[c].name = name

    for c, column in enumerate(table.columns):
        if column.name in roles and roles[column.name] != c:
            column.name = "other"

    nameByContent(table)
    full = Table(values)
    full.columns, full.open = table.columns, True
    if swapped:
        full.unknown.add(WHICH)
        table.unknown.add(WHICH)

    for page in {id(p): p for p, _ in hits}.values():
        start = next(n for n, row in enumerate(page.rows) if any(row is r for _, r in hits))
        height = page.rows[start].height
        names = [c for c in table.columns if c.name == "description"] if page is not hits[0][0] else []
        while (
            start
            and len(page.rows[start - 1].cells) == 1
            and (
                page.rows[start].top - page.rows[start - 1].top < 0.9 * height
                or page.rows[start].top - page.rows[start - 1].top < 2 * height
                and any(
                    c.x0 < page.rows[start - 1].cells[0].x1 and page.rows[start - 1].cells[0].x0 < c.x1
                    for c in names
                )
            )
        ):
            start -= 1  # the first line of a description can stand above its amounts. On a later page, the text of the last item can go on

        full.open = True
        full.read(replace(page, rows=page.rows[start:]))

    return full if len(full.lines) >= len(hits) else table

def nameByContent(table):
    """Without headings, the values tell which column is the item number, the code of the material, or the unit."""
    used = {c.name for c in table.columns}
    texts = {
        n: [line.texts[n].strip() for line in table.lines]
        for n, c in enumerate(table.columns)
        if c.name is None
    }
    numbers = {
        n: [tuple(map(int, t.rstrip(".").split("."))) for t in found]
        for n, found in texts.items()
        if all(re.fullmatch(r"\d{1,5}(\.\d{1,3})?\.?", t) for t in found)
    }
    tests = (
        (
            "item_no",
            lambda n, found: (
                len(found) > 1 and n in numbers and all(a < b for a, b in zip(numbers[n], numbers[n][1:]))
            ),
        ),
        (
            "unit",
            lambda n, found: (
                all(re.fullmatch(r"[^\W\d]{1,4}\.?", t) for t in found)
                and not set(found) & CURRENCIES
                and len(set(found)) <= max(6, len(found) / 2)
            ),
        ),
        (
            "material",
            lambda n, found: all(
                re.fullmatch(r"(?=.*\d)[\w./-]{4,40}|(?=.*\d)[\w-]{2,6}(?: [\w-]{2,6}){1,3}", t)
                and table.values.date(t) is None
                for t in found
            ),
        ),
    )
    for name, fits in tests:
        if name not in used and (
            hits := [n for n, found in texts.items() if table.columns[n].name is None and fits(n, found)]
        ):
            table.columns[hits[0]].name = name

def withoutColumns(pages, hits, values):
    """Rows such as "Paint  12 x 5.00  60.00", where the numbers do not stand below each other: the math tells what each of them is."""
    names = ("item_no", "material", "description", *NUMERIC)
    table = Table(values)
    table.columns = [Column(n, k, k + 1) for k, n in enumerate(names)]
    for page in pages:
        last = None
        for row in page.rows:
            if any(row is r for _, r in hits):
                numbers = rowFits(row, values)
                left = [c.text for c in row.cells if c.x1 <= min(n.x0 for n in numbers)]
                position = (
                    left.pop(0) if len(left) > 1 and re.fullmatch(r"\d{1,5}(\.\d{1,3})?\.?", left[0]) else ""
                )
                code = left.pop(0) if len(left) > 1 and values.id(left[0]) else ""
                if any(
                    c.x0 > min(n.x0 for n in numbers)
                    and re.search(r"[^\W\d]{3}", c.text)
                    and not any(c is n for n in numbers)
                    for c in row.cells
                ):
                    table.unknown.add(
                        f'nobody knows what "{row.cells[-1].text if len(row.cells) == 1 else row.text}" is'[:90]
                    )

                table.lines.append(Line([position, code, " ".join(left), *(n.text for n in numbers)]))
                last = row
            elif (
                last
                and len(row.cells) == 1
                and row.top - last.bottom < 0.9 * row.height
                and abs(row.cells[0].x0 - last.cells[0].x0) < 4 * row.height
                and not isTotal(row, values)
            ):
                table.lines[-1].extra.append((1, ["", "", row.text, "", "", ""]))  # a longer description
                last = row
            else:
                last = None

    if not wholeAndBroken([(line.texts[3], line.texts[4]) for line in table.lines], values):
        table.unknown.add(WHICH)

    return table

def itemsFromGrid(grids, values):
    """Items of tables with drawn borders. Text that wraps inside a cell is no problem here."""
    columns, lines, items = None, [], []

    def finish():
        table = Table(values)
        table.columns = columns
        table.lines = [
            line
            for line in lines
            if table._isItem(line.texts) and not CARRY.search(fold(" ".join(line.texts)))
        ]
        items.extend(table.items())

    for grid in grids:
        for number, row in enumerate(grid):
            cells = [re.sub(r"\s+", " ", c or "").strip() for c in row]
            heads = [splitHeading(c)[0] for c in cells]
            if len({h[0][0] for h in heads if len(h) == 1} - {"other"}) >= 3:
                if columns:
                    finish()  # another table, maybe with other columns

                columns, lines = (
                    [
                        Column(h[0][0] if len(h) == 1 else None, n, n + 1, c)
                        for n, (h, c) in enumerate(zip(heads, cells))
                    ],
                    [],
                )
            elif columns and len(cells) == len(columns):
                raw = [[t for t in (c or "").split("\n") if not isNote(t)] for c in row]
                lines.append(Line([" ".join(t).strip() for t in raw]))

    if columns:
        finish()

    return items
