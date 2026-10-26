"""Make made-up bills in four layouts that people download as a template and fill in, with their right answers.

"banner": dark bands with white text, "Invoice N 1234567", empty rows below the items, the total in a band.
"legal": the French form with everything the law asks for: two framed addresses, a discount and a tax rate per line, and a second table that sums up the taxes.
"letterhead": a black head with white text, items without quantity and price, TPS and TVQ.
"freelance": every label in French and English, values below their labels, often no tax at all.

    python -m tests.generators.generate_templates FOLDER --first 1 --count 20 [--words 0..3]

--words: 0 are the usual words. 1, 2 and 3 are other words, fonts and details, each used to test the program on what it was not fixed with.
"""
import argparse
import json
import random
from decimal import Decimal
from pathlib import Path

from tests.generators.generate_pictures import Sheet, answers, cents

D = Decimal
MONTHS = {"en": "January February March April May June July August September October November December".split(), "fr": "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()}
SHORT = {"en": "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split(), "fr": "JANV FÉVR MARS AVR MAI JUIN JUIL AOÛT SEPT OCT NOV DÉC".split()}
WORK = [("Création de logo", "Logo design"), ("Développement web", "Web development"), ("Relecture de textes", "Proofreading"), ("Séance photo", "Photo session"), ("Traduction du site", "Website translation"),
        ("Conseil en gestion", "Business advice"), ("Montage vidéo", "Video editing"), ("Entretien du jardin", "Garden care"), ("Réparation de vélo", "Bicycle repair"), ("Cours de piano", "Piano lessons"),
        ("Peinture des volets", "Shutter painting"), ("Livraison à domicile", "Home delivery")]
OTHER_WORK = [("Nettoyage de bureaux", "Office cleaning"), ("Location de salle", "Room rental"), ("Pose de carrelage", "Tile laying"), ("Dépannage à distance", "Remote support"), ("Mise en page du rapport", "Report layout"),
              ("Garde d'animaux", "Pet sitting"), ("Accord de guitare", "Guitar tuning"), ("Impression d'affiches", "Poster printing"), ("Tonte de pelouse", "Lawn mowing"), ("Révision de chaudière", "Boiler service")]
NAMES = ["Camille Laurent", "Robin Perry", "Atelier Verdier", "Marlowe Studio", "Noa Tremblay", "Kit Harper", "Maison Aubry", "Fernwood Works"]


THIRD_WORK = [("Lavage de vitres", "Window cleaning"), ("Garde d'enfants", "Babysitting"), ("Installation du réseau", "Network setup"), ("Rédaction d'articles", "Article writing"), ("Coupe de bois", "Wood cutting"),
              ("Déménagement", "Moving help"), ("Leçon de natation", "Swimming lesson"), ("Pose de papier peint", "Wallpaper hanging"), ("Enregistrement sonore", "Sound recording"), ("Taille de haies", "Hedge trimming")]
# A third way to say it, for each text of a layout. "{}" is what follows the label
THIRD = {
    "Invoice Nr. {}": ["Invoice ID: {}", "Bill No. {}", "Invoice Ref. {}"], "Inv. No {}": ["INVOICE NO: {}", "Invoice no.: {}"], "Invoice number {}": ["Tax invoice no. {}", "Invoice Number: {}"],
    "Facture n. {}": ["Facture numéro {}", "FACTURE N° : {}"], "Facture nº {}": ["Réf. facture : {}", "Facture N°{}"], "N° facture {}": ["Numéro de la facture : {}", "No. de facture {}"],
    "Seller": ["Issued by", "Supplier"], "Billed to": ["Invoice to", "Prepared for"], "Vendeur": ["Prestataire", "Émis par"], "Destinataire": ["À l'attention de", "Facture à"],
    "Item": ["Services", "Work done"], "Price": ["Unit cost", "Hourly rate"], "Hours": ["Units", "Quantity"], "Tarif": ["Prix unit.", "Prix HT"], "Heures": ["Nb", "Quantité"], "Montant": ["Total ligne", "Somme"], "Amount": ["Line total", "Sum"],
    "Sub Total": ["Total excl. tax", "Total net"], "Net amount": ["Net total", "Total (excl. VAT)"], "Montant HT": ["Total hors taxes", "Total net HT"], "Sales tax": ["Tax amount", "Taxes"], "Taxes": ["Montant de la TVA", "Total TVA"],
    "Total Due": ["Grand Total", "Please pay"], "Amount due": ["Amount payable", "Total incl. tax"], "Total TTC": ["Montant total TTC", "Total général"], "Net à payer": ["Reste à payer", "Montant à régler"],
    "Date d'émission :": ["Date de la facture :", "Facturé le :"], "N° de facture :": ["Facture N° :", "Numéro :"], "Commande du :": ["Date commande :"], "Votre commande :": ["Bon de commande :", "N° de commande :"], "Émise le :": ["Date :", "Établie le :"],
    "Numéro de facture :": ["N° facture :", "Réf. facture :"], "Facturé à :": ["Client :", "Adresse du client :"], "Désignation": ["Libellé", "Nature de la prestation"], "Qté": ["Qté.", "Nombre"], "PU HT": ["P.U. HT", "Prix U. HT"], "Remise %": ["Rabais", "Réduction"],
    "Total HT": ["Montant net HT", "Prix HT"], "TVA %": ["TVA", "Taux"], "Produit ou service": ["Prestations", "Description de l'article"], "Taux": ["Taux de taxe", "TVA (%)"], "Base HT": ["Montant hors taxe", "Total HT"], "TVA": ["Montant de TVA", "Taxe"], "TTC": ["Total TTC", "Montant total"],
    "Invoice no.": ["Invoice", "Inv. #"], "No.": ["Nº", "Invoice #"], "No de facture": ["Facture n°", "N° fact."], "N°": ["Facture", "Nº"], "Total before tax": ["Net total", "Taxable amount"], "Total avant taxes": ["Total partiel", "Montant taxable"], "Montant avant taxes": ["Sous total", "Total hors taxes"],
    "Total due": ["Total payable", "Amount owing"], "Balance due": ["Invoice total", "TOTAL (CAD)"], "Total à payer": ["Montant total", "Grand total"], "Solde dû": ["Montant dû", "Total de la facture"],
    "PRESTATION": ["TRAVAIL EFFECTUÉ"], "QUANTITÉ": ["QTÉ"], "TARIF": ["PRIX"], "TOTAL": ["SOMME"], "TAUX": ["PRIX UNITAIRE"], "Date de facture / Invoice date": ["Date de la facture / Date of invoice"], "Émise le / Issued on :": ["Facture du / Invoice of :", "Date :"],
}

FOURTH_WORK = [("Ramonage de cheminée", "Chimney sweeping"), ("Cours de cuisine", "Cooking class"), ("Pose de parquet", "Floor fitting"), ("Animation de soirée", "Event hosting"), ("Sous-titrage de films", "Film subtitling"),
               ("Aide aux devoirs", "Homework help"), ("Plomberie d'urgence", "Emergency plumbing"), ("Retouche de vêtements", "Clothes alterations"), ("Déneigement", "Snow clearing"), ("Audit de sécurité", "Security check")]
FOURTH = {
    "Invoice Nr. {}": ["Invoice Code: {}", "Our invoice no. {}"], "Inv. No {}": ["Bill Number {}", "INV# {}"], "Invoice number {}": ["Document no. {}", "Invoice - {}"],
    "Facture n. {}": ["Facture : {}", "Notre facture n° {}"], "Facture nº {}": ["FACT N° {}", "Numéro de document : {}"], "N° facture {}": ["Facture num. {}", "Facture #{}"],
    "Seller": ["Service provider", "Contractor"], "Billed to": ["Sold to", "Customer"], "Vendeur": ["Fournisseur", "Entreprise"], "Destinataire": ["Vendu à", "Adressé à"],
    "Item": ["Task", "Product / Service"], "Price": ["Price each", "Price/Unit"], "Hours": ["No. of units", "Count"], "Tarif": ["Prix à l'unité", "Taux horaire"], "Heures": ["Nbre", "Nb d'heures"], "Montant": ["Total HT", "Sous-total"], "Amount": ["Subtotal", "Extended price"],
    "Sub Total": ["Total before VAT", "Amount before tax"], "Net amount": ["Total exclusive of tax", "Taxable total"], "Montant HT": ["Total H.T.", "Montant hors taxes"], "Sales tax": ["Total tax", "Tax due"], "Taxes": ["T.V.A.", "Total des taxes"],
    "Total Due": ["Final total", "To pay"], "Amount due": ["Total inc. VAT", "Invoice amount"], "Total TTC": ["Total T.T.C.", "Total net à payer"], "Net à payer": ["Somme à payer", "Total toutes taxes comprises"],
    "Date d'émission :": ["Date d'établissement :", "Facture du :"], "N° de facture :": ["Facture numéro :", "Document n° :"], "Commande du :": ["Commandé le :"], "Votre commande :": ["Votre référence :", "PO n° :"], "Émise le :": ["Créée le :", "Le :"],
    "Numéro de facture :": ["Facture :", "No facture :"], "Facturé à :": ["Destinataire :", "Adressé à :"], "Désignation": ["Intitulé", "Détail"], "Qté": ["Quant.", "Q."], "PU HT": ["Prix unit. HT", "Tarif HT"], "Remise %": ["Rem. %", "% remise"],
    "Total HT": ["Montant H.T.", "Net HT"], "TVA %": ["% TVA", "T.V.A."], "Produit ou service": ["Articles / services", "Objet"], "Taux": ["T.V.A. %", "Taux applicable"], "Base HT": ["Base", "Base imposable"], "TVA": ["T.V.A.", "Montant taxe"], "TTC": ["Montant T.T.C.", "Total avec TVA"],
    "Invoice no.": ["Bill no.", "Reference"], "No.": ["Invoice num", "Document no."], "No de facture": ["Facture num.", "Référence"], "N°": ["N° de document", "Num."], "Total before tax": ["Subtotal before taxes", "Sum"], "Total avant taxes": ["Total avant TPS/TVQ", "Somme"], "Montant avant taxes": ["Sous-total avant taxes", "Total net"],
    "Total due": ["Balance to pay", "Final amount"], "Balance due": ["Total with tax", "Pay this amount"], "Total à payer": ["Montant dû", "Total avec taxes"], "Solde dû": ["Solde à payer", "Total taxes incluses"],
    "PRESTATION": ["MISSION"], "QUANTITÉ": ["NB"], "TARIF": ["PRIX UNIT."], "TOTAL": ["SOMME"], "TAUX": ["TARIF HORAIRE"], "Date de facture / Invoice date": ["Date du document / Document date"], "Émise le / Issued on :": ["Fait le / Made on :", "Date de création / Creation date :"],
}


class Page(Sheet):
    """A sheet with colours."""
    swap, words = None, {}

    def __init__(self, font):
        super().__init__(595, 842, font)

    def reword(self, value):
        """Another way to say it. The same label is always replaced by the same one on a page."""
        for old, new in self.words.items():
            before, after = old.split("{}") if "{}" in old else (old, "")
            if value == old or "{}" in old and value.startswith(before) and value[len(before):].strip("0123456789") == "":
                return self.swap.setdefault(old, self.choose(new)).replace("{}", value[len(before):])
        return value

    def write(self, x, y, value, colour=(0.1, 0.1, 0.12), **more):
        if self.swap is not None:
            value = self.reword(value)
            room = more.pop("room", None)
            while room and self.c.stringWidth(value, self.fonts[more.get("bold", False)], more.get("size", 9)) > room:
                more["size"] = more.get("size", 9) - 0.5
        more.pop("room", None)
        self.c.setFillColorRGB(*colour)
        self.text(x, y, value, **more)
        self.c.setFillColorRGB(0, 0, 0)

    def fill(self, x0, y0, x1, y1, colour):
        self.c.setFillColorRGB(*colour)
        self.c.rect(x0, self.high - y1, x1 - x0, y1 - y0, stroke=0, fill=1)
        self.c.setFillColorRGB(0, 0, 0)

    def box(self, x0, y0, x1, y1):
        self.c.setLineWidth(1)
        self.c.rect(x0, self.high - y1, x1 - x0, y1 - y0)


def amount(value, lang, sign="", places=2):
    text = f"{value:,.{places}f}"
    if lang == "fr":
        text = text.replace(",", " ").replace(".", ",")
        return f"{text} {sign}".strip()
    return f"{sign}{text}"


def plain(value, lang):
    text = f"{value.normalize():f}"
    return text.replace(".", ",") if lang == "fr" else text


def start(form, seed, other):
    r = random.Random(f"{form} {seed} {other}")
    names = (WORK, OTHER_WORK, THIRD_WORK, FOURTH_WORK)[int(other)]
    result = r, r.sample(names, len(names)), (r.randint(2021, 2027), r.randint(1, 12), r.randint(13, 28)), r.choice([["Helvetica"], ["Helvetica", "Times-Roman"], ["Courier", "Times-Roman", "Helvetica"]][min(2, int(other))])
    Page.words = FOURTH if other == 3 else THIRD
    Page.swap, Page.choose = {} if other > 1 else None, staticmethod(random.Random(f"words {form} {seed}").choice)
    return result


def banner(seed, other=False):
    r, work, (y0, m, d), font = start("banner", seed, other)
    lang = r.choice(["en", "en", "fr"])
    en, s = lang == "en", Page(font)
    dark, white, loud = r.choice([(0.08, 0.1, 0.32), (0.1, 0.3, 0.25), (0.15, 0.15, 0.15)]), (1, 1, 1), (0.85, 0.12, 0.16)
    say = lambda a, b: a if en else b
    pick = lambda usual, unusual: r.choice(unusual if other else usual)
    sign, currency, place = r.choice([("$", "USD", "Austin, TX 73301"), ("$", "CAD", "Toronto, ON M5V 2T6"), ("$", None, "City, State"), ("£", "GBP", "Leeds"), ("€", "EUR", "Dublin")] if en else
                                     [("€", "EUR", "69003 Lyon"), ("$", "CAD", "Montréal QC H2X 1Y4"), ("$", None, "Ville"), ("€", "EUR", "Rennes")])
    number, colour = str(r.randint(10**5, 10**7)), dark
    s.fill(42, 38, 58, 54, loud); s.write(66, 53, "logo", dark, bold=True, size=18); s.write(553, 54, say("INVOICE", "FACTURE"), loud, side="right", bold=True, size=20)
    s.write(44, 98, pick(say(["Invoice N {}", "Invoice No. {}", "Invoice # {}"], ["Facture N° {}", "Facture N {}", "Facture no {}"]), say(["Invoice Nr. {}", "Inv. No {}", "Invoice number {}"], ["Facture n. {}", "Facture nº {}", "N° facture {}"])).format(number))
    end = "th" if d < 21 or 23 < d else ["st", "nd", "rd"][d - 21]
    word = MONTHS[lang][m - 1]
    s.write(44, 118, pick(say([f"{word}. {d}{end}, {y0}", f"{word} {d}, {y0}", f"{word} {d}{end}, {y0}"], [f"{d} {word} {y0}", f"Le {d} {word} {y0}"]),
                          say([f"{d}{end} of {word} {y0}", f"{d} {word}, {y0}", f"{word[:3]}. {d}{end} {y0}"], [f"{word.capitalize()} {d}, {y0}", f"{d} {word[:4] if len(word) > 5 else word}. {y0}".replace("mai.", "mai").replace("mars.", "mars").replace("août.", "août").replace("juin.", "juin")])))
    people = r.sample(NAMES, 2)
    for x, label, name in ((42, pick(say(["Bill From"], ["Émetteur"]), say(["From", "Seller"], ["De", "Vendeur"])), people[0]), (318, pick(say(["Bill to"], ["Facturer à"]), say(["Billed to", "Client"], ["Client", "Destinataire"])), people[1])):
        s.fill(x, 146, x + 225, 163, colour); s.write(x + 10, 158, label, white, bold=True)
        for n, text in enumerate((name, f"{r.randint(2, 980)} {say('Mill Street', 'rue du Moulin')}, {place}", "+00 000 000 000")):
            s.write(x + 12, 180 + 14 * n, text, size=9)
    # --- the items
    s.fill(42, 240, 553, 258, colour)
    heads = pick([say(["Description", "Rate", "Qty", "Total"], ["Description", "Prix", "Qté", "Total"])], [say(["Item", "Price", "Hours", "Amount"], ["Désignation", "Tarif", "Heures", "Montant"])])
    for x, side, head in zip((52, 386, 450, 540), ("left", "right", "right", "right"), heads):
        s.write(x, 253, head, white, side=side, bold=True)
    items, y = [], 258
    for n in range(r.randint(1, 7)):
        price, quantity = D(r.randint(5, 900)) if r.random() < 0.6 else D(r.randint(500, 90000)) / 100, D(r.randint(1, 20)) if r.random() < 0.8 else D(r.randint(1, 30)) / 2
        name = work[n][0 if lang == "fr" else 1]
        items.append(dict(description=name, quantity=quantity, unit_price=price, line_total=cents(price * quantity)))
        s.write(54, y + 17, name)
        s.write(386, y + 17, amount(price, lang, places=0 if price == int(price) else 2), side="right"); s.write(450, y + 17, plain(quantity, lang), side="right"); s.write(540, y + 17, amount(items[-1]["line_total"], lang, sign), side="right")
        y += 25; s.line(42, y, 553, y)
    for _ in range(r.randint(0, 3)):  # rows that nobody filled in
        y += 25; s.line(42, y, 553, y)
    # --- the totals
    net, rate = sum(i["line_total"] for i in items), r.choice([D(5), D(10), D(20), D("7.5"), None])
    tax = cents(net * rate / 100) if rate is not None else D(0)
    y += 28
    s.write(400, y, pick(say(["Subtotal"], ["Sous-total"]), say(["Sub Total", "Net amount"], ["Total HT", "Montant HT"])), bold=True, room=80); s.write(540, y, amount(net, lang, sign), side="right")
    s.write(400, y + 15, pick(say(["Tax"], ["Taxe", "TVA"]), say(["VAT", "Sales tax"], ["TVA", "Taxes"])), bold=True, room=80); s.write(540, y + 15, amount(tax, lang, sign), side="right")
    s.fill(385, y + 27, 553, y + 44, colour); s.write(400, y + 39, pick(say(["Total"], ["Total"]), say(["Total Due", "Amount due"], ["Total TTC", "Net à payer"])), white, bold=True, room=80); s.write(540, y + 39, amount(net + tax, lang, sign), white, side="right", bold=True)
    s.fill(42, y - 2, 267, y + 15, colour); s.write(52, y + 10, say("Payment Info", "Informations de paiement"), white, bold=True)
    s.write(52, y + 30, say("Bank Account", "Compte bancaire")); s.write(52, y + 43, f"ER{r.randint(10000, 99999)} {r.randint(10000, 99999)} {r.randint(10000, 99999)}")
    s.write(44, y + 88, say("Thank you!", "Merci !"), loud, bold=True, size=17); s.write(44, y + 112, say("Terms and conditions", "Conditions générales"), bold=True)
    for n, text in enumerate(say([f"Please pay within {r.choice([14, 30, 45])} days. Goods stay our property until they are paid in full.", "The total of this invoice is due without deduction."],
                                 [f"Paiement sous {r.choice([14, 30, 45])} jours. Les biens restent notre propriété jusqu'au paiement complet.", "Le total de cette facture est dû sans escompte."])):
        s.write(44, y + 125 + 11 * n, text, size=8)
    return s.done(), answers(items, "VALID" if currency else "INCOMPLETE", document_number=number, document_date=f"{y0}-{m:02d}-{d:02d}", currency=currency, net_total=net, tax_amount=tax, gross_total=net + tax)


def legal(seed, other=False):
    r, work, (y0, m, d), font = start("legal", seed, other)
    s, blue, soft = Page(font), (0.2, 0.4, 0.75), (0.85, 0.89, 0.96)
    both = r.random() < 0.5  # with an English explanation of every label
    sign, exempt = r.choice(["", "€"]), r.random() < 0.2
    money = lambda v: amount(v, "fr", sign)
    pick = lambda usual, unusual: r.choice(unusual if other else usual)
    names = r.sample(NAMES, 2)
    for n, text in enumerate((names[0], f"{r.randint(2, 90)} rue des Tilleuls", f"{r.randint(10000, 95999)} {r.choice(['Lyon', 'Rennes', 'Dijon'])}", f"N° TVA : FR{r.randint(10**10, 10**11 - 1)}")):
        s.write(42, 44 + 13 * n, text)
    number, order = pick([f"F{y0}-{r.randint(1, 999):03d}", str(r.randint(1000, 99999)), f"FA{r.randint(10000, 99999)}"], [f"{y0}/{r.randint(1, 999):03d}", f"FAC-{r.randint(1000, 9999)}"]), f"CMD-{r.randint(100, 9999)}"
    before = (m - 2) % 12 + 1, y0 - (m == 1)
    labels = pick([["Date facture :", "Facture n° :", "Date de commande :", "Référence de commande :"]], [["Date d'émission :", "N° de facture :", "Commande du :", "Votre commande :"], ["Émise le :", "Numéro de facture :", "Date de la commande :", "Réf. commande :"]])
    for n, (label, value) in enumerate(zip(labels, (f"{d:02d}/{m:02d}/{y0}", number, f"{r.randint(13, 28)}/{before[0]:02d}/{before[1]}", order))):
        label = s.reword(label) if other > 1 else label
        s.write(42, 118 + 14 * n, label); s.write(46 + s.c.stringWidth(label, font, 9), 118 + 14 * n, value)
    for x, label in ((220, "Adresse de livraison :"), (400, pick(["Adresse de facturation :"], ["Facturé à :"]))):
        s.box(x, 108, x + 150, 178); s.fill(x + 0.5, 108.5, x + 149.5, 122, soft); s.write(x + 75, 118, label, side="middle", bold=True)
        s.write(x + 75, 136, names[1], side="middle"); s.write(x + 75, 149, f"{r.randint(2, 90)} rue du Lac", side="middle"); s.write(x + 75, 162, f"{r.randint(10000, 95999)} {r.choice(['Nantes', 'Lille'])}", side="middle")
    s.write(297, 222, "FACTURE (invoice)" if both else "FACTURE", side="middle", bold=True, size=15)
    # --- the items
    edges = [42, 230, 285, 357, 412, 484, 553]
    heads = pick([["Article", "Quantité", "Prix unitaire", "Remises", "Prix total", "Taux de TVA"]], [["Désignation", "Qté", "PU HT", "Remise %", "Total HT", "TVA %"], ["Produit ou service", "Quantité", "Prix unitaire HT", "Remise", "Montant HT", "Taux TVA"]])
    small = ["(product or service)", "(quantity)", "(price per unit)", "(discount rate)", "(total price)", "(VAT rate)"]
    high = 34 if both else 20
    s.fill(42, 245, 553, 245 + high, soft)
    for a, b, head, hint in zip(edges, edges[1:], heads, small):
        s.write((a + b) / 2, 258, head, side="middle", bold=True, size=8.5)
        if both:
            s.write((a + b) / 2, 271, hint, blue, side="middle", size=7)
    s.line(42, 245, 553, 245)
    items, groups, y = [], {}, 245 + high
    for n in range(r.randint(1, 5)):
        quantity, price, off, rate = D(r.randint(1, 40)), D(r.randint(200, 60000)) / 100, r.choice([None, None, D(5), D(10)]), r.choice([D("5.5"), D(10), D(20), D(20)])
        total = cents(quantity * price * (100 - (off or 0)) / 100)
        items.append(dict(description=work[n][0], quantity=quantity, unit_price=price, discount_percent=off, line_total=total))
        groups[rate] = groups.get(rate, 0) + total
        s.line(42, y, 553, y)
        s.write(48, y + 14, work[n][0]); s.write(257, y + 14, plain(quantity, "fr"), side="middle"); s.write(353, y + 14, money(price), side="right")
        if off:
            s.write(384, y + 14, f"{plain(off, 'fr')} %", side="middle")
        s.write(480, y + 14, money(total), side="right"); s.write(518, y + 14, "0 %" if exempt else f"{plain(rate, 'fr')} %", side="middle")
        y += 20
    s.line(42, y, 553, y)
    net = sum(groups.values())
    for x in edges:
        s.line(x, 245, x, y + (18 if x in (412, 484) else 0))
    s.fill(355, y + 0.5, 411.5, y + 18, soft); s.box(355, y, 484, y + 18); title = pick(["TOTAL"], ["TOTAL HT", "Total"]); s.write(383, y + 12, title, side="middle", bold=True); s.write(480, y + 12, money(net), side="right", bold=True)
    y += 44
    # --- the taxes
    tax = D(0)
    if exempt:
        s.write(297, y, "TVA non applicable, art. 293 B du CGI", side="middle")
    else:
        ends = [255, 330, 405, 480, 553]
        s.fill(255, y, 553, y + high, soft); start_y = y
        for a, b, head, hint in zip(ends, ends[1:], pick([["TAUX DE TVA", "BASE HT", "MONTANT TVA", "MONTANT TTC"]], [["Taux", "Base HT", "TVA", "TTC"], ["Taux TVA", "Montant HT", "Montant TVA", "Montant TTC"]]), ["(VAT rate)", "(without VAT)", "(VAT amount)", "(incl. VAT)"]):
            s.write((a + b) / 2, y + 13, head, side="middle", bold=True, size=8.5)
            if both:
                s.write((a + b) / 2, y + 26, hint, blue, side="middle", size=7)
        s.line(255, y, 553, y); y += high
        for rate in (D("5.5"), D(10), D(20)):
            s.line(255, y, 553, y); s.write(292, y + 12, f"{plain(rate, 'fr')}%", side="middle")
            if rate in groups:
                part = cents(groups[rate] * rate / 100); tax += part
                for x, v in zip((401, 476, 549), (groups[rate], part, groups[rate] + part)):
                    s.write(x, y + 12, money(v), side="right")
            y += 17
        for x in ends:
            s.line(x, start_y, x, y + (17 if x > 330 else 0))
        gross = net + tax
        s.line(255, y, 553, y); s.write(367, y + 12, "TOTAL", side="middle", bold=True); s.write(476, y + 12, money(tax), side="right", bold=True); s.write(549, y + 12, money(gross), side="right", bold=True); s.line(330, y + 17, 553, y + 17)
    y += 60
    for n, text in enumerate((f"SARL au capital de : {r.choice(['1 000', '10 000', '7 500'])} €", f"SIRET n° : {r.randint(100, 999)} {r.randint(100, 999)} {r.randint(100, 999)} 000{r.randint(10, 99)}", f"Code APE : {r.randint(1000, 9999)}Z", f"RCS n° : {r.randint(100, 999)} {r.randint(100, 999)} {r.randint(100, 999)}", "",
                              f"Règlement par {r.choice(['chèque', 'virement', 'carte bleue'])} au {r.randint(13, 28)}/{m % 12 + 1:02d}/{y0 + (m == 12)}", "Aucun escompte ne pourra être déduit", "Pénalité de retard de 10 %", "Indemnité forfaitaire pour frais de recouvrement : 40 €")):
        s.write(42, y + 13 * n, text)
    return s.done(), answers(items, "VALID", document_number=number, document_date=f"{y0}-{m:02d}-{d:02d}", currency="EUR",
                             **(dict(net_total=net, tax_amount=tax, gross_total=gross) if not exempt else dict(net_total=net, tax_amount=None, gross_total=None) if "HT" in title else dict(net_total=None, tax_amount=None, gross_total=net)))


def letterhead(seed, other=False):
    r, work, (y0, m, d), font = start("letterhead", seed, other)
    lang = r.choice(["fr", "fr", "en"])
    en, s = lang == "en", Page(font)
    say = lambda a, b: a if en else b
    pick = lambda usual, unusual: r.choice(unusual if other else usual)
    white, gold = (1, 1, 1), r.choice([(0.66, 0.53, 0.32), (0.3, 0.45, 0.5)])
    names, number = r.sample(NAMES, 2), pick([str(r.randint(10**5, 10**9)), f"{y0}-{r.randint(1, 400):03d}"], [f"QC{r.randint(1000, 9999)}", str(r.randint(100, 999))])
    s.fill(0, 0, 595, 170, (0, 0, 0))
    s.write(50, 88, say("Your logo here", "Votre logo ici"), white, bold=True, size=8); s.write(150, 72, names[0], gold, bold=True, size=13)
    for n, text in enumerate((f"{r.randint(2, 900)} {say('Lake Street', 'rue du Lac')}", say("Toronto ON M5V 2T6", "Québec QC G1R 4P5"), "bonjour@example.com", "555 010-0199")):
        s.write(150, 96 + 13 * n, text, white, size=8.5)
    s.write(385, 76, say("Invoice", "Facture"), gold, size=20)
    date = pick([f"{y0}-{m:02d}-{d:02d}", say(f"{MONTHS['en'][m - 1]} {d}, {y0}", f"{d} {MONTHS['fr'][m - 1]} {y0}")], [say(f"{d}-{SHORT['en'][m - 1].title()}-{y0}", f"{d:02d}-{m:02d}-{y0}"), f"{y0}/{m:02d}/{d:02d}"])
    for y, label, value in ((98, pick(say(["Number"], ["Numéro"]), say(["Invoice no.", "No."], ["No de facture", "N°"])), number), (124, "Date", date)):
        s.write(385, y, label, white, room=60); s.write(450, y, value, white, bold=y == 98, size=10)
    for x, label, name in ((55, pick(say(["Billed by"], ["Facturé par"]), say(["From"], ["De"])), names[0]), (385, pick(say(["Billed to"], ["Facturé à"]), say(["To"], ["À"])), names[1])):
        s.write(x, 200, label, bold=True); s.write(x, 213, name); s.write(x, 226, f"{r.randint(2, 90)} {say('Hill Road', 'rue des Pins')}")
    s.fill(52, 270, 543, 288, gold); s.write(230, 283, "Description", white, side="middle", bold=True); s.write(505, 283, pick(["Total"], say(["Amount"], ["Montant"])), white, side="middle", bold=True)
    items, y = [], 288
    for n in range(max(5, count := r.randint(1, 6))):
        if n % 2:
            s.fill(52, y, 543, y + 17, (0.93, 0.93, 0.93))
        if n < count:
            items.append(dict(description=work[n][1 if en else 0], quantity=None, unit_price=None, line_total=D(r.randint(1000, 90000)) / r.choice([10, 100])))
            items[-1]["line_total"] = cents(items[-1]["line_total"])
            s.write(56, y + 12, items[-1]["description"]); s.write(538, y + 12, amount(items[-1]["line_total"], lang, "$"), side="right")
        y += 17
    net = sum(i["line_total"] for i in items)
    ids = f"{r.randint(10**8, 10**9 - 1)} RT0001", f"{r.randint(10**9, 10**10 - 1)} TQ0001"
    rates = [(f"GST ({ids[0]})" if r.random() < 0.6 else "GST 5%", D(5))] if en and r.random() < 0.3 else [(f"HST ({ids[0]})", D(13))] if en else [(pick([f"TPS ({ids[0]})", "TPS 5 %"], [f"TPS 5 % ({ids[0]})", f"T.P.S. {ids[0]}"]), D(5)), (pick([f"TVQ ({ids[1]})", "TVQ 9,975 %"], [f"TVQ 9,975 % ({ids[1]})", f"T.V.Q. {ids[1]}"]), D("9.975"))]
    taxes = [cents(net * rate / 100) for _, rate in rates]
    rows = [(pick(say(["Subtotal"], ["Sous-total"]), say(["Total before tax"], ["Total avant taxes", "Montant avant taxes"])), net), *((label, v) for (label, _), v in zip(rates, taxes)), (pick(["Total"], say(["Total due", "Balance due"], ["Total à payer", "Solde dû"])), net + sum(taxes))]
    y += 24
    for n, (label, value) in enumerate(rows):
        s.write(465, y + 13 * n, label, side="right"); s.write(538, y + 13 * n, amount(value, lang, "$"), side="right", bold=n == len(rows) - 1)
    y += 100
    s.write(55, y, say("Payment terms", "Modalités de paiement"), gold, bold=True, size=11)
    for n, text in enumerate(say((f"Due in {r.choice([15, 30])} days", "By transfer to pay@example.com"), (f"Payable dans {r.choice([15, 30])} jours", "Par virement Interac à payer@example.com"))):
        s.write(55, y + 14 + 12 * n, text)
    s.write(55, y + 56, say("Thank you for your trust!", "Merci pour votre confiance !"), gold, size=8)
    return s.done(), answers(items, "VALID", document_number=number, document_date=f"{y0}-{m:02d}-{d:02d}", currency="CAD", net_total=net, tax_amount=sum(taxes), gross_total=net + sum(taxes))


def freelance(seed, other=False):
    r, work, (y0, m, d), font = start("freelance", seed, other)
    s, violet, lime = Page(font), (0.35, 0.3, 0.85), (0.8, 0.9, 0.3)
    pick = lambda usual, unusual: r.choice(unusual if other else usual)
    number, names = str(r.randint(10**4, 10**12)), r.sample(NAMES, 2)
    s.write(42, 58, pick(["Facture/Invoice"], ["Invoice / Facture", "FACTURE - INVOICE"]), bold=True, size=26); s.write(42, 78, pick([f"#{number}"], [f"N° {number}", f"# {number}"]), size=11)
    for n, text in enumerate((names[0], "bonjour@example.com", "+33 6 11 11 11 11", "France", f"SIRET {r.randint(100, 999)} {r.randint(100, 999)} {r.randint(100, 999)} 000{r.randint(10, 99)}")):
        s.write(50, 112 + 13 * n, text, bold=n == 0)
    s.write(545, 112, names[1], side="right", bold=True); s.write(545, 125, f"{r.randint(2, 90)} rue du Port", side="right"); s.write(545, 138, f"{r.randint(10000, 95999)} Nantes", side="right")
    due, y1 = m % 12 + 1, y0 + (m == 12)
    twice = lambda day, month, year: pick([f"{day} {SHORT['fr'][month - 1]}/{SHORT['en'][month - 1]} {year}"] if SHORT["fr"][month - 1] != SHORT["en"][month - 1] else [f"{day} {SHORT['fr'][month - 1]} {year}"],
                                         [f"{day} {MONTHS['fr'][month - 1]} / {MONTHS['en'][month - 1]} {year}", f"{day} {MONTHS['fr'][month - 1]} {year}", f"{day:02d}/{month:02d}/{year}"])
    labels = pick([("Date d'émission/Issue date :", "Date d'exigibilité du paiement/Payment due date :")], [("Date de facture / Invoice date", "Échéance / Due date"), ("Émise le / Issued on :", "À payer avant le / Pay before :")])
    s.write(50, 192, labels[0]); s.write(62, 205, twice(d, m, y0)); s.write(50, 218, labels[1]); s.write(62, 231, twice(r.randint(13, 28), due, y1))
    # --- the items: every name and every heading on two lines
    heads = pick([[("DESCRIPTION", ""), ("NOMBRE", "Quantity"), ("BASE", "Rate"), ("MONTANT DÛ", "Amount due")]], [[("PRESTATION", "Service"), ("QUANTITÉ", "Quantity"), ("TARIF", "Rate"), ("MONTANT", "Amount")], [("DÉSIGNATION", "Description"), ("HEURES", "Hours"), ("TAUX", "Rate"), ("TOTAL", "Total")]])
    for x, side, (french, english) in zip((52, 300, 410, 540), ("left", "right", "right", "right"), heads):
        s.write(x, 280, french, violet, side=side, bold=True); s.write(x, 293, english, violet, side=side, size=8)
    whole, items, y = r.random() < 0.6, [], 312
    show = lambda v: amount(v, "fr", "€", 0 if whole else 2)
    for n in range(r.randint(1, 5)):
        quantity, price = D(r.randint(1, 16)) / r.choice([1, 1, 2]), D(r.randint(2, 90)) * 10 if whole else D(r.randint(1000, 90000)) / 100
        items.append(dict(description=f"{work[n][0]} {work[n][1]}", quantity=quantity, unit_price=price, line_total=cents(quantity * price)))
        s.c.setStrokeColorRGB(*lime); s.line(50, y, 545, y); s.c.setStrokeColorRGB(0, 0, 0)
        s.write(52, y + 18, work[n][0]); s.write(52, y + 30, work[n][1], size=8.5)
        s.write(300, y + 18, plain(quantity, "fr") if r.random() < 0.7 else plain(quantity, "en"), side="right"); s.write(410, y + 18, show(price), side="right"); s.write(540, y + 18, show(items[-1]["line_total"]), side="right", bold=True)
        y += 42
    s.c.setStrokeColorRGB(*lime); s.line(50, y, 545, y); s.c.setStrokeColorRGB(0, 0, 0)
    net, taxed = sum(i["line_total"] for i in items), r.random() < 0.35
    s.write(400, y + 24, "Total HT", side="right", bold=True, size=11); s.write(540, y + 24, show(net), violet, side="right", bold=True, size=12)
    tax = cents(net * D(20) / 100) if taxed else None
    if taxed:
        s.write(400, y + 40, pick(["TVA/VAT 20 %"], ["TVA 20 %", "VAT / TVA (20 %)"]), side="right"); s.write(540, y + 40, amount(tax, "fr", "€"), side="right")
        s.write(400, y + 56, pick(["Total TTC"], ["Total TTC / Total incl. VAT", "Net à payer / Amount due"]), side="right", bold=True, size=11); s.write(540, y + 56, amount(net + tax, "fr", "€"), violet, side="right", bold=True, size=12)
    else:
        s.write(540, y + 42, pick(["TVA non applicable, art. 293 B du CGI"], ["TVA non applicable - article 293 B du CGI", "Exonération de TVA, article 293 B du CGI"]), side="right")
    y += 84
    for n, (text, bold) in enumerate((("Délai de paiement/Pay within", True), (f"{r.choice([15, 30, 45])} jours/days", False), ("Moyen de paiement/Method of payment", True), ("Virement bancaire/Direct deposit", False), ("", False), ("RELEVÉ D'IDENTITÉ BANCAIRE", True), ("Bank account details", False),
                                      ("Nom de la banque/Name of bank : Crédit du Port", False), (f"IBAN : FR76 {r.randint(1000, 9999)} {r.randint(1000, 9999)} {r.randint(1000, 9999)}", False), ("BIC : XXBKFRPP", False))):
        s.write(50, y + 13 * n, text, violet if n == 5 else (0.1, 0.1, 0.12), bold=bold)
    return s.done(), answers(items, "VALID", document_number=number, document_date=f"{y0}-{m:02d}-{d:02d}", currency="EUR", net_total=net, tax_amount=tax, gross_total=net + tax if taxed else None)


TEMPLATES = {"banner": banner, "legal": legal, "letterhead": letterhead, "freelance": freelance}


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--first", type=int, default=1)
    parser.add_argument("--count", type=int, default=5, help="how many bills of each form")
    parser.add_argument("--words", type=int, choices=range(4), default=0, help="1, 2 and 3: other words, fonts and details")
    args = parser.parse_args()
    args.folder.mkdir(parents=True, exist_ok=True)
    for form, make in TEMPLATES.items():
        for seed in range(args.first, args.first + args.count):
            name = f"{form}_{args.words}_{seed}"
            pdf, right = make(seed, args.words)
            (args.folder / f"{name}.pdf").write_bytes(pdf)
            (args.folder / f"{name}.json").write_text(json.dumps({"trick": form, "documents": [right]}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
