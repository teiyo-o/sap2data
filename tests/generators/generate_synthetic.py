"""Make synthetic SAP-style PDFs with known answers, in many layouts. No real document was used for them.

    python -m tests.generators.generate_synthetic [FOLDER] [--random N]

For every NAME.pdf there is a NAME.json with what a perfect reader would return.
"""
import argparse
import io
import json
import random
from decimal import Decimal
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

FOLDER = Path(__file__).resolve().parent.parent / "samples"
CENT = Decimal("0.01")

# Words that forms use, by language: titles, labels of the header, labels of the totals, column headings
WORDS = {
    "en": {
        "both": ["Number / Date", "Document No. / Date", "No./Date"], "terms": "Payment terms: 30 days net, 14 days 2.00 % discount", "thanks": "Please quote 4711 with your payment of",
        "INVOICE": ["Invoice", "Tax Invoice", "INVOICE"], "PURCHASE_ORDER": ["Purchase Order", "PURCHASE ORDER", "Standard Purchase Order"],
        "invoice_no": ["Invoice Number", "Invoice No.", "Invoice #", "Billing Document", "Document Number"],
        "po_no": ["PO #", "Purchase Order", "PO Number", "Order No.", "Purchase Order Number"],
        "invoice_date": ["Invoice Date", "Date", "Billing Date", "Date of issue"], "po_date": ["Order Date", "Date", "PO Date", "Document Date"],
        "vendor": ["Vendor Number", "Supplier No.", "Vendor ID", "Vendor", "Your vendor number"], "currency": ["Currency", "Document currency"],
        "net": ["Total net value", "Net amount", "Subtotal", "Total excl. tax", "Net total"], "tax": ["VAT 19%", "Sales tax", "Tax amount", "GST (10%)", "Total tax"],
        "gross": ["Total amount", "Grand total", "Amount due", "Total incl. VAT", "Invoice total", "Total"],
        "item_no": ["Item", "Pos.", "Line", "No."], "material": ["Material", "Part No.", "SKU", "Article number", "Product code"],
        "description": ["Description", "Goods and services", "Short text", "Item description"], "quantity": ["Quantity", "Qty", "Order qty.", "Qty."],
        "unit": ["Unit", "UoM"], "unit_price": ["Unit Price", "Price per unit", "Net price", "Price", "Rate"],
        "line_total": ["Net Value", "Amount", "Line Total", "Total", "Value"],
        "other": [("Customer Number", "id"), ("Delivery date", "date"), ("Due date", "date"), ("Your reference", "id"), ("VAT ID", "vat"), ("Contact", "name")],
        "extra": ["Tax code", "Plant", "Delivery date"], "note": "Delivery date:", "carry": "Carried forward", "page": "Page"},
    "fr": {
        "both": ["Numéro / Date", "N° / Date"], "terms": "Conditions de paiement : 30 jours net, 2,00 % à 14 jours", "thanks": "Merci d'indiquer 4711 avec votre paiement de",
        "INVOICE": ["Facture", "FACTURE"], "PURCHASE_ORDER": ["Bon de commande", "BON DE COMMANDE", "Commande"],
        "invoice_no": ["Numéro de facture", "Facture n°", "N° de facture"], "po_no": ["Numéro de commande", "Commande n°", "N° de commande"],
        "invoice_date": ["Date de facture", "Date", "Date de facturation"], "po_date": ["Date de commande", "Date"],
        "vendor": ["Numéro fournisseur", "N° fournisseur", "Code fournisseur"], "currency": ["Devise", "Monnaie"],
        "net": ["Total HT", "Montant HT", "Sous-total", "Total hors taxes"], "tax": ["TVA 20 %", "Montant TVA", "Total TVA"],
        "gross": ["Total TTC", "Montant total", "Net à payer", "Montant TTC"],
        "item_no": ["Poste", "Pos.", "Ligne"], "material": ["Article", "Référence article", "Code article"],
        "description": ["Désignation", "Description", "Libellé"], "quantity": ["Quantité", "Qté"], "unit": ["Unité", "UM"],
        "unit_price": ["Prix unitaire", "Prix unit. HT", "P.U.", "Prix"], "line_total": ["Montant", "Montant HT", "Valeur nette", "Total HT"],
        "other": [("Numéro client", "id"), ("Date de livraison", "date"), ("Date d'échéance", "date"), ("Votre référence", "id"), ("N° TVA", "vat"), ("Contact", "name")],
        "extra": ["Code TVA", "Division", "Livraison"], "note": "Date de livraison :", "carry": "À reporter", "page": "Page"},
}
PARTS = {
    "en": ["Safety valve", "Hex bolt M8", "Hydraulic hose", "Copper wire", "Bearing 6204", "Control panel", "Maintenance service", "Paint, grey"],
    "fr": ["Soupape de sécurité", "Boulon M8", "Tuyau hydraulique", "Fil de cuivre", "Roulement 6204", "Armoire électrique", "Entretien annuel", "Peinture grise"],
}
MORE = {"en": "zinc plated, food grade", "fr": "galvanisé, qualité alimentaire"}
UNITS = {"en": ["PC", "KG", "EA", "M", "HR"], "fr": ["PCE", "KG", "M", "H"]}
NAMES = ["Northwind Components", "Alder & Finch", "Quellmann Technik", "Atelier Brumaire", "Lumbrera Industrial", "Officina Verdi", "Blue Harbor Supply", "Kestrel Works"]
STREETS = ["12 Orchard Lane", "Lindenweg 8", "4 rue des Tilleuls", "Calle Olmo 21", "Via dei Pini 3", "880 Mill Road"]
CITIES = ["Springfield 40210", "34117 Kassel", "69003 Lyon", "46004 Valencia", "20121 Milano", "4020 Linz"]
PLACES = {"CAD": ["Montréal QC H2X 1Y4", "Hamilton ON L8P 1A1", "Québec (Québec) G1R 4S9", "Calgary AB T2P 1J9"], "USD": ["Springfield, IL 62704", "Dayton, OH 45402", "Austin, TX 78701-1234"]}
SIGNS = {"EUR": "€", "USD": "$", "GBP": "£", "CAD": "$"}
NUMERIC = ("quantity", "unit_price", "line_total")
WIDTHS = {"item_no": 38, "material": 72, "description": 135, "quantity": 52, "unit": 34, "unit_price": 66, "line_total": 74, "extra": 58}


class Layout:
    """The form of one company. Every choice comes from the seed, unless it is given."""

    def __init__(self, seed, **given):
        r = random.Random(seed)

        def pick(name, options):
            choice = r.choice(options)  # always drawn, so that a given value does not change the other choices
            setattr(self, name, given.get(name, choice))

        pick("lang", ["en", "fr"])
        pick("kind", ["INVOICE", "INVOICE", "PURCHASE_ORDER"])
        words = WORDS[self.lang]
        short = "invoice" if self.kind == "INVOICE" else "po"
        self.words = words
        self.labels = {k: r.choice(words[w]) for k, w in [("title", self.kind), ("document_number", f"{short}_no"), ("document_date", f"{short}_date"),
                                                          ("vendor_id", "vendor"), ("currency", "currency"), ("net_total", "net"), ("tax_amount", "tax"),
                                                          ("gross_total", "gross")]}
        self.heads = {k: r.choice(words[k]) for k in ("item_no", "material", "description", "quantity", "unit", "unit_price", "line_total", "extra")}
        self.labels["both"] = r.choice(words["both"])
        for name, label in given.get("rename", {}).items():
            (self.labels if name in self.labels else self.heads)[name] = label
        pick("decimal", {"en": [".", ".", "."], "fr": [", ", ","]}[self.lang])
        pick("money", {"en": ["USD", "GBP", "CAD", "EUR"]}.get(self.lang, ["EUR"]))
        dates = {"en": ["%d %B %Y", "%d.%m.%Y", "%Y-%m-%d", "%b %d, %Y"] + (["%m/%d/%Y"] * 3 if self.money == "USD" else ["%d/%m/%Y"] * 2),
                 "fr": ["%d/%m/%Y", "%d.%m.%Y"]}[self.lang]
        pick("date", dates)
        pick("box", ["inline", "right", "below", "pairs"])
        pick("side", ["left", "right"])
        pick("colon", [True, True, False])
        pick("font", ["Helvetica", "Helvetica", "Times-Roman", "Courier"])
        pick("size", [8, 9, 9, 10])
        pick("ruled", [False, False, True, "grid"])
        pick("sign", ["", "", "before", "after"])
        pick("number_heads", ["right", "right", "left", "center"])
        pick("two_line_heads", [False, False, True])
        pick("wrap", [None, None, "top", "middle"])
        pick("notes", [False, False, True])
        pick("caps", [False, False, True])
        pick("joined_unit", [False, False, False, True])
        pick("show_currency", [True, True, False])
        pick("show_vendor", [True, True, True, False])
        pick("totals", ["all", "all", "all", "gross"] if self.kind == "INVOICE" else ["all", "net", "net"])
        pick("rows", [2, 3, 5, 8, 12, 30])
        pick("start", [[], ["item_no"], ["item_no"], ["item_no"]])
        r2, r = r, random.Random(f"habits {seed}")
        pick("quantity_places", [0, 0, 3])
        pick("price_places", [2, 2, 2, 4])
        pick("head_currency", [None, None, "({})", "{}"])
        pick("totals_across", [False, False, False, True])
        pick("combined", [False, False, False, True])  # "Number / Date" in one field
        pick("title_number", [False, False, False, True])  # "Invoice 90001234" as the title
        pick("terms", [False, True])
        pick("rates", [False, False, True])  # a small table of the tax rates below the totals
        r = r2
        if self.head_currency:
            for name in ("unit_price", "line_total"):
                self.heads[name] += " " + self.head_currency.format(self.money)
        if self.font == "Courier":
            self.size = min(self.size, 8)
        if not self.sign or self.money == "CAD":  # "$" alone does not tell which dollar it is
            self.show_currency = True
        # Columns: the number comes first, the total last, and everything else in any order
        middle = ["description", "quantity", "unit_price"] + [c for c in ("material", "unit", "extra") if r.random() < (0.35 if c == "extra" else 0.65)]
        r.shuffle(middle)
        columns = given.get("columns") or [*self.start, *middle, "line_total"]
        if self.joined_unit and "unit" in columns:
            columns.remove("unit")
        while sum(WIDTHS[c] for c in columns) > 515:
            columns.remove(next(c for c in ("extra", "unit", "material", "item_no") if c in columns))
        spare, x, self.columns = (515 - sum(WIDTHS[c] for c in columns)) / len(columns), 40, []
        for name in columns:
            width = WIDTHS[name] + spare
            self.columns.append((name, x, x + width - 9))
            x += width
        self.others = r.sample(words["other"], r.randint(1, 4))
        self.extra_kind = words["extra"].index(self.heads["extra"])
        self.company, self.street, self.city = r.choice(NAMES), r.choice(STREETS), r.choice(PLACES.get(self.money, CITIES))

    def number(self, value, places=2):
        text = f"{value:,.{places}f}"
        thousands, mark = {".": (",", "."), ",": (".", ","), ", ": (" ", ",")}[self.decimal]
        return text.replace(",", "\0").replace(".", mark).replace("\0", thousands)

    def amount(self, value, places=2):
        sign = SIGNS[self.money]
        return {"": "{}", "before": sign + " {}", "after": "{} " + sign}[self.sign].format(self.number(value, places))

    def day(self, r):
        import datetime
        return datetime.date(2026, r.randint(1, 12), r.randint(13, 28))

    def show_day(self, day):
        months = {"%B": day.strftime("%B"), "%b": day.strftime("%b")}
        text = self.date
        for code, name in months.items():
            text = text.replace(code, name)
        return day.strftime(text)

    def draw(self, target, seed, error=Decimal(0)):
        """Print one document of this company. error: added to the printed gross total. Returns the right answers."""
        r = random.Random(f"document {seed}")
        date = self.day(r)
        number = r.choice(["{:08d}", "INV-2026-{:05d}", "RE26/{:06d}"] if self.kind == "INVOICE" else ["45{:08d}", "PO-{:06d}"]).format(r.randint(1000, 99999))
        vendor = r.choice([str(r.randint(10_000, 999_999)), f"V-{r.randint(1000, 99999)}"])
        items, printed = [], []
        for n in range(1, self.rows + 1):
            quantity, price = Decimal(r.randint(1, 1500)), Decimal(r.randint(100, 90_000)) / 100
            item = {"item_no": r.choice(["{}"]).format(n * 10 if self.kind == "PURCHASE_ORDER" else n), "material": f"{r.choice(['MAT', 'AX', 'P'])}-{r.randint(1000, 99999)}",
                    "description": r.choice(PARTS[self.lang]), "quantity": quantity, "unit": r.choice(UNITS[self.lang]), "unit_price": price,
                    "line_total": (quantity * price).quantize(CENT)}
            item["extra"] = [r.choice(["A1", "V9"]), str(r.randint(1000, 1900)), self.show_day(self.day(r))][self.extra_kind]
            printed.append(item)
        net = sum(i["line_total"] for i in printed)
        tax = (net * Decimal("0.19")).quantize(CENT)
        have = {name for name, _, _ in self.columns} | ({"unit"} if self.joined_unit else set())
        more = {n: MORE[self.lang] for n in range(len(printed)) if self.wrap and n % 2 == 0}
        for n, item in enumerate(printed):
            text = item["description"] + (" " + more[n] if n in more else "")
            items.append({k: (float(v) if isinstance(v, Decimal) else v) if k in have else None
                          for k, v in {**item, "description": text}.items() if k != "extra"})
        answers = {"document_number": number, "document_type": self.kind, "document_date": date.isoformat(), "vendor_id": vendor if self.show_vendor else None,
                   "currency": self.money, "net_total": float(net) if self.totals != "gross" else None, "tax_amount": float(tax) if self.totals == "all" else None,
                   "gross_total": float(net + tax + error) if self.totals == "all" else float(net + error) if self.totals == "gross" else None, "items": items}

        c = canvas.Canvas(target, pagesize=A4, invariant=1)
        bold = {"Helvetica": "Helvetica-Bold", "Times-Roman": "Times-Bold", "Courier": "Courier-Bold"}[self.font]
        size, step, page, top = self.size, self.size + 3, 1, 0

        def text(x, y, value, align="left", font=self.font, points=size):
            c.setFont(font, points)
            {"left": c.drawString, "right": c.drawRightString, "center": c.drawCentredString}[align](x, y, value)

        def foot():
            text(40, 34, f"{self.company}, {self.street}, {self.city}")
            text(40, 22, "Phone: 555 0134 2288  IBAN: XX12 3456 7890 1234 5678 90")
            text(555, 34, f"{self.words['page']} {page}", "right")

        def table_head(y):
            nonlocal top
            lines, top = 1, y + size + 1
            longest = max(stringWidth(word, bold, size) / (x1 - x0) for name, x0, x1 in self.columns
                          for word in (self.heads[name].upper() if self.caps else self.heads[name]).split())
            small = size / max(1, longest)  # no form prints one heading over the next one
            for name, x0, x1 in self.columns:
                label = self.heads[name].upper() if self.caps else self.heads[name]
                broken = self.two_line_heads or stringWidth(label, bold, small) > x1 - x0
                upper, _, lower = label.rpartition(" ") if broken else ("", "", label)
                align = self.number_heads if name in NUMERIC else "left"
                at = {"left": x0, "right": x1, "center": (x0 + x1) / 2}[align]
                for n, part in enumerate(filter(None, [upper, lower])):
                    text(at, y - n * (size + 1), part, align, bold, small)
                    lines = max(lines, n + 1)
            low = y - (lines - 1) * (size + 1) - 4
            if self.ruled:
                c.line(38, low, 557, low); c.line(38, y + size + 1, 557, y + size + 1)
            return low - step - 1

        # Letterhead and title
        c.setFont(bold, 15); c.drawString(40 if self.side == "right" else 330, 800, self.labels["title"] + (f" {number}" if self.title_number else ""))
        address = 40 if self.side == "right" else 360
        for n, line in enumerate([self.company, self.street, self.city]):
            text(address, 772 - n * step, line)
        # The box with the header fields, mixed with fields that nobody asked for
        fields = [] if self.title_number else [(self.labels["document_number"], number)]
        fields.append((self.labels["document_date"], self.show_day(date)))
        if self.combined and not self.title_number:
            fields = [(self.labels["both"], f"{number} / {self.show_day(date)}")]
        if self.show_vendor:
            fields.append((self.labels["vendor_id"], vendor))
        if self.show_currency:
            fields.append((self.labels["currency"], self.money))
        for label, kind in self.others:
            fields.append((label, {"id": str(r.randint(100_000, 9_999_999)), "date": self.show_day(self.day(r)), "vat": f"XX{r.randint(10**8, 10**9)}",
                                   "name": r.choice(["Robin Vale", "Sam Ortega"])}[kind]))
        r.shuffle(fields)
        left, y, end = (40 if self.side == "left" else 330), 772, ":" if self.colon else ""
        if self.box == "inline":
            for n, (label, value) in enumerate(fields):
                text(left, y - n * (step + 2), f"{label}: {value}")
            y -= len(fields) * (step + 2)
        elif self.box == "right":
            offset = max(stringWidth(l + end, self.font, size) for l, _ in fields) + 12
            for n, (label, value) in enumerate(fields):
                text(left, y - n * (step + 2), label + end); text(left + offset, y - n * (step + 2), value)
            y -= len(fields) * (step + 2)
        else:
            across, y = (3 if self.box == "below" else 2), 772 - 4 * step
            for n, (label, value) in enumerate(fields):
                row, col = divmod(n, across)
                x = 40 + col * 515 / across
                if self.box == "below":
                    text(x, y - row * 2.6 * step, label, font=bold); text(x, y - row * 2.6 * step - step, value)
                else:
                    text(x, y - row * (step + 2), label + end)
                    text(x + max(stringWidth(l + end, self.font, size) for l, _ in fields) + 8, y - row * (step + 2), value)
            y -= ((len(fields) + across - 1) // across) * (2.6 * step if self.box == "below" else step + 2)
        y = table_head(min(y, 772 - 4 * step) - 24)
        def shown(name, item):
            if name == "quantity":
                return self.number(item[name], self.quantity_places) + (f" {item['unit']}" if self.joined_unit else "")
            return self.amount(item[name], self.price_places if name == "unit_price" else 2) if name in NUMERIC else item[name]

        # Values never touch the next column
        fine = size / max(1, *(stringWidth(shown(name, item), self.font, size) / (x1 - x0) for name, x0, x1 in self.columns for item in printed))
        running = Decimal(0)
        for n, item in enumerate(printed):
            tall = (n in more) + bool(self.notes)
            if y - tall * step < 80:
                text(self.columns[-1][1] - 60, y, self.words["carry"], "right"); text(self.columns[-1][2], y, self.number(running), "right")
                foot(); c.showPage()
                page += 1
                y = table_head(790)
            middle = step / 2 if self.wrap == "middle" and n in more else 0
            for name, x0, x1 in self.columns:
                text(x1 if name in NUMERIC else x0, y - (0 if name == "description" else middle), shown(name, item), "right" if name in NUMERIC else "left", points=fine)
                if name == "description" and n in more:
                    text(x0, y - step, more[n])
                    at = x0
                elif name == "description":
                    at = x0
            y -= step * (n in more)
            if self.notes:
                y -= step
                text(at, y, f"{self.words['note']} {self.show_day(self.day(r))}")
            running += item["line_total"]
            y -= step + 4
            if self.ruled:
                c.line(38, y + step, 557, y + step)
            if self.ruled == "grid":
                for x in [38, *(x0 - 4 for _, x0, _ in self.columns[1:]), 557]:
                    c.line(x, top, x, y + step)
        if y < 170:
            foot(); c.showPage()
            page, y = page + 1, 770
        y -= 8
        for key, value in [("net_total", net), ("tax_amount", tax), ("gross_total", net + tax + error if self.totals == "all" else net + error)]:
            if answers[key] is None:
                continue
            if self.totals_across and self.totals == "all":
                at = {"net_total": 220, "tax_amount": 380, "gross_total": 555}[key]
                text(at, y, self.labels[key], "right", bold); text(at, y - step, self.amount(value), "right")
            else:
                text(330, y, self.labels[key] + end); text(555, y, self.amount(value), "right")
                y -= step + 3
        y -= 3 * step
        if self.rates and answers["tax_amount"] is not None:
            text(40, y, "%"); text(140, y, self.heads["line_total"], "right"); text(240, y, self.labels["tax_amount"].split(" ")[0], "right")
            text(40, y - step, self.number(Decimal(19))); text(140, y - step, self.number(net), "right"); text(240, y - step, self.number(tax), "right")
            y -= 3 * step
        if self.terms:
            text(40, y, self.words["terms"]); text(40, y - step, f"{self.words['thanks']} {self.amount(answers['gross_total'] or answers['net_total'])}")
        foot(); c.showPage(); c.save()
        return answers


def scan(pdf, target, angle=1.2, noise=14, seed=3, dpi=200, shadow=0):
    """Turn a digital PDF (bytes) into pictures of its pages: tilted, a little blurred and with noise. shadow: how much darker the left side is, 0 to 1."""
    import pypdfium2
    c = canvas.Canvas(target, pagesize=A4, invariant=1)
    document = pypdfium2.PdfDocument(pdf)
    for page in document:
        image = page.render(scale=dpi / 72, grayscale=True).to_pil().convert("L")
        image = image.rotate(angle, resample=Image.BICUBIC, fillcolor=255).filter(ImageFilter.GaussianBlur(0.6))
        if shadow:
            side = Image.linear_gradient("L").rotate(90).resize(image.size)
            image = ImageChops.multiply(image, side.point([round(255 - shadow * (255 - v)) for v in range(256)]))
        grain = Image.frombytes("L", image.size, random.Random(seed).randbytes(image.width * image.height))
        image = ImageChops.subtract(image, grain.point([v * noise // 255 for v in range(256)]))
        packed = io.BytesIO()
        image.save(packed, "JPEG", quality=70)
        packed.seek(0)
        c.setPageSize(page.get_size())  # some pages are landscape
        c.drawImage(ImageReader(packed), 0, 0, *page.get_size())
        c.showPage()
    c.save()


def make(target, seed, scanned=None, error=Decimal(0), **given):
    """Write the PDF of layout 'seed' and return its right answers. scanned: options for scan(), or None for a digital PDF."""
    layout = Layout(seed, **given)
    if scanned is None:
        return layout.draw(str(target), seed, error)
    digital = io.BytesIO()
    answers = layout.draw(digital, seed, error)
    scan(digital.getvalue(), str(target), **scanned)
    return answers


CORE = {  # the cases that must be there
    "invoice_en_ruled": dict(seed=1, lang="en", kind="INVOICE", box="right", side="right", ruled=True, totals="all", rows=5, wrap=None),
    "po_fr_reordered": dict(seed=2, lang="fr", kind="PURCHASE_ORDER", box="pairs", rows=8, totals="net",
                            columns=["quantity", "unit", "description", "material", "unit_price", "line_total"]),
    "invoice_fr_labels_above": dict(seed=3, lang="fr", kind="INVOICE", box="below", totals="all", rows=6, two_line_heads=True),
    "po_en_multipage": dict(seed=4, lang="en", kind="PURCHASE_ORDER", rows=60, notes=True, wrap="top", totals="all", rename={"document_number": "PO #"}),
    "invoice_scan_skewed": dict(seed=5, lang="en", kind="INVOICE", rows=6, totals="all", font="Helvetica", size=9, scanned={"angle": 1.4}),
    "invoice_math_mismatch": dict(seed=6, lang="en", kind="INVOICE", rows=4, totals="all", error=Decimal("250.00")),
    # Labels that no dictionary has. This one is for Tier 3
    "invoice_unusual_labels": dict(seed=7, lang="en", kind="INVOICE", rows=3, totals="all", box="right", font="Helvetica", show_vendor=True,
                                   columns=["description", "quantity", "unit_price", "line_total"], wrap=None, notes=False, joined_unit=False,
                                   rename={"document_number": "Docket", "document_date": "Made out on", "vendor_id": "Our file with you",
                                           "gross_total": "Please remit", "net_total": "Before levies", "tax_amount": "Levies", "description": "What we did",
                                           "quantity": "How many", "unit_price": "Each", "line_total": "Extension"}),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("folder", nargs="?", type=Path, default=FOLDER)
    parser.add_argument("--random", type=int, default=24, help="how many random layouts to add")
    parser.add_argument("--first", type=int, default=101, help="the seed of the first random layout")
    args = parser.parse_args()
    args.folder.mkdir(parents=True, exist_ok=True)
    jobs = dict(CORE)
    for n in range(args.random):
        seed = args.first + n
        angle = [0.8, -1.5, 2.0, -0.5][n // 6 % 4]
        jobs[f"layout_{seed}"] = dict(seed=seed, **({"scanned": {"angle": angle}, "rows": 5} if n % 6 == 5 else {}))
    for name, options in jobs.items():
        answers = make(args.folder / f"{name}.pdf", **options)
        (args.folder / f"{name}.json").write_text(json.dumps(answers, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(jobs)} PDFs in {args.folder}")


if __name__ == "__main__":
    main()
