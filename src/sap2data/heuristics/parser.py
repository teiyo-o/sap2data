"""Combine header, table and total readings into a checked document."""

import re
from itertools import permutations

from .. import labels
from ..labels import fold
from ..schemas import TAX_INSIDE, TOLERANCE, UNREADABLE, UNSURE, Metadata, SapDocument
from .blocks import itemsFromBlocks
from .columns import Column, Line, fit, twoNames
from .constants import CARRY, FOREIGN, OTHER_KIND
from .currency import SIGN_ONLY, findCurrency
from .discovery import discover, itemsFromGrid
from .documents import above, foreign, leftOut, listPrices, onlyADash, readTwice, withoutNumber
from .fields import (
    _likeVendor,
    findAmounts,
    findBoth,
    findInSentences,
    findLabelled,
    findNumber,
    findPlaceAndDate,
    findType,
    identifier,
    isTotal,
    segments,
)
from .roles import isFree, rowFits
from .tables import Table
from .totals import pickTotals, totalInSentence, totalsByMath
from .values import readValues

def parse(pages, source):
    """Turn the pages of one document into a checked SapDocument."""
    return _DocumentParser(pages).parse(source)

class _DocumentParser:
    def __init__(self, pages):
        self.pages = pages
        self.texts = [cell.text for page in pages for row in page.rows for cell in row.cells]
        self.values = readValues(pages)
        self.notes = [note for page in pages for note in page.notes]
        self.scanned = any(page.scanned for page in pages)

    def parse(self, source):
        kind, titled = findType(self.pages)

        table, blocks, items, unknown = self._readItems(kind)
        names = {c.name for c in table.columns or []}
        kind = self._inferKind(kind, names, blocks, items)
        self._checkItems(kind, items, unknown)

        if foreign(self.texts):
            self.notes.append(FOREIGN)

        if kind == "OTHER":
            self.notes.append(OTHER_KIND)

        kind = kind if kind and kind != "OTHER" else "UNKNOWN"
        if kind != "PAYMENT_ADVICE":
            for item in items:
                item.reference = item.reference_date = None

        if kind == "STOCK_LIST":
            items = [i for i in items if i.quantity is not None]

        header, currency_note = self._readHeader(kind, titled, items, blocks, table)
        if kind != "STOCK_LIST":
            self._readTotals(header, table, blocks, items)

        self._checkHeader(header, blocks, items)
        if self.scanned:
            self._checkScan(header, items, table, blocks, currency_note)

        return SapDocument(
            **header,
            items=items,
            metadata=Metadata(
                source_file=source,
                pages=len(self.pages),
                first_page=self.pages[0].number,
                extraction_tier="OCR_HEURISTIC" if self.scanned else "VECTOR_HEURISTIC",
                confidence_notes=self.notes,
            ),
        )

    def _readItems(self, kind):
        table = Table(self.values)
        blocks = [(p.number, table.read(p)) for p in self.pages]
        items = table.items()
        if not items:  # "Description" and "Total" are the only columns of some bills
            small = Table(self.values, two=True)
            rest = [(p.number, small.read(p)) for p in self.pages]
            for n, column in enumerate(small.columns or []):
                if (
                    column.name == "material"
                    and len(small.columns) == 2
                    and all(
                        re.search(r"[^\W\d]{3}", line.texts[n]) and not re.search(r"\d", line.texts[n])
                        for line in small.lines
                    )
                ):
                    column.name = "description"  # "Product" above names, and not above codes

            if small.lines and {c.name for c in small.columns} == {"description", "line_total"}:
                table, blocks, items = small, rest, small.items()

        names = {c.name for c in table.columns or []}
        unknown = table.unknown

        def quality(found):
            return sum(bool(i.addsUp()) for i in found), sum(i.line_total is not None for i in found)

        def filled(found):
            return sum(
                getattr(i, name) is not None
                for i in found
                for name in ("item_no", "material", "description", "quantity", "unit", "unit_price", "line_total")
            )

        grid = itemsFromGrid([g for p in self.pages for g in p.grids], self.values)
        if grid and quality(grid) > quality(items):
            items, unknown = grid, set()

        if (
            quality(items)[0] <= 0.5 * len(items)
            and ("reference" not in names or kind in ("INVOICE", "PURCHASE_ORDER"))
            and kind != "STOCK_LIST"
        ):
            everything = [(p.number, p.rows) for p in self.pages]
            if (other := itemsFromBlocks(everything, self.values)) and quality(other) > quality(items):
                items, blocks, unknown = other, everything, set()
            elif (other := discover(self.pages, self.values, table.columns)) and quality(
                other.items()
            ) > quality(items):
                items, unknown = other.items(), other.unknown
                self.notes.append(
                    "The headings of the table are unknown. Its columns were found by quantity x price = total"
                )
                if sum(isFree(r, self.values) for _, rows in blocks for r in rows) > sum(
                    i.line_total == 0 for i in items
                ):
                    self.notes.append(
                        f"{UNSURE}: a line with the price 0.00 is printed, but it is not among the items"
                    )
        elif (
            (unknown or items and not any(i.material or i.item_no for i in items))
            and ("reference" not in names or kind in ("INVOICE", "PURCHASE_ORDER"))
            and kind != "STOCK_LIST"
        ):  # the prices of one item can look like a table of their own
            everything = [(p.number, p.rows) for p in self.pages]
            if (
                (other := itemsFromBlocks(everything, self.values))
                and quality(other) >= quality(items)
                and filled(other) > filled(items)
            ):
                items, blocks, unknown = other, everything, set()

        return table, blocks, items, unknown

    def _inferKind(self, kind, names, blocks, items):
        if (
            kind is None
            and "reference" in names
            and not names & {"quantity", "unit_price"}
            and any({"payment", "paid"} & set(labels.ideas(t)[0]) for t in self.texts)
        ):
            kind = "PAYMENT_ADVICE"

        # A document number and a total can identify an untitled invoice.
        if kind is None and "reference" not in names:
            plain = [(p, rows[:15]) for p, rows in blocks[:2 if len(blocks[0][1]) <= 14 else 1]]  # the first page can be a short letter
            named = [
                one
                for one, idea in (("INVOICE", "invoice"), ("PURCHASE_ORDER", "order"))
                if any(
                    f.way < 3
                    for f in findLabelled(
                        plain,
                        self.values,
                        lambda t: (
                            labels.numberLabel(t, one)
                            if idea in labels.ideas(t)[0]
                            and not set(labels.ideas(t)[0]) & {"vendor", "customer"}
                            else None
                        ),
                        identifier(self.values),
                    )
                )
            ]
            # Invoices often reference the original order.
            if len(named) == 2:
                named = ["INVOICE"]

            if (
                len(named) == 1
                and items
                and (
                    "gross_total" in (amounts := findAmounts(blocks, self.values))
                    or totalInSentence(blocks, amounts, items, self.values)
                )
                and (named == ["PURCHASE_ORDER"] or any("tax" in labels.ideas(t)[0] for t in self.texts))
            ):
                kind = named[0]
            elif (
                not named
                and items
                and "tax_amount" in (amounts := findAmounts(blocks, self.values))
                and ("gross_total" in amounts or totalInSentence(blocks, amounts, items, self.values))
                and any(
                    "due" in labels.ideas(t)[0] or re.search(r"payable", fold(t))
                    for _, rows in plain
                    for r in rows
                    for c in r.cells
                    for t in [c.text.partition(":")[0]]
                )
            ):
                kind = "INVOICE"  # taxes, and a day until which it must be paid

            if kind:
                self.notes.append(
                    f"There is no title. The labels are those of {'an invoice' if kind == 'INVOICE' else 'a purchase order'}"
                )

        return kind

    def _checkItems(self, kind, items, unknown):
        if nameless := [
            str(n)
            for n, item in enumerate(items, 1)
            if item.description and not re.search(r"[^\W\d]", item.description)
        ]:
            unknown = unknown | {f"only a number was found as the name of item {', '.join(nameless[:5])}"}

        if kind in ("INVOICE", "PURCHASE_ORDER") and (
            nameless := [str(n) for n, item in enumerate(items, 1) if not (item.description or item.material)]
        ):
            unknown = unknown | {f"no name was found for item {', '.join(nameless[:5])}"}
        elif (
            kind in ("INVOICE", "PURCHASE_ORDER")
            and any(i.description for i in items)
            and (codes := [str(n) for n, i in enumerate(items, 1) if not i.description])
        ):
            unknown = unknown | {f"no name was found for item {', '.join(codes[:5])}, but for others"}  # what is taken for the code can be the name

        if unknown and kind != "STOCK_LIST":
            self.notes.append(f"{UNSURE}: {', '.join(sorted(unknown)[:5])}")

        if kind == "INVOICE" and (
            taxes := [
                str(n)
                for n, i in enumerate(items, 1)
                if i.quantity is None
                and i.unit_price is None
                and i.description
                and (labels.amountLabel(i.description) or ("",))[0]
                in ("tax_amount", "net_total", "gross_total")
            ]
        ):
            self.notes.append(f"{UNSURE}: item {', '.join(taxes[:5])} looks like a tax or a total")

    def _readHeader(self, kind, titled, items, blocks, table):
        header = {
            "document_type": kind,
            "document_number": findNumber(blocks, self.values, kind, titled, {i.material for i in items}),
        }

        def readDate(text, inline):
            return self.values.date(text)

        def rankOf(text):
            return labels.dateLabel(text, kind)

        def labelledDates(blocks):
            return (
                findLabelled(blocks, self.values, rankOf, readDate)
                + findInSentences(blocks, self.values, rankOf, readDate)
                + [f for _, f in findBoth(blocks, self.values, kind)]
            )

        dates = labelledDates(above(blocks, table)) or labelledDates(blocks)
        if dates := dates or findPlaceAndDate(blocks, self.values):
            found, sure = min(dates, key=lambda f: f.rank).value
            if sure:
                header["document_date"] = found
            else:
                self.notes.append(
                    f"The date can be read in two ways, as {found} or with its parts in another order. Nothing in the document tells which one is right"
                )

        number = identifier(self.values)

        def vendorNumber(text, inline):
            return number(text, inline) or (re.fullmatch(r"\s*(\d{1,2})\s*", text) or [None, None])[1]

        vendors = findLabelled(
            blocks,
            self.values,
            lambda t: labels.vendorLabel(t) if {"number", "account"} & set(labels.ideas(t)[0]) else None,
            vendorNumber,
        ) or findLabelled(blocks, self.values, labels.vendorLabel, number)
        header["vendor_id"] = vendors[0].value if vendors else None
        header["currency"], note = findCurrency(blocks, self.values, self.texts, self.scanned)
        if note and note != SIGN_ONLY:
            self.notes.append(note)

        return header, note

    def _readTotals(self, header, table, blocks, items):
        kind = header["document_type"]
        found = findAmounts(blocks, self.values, header["currency"])
        for name, amount in table.recap.items():
            found[name] = [amount]

        if spoken := totalInSentence(blocks, found, items, self.values):
            found["gross_total"] = sorted(found.get("gross_total", []) + spoken, key=lambda f: f.rank)

        header |= pickTotals(found, items, kind)
        goods = round(sum(i.line_total or 0 for i in items), 2)
        if (
            header.get("net_total") is None
            and goods
            and None not in (header.get("tax_amount"), header.get("gross_total"))
            and not header.get("other_charges")
            and abs(goods + header["tax_amount"] - header["gross_total"]) <= 0.005
            and any(
                self.values.number(r.cells[-1].text) == goods
                and len(r.cells) > 1
                and set((idea := labels.ideas(r.cells[-2].text))[0])
                and set(idea[0]) <= {"total", "amount", "subtotal", "net"}
                and not idea[1]
                for _, rows in blocks
                for r in rows
            )
        ):
            header["net_total"] = goods  # "Somme": the math tells that it is the total before the taxes

        if printed := [f.value for f in found.get("gross_total", []) if f.rank < 1]:
            if (
                header.get("gross_total") is not None
                and 0.005 < min(abs(p - header["gross_total"]) for p in printed) < 1
            ):
                self.notes.append(
                    f"{UNSURE}: the total could be {min(printed, key=lambda p: abs(p - header['gross_total'])):.2f}, too"
                )

        inside = {
            f.value
            for f in found.get("tax_amount", [])
            if f.value
            and any(
                f.value in numbers and "with" in labels.ideas(" ".join(label))[0]
                for _, rows in blocks
                for r in rows
                for label, numbers in segments(r, self.values)
            )
        }
        if (
            goods
            and header.get("tax_amount") is None
            and header.get("net_total") in (None, goods)
            and header.get("gross_total") == goods
            and len(inside) == 1
            and 0.01 < (tax := min(inside)) / (goods - tax) < 0.3
        ):
            header |= {"tax_amount": tax, "net_total": None}  # "Total 120.00", "Includes VAT 20.00"
            self.notes.append(TAX_INSIDE)
        elif kind == "INVOICE" and goods and not self.scanned:
            for name in ("net_total", "tax_amount"):
                left = [
                    f.value
                    for f in found.get(name, [])
                    if f.way == 0
                    and f.rank < 1
                    and 0.005 < f.value < (0.4 if name == "tax_amount" else 1.5) * goods
                    and f.value not in header.values()
                ]
                if header.get(name) is None and left:
                    self.notes.append(
                        f"{UNSURE}: {left[0]:.2f} is printed as {name}, but it does not fit the other amounts"
                    )

        if (
            self.scanned
            and header.get("tax_amount") is None
            and any(f.value for f in found.get("tax_amount", []))
        ):
            self.notes.append(f"{UNSURE}: a tax is printed, but it does not fit the total")

        if kind != "PAYMENT_ADVICE" and (better := totalsByMath(blocks, items, self.values, header)):
            header |= better
            self.notes.append("Totals with unknown labels were found by sum of items + tax = total")

        if (
            kind != "PAYMENT_ADVICE"
            and items
            and header.get("tax_amount") is None
            and header.get("gross_total") is not None
        ):
            base = header["gross_total"]
            if any(
                0.005 < tax < 0.4 * base and abs(base + tax - both) <= 0.005
                for _, rows in blocks
                for r in rows
                for n in [[n for _, some in segments(r, self.values) for n in some]]
                for tax, both in permutations(n, 2)
            ):
                self.notes.append(f"{UNSURE}: a tax and a larger total seem to be printed, too")

        if (
            kind != "PAYMENT_ADVICE"
            and items
            and not any(i.line_total for i in items)
            and not header.get("gross_total")
            and not header.get("net_total")
        ):
            self.notes.append(f"{UNSURE}: every amount is 0.00, as on a form that nobody filled in")

    def _checkHeader(self, header, blocks, items):
        kind = header["document_type"]
        if self.scanned and kind == "INVOICE" and header.get("tax_amount") is None:
            lower = [
                below.cells[0].text
                for _, rows in blocks
                for row, below in zip(rows, rows[1:])
                if len(below.cells) == 1
                and below.top - row.bottom < 0.5 * row.height
                and any(
                    (m := labels.amountLabel(c.text.strip(" .:")))
                    and m[0] == "tax_amount"
                    and below.cells[0].x0 > c.x1
                    and all(not re.search(r"\w", o.text) for o in row.cells[n + 1:])
                    for n, c in enumerate(row.cells)
                )
            ]
            if (
                header.get("net_total")
                and header["net_total"] == header.get("gross_total")
                and [self.values.number(t) for t in lower] == [0]
            ):
                header["tax_amount"] = 0.0  # a tax of 0.00 that stands a little lower than its label
            elif lower:
                self.notes.append(f"{UNSURE}: a label for a tax is printed, but its value was not found")

        if (
            self.scanned
            and (day := re.fullmatch(r"(20(?:19|20))-(\d\d)-(\d\d)", str(header.get("document_date") or "")))
            and any(re.search(r"\b\d{1,2}[-./]\d{1,2}[-./]20\d\d\b", t) for t in self.texts)
        ):
            cut = {f"{int(a)}{s}{int(b)}" for a, b in ((day[2], day[3]), (day[3], day[2])) for s in "-./"}
            if any(
                f"{int(m[1])}{m[2]}{int(m[3])}" in cut
                for t in self.texts
                for m in re.finditer(r"(?<!\d)(\d{1,2})([-./])(\d{1,2})\2(?:19|20)(?!\d)", t)
            ):
                self.notes.append(
                    f"{UNSURE}: the year of the date seems to be cut off. Other dates have a year with four digits"
                )

        if header["vendor_id"] is None and any(
            len(t.split()) < 14
            and (
                {"vendor", "number"} <= set(labels.ideas(t)[0])
                or {"vendor", "account"} <= set(labels.ideas(t)[0])
                or self.scanned
                and 1 < len(t.split()) < 8
                and "vendor" in labels.ideas(t)[0]
                and not any(t.strip() and t.strip() in (i.description or "") for i in items)
                and (len(t.split()) > 2 or not labels.ideas(t)[1])
            )
            for t in self.texts
        ):
            self.notes.append(f"{UNSURE}: a label for the vendor number is printed, but its value was not found")
        elif (
            self.scanned
            and header["vendor_id"] is None
            and any(
                _likeVendor(label)
                for t in self.texts
                for label in re.findall(r"^([^\d:]{8,40}?)\s*:?\s*\w*\d", t)
            )
        ):
            self.notes.append(
                f"{UNSURE}: a label that looks like the one of the vendor number is printed, but it is hard to read"
            )

        if (
            kind == "INVOICE"
            and header["net_total"] is None
            and any(
                (m := labels.amountLabel(t.strip(" .:")))
                and m[0] == "net_total"
                and m[1] < (1 if self.scanned else 0.1)
                for r in (r for _, rows in blocks for r in rows)
                for t in [r.cells[0].text, *([r.cells[-1].text] if len(r.cells) == 2 and self.scanned else [])]
            )
        ):
            self.notes.append(f"{UNSURE}: a label for the net total is printed, but its value was not found")

        if (
            kind in ("INVOICE", "PURCHASE_ORDER")
            and header["gross_total"] is None
            and any(
                (m := labels.amountLabel(re.sub(r"\d.*", "", c.text).strip(" .:/")))
                and m[0] == "gross_total"
                for _, rows in blocks
                for r in rows
                if len(r.cells) < 4 and re.search(r"\d[.,]\d\d", r.text)
                for c in r.cells
            )
        ):
            self.notes.append(f"{UNSURE}: a label for the gross total is printed, but its value was not found")  # the label can run into the amount
        elif kind == "INVOICE" and header["gross_total"] is None and header.get("tax_amount") is not None:
            self.notes.append(f"{UNSURE}: a tax is printed, but no gross total was found")
        elif (
            kind == "INVOICE"
            and header["gross_total"] is None
            and header["net_total"]
            and any(
                len(r.cells) < 4
                and re.search(r"\d[.,]\d\d\b", r.cells[-1].text)
                and (self.values.number(r.cells[-1].text) or 0) > header["net_total"] + 1
                for _, rows in blocks
                for r in rows
            )
        ):
            self.notes.append(
                f"{UNSURE}: an amount larger than the net total is printed, and could be the gross total"
            )
        elif (
            self.scanned
            and kind == "INVOICE"
            and header["gross_total"] is None
            and header["net_total"]
            and sum(
                len(r.cells) == 2
                and not re.search(r"\d", r.cells[0].text)
                and self.values.number(r.cells[1].text) == header["net_total"]
                for _, rows in blocks
                for r in rows
            )
            > 1
        ):
            self.notes.append(f"{UNSURE}: the net total is printed twice, and one of them could be the gross total")

        if re.match(r"[^\W\d_A-Z]{4}|\w[a-zà-ÿ]{4}", header["document_number"] or ""):
            self.notes.append(f"{UNSURE}: a word seems to stick to the document_number {header['document_number']}")
        elif (
            self.scanned
            and header["document_number"]
            and any(
                (m := re.search(rf"\b([A-Z]{{1,3}}) {re.escape(header['document_number'])}(?!\w)", t))
                and "number" not in labels.ideas(m[1])[0]
                for t in self.texts
            )
        ):
            self.notes.append(
                f"{UNSURE}: the document_number {header['document_number']} could start with the letters before it"
            )  # "IN V-1234"
        elif self.scanned and re.search(r"\d[a-z]{3,}$", header["document_number"] or ""):
            self.notes.append(f"{UNSURE}: a word seems to stick to the document_number {header['document_number']}")

    def _checkScan(self, header, items, table, blocks, currency_note):
        kind = header["document_type"]
        names = {c.name for c in table.columns or []}
        listPrices(items, self.pages, self.values)
        for item in items:
            if not re.search(r"\w", item.item_no or "x"):  # a faint "1" can look like a "-"
                item.item_no = None

        goods = (
            {"item_no", "material"}
            if "description" not in names and items and all(i.description for i in items)
            else set()
        )  # "Item" was the heading of the goods
        goods = {name for name in goods if not any(getattr(i, name) for i in items)}
        gaps = [
            f"{name} of item {n}"
            for name in ("item_no", "material", "description")
            if name in names - goods
            for n, item in enumerate(items, 1)
            if not getattr(item, name) and not (name == "item_no" and n - 1 in withoutNumber(items))
        ]
        if (
            kind in ("INVOICE", "PURCHASE_ORDER")
            and items
            and all(i.quantity is None and i.unit_price is None for i in items)
            and not (table.two and all(len(line.row.cells) == 2 for line in table.lines if line.row))
        ):
            gaps.append("quantity and price of all items")

        if re.fullmatch(r"N[o°º]?\d+", header["document_number"] or "") and any(
            (m := re.fullmatch(rf"(.*[^\W\d].*?)\W+{header['document_number']}\W*", t))
            and "number" not in labels.ideas(m[1])[0]
            for t in self.texts
        ):
            gaps.append("document_number (the N can belong to its label)")  # "Invoice N 4711" without its space

        if re.match(r"P0", header["document_number"] or ""):
            gaps.append("document_number (O or 0)")

        if header["currency"] in ("EUR", "GBP") and currency_note == SIGN_ONLY:
            gaps.append("currency sign (€ or £)")

        totals = {header.get(name) for name in ("net_total", "tax_amount", "gross_total")} - {None, 0}
        for n, item in enumerate(items, 1):
            for name in ("material", "description", "reference"):
                text = getattr(item, name) or ""
                if re.match(r"[€£$] ", text) or re.search(r"^0000|(\w)\1{5}", text):  # OCR miscounts "000000", and a sign belongs to an amount
                    gaps.append(f"{name} of item {n}")

            if any(
                re.search(r"\d[.,]\d\d$", w) and self.values.number(w) in totals
                for w in (item.description or "").split()
            ):  # a total that slipped into a name
                gaps.append(f"description of item {n}")

        heads = [
            fold(w)
            for c in table.columns or []
            if c.name in ("description", "material")
            for w in c.heading.split()
        ]
        for n, item in enumerate(items, 1):
            first, last = (
                ((item.description or "").split() or [""])[0],
                ((item.description or "").split() or [""])[-1],
            )
            if (
                last in ("L", "l", "I", "|", "[", "]")
                or len(first) > 2
                and n == 1
                and any(h.endswith(fold(first)) and h != fold(first) for h in heads)
            ):
                gaps.append(f"description of item {n}")  # a drawn line looks like an "L", and "ption" is the rest of "Description"

        gaps += [
            f"unit of item {n}"
            for n, item in enumerate(items, 1)
            if re.search(r"\d|\s[Il|]$", item.unit or "")
        ]  # "EA 1": the line between two columns
        gaps += [
            f"unit of item {n}"
            for n, item in enumerate(items, 1)
            if re.fullmatch(r"[a-z]", item.unit or "")
            and item.unit not in "hmlgtujdkpcs"
            or fold(item.unit or "") == "pes"
        ]  # an "h" that looks like an "n", or "pcs"
        units = [n for n, item in enumerate(items, 1) if item.unit]
        if "unit" not in names and len(units) < len(items) / 2:  # a speck beside a number looks like a letter
            gaps += [f"unit of item {n}" for n in units]

        if (
            kind == "INVOICE"
            and header["net_total"] is None
            and items
            and None not in (total := [i.line_total for i in items])
            and any(
                len(r.cells) > 1
                and self.values.number(r.cells[-1].text) is not None
                and abs(self.values.number(r.cells[-1].text) - sum(total)) <= TOLERANCE
                and re.search(r"[^\W\d]{3}", r.cells[-2].text)
                and (labels.amountLabel(r.cells[-2].text) or ("tax_amount",))[0] == "tax_amount"
                and not CARRY.match(re.sub(r"\W+", " ", fold(r.cells[0].text)).strip())
                for _, rows in blocks
                for r in rows
            )
        ):
            gaps.append("net_total")  # the sum of the items is printed, but its label is not readable

        gaps += [name for name in ("document_number", "vendor_id") if re.search(r"(\w)\1{5}", header[name] or "")]
        if header["vendor_id"] and header["vendor_id"] == header["document_number"]:
            gaps.append("vendor_id")  # one number cannot be both

        if "material" not in names and (
            any(c.name == "description" and twoNames(c.heading) for c in table.columns or [])
            or any(twoNames(c.text) for p in self.pages for r in p.rows for c in r.cells)
        ):  # one column or two?
            gaps += [
                f"material of item {n}"
                for n, item in enumerate(items, 1)
                if not item.material and re.match(r"(?=\S*\d)\S{5,}\s+\S*[^\W\d]{2}", item.description or "")
            ]

        gaps += readTwice(
            header, items, [d for p in self.pages for d in p.doubts if not onlyADash(*d)], self.values
        )
        gaps += leftOut(items, self.pages, table.columns, self.values)
        if gaps:
            gaps = list(dict.fromkeys(gaps))
            self.notes.append(f"{UNREADABLE}: {', '.join(gaps[:10])}{' and more' if len(gaps) > 10 else ''}")

def couldBeProven(rows, pages, values):
    """Could an answer about these rows ever be confirmed? Every row must add up, or the sum of a column must be printed below them."""
    if all(rowFits(row, values) for row in rows):
        return True

    if len(rows) < 2:
        return False

    numbers = {
        n
        for p in pages
        for r in p.rows
        if not any(r is row for row in rows)
        for _, found in segments(r, values)
        for n in found
    }
    ends = {}  # {the right end of a column: its sum}
    for row in rows:
        for cell in row.cells:
            if (n := values.number(cell.text)) is not None:
                key = next((k for k in ends if abs(k - cell.x1) < 1.5 * row.height), cell.x1)
                ends[key] = ends.get(key, 0) + n

    return any(total and abs(total - n) <= TOLERANCE for total in ends.values() for n in numbers)

def guessTable(pages, values):
    """(table without names, headings) for the language model: the rows that look most like items, whatever their headings say."""
    rows = [
        (page, n, row)
        for page in pages
        for n, row in enumerate(page.rows)
        if len(row.cells) >= 3
        and re.search(r"\d[.,]\d\d\D*$", row.cells[-1].text)
        and values.number(row.cells[-1].text) is not None
        and not isTotal(row, values)
    ]
    if not rows:
        return None

    # Rows of one table end at the same place
    groups = {}
    for entry in rows:
        key = next(
            (k for k in groups if abs(k - entry[2].cells[-1].x1) < 1.5 * entry[2].height),
            entry[2].cells[-1].x1,
        )
        groups.setdefault(key, []).append(entry)

    rows = max(groups.values(), key=len)
    if not couldBeProven([row for _, _, row in rows], pages, values):
        return None

    spans = []
    for _, _, row in rows:
        for cell in row.cells:
            over = [s for s in spans if cell.x0 < s[1] and s[0] < cell.x1]
            spans = [s for s in spans if s not in over] + [
                [min([cell.x0, *(s[0] for s in over)]), max([cell.x1, *(s[1] for s in over)])]
            ]

    table = Table(values)
    table.columns = [Column(None, a, b) for a, b in sorted(spans)]
    table.lines = [Line(fit(row, table.columns, values)[0]) for _, _, row in rows]
    page, first, _ = rows[0]
    above = [c for row in page.rows[max(0, first - 2):first] for c in row.cells]
    headings = [" ".join(c.text for c in above if c.x0 < b.x1 and b.x0 < c.x1) for b in table.columns]
    return table, headings
