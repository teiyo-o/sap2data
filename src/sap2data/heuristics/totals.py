"""Reconcile printed totals with line items."""

from itertools import product

from .. import labels
from ..layout import Cell, Row
from ..schemas import TOLERANCE
from .constants import AMOUNTS
from .fields import Found, segments

def totalsByMath(blocks, items, values, known):
    """Totals with unknown labels: the printed amounts that are the sum of the items, and that sum with a tax."""
    lines = round(sum(i.line_total or 0 for i in items), 2)
    printed = {n for _, rows in blocks for row in rows for _, numbers in segments(row, values) for n in numbers}
    if (not lines or lines not in printed or known["net_total"] not in (None, lines) or known.get("other_charges")):
        return None

    pairs = {
        (tax, gross)
        for tax in printed
        for gross in printed
        if TOLERANCE < tax < 0.4 * lines and abs(lines + tax - gross) <= TOLERANCE
    }
    if not pairs and all(known[n] is None for n in AMOUNTS) and max(printed) <= lines:  # "The value of this order is 1,234.00"
        without = any(
            "without" in labels.ideas(c.text)[0]
            for _, rows in blocks
            for r in rows
            if values.number(r.cells[-1].text) == lines
            for c in r.cells[:-1]
        )
        return {"net_total" if without else "gross_total": lines}

    if len(pairs) != 1:
        return None

    tax, gross = pairs.pop()
    found = {"net_total": lines, "tax_amount": tax, "gross_total": gross}
    return (
        found
        if all(known[n] in (None, v) for n, v in found.items())
        and any(known[n] != v for n, v in found.items())
        else None
    )

def totalInSentence(blocks, found, items, values):
    """The gross total from a sentence, such as "Please transfer 1,234.00 EUR by Friday": an amount that is the sum of what was found."""
    lines = round(sum(i.line_total or 0 for i in items), 2)
    taxes = list(dict.fromkeys(f.value for f in found.get("tax_amount", [])))[:4]
    extras = [f.value for f in found.get("charge", []) + found.get("rounding", [])] + [
        -abs(f.value) for f in found.get("discount", [])
    ]
    bases = [n for n in (lines, *(f.value for f in found.get("net_total", []))) if n]
    sums = {
        base + tax + extra
        for base in bases
        for tax in {0, sum(taxes), *taxes}
        for extra in {0, sum(extras), *extras}
    }
    full = {base + sum(taxes) + sum(extras) for base in bases}
    if not taxes and not extras:
        sums -= {f.value for f in found.get("net_total", [])}  # it only repeats the net total

    result = []
    for page, rows in blocks:
        for row in rows:
            for cell in row.cells:
                if len(cell.text.split()) < 5:
                    continue

                for number in (
                    n
                    for _, numbers in segments(
                        Row([Cell(cell.text.rstrip("."), cell.x0, cell.x1, cell.words)], 0, 1), values
                    )
                    for n in numbers
                ):
                    if any(abs(number - s) <= TOLERANCE for s in sums):
                        result.append(
                            Found(number, 3 if any(abs(number - s) <= TOLERANCE for s in full) else 4, page)
                        )

    return sorted(result, key=lambda f: f.rank)

def pickTotals(found, items, kind):
    """The net, tax, other charges and gross that fit together best. Without such a fit: the most certain label, and of those the last one."""

    def valuesOf(*names, limit=6):
        sorts = sorted((f for n in names for f in found.get(n, [])), key=lambda f: f.rank)
        return list(dict.fromkeys(f.value for f in sorts))[:limit], sorts

    lines = round(sum(i.line_total or 0 for i in items), 2)
    discounts = sum(i.discount or 0 for i in items)
    default, options = {}, {}
    for name in AMOUNTS:
        options[name], sorts = valuesOf(
            name, *(("paid",) if name == "gross_total" and kind == "PAYMENT_ADVICE" else ())
        )
        best = [f for f in sorts if f.rank == sorts[0].rank]
        default[name] = best[-1].value if best else None
        if best and best[-1].value not in options[name]:
            options[name].append(best[-1].value)

    if len(options["tax_amount"]) > 1:  # two taxes, such as GST and PST
        options["tax_amount"].append(round(sum(options["tax_amount"]), 2))

    extras = [f.value for f in found.get("charge", []) if f.rank < 1.5] + [
        -abs(f.value) for f in found.get("discount", []) if f.rank < 1.5
    ]
    extras += [s * f.value for f in found.get("rounding", []) for s in ((1, -1) if f.value else (1,))]
    extras = list(dict.fromkeys(extras))[:4]
    charges = [None, *extras] + ([round(sum(extras), 2)] if len(extras) > 1 else [])

    def score(combo):
        net, tax, gross, extra = combo
        same = lambda a, b: abs(a - b) <= TOLERANCE + 1e-9
        points, plus = 0, extra or 0
        if gross is not None and lines:
            if same(lines + plus + (tax or 0), gross):
                points += 4
            elif net is not None and tax and same(lines + plus, gross) and same(net + tax, gross):
                points += 4
            elif kind == "PAYMENT_ADVICE" and same(lines - discounts, gross):
                points += 4

        if None not in (net, tax, gross) and (same(net + tax, gross) or extra and same(net + tax + plus, gross)):
            points += 3

        if net is not None and lines and (same(net, lines) or extra and same(net, lines + plus)):
            points += 2

        exact = gross is not None and any(
            base and abs(base + plus + (tax or 0) - gross) < 0.005 for base in (lines, net)
        )
        return (
            points
            + 0.2 * bool(exact)
            + 0.15 * (net is not None and same(net, lines))
            - 0.05 * (extra is not None)
            + sum(0.1 for n, v in zip(AMOUNTS, combo) if v is not None and v == default[n])
            + 0.01 * sum(v is not None for v in combo)
        )

    combos = list(product(*([*options[n], None] for n in AMOUNTS), charges))
    best = max(combos, key=score)
    result = dict(zip((*AMOUNTS, "other_charges"), best))
    if score(best) < 2:
        result = default | {"other_charges": extras[0] if len(extras) == 1 and found.get("charge") else None}

    return result
