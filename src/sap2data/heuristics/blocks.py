"""Repair broken cells and recover items from text blocks."""

import re
from statistics import median

from .. import labels
from ..labels import fold
from ..layout import Cell, Word
from ..schemas import LineItem
from .columns import splitQuantity
from .constants import CURRENCIES
from .fields import isTotal, segments

def apart(word):
    """ "Number:4711" is a label and its value, "10:30" and "http://" are not."""
    match = re.match(r"(.*[^\W\d][.)°º#]{0,2}:)(?=[^\s/:])(.+)", word.text)
    if not match:
        return [word]

    middle = word.x0 + (word.x1 - word.x0) * len(match[1]) / len(word.text)
    return [
        Word(match[1], word.x0, middle, word.top, word.bottom),
        Word(match[2], middle, word.x1, word.top, word.bottom),
    ]

def repair(cell):
    """What OCR often does to a text: spaces between two values are lost, and the dots before a value stay."""
    text = re.sub(r"(?<!\S)[.·:]{1,}(?=[^\W_])", "", cell.text)  # "..26/05/2026"
    text = re.sub(r"(\d{1,2}[-./]\d{1,2}[-./]20\d\d)(?=\d{1,2}:\d\d)", r"\1 ", text)  # "21/06/202621:26"
    text = re.sub(r"(?<!\S)(\d\d)([/.])(\d\d)(20\d\d)(?!\S)", r"\1\2\3\2\4", text)  # "23/122026"
    text = re.sub(
        r"(?<!\S)(\d{1,3}(?:([.,'])\d{3})*(?!\2)[.,]\d\d)(?=\d{1,3}(?:\2\d{3})+(?!\2)[.,]\d\d(?!\S)|\d\d[./]\d\d[./]20\d\d(?!\S))",
        r"\1 ",
        text,
    )  # two amounts, or an amount and a date
    text = re.sub(
        r"(?<!\S)(\d{1,3}(?:([.,])\d{3})+)\2(\d\d)(?!\S)",
        lambda m: m[1] + {",": ".", ".": ","}[m[2]] + m[3],
        text,
    )  # "251.455.50"
    text = re.sub(r"(?<!\S)(\d[\d.,']*[.,]\d\d)[/|1]?(?=\d\d[./]\d\d[./]20\d\d(?!\S))", r"\1 ", text)  # an amount, a drawn line and a date
    text = re.sub(r"(\d[.,]\d\d\)?-?) [EC](?!\S)", r"\1 €", text)
    text = re.sub(r"(?<!\S)O ?(M|KG|PCE?|EA|HR?|UN|L)(?!\S)", r"0 \1", text)  # "0 M", of which nothing is open
    if text == cell.text or not text.strip():
        return [cell]

    size, top, bottom = (cell.x1 - cell.x0) / len(text), cell.words[0].top, cell.words[0].bottom
    words = [
        Word(m[0], cell.x0 + m.start() * size, cell.x0 + m.end() * size, top, bottom)
        for m in re.finditer(r"\S+", text)
    ]
    amounts = [bool(re.fullmatch(r"\d[\d.,']*[.,]\d\d|\d\d[./]\d\d[./]20\d\d", w.text)) for w in words]
    if len(words) == 2 and all(amounts):  # they belong to two columns
        return [Cell(w.text, w.x0, w.x1, [w]) for w in words]

    return [Cell(text, cell.x0, cell.x1, words)]

def rebuild(pages):
    """Rows in a form that the rest can read: "5 x 12.00" becomes two cells, and letters that are spaced out become words again."""
    for page in pages:
        for row in page.rows:
            if page.scanned:
                for cell in row.cells:
                    if (
                        re.search(r"\d [A-Z]{3} \S$", cell.text)
                        and len(cell.words) > 2
                        and cell.words[-2].text in CURRENCIES
                    ):  # the edge of the paper, read as a letter
                        cell.words = cell.words[:-1]
                        cell.text = " ".join(w.text for w in cell.words)

                    for word, following in zip(cell.words, cell.words[1:]):  # "n°" that was read as "na"
                        if re.fullmatch(r"[nN][aeoO0*\"'?]", word.text) and re.match(
                            r"(?:d'|de$|client|fournisseur|facture|commande|tva|tps|article|piece|compte|contrat|serie)",
                            fold(following.text),
                        ):
                            word.text = "n°" if word.text[0] == "n" else "N°"
                            cell.text = " ".join(w.text for w in cell.words)

                row.cells[:] = [part for cell in row.cells for part in repair(cell)]

            for cell in row.cells:
                if ":" in cell.text and len(words := [part for w in cell.words for part in apart(w)]) > len(
                    cell.words
                ):
                    cell.words, cell.text = words, " ".join(w.text for w in words)

            for cell in (row.cells):  # OCR reads a drawn line as a letter. In a digital PDF it can stick to the text: "7|"
                if "|" in cell.text and re.search(r"(?:^|\s)\||\|(?:\s|$)", cell.text):
                    for word in cell.words:
                        word.text = word.text.strip("|") or word.text

                    cell.text = " ".join(w.text for w in cell.words)

                if len(cell.words) > 1 and any(re.fullmatch(r"[|¦丨一—_]+", w.text) for w in cell.words):
                    cell.words = [w for w in cell.words if not re.fullmatch(r"[|¦丨一—_]+", w.text)] or cell.words
                    cell.text = " ".join(w.text for w in cell.words)

            row.cells[:] = [c for c in row.cells if not re.fullmatch(r"[|¦丨一]+|:", c.text)] or row.cells  # a ":" can stand far behind its label
            single = [all(len(w.text) == 1 for w in c.words) for c in row.cells]
            start = next((n for n, s in enumerate(single) if s), 0)
            end = next((n for n in range(start, len(single)) if not single[n]), len(single))
            words = [w for c in row.cells[start:end] for w in c.words]
            if len(words) >= 5 and sum(w.text.isalpha() for w in words) >= 5:
                gaps = [b.x0 - a.x1 for a, b in zip(words, words[1:])]
                text = words[0].text
                for word, gap in zip(words[1:], gaps):
                    text += (" " if gap > 1.8 * median(gaps) + 0.5 else "") + word.text

                row.cells[start:end] = [Cell(text, words[0].x0, words[-1].x1, words)]

            cells = []
            for cell in row.cells:
                at = next(
                    (n for n, w in enumerate(cell.words) if n and w.text in ("x", "X", "×", "*", "@", "à")),
                    None,
                )
                if (
                    at
                    and at + 1 < len(cell.words)
                    and re.fullmatch(
                        r"-?\d[\d.,']*(?: \d{3})*(?: [A-Za-z]{1,4}\.?)?",
                        " ".join(w.text for w in cell.words[:at]),
                    )
                    and re.search(r"\d", cell.words[at + 1].text)
                ):
                    for part in (cell.words[:at], cell.words[at + 1:]):
                        cells.append(Cell(" ".join(w.text for w in part), part[0].x0, part[-1].x1, part))
                else:
                    cells.append(cell)

            row.cells[:] = cells

def itemsFromBlocks(blocks, values):
    """Items that take several lines with labels, such as "Quantity: 5 PC" and "Price 12.00 EUR per 1 PC 60.00". Only if all of them add up."""
    found, item = [], None

    def finish():
        if item and item.get("line_total") is not None:
            found.append(LineItem(**{k: v for k, v in item.items() if k != "row"}))

    for _, rows in blocks:
        for row in rows:
            first = row.cells[0].text
            if (
                re.fullmatch(r"\d{1,5}(\.\d{1,3})?\.?", first)
                and len(row.cells) > 1
                and values.number(row.cells[1].text) is None
            ):
                finish()
                item = {"item_no": first.rstrip(".")}
                cells = row.cells[1:]
            else:
                cells = row.cells

            if item is None:
                continue

            if segments(row, values) and isTotal(row, values) and item.get("line_total") is not None:
                finish()
                item = None
                continue

            parts = [
                p
                for c in cells
                for p in ([c.text] if ":" not in c.text.rstrip(":") else [q for q in c.text.split(":", 1)])
            ]
            names = [
                labels.columnLabel(re.sub(r"[:\s]+$", "", p)) if not re.search(r"\d", p) else None
                for p in parts
            ]
            plain_text = []
            for n, (part, name) in enumerate(zip(parts, names)):
                after = parts[n + 1].strip() if n + 1 < len(parts) else ""
                if name in ("material", "description") and after and names[n + 1] is None:
                    item.setdefault(name, after)
                elif name == "quantity" and (number := splitQuantity(after, values))[0] is not None:
                    item.setdefault("quantity", number[0])
                    beside = parts[n + 2].strip() if n + 2 < len(parts) else ""
                    if unit := number[1] or (
                        beside
                        if re.fullmatch(r"[^\W\d]{1,5}\.?", beside) and beside not in CURRENCIES
                        else None
                    ):
                        item.setdefault("unit", unit)
                elif name == "unit_price":
                    rest = parts[n + 1:]
                    per = next((k for k, p in enumerate(rest) if labels.columnLabel(p) == "price_per"), None)
                    numbers = [
                        values.number(p)
                        for k, p in enumerate(rest)
                        if k != (per + 1 if per is not None else None)
                    ]
                    numbers = [v for v in numbers if v is not None]
                    if numbers:
                        item.setdefault("unit_price", numbers[0])
                        if (
                            per is not None
                            and per + 1 < len(rest)
                            and (base := splitQuantity(rest[per + 1], values)[0]) is not None
                        ):
                            item.setdefault("price_per", base)

                        if len(numbers) > 1:
                            item["line_total"] = numbers[-1]

                    break
                elif name == "discount" and re.search(r"\d", after):
                    number = values.number(after.split("%")[0].strip())
                    item.setdefault(
                        "discount_percent" if "%" in after else "discount",
                        None if number is None else abs(number),
                    )
                elif name == "line_total" and (number := values.number(after)) is not None:
                    item["line_total"] = number
                elif (
                    name is None
                    and (n == 0 or names[n - 1] is None)
                    and not part.rstrip().endswith(":")
                    and re.search(r"[A-Za-z]{3}", part)
                ):
                    plain_text.append(part)
                elif (
                    name is None
                    and n
                    and names[n - 1] in ("material",)
                    and item.get("material") == part.strip()
                ):
                    pass

            if (
                "line_total" not in item
                and "description" not in item
                and plain_text
                and not first.rstrip().endswith(":")
            ):
                item["description"] = plain_text[-1].strip()
            elif "line_total" not in item and "description" not in item and plain_text:
                item["description"] = plain_text[-1].strip()

    finish()
    if found and all(i.addsUp() for i in found):
        if all(i.price_per == 1 for i in found):
            for i in found:
                i.price_per = None

        return found

    return []
