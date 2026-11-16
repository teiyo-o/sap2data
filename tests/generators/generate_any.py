"""Make made-up bills whose layout is put together at random, with their right answers: no two look the same.

The order and the headings of the columns, frames, bands, sections, details below the names, where the facts and the totals stand,
discounts, shipping, a deposit, the words, and what is printed at the foot of the page: all of it is drawn by lot.

    python -m tests.generators.generate_any FOLDER --first 1 --count 20 [--wild]

--wild: also prices with the tax in them, totals side by side, items with only a name and an amount, headings on two lines or in two languages,
and texts beside the totals.
"""
import argparse
import json
import random
from pathlib import Path

from reportlab.pdfbase.pdfmetrics import stringWidth

from tests.generators.generate_pictures import answers, cents
from tests.generators.generate_templates import D, EIGHTH_WORK, GOODS, MONTHS, NAMES, Page, amount, plain

# {name: (English, French)}
SAY = {
    "title": (["Invoice", "INVOICE", "Tax invoice", "Sales invoice", "Bill"], ["Facture", "FACTURE", "Facture de vente"]),
    "number": (["Invoice number", "Invoice no.", "Invoice #", "Invoice No", "Number", "Reference no.", "Bill number"], ["Numéro de facture", "Facture n°", "N° de facture", "Facture no", "No facture", "Numéro"]),
    "date": (["Invoice date", "Date", "Date of issue", "Issue date", "Issued on", "Billing date"], ["Date de facture", "Date", "Date d'émission", "Date de facturation", "Émise le"]),
    "due": (["Due date", "Payment due", "Pay by"], ["Date d'échéance", "Échéance", "À payer avant le"]),
    "client": (["Customer no.", "Customer ID", "Account no."], ["N° client", "Code client", "No de client"]),
    "order": (["PO number", "Your order", "Order no."], ["N° de commande", "Votre commande", "Bon de commande"]),
    "terms": (["Terms", "Payment terms"], ["Conditions", "Modalités de paiement"]),
    "to": (["Bill to", "Billed to", "Invoice to", "Sold to", "Customer", "Client"], ["Facturé à", "Facturer à", "Client", "Vendu à", "Destinataire"]),
    "from": (["From", "Seller", "Supplier"], ["De", "Vendeur", "Émetteur"]),
    "no": (["No.", "#", "Line", "Pos."], ["N°", "Pos.", "Ligne", "#"]),
    "code": (["Code", "Item code", "SKU", "Product code", "Part no."], ["Code", "Réf.", "Référence", "Code article", "Réf. article"]),
    "name": (["Description", "Item description", "Product", "Service", "Details", "Goods and services"], ["Description", "Désignation", "Produit", "Prestation", "Libellé", "Article"]),
    "unit": (["Unit", "UOM"], ["Unité", "Unité"]),
    "quantity": (["Qty", "Quantity", "QTY", "Units"], ["Qté", "Quantité", "QTÉ"]),
    "price": (["Unit price", "Price", "Rate", "Unit cost", "Price each"], ["Prix unitaire", "Prix", "P.U.", "Prix unit. HT", "PU HT"]),
    "cut": (["Disc. %", "Discount %", "Discount"], ["Remise %", "Rem. %", "Rabais %"]),
    "rate": (["VAT %", "VAT rate", "VAT"], ["TVA %", "Taux TVA", "TVA"]),
    "total": (["Amount", "Total", "Line total", "Net amount", "Total price"], ["Montant", "Total", "Total HT", "Montant HT", "Prix total"]),
    "net": (["Subtotal", "Sub-total", "Net total", "Total excl. VAT", "Total before tax"], ["Sous-total", "Total HT", "Montant HT", "Total hors taxes"]),
    "less": (["Discount", "Discount {}"], ["Remise", "Remise {}", "Rabais"]),
    "ship": (["Shipping", "Delivery", "Shipping and handling", "Freight"], ["Frais de port", "Livraison", "Transport", "Frais de livraison"]),
    "gross": (["Total", "Total due", "Amount due", "Grand total", "Total to pay", "Invoice total", "Balance due"], ["Total TTC", "Total", "Net à payer", "Total à payer", "Montant à payer", "Montant total"]),
    "paid": (["Deposit paid", "Paid", "Payment received", "Less deposit"], ["Acompte versé", "Déjà payé", "Acompte reçu"]),
    "rest": (["Balance due", "Amount due", "Remaining balance"], ["Reste à payer", "Solde dû", "Solde à payer"]),
}
TERMS = (["30 days", "Net 30", "Due on receipt", "14 days net"], ["30 jours", "Net 30 jours", "À réception", "30 jours fin de mois"])
DETAILS = (["2 year warranty", "Colour: grey", "delivered to the site", "as agreed by phone", "Large, set of three", "for the ground floor"], ["Garantie 2 ans", "Couleur : gris", "livré sur le chantier", "selon notre entretien", "Grand, lot de trois", "pour le rez-de-chaussée"])
CHAPTERS = (["Preparation", "Main work", "Options", "Phase one", "Extras", "Materials supplied"], ["Préparation", "Travaux principaux", "Options", "Première phase", "Divers", "Matériel fourni"])
STREETS = (["Mill Road", "Queen Street", "Dock Road", "Park Avenue"], ["rue du Four", "rue de la Gare", "avenue Foch", "chemin des Prés"])
LANDS = {  # {currency: (language or None, sign, places, taxes)}
    "GBP": ("en", "£", ["Leeds LS1 4AP", "Bristol BS1 5TR"], [[("VAT", "20")]]),
    "EUR": (None, "€", (["Dublin 4, Ireland", "Cork, Ireland"], ["69003 Lyon", "44000 Nantes"]), [[("VAT", "20")]]),
    "CAD": (None, "$", (["Toronto ON M5V 2T6", "Calgary AB T2P 1A1"], ["Québec QC G1R 4P5", "Montréal QC H3A 1B9"]), None),
}


def date_text(r, lang, y, m, d):
    name = MONTHS[lang][m - 1]
    return r.choice([f"{y}-{m:02d}-{d:02d}", f"{d:02d}/{m:02d}/{y}", f"{d:02d}.{m:02d}.{y}", *([f"{name} {d}, {y}", f"{d} {name} {y}", f"{d} {name[:3]} {y}"] if lang == "en" else [f"{d} {name} {y}"] * 2)])


def wild_bill(seed, other=False):
    return bill(seed, True)


def bill(seed, wild=False):
    r = random.Random(f"any layout {seed}{' wild' if wild else ''}")
    also = lambda share: wild and r.random() < share
    currency = r.choice(list(LANDS))
    only, sign, places, taxes = LANDS[currency]
    lang = only or r.choice(["en", "fr"])
    f = lang == "fr"
    say = lambda name: r.choice(SAY[name][f])
    if isinstance(places, tuple):
        places = places[f]
    if taxes is None:
        taxes = [("TPS", "5"), ("TVQ", "9.975")] if f else [("GST", "5"), *([("PST", "7")] if r.random() < 0.4 else [])]
    else:
        taxes = [("TVA" if f else "VAT", r.choice(["20", "20", "10"]))]
    if r.random() < 0.12:
        taxes = []
    s = Page(r.choice(["Helvetica", "Helvetica", "Times-Roman"]))
    size, left, right = r.choice([8, 8.5, 9, 9.5]), r.choice([36, 42, 50, 57]), 595 - r.choice([36, 42, 50, 57])
    wide = lambda text, bold=False, z=None: stringWidth(str(text), s.fonts[bold], z or size)
    step = size + r.choice([3.5, 4.5, 6])
    accent = r.choice([(0.1, 0.1, 0.12), (0.12, 0.25, 0.5), (0.55, 0.1, 0.12), (0.05, 0.4, 0.3)])
    y0, m, d = r.randint(2021, 2027), r.randint(1, 12), r.randint(13, 28)
    number = r.choice([str(r.randint(1000, 10**7)), f"INV-{r.randint(100, 9999):05d}", f"{y0}-{r.randint(1, 999):03d}", f"F{y0 % 100}{r.randint(100, 9999)}", f"{r.choice('ABCDK')}{r.randint(10000, 999999)}", f"{y0}/{r.randint(10, 999)}"])
    seller, buyer = r.sample(NAMES, 2)
    street = lambda: f"{r.randint(2, 900)} {r.choice(STREETS[f])}"

    # --- the head of the page
    y, title, big = r.choice([50, 60, 75]), say("title"), r.choice([14, 18, 22, 26])
    inline = r.random() < 0.15  # "Invoice INV-0042" as title
    own = [seller, street(), r.choice(places), *([r.choice(["Tel. 555 010-0123", "Phone: 555 010-0123"][:2] if not f else ["Tél. 555 010-0123", "Téléphone : 555 010-0123"])] if r.random() < 0.6 else []), *(["hello@example.com"] if r.random() < 0.4 else [])]
    title_left = r.random() < 0.5
    if r.random() < 0.2:
        s.fill(0, 0, 595, y + 16, accent); colour = (1, 1, 1)
    else:
        colour = accent
    s.write(left if title_left else right, y, f"{title} {number}" if inline else title, colour, side="left" if title_left else "right", bold=r.random() < 0.8, size=big)
    beside = r.random() < 0.6  # the seller beside the title, or below it
    if beside:
        s.write(right if title_left else left, y, seller, colour, side="right" if title_left else "left", bold=True, size=12)
        top = y + 30
        for n, text in enumerate(own[1:]):
            s.write(right if title_left else left, top + n * step, text, side="right" if title_left else "left", size=size)
        own_side, y = ("right" if title_left else "left"), top
        own_end = top + len(own) * step
    else:
        y += 30
        for n, text in enumerate(own):
            s.write(left, y + n * step, text, bold=n == 0, size=size)
        own_side, own_end = "left", y + len(own) * step

    # --- the facts and the buyer
    facts = [*([] if inline else [("number", number)]), ("date", date_text(r, lang, y0, m, d))]
    extra = [("due", None), ("client", str(r.randint(100, 99999))), ("order", f"{r.choice('PQR')}{r.randint(1000, 99999)}"), ("terms", r.choice(TERMS[f]))]
    shape = r.choice(["colon", "columns", "columns", "right", "stack", "grid"])
    dates = random.Random(f"{seed}")
    keep = dates.getstate()
    facts += r.sample(extra, r.randint(0, 3 if shape in ("colon", "columns", "right") else 2))
    form = random.Random(f"date form {seed}").randrange(10**6)
    facts[0 if inline else 1] = ("date", date_text(random.Random(form), lang, y0, m, d))
    facts = [(say(name), date_text(random.Random(form), lang, y0 + (m == 12), m % 12 + 1, d) if name == "due" else value) for name, value in facts]
    if r.random() < 0.3 and not inline:
        facts[0], facts[1] = facts[1], facts[0]
    colon = r.choice([" :", " : "]).rstrip() if f else ":"
    client = [buyer, street(), r.choice(places)]
    label = say("to")
    fact_side = "left" if own_side == "right" else "right"  # the facts stand on the free side, the buyer below the seller
    y_facts = y_client = max(y, own_end + 12) if shape in ("stack", "grid") else y
    if shape in ("colon", "columns", "right"):
        x = left if fact_side == "left" else 330
        gap = max(wide(a + colon, True) for a, _ in facts) + r.choice([8, 14, 25])
        marks, strong = r.random() < 0.5, r.random() < 0.5
        for a, b in facts:
            if shape == "colon":
                s.write(x, y_facts, f"{a}{colon} {b}", size=size)
            elif shape == "columns":
                s.write(x, y_facts, a + colon * marks, bold=strong, size=size); s.write(x + gap, y_facts, b, size=size)
            else:
                edge = right if fact_side == "right" else 270
                s.write(edge - 90, y_facts, a + colon * marks, side="right", bold=strong, size=size); s.write(edge, y_facts, b, side="right", size=size)
            y_facts += step
        y_client = max(own_end, y_facts) + r.choice([10, 18])
        s.write(left, y_client, label + colon * r.randint(0, 1), accent, bold=True, size=size)
        for n, text in enumerate(client):
            s.write(left, y_client + (n + 1) * step, text, size=size)
        y = y_client + 4 * step
    else:
        s.write(left, y_client, label + colon * r.randint(0, 1), accent, bold=True, size=size)
        for n, text in enumerate(client):
            s.write(left, y_client + (n + 1) * step, text, size=size)
        y = y_client + 4 * step + 14
        part = (right - left) / len(facts)
        if shape == "grid":
            s.fill(left, y - step, right, y + 4, (0.92, 0.92, 0.92))
        for n, (a, b) in enumerate(facts):
            s.write(left + 5 + n * part, y, a, bold=True, size=size); s.write(left + 5 + n * part, y + step + 3, b, size=size)
            if shape == "grid":
                s.box(left + n * part, y - step, left + (n + 1) * part, y + step + 8)
        y += step + 10

    # --- the items
    kind = r.choice(["goods", "goods", "work"])
    stock = r.sample(GOODS if kind == "goods" else EIGHTH_WORK, 10)
    names = ["name", "quantity", "price", "total"]
    if r.random() < 0.2:
        names = ["quantity", "name", "price", "total"]
    if r.random() < 0.35:
        names.insert(0, "code")
    if r.random() < 0.3:
        names.insert(0, "no")
    if r.random() < 0.25:
        names.insert(names.index("quantity") + 1, "unit")
    if r.random() < 0.2:
        names.insert(names.index("price") + 1, "cut")
    if taxes and len(taxes) == 1 and r.random() < 0.25:
        names.insert(names.index("total"), "rate")
    simple = also(0.12)  # only names and amounts
    if simple:
        names = [name for name in names if name in ("no", "name", "total")]
    heads = {name: say(name) for name in names}
    if "quantity" in names and "unit" not in names and "cut" not in names and "rate" not in names and also(0.15):  # in two languages, one above the other
        second = {"name": ("Désignation", "Description"), "quantity": ("Quantité", "Quantity"), "price": ("Prix unitaire", "Unit price"), "total": ("Montant", "Amount"), "code": ("Code article", "Item code"), "no": ("Ligne", "Line")}
        heads = {name: second[name][f] for name in names}; second = {name: second[name][not f] for name in names}
    else:
        second = {}
        if "price" in names and also(0.2):
            second = {"price": "unitaire" if f else "price"}; heads["price"] = "Prix" if f else "Unit"
    if heads.get("rate") == heads.get("cut"):
        heads["cut"] = SAY["cut"][f][0]
    if r.random() < 0.25:
        heads = {k: v.upper() for k, v in heads.items()}
    signs, code_form = r.random() < 0.4, r.choice(["A###", "AA-####", "#####", "###-##"])
    items, rows = [], []
    for n in range(r.choice([1, 2, 3, 3, 4, 5, 6, 8, 10])):
        q = D(r.randint(1, 60)) if kind == "goods" else D(r.randint(1, 60)) / r.choice([1, 2, 4])
        p, off = D(r.randint(150, 60000)) / 100, r.choice([None, D(5), D(10), D(20)]) if "cut" in names else None
        total = cents(q * p * (100 - (off or 0)) / 100)
        item = dict(description=stock[n][0 if f else 1], quantity=q, unit_price=p, line_total=total)
        cells = {"name": item["description"], "quantity": plain(q, lang), "price": amount(p, lang, sign if signs else ""), "total": amount(total, lang, sign if signs else "")}
        if simple:
            item |= dict(quantity=None, unit_price=None)
        if "no" in names:
            item["item_no"] = cells["no"] = str(n + 1)
        if "code" in names:
            item["material"] = cells["code"] = "".join(str(r.randint(1, 9)) if c == "#" else r.choice("BCDFGHK") if c == "A" else c for c in code_form)
        if "unit" in names:
            item["unit"] = cells["unit"] = (["pcs", "box", "set"] if not f else ["pce", "bte", "lot"])[r.randrange(3)] if kind == "goods" else "h"
        if "cut" in names:
            cells["cut"] = f"{off}%" if off and "%" not in heads["cut"] else str(off) if off else r.choice(["", "0"]) if n else ""
            item["discount_percent"] = off or (D(0) if cells["cut"] else None)
        if "rate" in names:
            cells["rate"] = taxes[0][1] + ("" if "%" in heads["rate"] else "%")
        items.append(item); rows.append(cells)
    sides = {name: "left" if name in ("name", "code", "unit", "no") else r.choice(["right", "right", "right", "middle"]) for name in names}
    if r.random() < 0.7:
        sides = {name: "right" if name in ("price", "total", "quantity") else side for name, side in sides.items()}
    width = lambda name, more: max([wide(heads[name], True), wide(second.get(name, ""), True), *(wide(row[name]) for row in rows)]) + more
    need = {name: width(name, 12) for name in names}
    if need["name"] < 130:
        need["name"] = 130
    while sum(need.values()) > right - left:  # too many columns for this page
        size -= 0.5; need = {name: width(name, 10) for name in names}
    spare = right - left - sum(need.values())
    weight = {name: 3 if name == "name" else 1 for name in names}
    edges, x = {}, left
    for name in names:
        w = need[name] + spare * weight[name] / sum(weight.values())
        edges[name] = (x, x + w); x += w
    place = lambda name: {"left": edges[name][0] + 5, "right": edges[name][1] - 5, "middle": sum(edges[name]) / 2}[sides[name]]
    high = r.choice([size + 6, size + 9, size + 13])
    look = r.choice(["dark", "light", "lines", "plain", "grid", "grid dark"])
    y += r.choice([12, 20, 30])
    lift = size + 1 if second else 0
    if "dark" in look or look == "light":
        s.fill(left, y, right, y + high + lift, accent if "dark" in look else (0.9, 0.9, 0.92))
    base = lambda top: top + high / 2 + size * 0.35
    for name in names:
        s.write(place(name), base(y) + (0 if name in second else lift / 2), heads[name], (1, 1, 1) if "dark" in look else (0.1, 0.1, 0.12), side=sides[name], bold=look != "plain" or r.random() < 0.7, size=size)
        if name in second:
            s.write(place(name), base(y) + lift, second[name], (1, 1, 1) if "dark" in look else (0.1, 0.1, 0.12), side=sides[name], size=size)
    top_of_table = y
    y += high + lift
    if look in ("lines", "plain"):
        s.line(left, y, right, y)
    details, chapters = r.choice(["none", "none", "none", "all", "some"]), r.random() < 0.12 and len(items) > 2
    turn = r.randint(1, len(items) - 1) if chapters else None
    title_at, titles = left + 5 if edges["name"][0] > left else left - 1, r.sample(CHAPTERS[f], 2)
    for n, (item, row) in enumerate(zip(items, rows)):
        if chapters and n in (0, turn):
            s.fill(left, y, right, y + high, (0.95, 0.95, 0.96)); s.write(title_at, base(y), titles[n > 0], bold=True, size=size); y += high
        for name in names:
            s.write(place(name), base(y), row[name], side=sides[name], size=size)
        if details == "all" or details == "some" and r.random() < 0.4:
            text = r.choice(DETAILS[f]); small = size - r.choice([0, 1])
            s.write(place("name"), base(y) + size + 1.5, text, (0.4, 0.4, 0.4), size=small)
            item["description"] += f" {text}"; y += size + 1.5
        y += high
        if look.startswith("grid") or look == "lines":
            s.line(left, y, right, y)
    if look.startswith("grid"):
        for _ in range(r.choice([0, 0, 2, 4]) if y < 520 else 0):
            y += high; s.line(left, y, right, y)
        for x in {left, right, *(a for a, _ in edges.values())}:
            s.line(x, top_of_table, x, y)
    elif look != "lines":
        s.line(left, y + 2, right, y + 2)

    # --- the totals
    net = sum(i["line_total"] for i in items)
    less = cents(net * r.choice([5, 10]) / 100) if r.random() < 0.12 and "cut" not in names else D(0)
    ship = D(r.randint(500, 9000)) / 100 if r.random() < 0.2 else D(0)
    included = taxes and "rate" not in names and heads["price" if "price" in names else "total"] not in ("PU HT", "Prix unit. HT") and "HT" not in heads["total"].upper() and "NET" not in heads["total"].upper() and also(0.12)  # the prices have the tax in them
    if included:
        taxes, less, ship = taxes[:1] if currency != "CAD" else [("TPS/TVQ", "14.975") if f else ("HST", "13")], D(0), D(0)
    base_ = net - less + ship
    percent = lambda rate: (f"{D(rate).normalize():f}".replace(".", ",") + " %") if f else f"{D(rate).normalize():f}%"
    shown, lines, values = False, [], [cents(base_ * D(rate) / 100) for _, rate in taxes]
    if taxes or less or ship or r.random() < 0.4:
        lines.append((say("net"), net)); shown = True
    if less:
        lines.append((say("less").replace("{}", percent(str(cents(less * 100 / net).quantize(D(1))))), -less))
    if ship:
        lines.append((say("ship"), ship))
    lines += [(r.choice([a, f"{a} {percent(b)}", f"{a} ({percent(b)})"]), v) for (a, b), v in zip(taxes, values)]
    gross = base_ + sum(values)
    if included:
        inside = cents(net * D(taxes[0][1]) / (100 + D(taxes[0][1]))); name = taxes[0][0]
        lines, gross, values = [], net, [inside]
        if r.random() < 0.5:
            lines = [(r.choice(["Total HT", "Montant HT"] if f else [f"Total excl. {name}", "Net amount"]), net - inside), (f"{name} {percent(taxes[0][1])}", inside)]
    paid = cents(gross * D(r.choice(["0.3", "0.5"]))) if r.random() < 0.12 and not included else D(0)
    lines.append((r.choice(["Total TTC", "Total"]) if paid and f else "Total" if paid else say("gross"), gross))
    if paid:
        lines += [(say("paid"), -paid), (say("rest"), gross - paid)]
    if included and len(lines) == 1:
        lines.append((f"dont {taxes[0][0]} {percent(taxes[0][1])}" if f else r.choice([f"Includes {taxes[0][0]} {percent(taxes[0][1])}", f"{taxes[0][0]} {percent(taxes[0][1])} included"]), inside)); paid = D(0)
    y += r.choice([14, 22, 34])
    where, money = r.choice(["right", "right", "labels right", "left", "frame", "band"]), sign if signs or r.random() < 0.7 else ""
    if not money and currency == "CAD" or not signs and not money:
        money = sign
    span = max(wide(a, True) for a, _ in lines) + max(wide(amount(abs(v), lang, money), True) for _, v in lines) + 30
    x0 = left if where == "left" else right - max(span, r.choice([150, 190, 230]))
    x1 = x0 + max(span, 190) if where == "left" else right
    if len(lines) > 2 and not included and also(0.15):  # side by side, the names above their amounts
        part = (right - left) / len(lines)
        if max(max(wide(a, True), wide(amount(abs(v), lang, money), True)) for a, v in lines) < part - 12:
            for n, (a, v) in enumerate(lines):
                s.write(left + 5 + n * part, y + size, a, bold=True, size=size); s.write(left + 5 + n * part, y + 2 * size + 5, ("-" if v < 0 else "") + amount(abs(v), lang, money), size=size)
                s.box(left + n * part, y - 2, left + (n + 1) * part, y + 2 * size + 10)
            y, where = y + 3 * size + 10, "row"
    low = 0
    if where not in ("left", "row") and x0 - left > 190 and also(0.3):  # beside the totals
        for n, text in enumerate((["Coordonnées bancaires", "Banque du Port, compte 000123456", "Référence à rappeler : " + number] if f else ["Payment details", "Harbour Bank, account 000123456", "Please quote: " + number])):
            s.write(left, y + size + n * (step + 1), text, bold=n == 0, size=size - 1)
        low = y + size + 3 * (step + 1)
    for n, (a, v) in enumerate(lines if where != "row" else []):
        final = n == len(lines) - 1
        text = ("-" if v < 0 else "") + amount(abs(v), lang, money)
        white = where == "band" and final
        if white:
            s.fill(x0 - 4, y, x1, y + step + 4, accent)
        row = y + step * 0.5 + 2 + size * 0.35
        if where == "labels right":
            s.write(x1 - max(wide(amount(abs(v), lang, money), True) for _, v in lines) - 20, row, a + colon * (seed % 2), side="right", bold=final, size=size)
        else:
            s.write(x0 + 3, row, a, (1, 1, 1) if white else (0.1, 0.1, 0.12), bold=final, size=size)
        s.write(x1 - 5, row, text, (1, 1, 1) if white else (0.1, 0.1, 0.12), side="right", bold=final, size=size)
        if where == "frame":
            s.box(x0 - 2, y, x1, y + step + 4)
        y += step + 4

    # --- the foot of the page
    foot = [("Thank you for your business.", "Merci de votre confiance."), ("Please pay within 30 days.", "Merci de régler sous 30 jours."), ("Bank transfer: IBAN GB00 TEST 0000 0000 0000 00", "Virement : IBAN FR00 TEST 0000 0000 0000 00"),
            ("Late payments are charged 1.5% per month.", "Tout retard entraîne des intérêts de 1,5 % par mois."), ("Questions? Call 555 010-0123.", "Questions ? Appelez le 555 010-0123.")]
    y = max(y + 25, low + 10, r.choice([0, 700, 740]))
    for text in r.sample(foot, r.randint(0, 3)):
        s.write(left, y, text[f], (0.35, 0.35, 0.35), size=size - 1); y += step
    facts = dict(document_number=number, document_date=f"{y0}-{m:02d}-{d:02d}", currency=currency, gross_total=gross)
    if included:
        facts |= dict(net_total=net - inside if len(lines) > 2 else None, tax_amount=inside)
    elif not shown:
        facts |= dict(net_total=None, tax_amount=None)
    else:
        facts |= dict(net_total=net, tax_amount=sum(values) if taxes else None)
    return s.done(), answers(items, "VALID", other_charges=(ship - less) if ship or less else None, **facts)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--first", type=int, default=1)
    parser.add_argument("--count", type=int, default=20)
    parser.add_argument("--wild", action="store_true", help="also rarer forms, such as prices with the tax in them and totals side by side")
    args = parser.parse_args()
    args.folder.mkdir(parents=True, exist_ok=True)
    for seed in range(args.first, args.first + args.count):
        pdf, right = bill(seed, args.wild)
        (args.folder / f"any_{seed}.pdf").write_bytes(pdf)
        (args.folder / f"any_{seed}.json").write_text(json.dumps({"trick": "any", "documents": [right]}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
