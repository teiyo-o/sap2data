"""Infer quantities, prices and discounts from line arithmetic."""

import re
from itertools import combinations, permutations, product

from .. import labels
from ..labels import fold
from ..schemas import LineItem, slack
from .columns import Column, splitQuantity
from .constants import CURRENCIES, NUMERIC

def rowFits(row, values):
    """The three cells with quantity, price and total if quantity x price is the total in this row, also with "per 100" or a discount in percent."""
    numbers = [(c, splitQuantity(c.text.replace("%", ""), values)[0]) for c in row.cells]
    numbers = [(c, n) for c, n in numbers if n]
    if not 3 <= len(numbers) <= 9:
        return None

    for (a, q), (b, p), (c, t) in permutations(numbers, 3):
        if (
            a.x0 < c.x0
            and a.x0 < b.x0
            and re.search(r"[.,](?:\d\d|-)", c.text)
            and t not in (q, p)
            or q == 1
            and p == t
            and a.x0 < b.x0 < c.x0
        ):
            others = [n for d, n in numbers if d not in (a, b, c)]
            factors = [
                1.0,
                *(1 / n for n in others if n in (10, 100, 1000)),
                *(1 - n / 100 for n in others if 0 < n < 100),
            ]
            factors += [x * y for x in factors[1:] for y in factors[1:]]
            if any(abs(q * p * f - t) <= slack(q * f, p) for f in factors):
                return a, b, c

    cents = lambda cell: re.search(r"[.,]\d\d(?!\d)", cell.text)
    for (a, q), (b, p), (c, t) in permutations(numbers, 3):  # the total can be the first column. Then only the price and the total have cents
        if (
            c.x0 < min(a.x0, b.x0)
            and cents(b)
            and cents(c)
            and not cents(a)
            and q != 1
            and abs(q * p - t) <= slack(q, p)
        ):
            return a, b, c

    return None

def isFree(row, values):
    """Is this "Paint | 297 x 0.00 | 0.00", an item that costs nothing?"""
    numbers = [values.number(t) for c in row.cells[1:] for t in re.findall(r"\d(?:[\d.,]*\d)?", c.text)]
    return (
        len(row.cells) > 2
        and bool(re.search(r"[^\W\d]{2}", row.cells[0].text + row.cells[1].text))
        and re.fullmatch(r"\D{0,4}0[.,]00\D{0,4}", row.cells[-1].text) is not None
        and numbers.count(0) > 1
        and any(numbers)
        and not any(labels.amountLabel(c.text) for c in row.cells[:-1])
    )

def factor(line, columns, values):
    """What a price is multiplied with because of "per 100" or a discount in percent."""
    result = 1.0
    for column, text in zip(columns, line.texts):
        if column.name == "price_per" and (per := splitQuantity(text, values)[0]):
            result /= per
        elif (
            column.name == "discount"
            and (cut := values.number(text.replace("%", ""))) is not None
            and abs(cut) < 100
        ):
            result *= 1 - abs(cut) / 100

    return result

def discountInPercent(columns, lines, roles, values):
    """Is the column of discounts a percentage, or an amount?"""
    c = roles.get("discount")
    if c is None or "%" in columns[c].heading or any("%" in line.texts[c] for line in lines):
        return c is not None

    trio = tuple(roles.get(n) for n in NUMERIC)
    return None not in trio and mathRows(lines, columns, trio, values) > 0.5 * len(lines)

def fixQuantity(item, line, roles, values):
    """'1,000' can be one or a thousand. The price and the total of the line tell which."""
    if LineItem(**item).addsUp() is not False:
        return

    other = values.number(re.sub(r"[A-Za-z\s]+$", "", line.texts[roles["quantity"]]), other=True)
    if other is not None and LineItem(**item | {"quantity": other}).addsUp():
        item["quantity"] = other

def mathRows(lines, columns, trio, values):
    """In how many lines is quantity * price the total?"""
    good = 0
    for line in lines:
        q, p, t = (
            splitQuantity(line.texts[c], values)[0] if c is not None and line.texts[c] else None
            for c in trio
        )
        good += (
            None not in (q, p, t)
            and (t != 0 or p == 0)
            and any(abs(q * p * f - t) <= slack(q * f, p) for f in {factor(line, columns, values), 1.0})
        )

    return good

def withDiscounts(columns, lines, values):
    """Several discounts, or a total before and one after them. Only the math tells, in every line: quantity x price - all discounts = the total of the line."""
    names = [c.name for c in columns]
    if "price_per" in names or not {"quantity", "unit_price"} <= set(names):
        return columns

    numbers = {
        c: found
        for c in range(len(columns))
        if None
        not in (
            found := [
                splitQuantity(line.texts[c], values)[0]
                if names[c] == "quantity"
                else values.number(line.texts[c])
                for line in lines
            ]
        )
    }
    cuts = [c for c in numbers if names[c] in ("discount", None) and any(numbers[c]) or names[c] == "discount"][:5]
    for q, p, t in product(
        *(
            [c for c in reversed(numbers) if names[c] in some]
            for some in (("quantity",), ("unit_price",), ("line_total", None))
        )
    ):
        before = [a * b for a, b in zip(numbers[q], numbers[p])]
        room = [slack(a, b) for a, b in zip(numbers[q], numbers[p])]
        gross = [
            c
            for c in numbers
            if c not in (q, p, t)
            and names[c] in ("line_total", None)
            and all(abs(a - b) <= r for a, b, r in zip(numbers[c], before, room))
        ]
        for some in (s for size in range(len(cuts), 0, -1) for s in combinations(cuts, size)):
            if t in some or set(some) & set(gross) or len(some) < 2 and not gross:
                continue

            off = [round(sum(abs(numbers[c][n]) for c in some), 2) for n in range(len(lines))]
            if any(off) and all(abs(b - o - a) <= r for b, o, a, r in zip(before, off, numbers[t], room)):
                named = {q: "quantity", p: "unit_price", t: "line_total"}
                some += tuple(
                    c
                    for c in numbers
                    if c not in named and names[c] in ("discount", None) and not any(numbers[c])
                )  # nothing but zeros
                for line, amount in zip(lines, off):
                    line.cut, line.texts = (
                        amount,
                        ["" if c in (*some, *gross) else text for c, text in enumerate(line.texts)],
                    )

                return [
                    Column(
                        named.get(n, "other" if n in (*some, *gross) or c.name in NUMERIC else c.name),
                        c.x0,
                        c.x1,
                        c.heading,
                    )
                    for n, c in enumerate(columns)
                ]

    return columns

def findRoles(columns, lines, values):
    """Which column is which field: {name: index}. If a heading is unknown or used twice, the math decides."""
    roles = {}
    for index, column in enumerate(columns):
        if column.name and column.name != "other":
            roles.setdefault(column.name, []).append(index)

    first = {
        name: found[-1]
        if name == "line_total"
        else next((c for c in found if any(line.texts[c] for line in lines)), found[0])
        for name, found in roles.items()
    }
    if "unit_price" not in first and "price_per" in first:
        first["unit_price"] = first.pop("price_per")

    trio = tuple(first.get(name) for name in NUMERIC)
    fits = 0 if None in trio else mathRows(lines, columns, trio, values)
    if None in trio or fits < len(lines):
        numeric = [
            c
            for c in range(len(columns))
            if columns[c].name not in ("item_no", "date", "material", "reference")
            and sum(splitQuantity(line.texts[c], values)[0] is not None for line in lines if line.texts[c])
            > 0.5 * len(lines)
        ]

        def whole(c):  # a quantity is more often a whole number than a price
            return sum((splitQuantity(line.texts[c], values)[0] or 0.5) % 1 == 0 for line in lines)

        def error(t):  # of an ordered and a delivered quantity, the one that fits better
            rows = [
                (
                    splitQuantity(line.texts[t[0]], values)[0],
                    splitQuantity(line.texts[t[1]], values)[0],
                    splitQuantity(line.texts[t[2]], values)[0],
                    factor(line, columns, values),
                )
                for line in lines
                if all(line.texts[c] for c in t)
            ]
            return round(
                sum(
                    1
                    if None in row
                    else min(1, *(abs(row[0] * row[1] * f / (row[2] or 1) - 1) for f in (row[3], 1.0)))
                    for row in rows
                ),
                5,
            )

        options = [
            (
                mathRows(lines, columns, t, values),
                sum(columns[c].name == n for c, n in zip(t, NUMERIC)),
                -error(t),
                whole(t[0]),
                t[2],
                -t[0],
                t,
            )
            for t in permutations(numeric, 3)
            if (columns[t[0]].name, columns[t[1]].name) != ("unit_price", "quantity")
        ]
        if options and max(options)[0] > max(0.5 * len(lines), fits):
            trio = max(options)[-1]
            first = {name: next((c for c in found if c not in trio), None) for name, found in roles.items()}
            first = {name: c for name, c in first.items() if c is not None} | dict(zip(NUMERIC, trio))

    amounts = [
        c
        for c in range(len(columns))
        if columns[c].name in (None, "quantity")
        and lines
        and all(splitQuantity(line.texts[c], values)[0] is not None for line in lines)
    ]
    if len(amounts) > 1 and trio[0] in amounts and None not in trio:  # ordered and delivered: the one that fits the amounts best

        def error(c):
            rows = [
                (
                    splitQuantity(line.texts[c], values)[0],
                    values.number(line.texts[trio[1]]),
                    values.number(line.texts[trio[2]]),
                    factor(line, columns, values),
                )
                for line in lines
            ]
            return sum(
                1
                if None in row
                else min(1, *(abs(row[0] * row[1] * f / (row[2] or 1) - 1) for f in (row[3], 1.0)))
                for row in rows
            )

        best = min(amounts, key=error)
        if error(best) < error(trio[0]):
            first["quantity"] = best
            trio = (best, *trio[1:])

    if (
        "discount" in first and None not in trio and columns[first["discount"]].name == "discount"
    ):  # of a list price and a net price, the discount belongs to the list price

        def strict(c):
            rows = [
                (
                    splitQuantity(line.texts[trio[0]], values)[0],
                    values.number(line.texts[c]),
                    values.number(line.texts[trio[2]]),
                    factor(line, columns, values),
                )
                for line in lines
            ]
            return sum(
                None not in row and abs(row[0] * row[1] * row[3] - row[2]) <= slack(row[0], row[1])
                for row in rows
            )

        prices = [
            c
            for c in range(len(columns))
            if c not in first.values() and columns[c].name in (None, "unit_price")
        ]
        better = max(prices, key=strict, default=None)
        if better is not None and strict(better) > strict(trio[1]):
            first["unit_price"] = better

    same = [
        c
        for c in range(len(columns))
        if columns[c].name in (None, "quantity")
        and lines
        and all(splitQuantity(line.texts[c], values)[0] is not None for line in lines)
    ]
    if len(same) > 1 and None not in trio and "unit_price" in first:
        prices = [
            c
            for c in range(len(columns))
            if columns[c].name in (None, "unit_price")
            and c not in same
            and all(values.number(line.texts[c]) is not None for line in lines)
        ] or [first["unit_price"]]

        def far(line, c, p):
            count, price, total = (
                splitQuantity(line.texts[c], values)[0],
                values.number(line.texts[p]),
                values.number(line.texts[trio[2]]) or 0,
            )
            if None in (count, price):  # nothing is printed there in this line
                return abs(total)

            return min(abs(count * price * f - total) for f in {factor(line, columns, values), 1.0})

        def off(c):
            return round(min(sum(far(line, c, p) for line in lines) for p in prices), 4)

        best = min(same, key=lambda c: (off(c), c != first["quantity"]))
        if off(best) < off(first["quantity"]):
            first["quantity"] = best

    if "quantity" not in first:  # "Unidades" is a quantity or a unit
        for c in roles.get("unit", []):
            if len(roles["unit"]) > 1 and all(
                values.number(line.texts[c]) is not None for line in lines if line.texts[c]
            ):
                first["quantity"] = c
                first["unit"] = next(o for o in roles["unit"] if o != c)
                break

    def texty(c):  # more like words than like a code
        return sum(
            len(re.findall(r"[A-Za-zÀ-ÿ]{3,}", line.texts[c]))
            - 2 * bool(re.fullmatch(r"\S*\d\S*", line.texts[c]))
            for line in lines
        )

    if "description" not in first:  # the column with the most words
        free = [
            c
            for c in range(len(columns))
            if (c not in first.values() or c in (first.get("material"), first.get("item_no")))
            and columns[c].name in (None, "description", "material", "item_no")
        ]
        best = max(free, key=texty, default=None)
        if best is not None and texty(best) > 0:
            for name in ("material", "item_no"):  # "Item" is the name of the goods here
                if best == first.get(name):
                    del first[name]

            if others := [c for c in roles.get("material", []) if c != best]:
                first["material"] = others[0]

            first["description"] = best

    if "item_no" in first and "material" not in first:  # "Item" above codes, and not above the numbers of the lines
        codes = [t for line in lines if (t := line.texts[first["item_no"]])]
        if codes and all(
            re.search(r"[^\W\d]", t)
            and len(t) > 3
            or re.fullmatch(r"\d{4,}", t)
            and not re.match(r"0*\d{1,4}$", t)
            or re.fullmatch(r"[1-9]\d\d+(?:[./-]\d{2,})+", t)
            for t in codes
        ):
            first["material"] = first.pop("item_no")

    return first

def unknownColumns(columns, lines, roles, values):
    """The columns without a known heading whose values could be a field that was not found."""
    found = set()
    for c, column in enumerate(columns):
        texts = [t for line in lines if (t := line.texts[c].strip())]
        if (
            column.name in NUMERIC
            and c not in roles.values()
            and sum(
                bool(re.search(r"[^\W\d]", t) and re.search(r"\d", t)) and values.number(t) is None
                for t in texts
            )
            > 0.5 * len(lines)
        ):
            found.add(f'"{column.heading}" holds more than one value')  # "M 471.39": two columns that were read as one
            continue

        if (
            column.name
            and (column.name != "other" or column.heading)
            or c in roles.values()
            or not texts
            or set(texts) <= CURRENCIES
        ):
            continue

        numbers = all(values.number(t) is not None for t in texts)
        if not numbers and all(re.search(r"\d\D+\d", t) and values.date(t) for t in texts):
            continue  # the day of the work, or from when to when something was rented

        if (
            len(texts) == len(lines) and numbers and re.search(r"[a-z]", fold(column.heading))
        ):  # a price, a discount or a quantity that is not in the result
            found.add(f'"{column.heading}" is a column of numbers with an unknown heading')
            continue

        could_be = [
            name
            for name, fits in (
                ("quantity", numbers),
                ("unit_price", numbers),
                ("unit", all(re.fullmatch(r"[^\W\d]{1,4}\.?", t) for t in texts)),
                ("material", all(re.fullmatch(r"(?=.*\d)[\w./-]{4,}", t) for t in texts)),
                ("description", not numbers),
            )
            if name not in roles and fits
        ]
        if could_be:
            found.add(f'"{column.heading or texts[0]}" could be the {could_be[0]}')

    def exact(c, price):
        rows = [
            (
                splitQuantity(line.texts[c], values)[0],
                values.number(line.texts[price]),
                values.number(line.texts[roles["line_total"]]),
                factor(line, columns, values),
            )
            for line in lines
        ]
        return all(
            None not in row
            and any(abs(row[0] * row[1] * f - row[2]) <= slack(row[0] * f, row[1]) for f in (row[3], 1.0))
            for row in rows
        )

    if {"quantity", "unit_price", "line_total"} <= set(roles):  # ordered 1,000 and delivered 1,001: do both fit?
        for c, column in enumerate(columns):
            if (
                c not in roles.values()
                and column.name in (None, "quantity", "other")
                and [line.texts[c] for line in lines] != [line.texts[roles["quantity"]] for line in lines]
                and exact(c, roles["unit_price"])
            ):
                found.add(f'"{column.heading or lines[0].texts[c]}" could be the quantity, too')

    return found

WHICH = "the quantity and the price could be the other way round"

def wholeAndBroken(pairs, values):
    """Are the first numbers whole, and the second ones not? Then the first ones are the quantities, also without a heading."""
    cents = all(re.search(r"\d[.,]\d\d(?!\d)", b) for _, b in pairs)
    pairs = [(splitQuantity(a, values)[0], splitQuantity(b, values)[0]) for a, b in pairs]
    return all(None not in p and p[0] % 1 == 0 for p in pairs) and any(
        p[1] % 1 and (cents or p[1] % 0.25) for p in pairs
    )  # 629 x 6.5 can be 6.5 hours
