"""Make made-up bills that exist only as pictures, such as screenshots, with their right answers.

Two forms: "tax_summary" has several discounts per item, gifts without a price, and a second table that sums up the taxes.
"conditions" prints the item first, and its price in a table of price conditions below the sum of the items.

    python -m tests.generators.generate_pictures FOLDER --first 1 --count 20 [--width 1000]
"""
import argparse
import io
import json
import random
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pypdfium2
from PIL import Image
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

D, CENT = Decimal, Decimal("0.01")
GOODS = {"en": ["Garden soap", "Lamp oil", "Paper cups", "Tea light", "Floor wax", "Hand towel"], "fr": ["Savon de jardin", "Huile de lampe", "Gobelets", "Bougie", "Cire à parquet", "Clé dorée"]}
PEOPLE = ["Harrow Trading", "Maison Verlaine", "Pike & Sons", "Orchid Stores", "Comptoir Lenoir"]
TOWNS = {"en": ["Bristol", "Leeds", "Dover"], "fr": ["Lyon", "Rennes", "Dijon"]}


def cents(value):
    return D(value).quantize(CENT, ROUND_HALF_UP)


class Sheet:
    """A page with short commands to draw on it."""
    def __init__(self, wide, high, font):
        self.file = io.BytesIO()
        self.c, self.high = canvas.Canvas(self.file, pagesize=(wide, high), invariant=1), high
        self.fonts = {False: font, True: {"Helvetica": "Helvetica-Bold", "Times-Roman": "Times-Bold", "Courier": "Courier-Bold"}[font]}

    def text(self, x, y, value, side="left", bold=False, size=9):
        self.c.setFont(self.fonts[bold], size)
        {"left": self.c.drawString, "right": self.c.drawRightString, "middle": self.c.drawCentredString}[side](x, self.high - y, str(value))

    def line(self, x0, y0, x1, y1):
        self.c.setLineWidth(0.6)
        self.c.line(x0, self.high - y0, x1, self.high - y1)

    def band(self, x0, y0, x1, y1, grey=0.8):
        self.c.setFillGray(grey)
        self.c.rect(x0, self.high - y1, x1 - x0, y1 - y0, stroke=0, fill=1)
        self.c.setFillGray(0)

    def done(self):
        self.c.save()
        return self.file.getvalue()


def answers(items, status, **header):
    empty = dict(document_type="INVOICE", vendor_id=None, other_charges=None)
    number = lambda v: float(v) if isinstance(v, D) else v
    return {k: number(v) for k, v in (empty | header).items()} | {"items": [{k: number(v) for k, v in i.items()} for i in items], "status": status}


def tax_summary(seed):
    r = random.Random(f"tax summary {seed}")
    lang = r.choice(["en", "fr"])
    en, s = lang == "en", Sheet(842, 595, r.choice(["Times-Roman", "Helvetica"]))
    say = lambda a, b: a if en else b
    money = lambda v: f"{v:.2f}" if en else f"{v:.2f}".replace(".", ",")
    currency = r.choice(["INR", "GBP", None]) if en else r.choice(["CAD", "EUR", None])
    number, day, month = str(r.randint(10**7, 10**8 - 1)), r.randint(13, 28), r.randint(1, 12)
    taxes = say(("SGST", "CGST"), ("TPS", "TVQ"))
    # --- the items
    items, groups = [], {}
    for n in range(1, r.randint(3, 6)):
        code, quantity, price = str(r.randint(1000, 99999999)), D(r.randint(2, 40)), D(r.randint(20, 900))
        gross = quantity * price
        cuts = [cents(gross * D(r.choice(["0.0225", "0.01", "0.03"]))), cents(gross * D("0.05")) if r.random() < 0.4 else D(0), cents(gross * D("0.055")) if r.random() < 0.3 else D(0)]
        items.append(dict(item_no=str(n), material=f"{r.choice('KTRW')}{r.choice('ABX')}{r.randint(100, 999)}", description=r.choice(GOODS[lang]), quantity=quantity, unit=say("UNIT", "PCE"), unit_price=price,
                          line_total=gross - sum(cuts), discount=sum(cuts), code=code, gross=gross, cuts=cuts))
        rate = r.choice([D("2.5"), D(6), D(9)])
        groups[code] = [gross - sum(cuts), rate, cents((gross - sum(cuts)) * rate / 100)]
        if r.random() < 0.4:  # a gift, without a number of its own
            items.append(dict(item_no=None, material=f"{r.choice('KTRW')}{r.choice('ABX')}{r.randint(100, 999)}", description=r.choice(GOODS[lang]), quantity=quantity, unit="PC", unit_price=D(0),
                              line_total=D(0), discount=D(0), code=code, gross=D(0), cuts=[D(0)] * 3))
    net, tax = sum(i["line_total"] for i in items), sum(2 * g[2] for g in groups.values())
    total = (net + tax).quantize(D(1), ROUND_HALF_UP)
    off = total - net - tax
    # --- the head
    right = 822
    s.text(420, 30, r.choice(PEOPLE), "middle", True, 12); s.text(420, 43, f"{r.randint(2, 90)} {say('Mill Road', 'rue des Tilleuls')}, {r.choice(TOWNS[lang])}", "middle")
    s.text(420, 74, say("Tax Invoice", "Facture"), "middle", True, 14); s.line(20, 60, right, 60); s.line(20, 80, right, 80)
    date = f"{day:02d}.{month:02d}.2024"
    left = [(say("Invoice Number", "Numéro de facture"), number), (say("Invoice Date", "Date de facture"), date), (say("Way Bill No", "N° de bordereau"), ""), (say("Way Bill Date", "Date du bordereau"), "")]
    middle = [(say("Transporter Name", "Transporteur"), ""), (say("Vehicle", "Véhicule"), "/"), (say("No.of Cases", "Nombre de colis"), ""), (say("Weight", "Poids"), "")]
    other = [(say("Date of Supply", "Date de livraison"), date), (say("Place of Supply", "Lieu de livraison"), r.choice(TOWNS[lang])), (say("Currency", "Devise"), currency) if currency else (say("Marks", "Marques"), ""), (say("PO No & Date", "N° et date de commande"), f"{r.randint(600000, 699999)} {date}")]
    for x, gap, rows in ((24, 88, left), (292, 88, middle), (560, 104, other)):
        for n, (label, value) in enumerate(rows):
            s.text(x, 94 + 14 * n, label); s.text(x + gap, 94 + 14 * n, ":"); s.text(x + gap + 14, 94 + 14 * n, value)
    s.line(20, 142, right, 142)
    for x, label in ((24, say("Bill to Party", "Facturer à")), (424, say("Ship to Party", "Livrer à"))):
        s.text(x, 154, label); s.text(x, 168, f"{say('Customer Code', 'Code client')}: {r.randint(10**6, 10**7)}"); s.text(x, 182, f"{say('Customer Name', 'Nom du client')}: {PEOPLE[seed % 5]}")
        s.text(x, 204, f"{say('City', 'Ville')} : {r.choice(TOWNS[lang])}", bold=True); s.text(x + 230, 204, f"{say('PIN Code', 'Code postal')} : {r.randint(10000, 99999)}")
    # --- the items: headings of two lines, and a frame around every cell
    edges = [20, 42, 200, 258, 316, 374, 432, 490, 548, 606, 664, 722, right]
    heads = say(["Sl|No", "Description of Goods", "Product Code", "HSN Code", "UOM", "Quantity", "Rate", "Gross Value", "Cash|Discount", "Trade|Discount", "Promo|Discount", "Primary Value"],
                ["N°", "Désignation", "Code article", "Code SH", "UQ", "Quantité", "Prix unitaire", "Valeur brute", "Remise|comptant", "Remise|client", "Remise|promo", "Valeur nette"])
    y = 216
    s.line(20, y, right, y)
    for a, b, head in zip(edges, edges[1:], heads):
        for n, part in enumerate(head.split("|")):
            s.text((a + b) / 2, y + 11 + 11 * n, part, "middle", True, 8 if len(part) < 13 else 7.5)
    top, y = y, y + 28
    for i in items:
        s.line(20, y, right, y)
        for x, side, value in ((25, "left", i["item_no"] or ""), (45, "left", i["description"]), (203, "left", i["material"]), (261, "left", i["code"]), (319, "left", i["unit"]), (429, "right", f"{i['quantity']:.3f}".replace(".", say(".", ","))),
                               (487, "right", money(i["unit_price"])), (545, "right", money(i["gross"])), *((x, "right", money(v)) for x, v in zip((603, 661, 719), i["cuts"])), (right - 3, "right", money(i["line_total"]))):
            s.text(x, y + 10.5, value, side)
        y += 14
    s.line(20, y, right, y)
    for x in edges:
        s.line(x, top, x, y)
    s.text(487, y + 10.5, "Total", "right", True)
    for x, v in zip((545, 603, 661, 719, right - 3), (sum(i["gross"] for i in items), *(sum(i["cuts"][k] for i in items) for k in range(3)), net)):
        s.text(x, y + 10.5, money(v), "right")
    # --- the summary of the taxes
    y += 14
    s.line(20, y, right, y); s.text(420, y + 10.5, say("TAX SUMMARY", "RÉCAPITULATIF DES TAXES"), "middle", True); y += 14
    ends = [74, 134, 204, 278, 358, 438, 518, 598, 700, right]
    heads = say(["HSN Code", "Primary Value", "Taxable Value", "SGST Rate", "SGST Amount", "CGST Rate", "CGST Amount", "Total Tax", "Invoice Value"],
                ["Code SH", "Valeur nette", "Base taxable", "Taux TPS", "Montant TPS", "Taux TVQ", "Montant TVQ", "Total taxes", "Valeur facturée"])
    start = y
    s.line(74, y, right, y)
    for a, b, head in zip(ends, ends[1:], heads):
        s.text((a + b) / 2, y + 10.5, head, "middle", True, 8)
    rows = [[code, money(v), money(v), f"{str(rate).replace('.', say('.', ','))}%", money(t), f"{str(rate).replace('.', say('.', ','))}%", money(t), money(2 * t), money(v + 2 * t)] for code, (v, rate, t) in sorted(groups.items())]
    rows.append(["Total", money(net), money(net), "", money(tax / 2), "", money(tax / 2), money(tax), money(net + tax)])
    for row in rows:
        y += 14
        s.line(74, y, right, y)
        for b, value in zip(ends[1:], row):
            s.text(b - 3, y + 10.5, value, "right", row[0] == "Total")
    y += 14
    s.line(74, y, right, y)
    for x in ends:
        s.line(x, start, x, y)
    if off:
        s.text(696, y + 11, say("Round Off", "Arrondi"), "right"); s.text(right - 3, y + 11, money(abs(off)) + ("-" if off < 0 else ""), "right"); y += 14
    s.text(696, y + 11, say("Invoice Value", "Montant de la facture"), "right", True); s.text(right - 3, y + 11, money(total), "right", True)
    s.text(420, y + 28, say('"SAVE WATER. USE IT TWICE"', "« ÉCONOMISEZ L'EAU »"), "middle", True, 11); s.text(right - 60, y + 28, say("Page 1 of 1", "Page 1 sur 1"))
    keep = "item_no material description quantity unit unit_price line_total discount".split()
    found = [{k: i[k] for k in keep} for i in items]
    return s.done(), answers(found, "VALID" if currency else "INCOMPLETE", document_number=number, document_date=f"2024-{month:02d}-{day:02d}", currency=currency, net_total=net, tax_amount=tax, other_charges=off or None, gross_total=total)


def conditions(seed):
    r = random.Random(f"conditions {seed}")
    lang = r.choice(["en", "en", "fr"])
    en, s = lang == "en", Sheet(630, 480, "Helvetica")
    say = lambda a, b: a if en else b
    def money(v, places=2):
        text = f"{v:,.{places}f}"
        return text if en else text.replace(",", " ").replace(".", ",")
    number, item = str(r.randint(90000000, 90099999)), dict(item_no="10", material=f"{r.choice(['KRM', 'PLT', 'VX'])}{r.randint(10, 999)}", description=f"{r.choice(GOODS[lang])} {r.randint(1, 20):02d}", unit=say("PC", "PCE"))
    quantity, price, rate = D(r.randint(2, 60)), cents(D(r.randint(150, 9000)) / 100), D(r.choice([15, 19, 20]))
    value = quantity * price
    tax, hidden = cents(value * rate / 100), cents(D(r.randint(500, 4000)) / 100) if r.random() < 0.4 else D(0)  # a price condition that is not printed: this bill does not add up
    y0, m, d = 2013 + r.randint(0, 10), r.randint(1, 12), r.randint(13, 28)
    names = say("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec", "janv. févr. mars avr. mai juin juil. août sept. oct. nov. déc.").split()
    day = say(f"{names[m - 1]} {d}, {y0}", f"{d} {names[m - 1]} {y0}")
    s.text(10, 16, f"{r.choice(PEOPLE)}, {r.randint(2, 90)} {say('Mill Road', 'rue des Tilleuls')}, {r.choice(TOWNS[lang])}", size=7.5); s.line(10, 28, 185, 28)
    for n, text in enumerate((say("Mr.", "M."), "Robin", f"{r.randint(2, 90)} {say('Hill Street', 'rue du Lac')}", f"{r.randint(10000, 99999)} {r.choice(TOWNS[lang])}")):
        s.text(10, 43 + 13 * n, text)
    s.band(325, 8, 625, 172); s.c.roundRect(325, 480 - 172, 300, 164, 6)
    s.text(332, 27, say("Invoice", "Facture"), bold=True, size=13)
    own = [(say("Number", "Numéro"), number), ("Date", day), (say("Delivery Number", "N° de livraison"), r.randint(80000000, 80099999)), ("Date", day), (say("Order Number", "N° de commande"), r.randint(10000, 99999)), ("Date", day),
           (say("Customer Number", "N° de client"), f"ROBIN_{r.randint(100, 999)}"), (say("Our tax Number", "Notre N° de TVA"), f"{say('GB', 'FR')}{r.randint(10**8, 10**9 - 1)}")]
    for n, (label, text) in enumerate(own):
        s.text(332, 48 + 16.6 * n, label); s.text(475, 48 + 16.6 * n, text)
        if n in (0, 2, 4, 6, 7):
            s.line(325, 36.5 + 16.6 * n, 625, 36.5 + 16.6 * n)
    currency = say(r.choice(["EUR", "GBP"]), "EUR")
    s.text(535, 192, say("Currency", "Devise")); s.text(598, 192, currency)
    def head(y, *texts):
        s.band(8, y - 10, 625, y + 4)
        for x, text in texts:
            s.text(x, y, text, bold=True, size=8)
    head(209, (12, "Conditions:"))
    s.text(12, 226, say("Terms of payment", "Conditions de paiement")); s.text(155, 226, say(f"Up to {d:02d}.{m:02d}.{y0} without deduction", f"Jusqu'au {d:02d}.{m:02d}.{y0} sans déduction"))
    s.text(12, 242, say("Terms of delivery", "Conditions de livraison")); s.text(155, 242, f"CFR {r.randint(100, 999)}")
    head(264, (12, say("Weights - Volume:", "Poids - Volume :")))
    for y, label in ((281, say("Net weight:", "Poids net :")), (297, say("Gross weight:", "Poids brut :"))):
        s.text(12, y, label); s.text(155, y, f"{quantity} KG")
    head(319, (12, say("Item", "Poste")), (310, say("Item Detail", "Détail du poste")))
    s.text(12, 336, "10"); s.text(43, 336, say("Material:", "Article :")); s.text(170, 336, item["material"]); s.text(341, 336, item["description"])
    s.text(43, 352, say("Quantity:", "Quantité :")); s.text(170, 352, f"{quantity} {item['unit']}")
    s.line(8, 358, 625, 358)
    s.text(12, 373, say("Items total:", "Total des postes :")); s.text(620, 373, money(value + hidden), "right")
    s.band(8, 380, 625, 394, 0.92)
    for x, side, text in ((12, "left", say("Price Type", "Type de prix")), (155, "left", say("Tax", "Taxe")), (274, "right", say("Rate", "Taux")), (280, "left", "RU"), (312, "left", say("per", "par")), (374, "left", "CUD"), (495, "right", "Base"), (620, "right", say("Value", "Valeur"))):
        s.text(x, 389, text, side, True, 8)
    s.text(12, 405, say("Price", "Prix")); s.text(155, 405, "A1"); s.text(274, 405, money(price), "right"); s.text(280, 405, currency); s.text(318, 405, say("per", "par")); s.text(363, 405, "1", "right"); s.text(374, 405, item["unit"])
    s.text(495, 405, money(quantity, 3), "right"); s.text(620, 405, money(value), "right")
    s.text(12, 422, say("Output Tax", "TVA collectée")); s.text(155, 422, "A1"); s.text(274, 422, money(rate, 3), "right"); s.text(280, 422, "%"); s.text(495, 422, money(value), "right"); s.text(620, 422, money(tax), "right")
    s.text(12, 446, say("Final amount:", "Montant final :"), bold=True); s.text(620, 446, money(value + hidden + tax), "right", True)
    s.text(12, 469, say("Qualif. for cash discount:", "Soumis à escompte :")); s.text(620, 469, money(D(0)), "right")
    return s.done(), answers([item | dict(quantity=quantity, unit_price=price, line_total=value, discount=None)], "MATH_MISMATCH" if hidden else "VALID",
                             document_number=number, document_date=f"{y0}-{m:02d}-{d:02d}", currency=currency, net_total=value + hidden, tax_amount=tax, gross_total=value + hidden + tax)


FORMS = {"tax_summary": tax_summary, "conditions": conditions}


def make_picture(target, form, seed, width=1000):
    """Write a PDF that holds only a picture of the bill, with a dark border like a screenshot, and return the right answers."""
    pdf, right = FORMS[form](seed)
    r = random.Random(f"picture {seed}")
    page = pypdfium2.PdfDocument(pdf)[0]
    border = round(width * r.choice([0.02, 0.06]))
    image = page.render(scale=(width - 2 * border) / page.get_width()).to_pil().convert("RGB")
    whole = Image.new("RGB", (width, image.height + 2 * border), (12, 12, 12))
    whole.paste(image, (border, border))
    file = io.BytesIO()
    whole.save(file, *r.choice([("PNG",), ("JPEG",)]), **{"quality": 85})
    file.seek(0)
    size = (842, 842 * whole.height / whole.width)
    c = canvas.Canvas(str(target), pagesize=size, invariant=1)
    c.drawImage(ImageReader(file), 0, 0, *size)
    c.save()
    return right


def make_photo(pdf, target, seed, long=4032):
    """Take a made-up photo of the first page of a PDF: paper on a table, a little crooked, with a shadow and the noise of a camera.

    target: a .jpg or .png file. long: the long side of the photo in pixels, 4032 for a usual phone.
    """
    import cv2
    import numpy as np

    r, noise = random.Random(f"photo {seed}"), np.random.default_rng(seed)
    wide, high = round(long * 0.75), long
    with pypdfium2.PdfDocument(pdf) as document:
        page = document[0]
        share = r.uniform(0.75, 0.95)  # how much of the photo the paper fills
        paper = page.render(scale=share * min(wide / page.get_width(), high / page.get_height())).to_numpy()[:, :, :3].astype(np.float32)
    h, w = paper.shape[:2]
    left, top = (wide - w) * r.uniform(0.3, 0.7), (high - h) * r.uniform(0.3, 0.7)
    turn, lean = np.deg2rad(r.uniform(-3, 3)), lambda: r.uniform(-0.015, 0.015) * w  # no phone is held exactly above the paper
    corners = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    middle = corners - (w / 2, h / 2)
    placed = np.stack([middle[:, 0] * np.cos(turn) - middle[:, 1] * np.sin(turn), middle[:, 0] * np.sin(turn) + middle[:, 1] * np.cos(turn)], axis=1)
    placed = np.float32([(x + left + w / 2 + lean(), y + top + h / 2 + lean()) for x, y in placed])
    table = np.zeros((high, wide, 3), np.float32) + r.choice([(60, 85, 120), (70, 70, 75), (150, 160, 170), (35, 40, 45)])
    table += cv2.GaussianBlur(noise.normal(0, 60, (high, 1, 1)).astype(np.float32), (1, 31), 0).reshape(high, 1, 1)  # the grain of wood
    photo = cv2.warpPerspective(paper, cv2.getPerspectiveTransform(corners, placed), (wide, high), dst=table, flags=cv2.INTER_AREA, borderMode=cv2.BORDER_TRANSPARENT)
    across, down = np.meshgrid(np.linspace(0, 1, wide, dtype=np.float32), np.linspace(0, 1, high, dtype=np.float32))
    slope, dark = r.uniform(-1, 1), r.uniform(0.0, 0.4)
    photo *= (0.97 - dark * np.clip(across * slope + down * (1 - abs(slope)) + 0.2, 0, 1))[:, :, None]
    photo = cv2.GaussianBlur(photo, (0, 0), long / 4032 * r.uniform(0.6, 1.4)) + noise.normal(0, 4, photo.shape).astype(np.float32)
    picture, exif = Image.fromarray(photo.clip(0, 255).astype(np.uint8)[:, :, ::-1]), Image.Exif()
    if r.random() < 0.5:  # the phone was held on its side, and only notes it
        picture, exif[0x0112] = picture.transpose(Image.Transpose.ROTATE_90), 6
    picture.save(target, **({"quality": 85} if str(target).lower().endswith("g") and not str(target).lower().endswith(".png") else {}), exif=exif)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--first", type=int, default=1)
    parser.add_argument("--count", type=int, default=5, help="how many pictures of each form")
    parser.add_argument("--width", type=int, default=1000, help="of the picture, in pixels")
    args = parser.parse_args()
    args.folder.mkdir(parents=True, exist_ok=True)
    for form in FORMS:
        for seed in range(args.first, args.first + args.count):
            name = f"{form}_{args.width}_{seed}"
            right = make_picture(args.folder / f"{name}.pdf", form, seed, args.width)
            (args.folder / f"{name}.json").write_text(json.dumps({"trick": f"{form}_{args.width}", "documents": [right]}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
