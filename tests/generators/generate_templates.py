"""Make made-up bills in four layouts that people download as a template and fill in, with their right answers.

"banner": dark bands with white text, "Invoice N 1234567", empty rows below the items, the total in a band.
"legal": the French form with everything the law asks for: two framed addresses, a discount and a tax rate per line, and a second table that sums up the taxes.
"letterhead": a black head with white text, items without quantity and price, TPS and TVQ.
"freelance": every label in French and English, values below their labels, often no tax at all.

    python -m tests.generators.generate_templates FOLDER --first 1 --count 20 [--words 0..5] [--more]

--more: many further layouts instead of these four, from an online shop, a garage, a club, a consultant, with several pages, sections or a deposit (LAYOUTS).

--words: 0 are the usual words. 1 to 5 are other words, fonts and details, each used to test the program on what it was not fixed with.
2 and 3 are unusual on purpose. The words of 4 and 5 are those that websites with templates and advice about invoices use.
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

FIFTH_WORK = [("Pose de clôture", "Fence building"), ("Nettoyage de tapis", "Carpet cleaning"), ("Formation en ligne", "Online training"), ("Création de site", "Website design"), ("Gardiennage de maison", "House sitting"),
              ("Réparation de toiture", "Roof repair"), ("Correction de mémoire", "Thesis editing"), ("Maquillage de mariage", "Wedding makeup"), ("Assemblage de meubles", "Furniture assembly"), ("Analyse de données", "Data analysis")]
FIFTH = {
    "Invoice Nr. {}": ["Invoice number: {}", "INVOICE No. {}"], "Inv. No {}": ["Invoice number {}", "Invoice #{}"], "Invoice number {}": ["Invoice Number: {}"],
    "Facture n. {}": ["FACTURE N°{}", "Numéro de facture : {}"], "Facture nº {}": ["Numéro de la facture : {}", "FACTURE N° {}"], "N° facture {}": ["Facture N° {}", "Numéro de facture {}"],
    "Seller": ["Business details", "From"], "Billed to": ["Customer details", "Bill to"], "Vendeur": ["Fournisseur", "Vos informations"], "Destinataire": ["Client :", "Coordonnées du client"],
    "Item": ["Description", "Goods & services"], "Price": ["Unit price", "Hourly rate"], "Hours": ["Quantity", "Hours"], "Tarif": ["Prix Unitaire (HT)", "Prix unitaire"], "Heures": ["Quantité"], "Montant": ["Total (HT)", "Prix total (HT)"], "Amount": ["Line total", "Total"],
    "Sub Total": ["Subtotal", "Total before tax"], "Net amount": ["Subtotal", "Total amount before tax"], "Montant HT": ["SOUS-TOTAL HT", "Total HT"], "Sales tax": ["Sales taxes", "Tax"], "Taxes": ["TVA", "Montant des taxes"],
    "Total Due": ["Total due", "Final total"], "Amount due": ["Total amount owing", "Final amount due"], "Total TTC": ["Total TTC", "TOTAL À PAYER"], "Net à payer": ["Montant à payer", "Montant total de la facture"],
    "Date d'émission :": ["Date d'émission :", "Date de la facturation :"], "N° de facture :": ["Numéro de facture :", "Facture N° :"], "Commande du :": ["Date de la prestation :"], "Votre commande :": ["N° de commande :"], "Émise le :": ["Date de facturation :", "Date de facture :"],
    "Numéro de facture :": ["Numéro de la facture :", "N° :"], "Facturé à :": ["Client :", "Coordonnées du client :"], "Désignation": ["Désignation", "Description des produits ou prestations"], "Qté": ["Quantité"], "PU HT": ["Prix Unitaire (HT)"], "Remise %": ["Rabais", "Remise"],
    "Total HT": ["Total (HT)", "Prix total (HT)"], "TVA %": ["Taux de TVA", "TVA"], "Produit ou service": ["Désignation", "Description"], "Taux": ["Taux de TVA"], "Base HT": ["Total HT"], "TVA": ["Montant de la TVA", "TVA"], "TTC": ["Total TTC"],
    "Invoice no.": ["Invoice number"], "No.": ["Invoice #"], "No de facture": ["Numéro de facture"], "N°": ["N°", "Facture N°"], "Total before tax": ["Subtotal", "Total amount before GST/HST"], "Total avant taxes": ["Sous-total"], "Montant avant taxes": ["SOUS-TOTAL HT", "Sous-total"],
    "Total due": ["Total amount owing", "Total due"], "Balance due": ["Amount due", "Final total"], "Total à payer": ["TOTAL À PAYER", "Montant total de la facture"], "Solde dû": ["Montant à payer", "Total"],
    "PRESTATION": ["DÉSIGNATION"], "QUANTITÉ": ["QUANTITÉ"], "TARIF": ["PRIX UNITAIRE"], "TOTAL": ["TOTAL (HT)"], "TAUX": ["PRIX UNITAIRE (HT)"], "Date de facture / Invoice date": ["Date de la facturation / Invoice date"], "Émise le / Issued on :": ["Date d'émission / Date of issue :"],
}

SIXTH_WORK = [("Dépannage de serrure", "Lock repair"), ("Élagage d'arbres", "Tree trimming"), ("Rédaction d'articles", "Article writing"), ("Coaching sportif", "Fitness coaching"), ("Montage vidéo", "Video editing"),
              ("Lavage de vitres", "Window washing"), ("Tenue de livres", "Bookkeeping"), ("Pose de carrelage", "Tile laying"), ("Animation d'atelier", "Workshop hosting"), ("Dessin technique", "Technical drawing")]
SIXTH = {
    "Invoice Nr. {}": ["Invoice # {}", "INVOICE NUMBER {}"], "Inv. No {}": ["Invoice # {}", "Unique invoice number: {}"], "Invoice number {}": ["Invoice # {}"],
    "Facture n. {}": ["Numéro unique de la facture : {}", "Facture # {}"], "Facture nº {}": ["Numérotation de la facture : {}", "Numéro unique de la facture : {}"], "N° facture {}": ["No de la facture : {}"],
    "Seller": ["Your business and contact details", "Business information"], "Billed to": ["To", "Client details"], "Vendeur": ["Identité du vendeur", "Nom du fournisseur"], "Destinataire": ["Identité de l'acheteur", "Nom du client"],
    "Item": ["Description of goods & services", "Line items"], "Price": ["Rate", "Unit prices"], "Hours": ["Qty", "Quantity or hours"], "Tarif": ["Prix unitaire HT", "Prix unitaire hors taxes"], "Heures": ["Quantité", "Quantité vendue"], "Montant": ["Montant HT", "Montant total HT"], "Amount": ["Amount", "Line total"],
    "Sub Total": ["Subtotal", "Total amount before tax"], "Net amount": ["Total before taxes", "Subtotal"], "Montant HT": ["Montant total HT", "Total hors taxes HT"], "Sales tax": ["Applicable tax", "Tax"], "Taxes": ["Montant de la TVA", "Taxes applicables"],
    "Total Due": ["Total amount due", "Total Due"], "Amount due": ["Taxes and final total", "Final amount due"], "Total TTC": ["Montant total TTC", "Somme totale à payer"], "Net à payer": ["Somme totale à payer", "Total à payer TTC"],
    "Date d'émission :": ["Date d'émission de la facture :", "Date de délivrance :"], "N° de facture :": ["Numéro unique de la facture :", "No de la facture :"], "Commande du :": ["Date de la vente :"], "Votre commande :": ["Numéro de bon de commande :"], "Émise le :": ["Date d'émission de la facture :", "Date de la facturation :"],
    "Numéro de facture :": ["Numérotation de la facture :", "Numéro unique :"], "Facturé à :": ["Identité de l'acheteur :", "Nom du client :"], "Désignation": ["Désignation du produit", "Désignation de la prestation"], "Qté": ["Quantité"], "PU HT": ["Prix unitaire hors taxes"], "Remise %": ["Réduction", "Rabais"],
    "Total HT": ["Montant HT", "Montant total HT"], "TVA %": ["Taux de TVA applicable", "Taux de TVA"], "Produit ou service": ["Désignation du produit ou de la prestation"], "Taux": ["Taux applicable"], "Base HT": ["Montant HT"], "TVA": ["Montant de la TVA"], "TTC": ["Montant TTC"],
    "Invoice no.": ["Invoice #"], "No.": ["Invoice number"], "No de facture": ["No de la facture"], "N°": ["Facture #"], "Total before tax": ["Total before GST/HST", "Subtotal"], "Total avant taxes": ["Montant avant taxes"], "Montant avant taxes": ["Total hors taxes"],
    "Total due": ["Total amount due", "Final amount due"], "Balance due": ["Total Due", "Total amount due"], "Total à payer": ["Somme totale à payer"], "Solde dû": ["Somme à payer", "Montant total à payer"],
    "PRESTATION": ["DÉSIGNATION DE LA PRESTATION"], "QUANTITÉ": ["QTÉ"], "TARIF": ["PRIX UNITAIRE HT"], "TOTAL": ["MONTANT HT"], "TAUX": ["TAUX HORAIRE HT"], "Date de facture / Invoice date": ["Date de facturation / Date of invoice issuance"], "Émise le / Issued on :": ["Date d'émission de la facture / Invoice date :"],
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
            value = value if more.pop("raw", False) else self.reword(value)
            room = more.pop("room", None)
            while room and self.c.stringWidth(value, self.fonts[more.get("bold", False)], more.get("size", 9)) > room:
                more["size"] = more.get("size", 9) - 0.5
        more.pop("room", None), more.pop("raw", None)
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
    names = (WORK, OTHER_WORK, THIRD_WORK, FOURTH_WORK, FIFTH_WORK, SIXTH_WORK)[int(other)]
    result = r, r.sample(names, len(names)), (r.randint(2021, 2027), r.randint(1, 12), r.randint(13, 28)), r.choice([["Helvetica"], ["Helvetica", "Times-Roman"], ["Courier", "Times-Roman", "Helvetica"]][min(2, int(other))])
    Page.words = {3: FOURTH, 4: FIFTH, 5: SIXTH}.get(int(other), THIRD)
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
        s.write(x, 253, head, white, side=side, bold=True, **({"room": {386: 100, 450: 58, 540: 84}.get(x, 200)} if other > 3 else {}))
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
    room = 76 if other > 4 else 80
    s.write(400, y, pick(say(["Subtotal"], ["Sous-total"]), say(["Sub Total", "Net amount"], ["Total HT", "Montant HT"])), bold=True, room=room); s.write(540, y, amount(net, lang, sign), side="right")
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
        small, raw = 9, other > 3
        while raw and s.c.stringWidth(label + value, font, small) > 168:
            small -= 0.5
        s.write(42, 118 + 14 * n, label, size=small, raw=raw); s.write(46 + s.c.stringWidth(label, font, small), 118 + 14 * n, value, size=small)
    for x, label in ((220, "Adresse de livraison :"), (400, pick(["Adresse de facturation :"], ["Facturé à :"]))):
        s.box(x, 108, x + 150, 178); s.fill(x + 0.5, 108.5, x + 149.5, 122, soft); s.write(x + 75, 118, label, side="middle", bold=True, room=145)
        s.write(x + 75, 136, names[1], side="middle"); s.write(x + 75, 149, f"{r.randint(2, 90)} rue du Lac", side="middle"); s.write(x + 75, 162, f"{r.randint(10000, 95999)} {r.choice(['Nantes', 'Lille'])}", side="middle")
    s.write(297, 222, "FACTURE (invoice)" if both else "FACTURE", side="middle", bold=True, size=15)
    # --- the items
    edges = [42, 230, 285, 357, 412, 484, 553]
    heads = pick([["Article", "Quantité", "Prix unitaire", "Remises", "Prix total", "Taux de TVA"]], [["Désignation", "Qté", "PU HT", "Remise %", "Total HT", "TVA %"], ["Produit ou service", "Quantité", "Prix unitaire HT", "Remise", "Montant HT", "Taux TVA"]])
    small = ["(product or service)", "(quantity)", "(price per unit)", "(discount rate)", "(total price)", "(VAT rate)"]
    high = 34 if both else 20
    s.fill(42, 245, 553, 245 + high, soft)
    for a, b, head, hint in zip(edges, edges[1:], heads, small):
        s.write((a + b) / 2, 258, head, side="middle", bold=True, size=8.5, room=b - a - 4)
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
            s.write((a + b) / 2, y + 13, head, side="middle", bold=True, size=8.5, room=b - a - 4)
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
        s.line(255, y, 553, y); s.write(367, y + 12, "TOTAL", side="middle", bold=True, raw=other > 3); s.write(476, y + 12, money(tax), side="right", bold=True); s.write(549, y + 12, money(gross), side="right", bold=True); s.line(330, y + 17, 553, y + 17)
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


def generator(seed, other=False):
    """Like the bills of generators on the web: the labels stand right of the middle, a dark head above the items, a grey band with what is to pay."""
    r, work, (y0, m, d), font = start("generator", seed, 0)
    work = r.sample(SEVENTH_WORK, len(SEVENTH_WORK))
    s, en, any_of = Page(font), r.random() < 0.6, lambda a, b: r.choice(a if en else b)
    lang, sign = "en" if en else "fr", r.choice(["£", "€"] if en else ["€"])
    number, names = r.choice([str(r.randint(1, 9999)), f"INV-{r.randint(1000, 99999)}" if en else f"FA-{y0}-{r.randint(10, 999)}", f"{r.randint(1, 999):05d}"]), r.sample(NAMES, 2)
    day = lambda y, mo, dd: f"{MONTHS['en'][mo - 1][:3]} {dd}, {y}" if en else f"{dd} {MONTHS['fr'][mo - 1]} {y}"
    s.write(553, 62, any_of(["INVOICE", "Invoice"], ["FACTURE", "Facture"]), side="right", size=26)
    s.write(553, 80, any_of([f"# {number}", f"Invoice number {number}"], [f"N° {number}", f"Numéro de la facture : {number}"]), (0.45, 0.45, 0.45), side="right", size=11)
    s.write(42, 100, names[0], bold=True, size=11); s.write(42, 114, f"{r.randint(2, 900)} {any_of(['Mill Lane'], ['rue des Lilas'])}"); s.write(42, 127, any_of(["Leeds LS1 4AP"], ["69002 Lyon"]))
    grey, y = (0.5, 0.5, 0.5), 175
    s.write(42, y, any_of(["Bill To", "Bill to:", "Customer details"], ["Destinataire", "Contact client", "Facturé à"]), grey); s.write(42, y + 14, names[1], bold=True); s.write(42, y + 27, f"{r.randint(2, 900)} {any_of(['Church Road'], ['avenue du Port'])}")
    if r.random() < 0.4:
        s.write(200, y, any_of(["Ship To"], ["Livrer à"]), grey); s.write(200, y + 14, names[1], bold=True); s.write(200, y + 27, f"{r.randint(2, 900)} {any_of(['Church Road'], ['avenue du Port'])}")
    whole = [dict(quantity=D(r.randint(1, 40)) / r.choice([1, 1, 1, 2]), unit_price=D(r.randint(500, 60000)) / 100) for _ in range(r.randint(1, 6))]
    items = [dict(description=work[n][1 if en else 0], **i, line_total=cents(i["quantity"] * i["unit_price"])) for n, i in enumerate(whole)]
    net = sum(i["line_total"] for i in items)
    rate = r.choice([D(0), D(20), D(20), D(5)] if en else [D(20), D(10), D("5.5")])
    tax, ship = cents(net * rate / 100), D(r.randint(500, 9000)) / 100 if r.random() < 0.25 else None
    gross = net + tax + (ship or 0)
    paid = cents(gross / 4) if r.random() < 0.25 else None
    rows = [(any_of(["Date:", "Invoice date:"], ["Date de la facture :", "Date :"]), day(y0, m, d))]
    if r.random() < 0.6:
        rows.append((any_of(["Payment Terms:", "Terms:"], ["Conditions de paiement :"]), any_of(["Net 30", "30 days"], ["30 jours"])))
    if r.random() < 0.7:
        rows.append((any_of(["Due Date:", "Payment due date:"], ["Date limite de paiement :", "Échéance :"]), day(y0 + (m == 12), m % 12 + 1, r.randint(13, 28))))
    if r.random() < 0.4:
        rows.append((any_of(["PO Number:"], ["N° de commande :"]), str(r.randint(1000, 99999))))
    for n, (label, value) in enumerate(rows):
        s.write(455, 145 + 17 * n, label, grey, side="right"); s.write(545, 145 + 17 * n, value, side="right")
    owed = any_of(["Balance Due:", "Amount Owed:", "Amount due:"], ["Solde dû :", "Reste à payer :", "Net à payer :"])
    y = 150 + 17 * len(rows)
    s.fill(330, y - 4, 553, y + 16, (0.94, 0.94, 0.94)); s.write(455, y + 9, owed, side="right", bold=True, size=10); s.write(545, y + 9, amount(gross - (paid or 0), lang, sign), side="right", bold=True, size=10)
    y = 262
    s.fill(42, y, 553, y + 19, (0.2, 0.2, 0.2))
    for x, side, head in zip((50, 350, 450, 545), ("left", "right", "right", "right"), (any_of(["Item", "Description"], ["Produit et service", "Description", "Désignation"]), any_of(["Quantity", "Qty"], ["Quantité", "Qté"]), any_of(["Rate", "Price"], ["Prix unitaire", "Prix", "Tarif"]), any_of(["Amount", "Total"], ["Montant", "Total"]))):
        s.write(x, y + 13, head, (1, 1, 1), side=side, bold=r.random() < 0.5)
    y += 19
    for i in items:
        s.write(50, y + 15, i["description"], bold=True); s.write(350, y + 15, plain(i["quantity"], lang), side="right"); s.write(450, y + 15, amount(i["unit_price"], lang, sign), side="right"); s.write(545, y + 15, amount(i["line_total"], lang, sign), side="right")
        y += 22
    y += 30
    percent = f"{rate.normalize():f}".replace(".", "." if en else ",")
    totals = [(any_of(["Subtotal:", "Sub-total:"], ["Sous-total :", "Total HT :"]), net), (any_of([f"Tax ({percent}%):", f"VAT ({percent}%):"], [f"TVA ({percent} %) :", f"TVA {percent} % :"]), tax)]
    totals += [(any_of(["Shipping:"], ["Frais de port :", "Livraison :"]), ship)] if ship else []
    totals += [(any_of(["Total:", "Invoice Total:"], ["Total :", "Total TTC :", "Montant total :"]), gross)] + ([(any_of(["Amount Paid:"], ["Montant payé :", "Acompte versé :"]), paid)] if paid else [])
    for label, value in totals:
        s.write(455, y, label, grey, side="right"); s.write(545, y, amount(value, lang, sign), side="right"); y += 18
    s.write(42, y + 40, any_of(["Notes:"], ["Notes :"]), grey); s.write(42, y + 54, any_of(["It was a pleasure to work with you."], ["Ce fut un plaisir de travailler avec vous."]))
    return s.done(), answers(items, "VALID", document_number=number, document_date=f"{y0}-{m:02d}-{d:02d}", currency={"£": "GBP", "€": "EUR"}[sign], net_total=net, tax_amount=tax, gross_total=gross, other_charges=ship)


def contractor(seed, other=False):
    """The bill of a tradesperson in Canada, as made in a spreadsheet: everything in boxes, the quantity first, the totals are rows of the table."""
    r, work, (y0, m, d), font = start("contractor", seed, 0)
    work = r.sample(SEVENTH_WORK, len(SEVENTH_WORK))
    s, en, any_of = Page(font), r.random() < 0.45, lambda a, b: r.choice(a if en else b)
    lang, number, names = "en" if en else "fr", r.choice([str(r.randint(100, 99999)), f"{y0}-{r.randint(1, 99):02d}"]), r.sample(NAMES, 2)
    s.write(42, 60, names[0], bold=True, size=15)
    for n, text in enumerate((f"{r.randint(2, 900)} {any_of(['Pine Street'], ['rue des Érables'])}", any_of(["Ottawa ON K1P 1J1"], ["Laval QC H7N 5H9"]), "555 010-0144")):
        s.write(42, 74 + 12 * n, text)
    s.write(553, 62, any_of(["INVOICE", "I N V O I C E"], ["FACTURE"]), side="right", bold=True, size=18)
    rows = [(any_of(["Invoice No", "Invoice number", "Invoice #"], ["No de facture", "Numéro de la facture", "Facture no"]), number),
            (any_of(["Date", "Invoice date"], ["Date", "Date de la facture"]), any_of([f"{y0}-{m:02d}-{d:02d}", f"{MONTHS['en'][m - 1]} {d}, {y0}"], [f"{y0}-{m:02d}-{d:02d}", f"{d} {MONTHS['fr'][m - 1]} {y0}"]))]
    if r.random() < 0.5:
        rows.append((any_of(["Terms", "Payment due date"], ["Modalités", "Date limite de paiement"]), any_of(["Net 30"], ["Net 30 jours"])))
    if r.random() < 0.5:
        r.shuffle(rows)
    for n, (label, value) in enumerate(rows):
        s.box(350, 78 + 17 * n, 455, 95 + 17 * n); s.box(455, 78 + 17 * n, 553, 95 + 17 * n)
        s.write(355, 90 + 17 * n, label, bold=True, size=8.5); s.write(504, 90 + 17 * n, value, side="middle", size=8.5)
    s.box(42, 148, 300, 205); s.write(47, 160, any_of(["Bill To", "Customer", "Customer details"], ["Client", "Facturé à", "Contact client"]), bold=True); s.write(47, 175, names[1]); s.write(47, 188, f"{r.randint(2, 900)} {any_of(['Bank Street, Ottawa'], ['boulevard Laval, Laval'])}")
    if r.random() < 0.4:
        s.box(300, 148, 553, 205); s.write(305, 160, any_of(["Job", "Job site"], ["Chantier", "Lieu des travaux"]), bold=True); s.write(305, 175, f"{r.randint(2, 900)} {any_of(['Lake Road'], ['chemin du Lac'])}")
    edges, y = (42, 100, 380, 465, 553), 225
    heads = any_of(["Quantity", "Qty", "Hours"], ["Quantité", "Qté", "Heures"]), any_of(["Description", "Description of work"], ["Description", "Description des travaux", "Désignation"]), any_of(["Rate", "Price", "Unit price"], ["Taux", "Prix", "Prix unitaire"]), any_of(["Amount", "Total"], ["Montant", "Total"])
    for a, b, head in zip(edges, edges[1:], heads):
        s.fill(a, y, b, y + 18, (0.85, 0.88, 0.9)); s.box(a, y, b, y + 18); s.write((a + b) / 2, y + 12, head, side="middle", bold=True)
    y += 18
    dollar = "$" if r.random() < 0.7 else ""
    items = []
    for n in range(max(5, count := r.randint(1, 6))):
        for a, b in zip(edges, edges[1:]):
            s.box(a, y, b, y + 17)
        if n < count:
            q, p = D(r.randint(1, 30)) / r.choice([1, 1, 2]), D(r.randint(500, 40000)) / 100
            items.append(dict(description=work[n][1 if en else 0], quantity=q, unit_price=p, line_total=cents(q * p)))
            s.write(71, y + 12, plain(q, lang), side="middle"); s.write(105, y + 12, items[-1]["description"]); s.write(460, y + 12, amount(p, lang, dollar), side="right"); s.write(548, y + 12, amount(items[-1]["line_total"], lang, dollar), side="right")
        y += 17
    net = sum(i["line_total"] for i in items)
    rates = [("HST 13%", D(13))] if en and r.random() < 0.6 else [("GST 5%", D(5))] if en else [(r.choice(["TPS 5 %", "TPS (5 %)", "TPS"]), D(5)), (r.choice(["TVQ 9,975 %", "TVQ (9,975 %)", "TVQ"]), D("9.975"))]
    taxes = [cents(net * rate / 100) for _, rate in rates]
    rows = [(any_of(["Subtotal", "Sub-total"], ["Sous-total", "Total avant taxes"]), net), *((label, tax) for (label, _), tax in zip(rates, taxes)), (any_of(["Total", "Invoice Total", "Amount Owed"], ["Total", "Montant total", "Total à payer"]), net + sum(taxes))]
    for n, (label, value) in enumerate(rows):
        s.box(380, y, 465, y + 17); s.box(465, y, 553, y + 17)
        s.write(385, y + 12, label, bold=n == len(rows) - 1); s.write(548, y + 12, amount(value, lang, dollar or "$" if n == len(rows) - 1 else dollar), side="right", bold=n == len(rows) - 1); y += 17
    ids = [f"{any_of(['GST/HST no.'], ['No TPS'])} : {r.randint(10**8, 10**9 - 1)} RT0001"] + ([] if en else [f"No TVQ : {r.randint(10**9, 10**10 - 1)} TQ0001"])
    for n, text in enumerate([*ids, any_of(["Please make cheques payable to the name above."], ["Merci de libeller votre chèque au nom ci-dessus."])]):
        s.write(42, y + 25 + 13 * n, text, size=8.5)
    return s.done(), answers(items, "VALID", document_number=number, document_date=f"{y0}-{m:02d}-{d:02d}", currency="CAD", net_total=net, tax_amount=sum(taxes), gross_total=net + sum(taxes))


SEVENTH_WORK = [("Remplacement de robinet", "Tap replacement"), ("Peinture du salon", "Living room painting"), ("Installation de luminaires", "Light installation"), ("Réfection de l'escalier", "Stair renovation"), ("Taille de rosiers", "Rose pruning"),
                ("Conception de brochure", "Brochure design"), ("Saisie de données", "Data entry"), ("Cours de cuisine", "Cooking lesson"), ("Ménage de printemps", "Spring cleaning"), ("Réglage de freins", "Brake adjustment")]
LAST_WORK = [("Entretien de piscine", "Pool maintenance"), ("Pose de parquet", "Floor laying"), ("Traduction juridique", "Legal translation"), ("Portrait de famille", "Family portrait"), ("Révision de vélo", "Bicycle check"),
             ("Audit de sécurité", "Security audit"), ("Création de vidéo", "Video creation"), ("Décoration de table", "Table decoration"), ("Transport de meubles", "Furniture transport"), ("Atelier de poterie", "Pottery workshop")]


def minimal(seed, other=False):
    """A plain modern bill: three small columns of facts above the items, thin lines only, the date of every job, one big total."""
    r, work, (y0, m, d), font = start("minimal", seed, 0)
    work = r.sample(LAST_WORK, len(LAST_WORK))
    s, en, any_of = Page(font), r.random() < 0.5, lambda a, b: r.choice(a if en else b)
    lang, sign, pale, names = "en" if en else "fr", r.choice(["£", "€", "US$"] if en else ["€"]), (0.4, 0.4, 0.45), r.sample(NAMES, 2)
    number = r.choice([f"{y0}{r.randint(1, 9999):04d}", f"A-{r.randint(100, 9999)}", str(r.randint(10, 999))])
    long = lambda y, mo, dd: r.choice([f"{dd} {MONTHS['en'][mo - 1]} {y}", f"{MONTHS['en'][mo - 1]} {dd}, {y}"]) if en else f"{dd} {MONTHS['fr'][mo - 1]} {y}"
    s.write(42, 66, names[0], bold=True, size=14); s.write(42, 82, f"{r.randint(2, 900)} {any_of(['Harbour Street'], ['quai du Canal'])}, {any_of(['Bristol'], ['31000 Toulouse'])}", pale, size=8)
    s.write(42, 128, any_of(["Invoice", "Tax invoice"], ["Facture"]), size=20)
    facts = [(any_of(["Billed to", "Prepared for", "Client"], ["Facturé à", "Adressé à", "Client"]), [names[1], f"{r.randint(2, 900)} {any_of(['Green Lane'], ['rue Haute'])}", any_of(["Exeter"], ["33000 Bordeaux"])]),
             (any_of(["Invoice number", "Invoice no."], ["Numéro de facture", "Facture n°"]), [number]), (any_of(["Issued on", "Date of issue", "Invoice date"], ["Date d'émission", "Émise le", "Date de facturation"]), [long(y0, m, d)])]
    if r.random() < 0.6:
        facts.append((any_of(["Due on", "Payment due"], ["Échéance", "À régler avant le"]), [long(y0 + (m == 12), m % 12 + 1, r.randint(13, 28))]))
    for n, (label, lines) in enumerate(facts):
        s.write(42 + 130 * n, 160, label, pale, size=8)
        for k, text in enumerate(lines):
            s.write(42 + 130 * n, 174 + 12 * k, text, bold=k == 0)
    dated, y = r.random() < 0.5, 240
    x0 = 105 if dated else 42
    heads = [(x0, "left", any_of(["Description", "Service", "Details"], ["Prestation", "Description", "Détail"])), (365, "right", any_of(["Hours", "Qty", "Quantity"], ["Heures", "Qté", "Quantité"])), (455, "right", any_of(["Rate", "Unit price", "Price"], ["Tarif", "Prix unitaire", "P.U. HT"])), (553, "right", any_of(["Amount", "Total", "Line total"], ["Montant", "Total", "Total HT"]))]
    for x, side, head in ([(42, "left", "Date")] if dated else []) + heads:
        s.write(x, y, head, pale, side=side, size=8)
    s.line(42, y + 6, 553, y + 6)
    items = []
    for n in range(r.randint(1, 6)):
        q, p = D(r.randint(1, 60)) / r.choice([1, 2, 4]), D(r.randint(20, 300)) if r.random() < 0.5 else D(r.randint(1000, 60000)) / 100
        items.append(dict(description=work[n][1 if en else 0], quantity=q, unit_price=p, line_total=cents(q * p)))
        y += 22
        if dated:
            s.write(42, y, f"{r.randint(1, 28):02d}/{m:02d}/{y0}", size=8.5)
        s.write(x0, y, items[-1]["description"]); s.write(365, y, plain(q, lang), side="right"); s.write(455, y, amount(p, lang, sign), side="right"); s.write(553, y, amount(items[-1]["line_total"], lang, sign), side="right")
        s.line(42, y + 8, 553, y + 8)
    net, rate = sum(i["line_total"] for i in items), D(20)
    off = cents(net * D(10) / 100) if r.random() < 0.25 else None
    base = net - (off or 0); tax = cents(base * rate / 100)
    y += 34
    lines = [(any_of(["Subtotal", "Total excl. VAT"], ["Sous-total HT", "Total HT"]), net)] + ([(any_of(["Discount 10%"], ["Remise 10 %"]), -off)] if off else []) + [(any_of(["VAT 20%", "VAT at 20%"], ["TVA 20 %", "TVA à 20 %"]), tax)]
    for label, value in lines:
        s.write(455, y, label, pale, side="right"); s.write(553, y, ("-" if value < 0 else "") + amount(abs(value), lang, sign), side="right"); y += 16
    s.line(330, y - 6, 553, y - 6)
    s.write(330, y + 14, any_of(["Total due", "Amount due", "Total incl. VAT"], ["Total TTC", "Net à payer", "Total à régler"]), bold=True, size=11); s.write(553, y + 14, amount(base + tax, lang, sign), side="right", bold=True, size=14)
    s.write(42, 780, any_of(["Bank transfer to: IBAN GB00 XXBK 0000 0000 0000 00"], ["Virement : IBAN FR00 0000 0000 0000 0000 0000 000"]), pale, size=8); s.write(42, 792, any_of(["VAT no. GB 000 0000 00"], ["SIRET 000 000 000 00000 - TVA FR00000000000"]), pale, size=8)
    return s.done(), answers(items, "VALID", document_number=number, document_date=f"{y0}-{m:02d}-{d:02d}", currency={"£": "GBP", "€": "EUR", "US$": "USD"}[sign], net_total=net, tax_amount=tax, gross_total=base + tax, other_charges=-off if off else None)


def workshop(seed, other=False):
    """The bill of a garage or a repair shop: facts in one row of boxes, parts and labour in two tables with a sum each, the taxes below."""
    r, work, (y0, m, d), font = start("workshop", seed, 0)
    work = r.sample(LAST_WORK, len(LAST_WORK))
    s, en, any_of = Page(font), r.random() < 0.5, lambda a, b: r.choice(a if en else b)
    lang, names, number = "en" if en else "fr", r.sample(NAMES, 2), str(r.randint(1000, 999999))
    s.write(297, 52, names[0], side="middle", bold=True, size=16); s.write(297, 67, f"{r.randint(2, 900)} {any_of(['Station Road, Halifax NS B3J 1A1'], ['rue Principale, Gatineau QC J8X 1A1'])}", side="middle"); s.write(297, 95, any_of(["INVOICE"], ["FACTURE"]), side="middle", bold=True, size=14)
    facts = [(any_of(["Invoice #", "Invoice No."], ["No de facture", "Facture no"]), number), (any_of(["Date"], ["Date"]), f"{y0}-{m:02d}-{d:02d}"), (any_of(["Customer", "Sold to"], ["Client", "Vendu à"]), names[1]), (any_of(["Terms"], ["Conditions"]), any_of(["Due on receipt", "Net 15"], ["Payable à la réception", "Net 15 jours"]))]
    for n, (label, value) in enumerate(facts):
        x = 42 + 127.75 * n
        s.box(x, 110, x + 127.75, 142); s.fill(x + 0.5, 110.5, x + 127.25, 124, (0.88, 0.88, 0.88)); s.write(x + 64, 120, label, side="middle", bold=True, size=8); s.write(x + 64, 136, value, side="middle")
    edges, y, items = (42, 330, 390, 470, 553), 165, []
    parts = [("Courroie", "Belt"), ("Filtre à air", "Air filter"), ("Joint torique", "O-ring"), ("Huile 5W-30", "Oil 5W-30"), ("Vis inox", "Steel screw"), ("Plaquettes", "Brake pads")]
    for title, goods, sums in ((any_of(["Parts"], ["Pièces"]), r.sample(parts, r.randint(1, 4)), any_of(["Total parts"], ["Total pièces"])), (any_of(["Labour"], ["Main-d'œuvre"]), work[:r.randint(1, 2)], any_of(["Total labour"], ["Total main-d'œuvre"]))):
        s.write(42, y, title, bold=True, size=10); y += 6
        for a, b, head in zip(edges, edges[1:], (any_of(["Description"], ["Description"]), any_of(["Hours"], ["Heures"]) if goods[0] in work else any_of(["Qty"], ["Qté"]), any_of(["Rate"], ["Taux"]) if goods[0] in work else any_of(["Price"], ["Prix"]), any_of(["Amount"], ["Montant"]))):
            s.box(a, y, b, y + 16); s.write((a + b) / 2, y + 11, head, side="middle", bold=True, size=8.5)
        y += 16
        first = len(items)
        for name in goods:
            q, p = D(r.randint(1, 12)) / (r.choice([1, 2]) if name in work else 1), D(r.randint(300, 15000)) / 100
            items.append(dict(description=name[1 if en else 0], quantity=q, unit_price=p, line_total=cents(q * p)))
            for a, b in zip(edges, edges[1:]):
                s.box(a, y, b, y + 16)
            s.write(47, y + 11, items[-1]["description"]); s.write(385, y + 11, plain(q, lang), side="right"); s.write(465, y + 11, amount(p, lang, ""), side="right"); s.write(548, y + 11, amount(items[-1]["line_total"], lang, ""), side="right"); y += 16
        s.write(465, y + 12, sums, side="right", size=8.5); s.write(548, y + 12, amount(sum(i["line_total"] for i in items[first:]), lang, ""), side="right"); y += 38
    net = sum(i["line_total"] for i in items)
    rates = [("HST 15%", D(15))] if en else [("TPS 5 %", D(5)), ("TVQ 9,975 %", D("9.975"))]
    taxes = [cents(net * rate / 100) for _, rate in rates]
    for n, (label, value) in enumerate([(any_of(["Subtotal"], ["Sous-total"]), net), *((label, t) for (label, _), t in zip(rates, taxes)), (any_of(["TOTAL", "Total due"], ["TOTAL", "Total à payer"]), net + sum(taxes))]):
        last = n == len(rates) + 1
        s.write(465, y, label, side="right", bold=last); s.write(548, y, amount(value, lang, "$" if last else ""), side="right", bold=last); y += 15
    s.write(42, y + 20, any_of(["HST no. 000000000 RT0001 - All parts are covered by a warranty of 90 days."], ["TPS 000000000 RT0001 - TVQ 0000000000 TQ0001 - Pièces garanties 90 jours."]), size=8)
    return s.done(), answers(items, "VALID", document_number=number, document_date=f"{y0}-{m:02d}-{d:02d}", currency="CAD", net_total=net, tax_amount=sum(taxes), gross_total=net + sum(taxes))


EIGHTH_WORK = [("Sauvegarde en ligne", "Online backup"), ("Hébergement du site", "Site hosting"), ("Assistance prioritaire", "Priority support"), ("Analyse du trafic", "Traffic analysis"), ("Licence de logiciel", "Software licence"),
               ("Étude de marché", "Market study"), ("Plan de formation", "Training plan"), ("Rédaction du rapport", "Report writing"), ("Réunion de suivi", "Progress meeting"), ("Recherche de fournisseurs", "Sourcing research")]


def begin(form, seed, share=0.5):
    r, _, day, font = start(form, seed, 0)
    en = r.random() < share
    return r, r.sample(EIGHTH_WORK, len(EIGHTH_WORK)), day, Page(font), en, "en" if en else "fr", r.sample(NAMES, 2), lambda a, b: r.choice(a if en else b)


def written(lang, y, m, d):
    return f"{MONTHS['en'][m - 1]} {d}, {y}" if lang == "en" else f"{d} {MONTHS['fr'][m - 1]} {y}"


def subscription(seed, other=False):
    """The bill of an online service: facts as a list at the top left, what is due as a sentence, and the period below every item."""
    r, work, (y0, m, d), s, en, lang, names, any_of = begin("subscription", seed, 0.6)
    sign = r.choice(["US$", "£", "€"]) if en else "€"
    number, after = f"{r.choice(['A', 'B', 'F'])}{r.randint(10000, 99999)}-{r.randint(1, 60):04d}", (y0 + (m == 12), m % 12 + 1, d)
    s.write(42, 64, any_of(["Invoice"], ["Facture"]), bold=True, size=20); s.write(553, 64, names[0], (0.5, 0.5, 0.5), side="right", bold=True, size=14)
    facts = [(any_of(["Invoice number"], ["Numéro de facture"]), number), (any_of(["Date of issue", "Date issued"], ["Date d'émission"]), written(lang, y0, m, d)), (any_of(["Date due", "Due date"], ["Date d'échéance"]), written(lang, *after))]
    for n, (label, value) in enumerate(facts):
        s.write(42, 92 + 13 * n, label, bold=n == 0); s.write(135, 92 + 13 * n, value, bold=n == 0)
    s.write(42, 155, names[0], bold=True); s.write(42, 168, f"{r.randint(2, 900)} {any_of(['Queen Street'], ['rue de la Gare'])}"); s.write(42, 181, any_of(["United Kingdom"], ["France"]))
    s.write(300, 155, any_of(["Bill to"], ["Facturer à", "Facturé à"]), bold=True); s.write(300, 168, names[1]); s.write(300, 181, f"{r.randint(2, 900)} {any_of(['Mill Road'], ['rue du Four'])}")
    items = []
    for n in range(r.randint(1, 5)):
        q, p = D(r.choice([1, 1, 1, 2, 3, 5, 10])), D(r.randint(400, 30000)) / 100
        period = f"{MONTHS['en'][m - 1][:3]} {d} – {MONTHS['en'][after[1] - 1][:3]} {d}, {after[0]}" if en else f"{d} {MONTHS['fr'][m - 1]} – {d} {MONTHS['fr'][after[1] - 1]} {after[0]}"
        items.append(dict(description=f"{work[n][1 if en else 0]} {period}", quantity=q, unit_price=p, line_total=q * p))
    net = sum(i["line_total"] for i in items); tax = cents(net * 20 / 100)
    s.write(42, 222, any_of([f"{amount(net + tax, lang, sign)} due {written(lang, *after)}"], [f"{amount(net + tax, lang, sign)} dus le {written(lang, *after)}"]), bold=True, size=14)
    y = 262
    for x, side, head in ((42, "left", "Description"), (380, "right", any_of(["Qty"], ["Qté"])), (465, "right", any_of(["Unit price"], ["Prix unitaire"])), (553, "right", any_of(["Amount"], ["Montant"]))):
        s.write(x, y, head, (0.4, 0.4, 0.4), side=side, size=8)
    s.line(42, y + 6, 553, y + 6)
    for i, (french, english) in zip(items, work):
        y += 24
        name = english if en else french
        s.write(42, y, name); s.write(42, y + 12, i["description"][len(name) + 1:], (0.4, 0.4, 0.4), size=8)
        s.write(380, y, plain(i["quantity"], lang), side="right"); s.write(465, y, amount(i["unit_price"], lang, sign), side="right"); s.write(553, y, amount(i["line_total"], lang, sign), side="right"); y += 12
    y += 28
    for n, (label, value) in enumerate([(any_of(["Subtotal"], ["Sous-total"]), net), (any_of(["VAT (20%)", "VAT - United Kingdom (20%)"], ["TVA (20 %)", "TVA - France (20 %)"]), tax), (any_of(["Total"], ["Total"]), net + tax), (any_of(["Amount due"], ["Montant dû"]), net + tax)]):
        s.line(300, y - 11, 553, y - 11); s.write(300, y, label, bold=n == 3); s.write(553, y, amount(value, lang, sign), side="right", bold=n == 3); y += 17
    s.write(42, 800, f"{number} · {any_of(['Page 1 of 1'], ['Page 1 sur 1'])}", (0.5, 0.5, 0.5), size=8)
    return s.done(), answers(items, "VALID", document_number=number, document_date=f"{y0}-{m:02d}-{d:02d}", currency={"US$": "USD", "£": "GBP", "€": "EUR"}[sign], net_total=net, tax_amount=tax, gross_total=net + tax)


def consultant(seed, other=False):
    """A letter with a bill in it: the seller at the right, a subject, a sentence, items with a line of details, the totals in a frame."""
    r, work, (y0, m, d), s, en, lang, names, any_of = begin("consultant", seed)
    number, sign = r.choice([f"{r.randint(1, 60):02d}/{y0}", f"{y0}{m:02d}-{r.randint(1, 30):02d}", f"HC{r.randint(100, 9999)}"]), r.choice(["£", "€"]) if en else "€"
    for n, text in enumerate((names[0], f"{r.randint(2, 900)} {any_of(['Park Avenue'], ['allée des Tilleuls'])}", any_of(["Dublin 4"], ["44000 Nantes"]), "555 010-0177")):
        s.write(553, 60 + 13 * n, text, side="right", bold=n == 0)
    s.write(42, 130, names[1], bold=True); s.write(42, 143, f"{r.randint(2, 900)} {any_of(['Castle Street'], ['cours Vitton'])}"); s.write(553, 175, any_of([f"Dublin, {written(lang, y0, m, d)}"], [f"Nantes, le {written(lang, y0, m, d)}"]), side="right")
    s.write(42, 205, any_of([f"Invoice no. {number}", f"Invoice {number}"], [f"Facture n° {number}", f"Note d'honoraires n° {number}"]), bold=True, size=12)
    s.write(42, 228, any_of(["Please find below the work done for you this month."], ["Veuillez trouver ci-dessous le détail de nos prestations du mois."]))
    y, day = 252, r.random() < 0.5
    heads = any_of(["Service", "Description"], ["Prestation", "Désignation"]), any_of(["Days"], ["Jours", "Nb jours"]) if day else any_of(["Hours"], ["Heures"]), any_of(["Daily rate"], ["Tarif journalier", "Taux journalier"]) if day else any_of(["Hourly rate"], ["Taux horaire", "Tarif horaire"]), any_of(["Fee", "Total"], ["Honoraires HT", "Total HT"])
    for x, side, head in zip((46, 370, 460, 549), ("left", "right", "right", "right"), heads):
        s.write(x, y, head, side=side, bold=True)
    s.line(42, y + 5, 553, y + 5)
    more = [("with a summary in writing", "avec un résumé écrit"), ("two sessions with the team", "deux séances avec l'équipe"), ("on site and remotely", "sur place et à distance"), ("including preparation", "préparation incluse")]
    items = []
    for n in range(r.randint(1, 5)):
        q, p, detail = D(r.randint(1, 40)) / 2, D(r.randint(8, 160)) * 5, r.choice(more)[0 if en else 1]
        name = work[n][1 if en else 0]
        items.append(dict(description=f"{name} {detail}", quantity=q, unit_price=p, line_total=cents(q * p))); y += 20
        s.write(46, y, name); s.write(46, y + 11, detail, (0.35, 0.35, 0.35), size=8); s.write(370, y, plain(q, lang), side="right"); s.write(460, y, amount(p, lang, sign), side="right"); s.write(549, y, amount(items[-1]["line_total"], lang, sign), side="right"); y += 11
    net = sum(i["line_total"] for i in items); tax = cents(net * 20 / 100)
    y += 25; s.box(330, y, 553, y + 58)
    for n, (label, value) in enumerate([(any_of(["Total fees", "Net total"], ["Total HT", "Total honoraires HT"]), net), (any_of(["VAT 20%"], ["TVA 20 %"]), tax), (any_of(["Total to pay", "Amount payable"], ["Total TTC", "Net à payer"]), net + tax)]):
        s.write(338, y + 17 + 16 * n, label, bold=n == 2); s.write(545, y + 17 + 16 * n, amount(value, lang, sign), side="right", bold=n == 2)
    s.write(42, y + 90, any_of([f"Payable within {r.choice([14, 30])} days. Yours sincerely,"], [f"Règlement sous {r.choice([15, 30])} jours. Cordialement,"])); s.write(42, y + 104, names[0])
    return s.done(), answers(items, "VALID", document_number=number, document_date=f"{y0}-{m:02d}-{d:02d}", currency={"£": "GBP", "€": "EUR"}[sign], net_total=net, tax_amount=tax, gross_total=net + tax)


def line_taxes(seed, other=False):
    """The bill of an online shop: the rate, the tax and the amount with it on every line, then the totals."""
    r, work, (y0, m, d), s, en, lang, names, any_of = begin("line taxes", seed)
    number, sign = r.choice([f"{r.choice(['IN', 'FC'])}{r.randint(100000, 999999)}", str(r.randint(10**8, 10**9))]), r.choice(["£", "€"]) if en else "€"
    s.write(42, 60, names[0], bold=True, size=15); s.write(553, 60, any_of(["VAT invoice", "Invoice"], ["Facture"]), side="right", bold=True, size=15)
    for n, (label, value) in enumerate([(any_of(["Invoice number:", "Invoice no.:"], ["Numéro de facture :", "Facture n° :"]), number), (any_of(["Invoice date:", "Date:"], ["Date de facture :", "Date :"]), f"{d:02d}/{m:02d}/{y0}"), (any_of(["Order number:"], ["Numéro de commande :"]), f"{r.randint(100, 999)}-{r.randint(10**6, 10**7)}")]):
        s.write(553, 80 + 13 * n, f"{label} {value}", side="right")
    for x, label in ((42, any_of(["Billing address"], ["Adresse de facturation"])), (230, any_of(["Delivery address"], ["Adresse de livraison"]))):
        s.write(x, 140, label, bold=True); s.write(x, 154, names[1]); s.write(x, 167, f"{r.randint(2, 900)} {any_of(['Bridge Street'], ['rue du Pont'])}"); s.write(x, 180, any_of(["York"], ["35000 Rennes"]))
    things = [("Lampe de bureau", "Desk lamp"), ("Théière en fonte", "Cast iron teapot"), ("Sac à dos", "Backpack"), ("Carnet ligné", "Lined notebook"), ("Chargeur rapide", "Fast charger"), ("Tapis de yoga", "Yoga mat")]
    edges, y = (42, 215, 255, 325, 370, 440, 553), 210
    heads = any_of(["Product", "Item"], ["Produit", "Article"]), any_of(["Qty"], ["Qté"]), any_of(["Unit price excl. VAT", "Net price"], ["Prix unitaire HT", "P.U. HT"]), any_of(["VAT %"], ["TVA %", "Taux TVA"]), any_of(["Net amount", "Total excl. VAT"], ["Montant HT", "Total HT"]), any_of(["Amount incl. VAT", "Total incl. VAT"], ["Montant TTC", "Total TTC"])
    s.fill(42, y, 553, y + 18, (0.9, 0.9, 0.9))
    for n, (a, b, head) in enumerate(zip(edges, edges[1:], heads)):
        size = 8
        while s.c.stringWidth(head, s.fonts[True], size) > b - a - 5:
            size -= 0.5
        s.write(a + 3 if n == 0 else b - 3, y + 12, head, side="left" if n == 0 else "right", bold=True, size=size)
    items, groups = [], {}
    y += 18
    for name in r.sample(things, r.randint(1, 5)):
        q, p, rate = D(r.randint(1, 6)), D(r.randint(300, 15000)) / 100, r.choice([D(20), D(20), D("5.5") if not en else D(5)])
        items.append(dict(description=name[1 if en else 0], quantity=q, unit_price=p, line_total=q * p)); groups[rate] = groups.get(rate, 0) + q * p
        percent = f"{rate.normalize():f} %".replace(".", "." if en else ",") if not en else f"{rate.normalize():f}%"
        for n, (b, text) in enumerate(zip(edges[1:], (items[-1]["description"], plain(q, lang), amount(p, lang, sign), percent, amount(q * p, lang, sign), amount(cents(q * p * (100 + rate) / 100), lang, sign)))):
            s.write(45 if n == 0 else b - 3, y + 13, text, side="left" if n == 0 else "right")
        y += 19; s.line(42, y, 553, y)
    net = sum(i["line_total"] for i in items); gross = sum(cents(i * (100 + rate) / 100) for rate, i in groups.items()); y += 22
    for n, (label, value) in enumerate([(any_of(["Total excl. VAT", "Net total"], ["Total HT"]), net), (any_of(["Total VAT", "VAT"], ["Total TVA", "Montant TVA"]), gross - net), (any_of(["Total incl. VAT", "Grand total"], ["Total TTC", "Total à payer"]), gross)]):
        s.write(440, y, label, side="right", bold=n == 2); s.write(550, y, amount(value, lang, sign), side="right", bold=n == 2); y += 15
    return s.done(), answers(items, "VALID", document_number=number, document_date=f"{y0}-{m:02d}-{d:02d}", currency={"£": "GBP", "€": "EUR"}[sign], net_total=net, tax_amount=gross - net, gross_total=gross)


def sections(seed, other=False):
    """A quote that became a bill: titles of the parts of the work stand inside of the table, with the sum of each part."""
    r, work, (y0, m, d), s, en, lang, names, any_of = begin("sections", seed)
    number, taxes = f"{any_of(['INV', 'S'], ['F', 'FACT'])}-{r.randint(1000, 99999)}", [("GST 5%", D(5)), ("QST 9.975%", D("9.975"))] if en else [("TPS (5 %)", D(5)), ("TVQ (9,975 %)", D("9.975"))]
    s.write(42, 58, names[0], bold=True, size=14); s.write(42, 73, f"{r.randint(2, 900)} {any_of(['Sherbrooke Street, Montreal QC H3A 1B9'], ['rue Sherbrooke, Montréal QC H3A 1B9'])}")
    s.write(42, 110, any_of(["INVOICE"], ["FACTURE"]), bold=True, size=16)
    for n, (label, value) in enumerate([(any_of(["No.", "Number"], ["No", "Numéro"]), number), (any_of(["Date"], ["Date"]), written(lang, y0, m, d)), (any_of(["Client"], ["Client"]), names[1]), (any_of(["Project"], ["Projet"]), any_of(["Renovation of the ground floor"], ["Rénovation du rez-de-chaussée"]))]):
        s.write(42, 132 + 14 * n, label, bold=True); s.write(110, 132 + 14 * n, value)
    edges, y = (42, 330, 390, 470, 553), 200
    for n, (a, b, head) in enumerate(zip(edges, edges[1:], (any_of(["Description"], ["Description"]), any_of(["Qty"], ["Qté"]), any_of(["Unit price"], ["Prix unitaire"]), any_of(["Amount"], ["Montant"])))):
        s.fill(a, y, b, y + 17, (0.25, 0.35, 0.45)); s.write(a + 4 if n == 0 else b - 4, y + 12, head, (1, 1, 1), side="left" if n == 0 else "right", bold=True)
    y += 17
    chapters = [(("Démolition", "Demolition"), [("Enlèvement des cloisons", "Removal of partitions"), ("Location d'un conteneur", "Container rental"), ("Évacuation des gravats", "Rubble disposal")]),
                (("Électricité", "Electrical work"), [("Prise murale", "Wall socket"), ("Tableau électrique", "Electrical panel"), ("Câblage de la cuisine", "Kitchen wiring")]),
                (("Finition", "Finishing"), [("Peinture des murs", "Wall painting"), ("Pose de plinthes", "Skirting boards"), ("Nettoyage final", "Final cleaning")])]
    items, sums = [], r.random() < 0.6
    for (title, goods) in r.sample(chapters, r.randint(2, 3)):
        s.fill(42, y, 553, y + 16, (0.92, 0.94, 0.96)); s.write(46, y + 11, title[1 if en else 0], bold=True); y += 16; first = len(items)
        for name in r.sample(goods, r.randint(1, 3)):
            q, p = D(r.randint(1, 40)), D(r.randint(500, 40000)) / 100
            items.append(dict(description=name[1 if en else 0], quantity=q, unit_price=p, line_total=q * p))
            s.write(54, y + 11, items[-1]["description"]); s.write(386, y + 11, plain(q, lang), side="right"); s.write(466, y + 11, amount(p, lang, "$"), side="right"); s.write(549, y + 11, amount(q * p, lang, "$"), side="right"); y += 16
        if sums:
            s.write(466, y + 11, f"{any_of(['Subtotal'], ['Sous-total'])} {title[1 if en else 0]}", side="right", size=8); s.write(549, y + 11, amount(sum(i["line_total"] for i in items[first:]), lang, "$"), side="right", bold=True); y += 16
    s.line(42, y + 2, 553, y + 2); y += 24
    net = sum(i["line_total"] for i in items); values = [cents(net * rate / 100) for _, rate in taxes]
    for n, (label, value) in enumerate([(any_of(["Total before taxes", "Subtotal"], ["Total avant taxes", "Sous-total"]), net), *((label, v) for (label, _), v in zip(taxes, values)), (any_of(["Total", "Amount due"], ["Total", "Montant à payer"]), net + sum(values))]):
        s.write(466, y, label, side="right", bold=n == 3); s.write(549, y, amount(value, lang, "$"), side="right", bold=n == 3); y += 15
    return s.done(), answers(items, "VALID", document_number=number, document_date=f"{y0}-{m:02d}-{d:02d}", currency="CAD", net_total=net, tax_amount=sum(values), gross_total=net + sum(values))


GOODS = [("Boulon galvanisé", "Galvanised bolt"), ("Colle à bois", "Wood glue"), ("Ruban adhésif", "Adhesive tape"), ("Gants de travail", "Work gloves"), ("Pinceau plat", "Flat brush"), ("Équerre en acier", "Steel bracket"), ("Bâche de protection", "Dust sheet"), ("Lame de scie", "Saw blade"),
         ("Mastic acrylique", "Acrylic sealant"), ("Cheville en nylon", "Nylon plug"), ("Rallonge électrique", "Extension lead"), ("Seau en plastique", "Plastic bucket"), ("Niveau à bulle", "Spirit level"), ("Papier abrasif", "Sandpaper"), ("Corde tressée", "Braided rope"), ("Cadenas laiton", "Brass padlock")]


def table_head(s, y, places, heads, dark=False):
    """One row of headings. places: [(x, side)]"""
    for (x, side), head in zip(places, heads):
        s.write(x, y, head, (1, 1, 1) if dark else (0.1, 0.1, 0.12), side=side, bold=True, size=8.5)


def totals_block(s, y, rows, lang, sign, left=440, right=550):
    for n, (label, value) in enumerate(rows):
        s.write(left, y, label, side="right", bold=n == len(rows) - 1); s.write(right, y, ("-" if value < 0 else "") + amount(abs(value), lang, sign), side="right", bold=n == len(rows) - 1); y += 15
    return y


def two_pages(seed, other=False):
    """Many items: the table goes on after the page, with its headings again."""
    r, work, (y0, m, d), s, en, lang, names, any_of = begin("two pages", seed)
    sign, number = (r.choice(["£", "€"]) if en else "€"), f"{r.randint(10**5, 10**6)}"
    count, items = r.randint(24, 44), []
    for n in range(count):
        a, b = r.sample(GOODS, 2); size = r.choice(["10 mm", "25 mm", "40 cm", "2 L", "x 50", "M8"])
        q, p = D(r.randint(1, 60)), D(r.randint(20, 9000)) / 100
        items.append(dict(description=f"{a[1 if en else 0]} {size}", quantity=q, unit_price=p, line_total=q * p))
    heads, places = (any_of(["Description", "Product"], ["Désignation", "Description"]), any_of(["Quantity", "Qty"], ["Quantité", "Qté"]), any_of(["Unit price", "Price"], ["Prix unitaire", "P.U. HT"]), any_of(["Total", "Amount"], ["Total HT", "Montant"])), ((46, "left"), (360, "right"), (455, "right"), (549, "right"))
    pages, left, page, y = 2, list(items), 1, 0
    while left:
        s.write(42, 50, names[0], bold=True, size=13); s.write(553, 50, any_of([f"Page {page} of {pages}"], [f"Page {page} sur {pages}"]), side="right", size=8)
        if page == 1:
            s.write(42, 95, any_of(["Invoice"], ["Facture"]), bold=True, size=18)
            for n, (label, value) in enumerate([(any_of(["Invoice number", "Invoice no."], ["Numéro de facture", "Facture n°"]), number), (any_of(["Invoice date"], ["Date de facture"]), f"{d:02d}/{m:02d}/{y0}"), (any_of(["Customer"], ["Client"]), names[1])]):
                s.write(42, 118 + 13 * n, label); s.write(150, 118 + 13 * n, value)
        else:
            s.write(42, 66, any_of([f"Invoice {number}"], [f"Facture {number}"]), size=8)
        y = 185 if page == 1 else 95
        table_head(s, y, places, heads); s.line(42, y + 5, 553, y + 5); y += 18
        while left and y < 760:
            i = left.pop(0)
            for (x, side), text in zip(places, (i["description"], plain(i["quantity"], lang), amount(i["unit_price"], lang, ""), amount(i["line_total"], lang, ""))):
                s.write(x, y, text, side=side)
            y += 17
        if left or page < pages:
            s.c.showPage(); page += 1
            if not left:  # only the totals stand on the last page
                s.write(42, 50, names[0], bold=True, size=13); s.write(553, 50, any_of([f"Page {page} of {pages}"], [f"Page {page} sur {pages}"]), side="right", size=8); y = 90
    net = sum(i["line_total"] for i in items); tax = cents(net * 20 / 100)
    totals_block(s, y + 15, [(any_of(["Subtotal", "Net total"], ["Total HT", "Sous-total"]), net), (any_of(["VAT 20%"], ["TVA 20 %"]), tax), (any_of(["Total due", "Total incl. VAT"], ["Total TTC", "Net à payer"]), net + tax)], lang, sign)
    return s.done(), answers(items, "VALID", document_number=number, document_date=f"{y0}-{m:02d}-{d:02d}", currency={"£": "GBP", "€": "EUR"}[sign], net_total=net, tax_amount=tax, gross_total=net + tax)


def wholesale(seed, other=False):
    """A dealer: codes, units and a discount in percent on every line."""
    r, work, (y0, m, d), s, en, lang, names, any_of = begin("wholesale", seed)
    number, code = f"{r.randint(10**6, 10**7)}", r.choice(["#####", "AA-####", "###.###"])
    fill = lambda: "".join(str(r.randint(1, 9)) if c == "#" else r.choice("BCDFGHK") if c == "A" else c for c in code)
    s.write(42, 55, names[0], bold=True, size=15); s.write(42, 70, f"{r.randint(2, 900)} {any_of(['Dock Road, Vancouver BC V6A 1A1'], ['boulevard Industriel, Québec QC G1N 2A1'])}", size=8)
    s.box(340, 40, 553, 100)
    for n, (label, value) in enumerate([(any_of(["INVOICE NO.", "Invoice number"], ["FACTURE NO", "No de facture"]), number), (any_of(["DATE", "Invoice date"], ["DATE", "Date de facture"]), f"{y0}-{m:02d}-{d:02d}"), (any_of(["CUSTOMER NO."], ["NO CLIENT"]), str(r.randint(1000, 99999)))]):
        s.write(347, 56 + 16 * n, label, bold=True, size=8); s.write(546, 56 + 16 * n, value, side="right")
    s.write(42, 120, any_of(["Sold to:"], ["Vendu à :"]), bold=True); s.write(42, 133, names[1])
    places, y = ((46, "left"), (115, "left"), (330, "right"), (345, "left"), (430, "right"), (480, "right"), (549, "right")), 165
    s.fill(42, y - 12, 553, y + 5, (0.85, 0.85, 0.85))
    table_head(s, y, places, (any_of(["Item no.", "Code", "SKU"], ["Code", "No article", "Réf."]), any_of(["Description"], ["Description", "Désignation"]), any_of(["Qty"], ["Qté"]), any_of(["Unit"], ["Unité"]), any_of(["Unit price", "Price"], ["Prix unitaire", "Prix"]), any_of(["Disc. %"], ["Rem. %", "Esc. %"]), any_of(["Amount", "Extension"], ["Montant"])))
    items = []
    for name in r.sample(GOODS, r.randint(2, 12)):
        q, p, off = D(r.randint(1, 80)), D(r.randint(50, 20000)) / 100, r.choice([None, None, D(5), D(10), D(15)])
        total = cents(q * p * (100 - (off or 0)) / 100)
        items.append(dict(material=fill(), description=name[1 if en else 0], quantity=q, unit=any_of(["EA", "BOX"], ["UN", "BTE"]), unit_price=p, discount_percent=off, line_total=total)); y += 18
        for (x, side), text in zip(places, (items[-1]["material"], items[-1]["description"], plain(q, lang), items[-1]["unit"], amount(p, lang, ""), f"{off}" if off else "", amount(total, lang, ""))):
            s.write(x, y, text, side=side)
    net = sum(i["line_total"] for i in items); rates = [("GST 5%", D(5)), ("PST 7%", D(7))] if en else [("TPS 5 %", D(5)), ("TVQ 9,975 %", D("9.975"))]; taxes = [cents(net * rate / 100) for _, rate in rates]
    s.line(42, y + 8, 553, y + 8)
    totals_block(s, y + 26, [(any_of(["Subtotal"], ["Sous-total"]), net), *((label, t) for (label, _), t in zip(rates, taxes)), (any_of(["TOTAL", "Total CAD"], ["TOTAL", "Total CAD"]), net + sum(taxes))], lang, "$")
    return s.done(), answers(items, "VALID", document_number=number, document_date=f"{y0}-{m:02d}-{d:02d}", currency="CAD", net_total=net, tax_amount=sum(taxes), gross_total=net + sum(taxes))


def timesheet(seed, other=False):
    """The hours of a month, one line per day, with the sum of the hours above the totals."""
    r, work, (y0, m, d), s, en, lang, names, any_of = begin("timesheet", seed)
    number, sign, rate = f"{y0}/{r.randint(1, 99):02d}", r.choice(["£", "€"]) if en else "€", D(r.randint(5, 24)) * 5
    s.write(42, 60, any_of(["INVOICE", "Invoice for services"], ["FACTURE", "Facture de prestations"]), bold=True, size=16)
    for n, (label, value) in enumerate([(any_of(["Invoice no:", "Invoice number:"], ["Facture n° :", "N° de facture :"]), number), (any_of(["Date:", "Issue date:"], ["Date :", "Date d'émission :"]), written(lang, y0, m, 28)), (any_of(["From:"], ["De :"]), names[0]), (any_of(["To:"], ["À :"]), names[1]), (any_of(["Period:"], ["Période :"]), f"{MONTHS[lang][m - 1]} {y0}")]):
        s.write(42, 85 + 14 * n, label, bold=True); s.write(140, 85 + 14 * n, value)
    places, y, items = ((42, "left"), (120, "left"), (380, "right"), (465, "right"), (553, "right")), 180, []
    table_head(s, y, places, (any_of(["Date", "Day"], ["Date", "Jour"]), any_of(["Task", "Work done"], ["Tâche", "Description", "Travail effectué"]), any_of(["Hours"], ["Heures", "Nb heures"]), any_of(["Rate", "Hourly rate"], ["Taux", "Taux horaire"]), any_of(["Total", "Amount"], ["Total", "Montant"])))
    s.line(42, y + 5, 553, y + 5)
    for day in sorted(r.sample(range(1, 28), r.randint(3, 14))):
        q = D(r.randint(2, 18)) / 2; y += 16; name = r.choice(work)[1 if en else 0]
        items.append(dict(description=name, quantity=q, unit_price=rate, line_total=cents(q * rate)))
        for (x, side), text in zip(places, (f"{day:02d}/{m:02d}/{y0}", name, plain(q, lang), amount(rate, lang, sign), amount(items[-1]["line_total"], lang, sign))):
            s.write(x, y, text, side=side)
    net, hours = sum(i["line_total"] for i in items), sum(i["quantity"] for i in items); tax = cents(net * 20 / 100)
    s.line(42, y + 7, 553, y + 7); y += 22; s.write(120, y, any_of(["Total hours"], ["Total heures", "Total des heures"]), bold=True); s.write(380, y, plain(hours, lang), side="right", bold=True)
    totals_block(s, y + 24, [(any_of(["Net", "Subtotal"], ["Total HT", "Montant HT"]), net), (any_of(["VAT at 20%", "VAT (20%)"], ["TVA 20 %"]), tax), (any_of(["Total", "Amount to pay"], ["Total TTC", "Montant à régler"]), net + tax)], lang, sign, 465, 553)
    return s.done(), answers(items, "VALID", document_number=number, document_date=f"{y0}-{m:02d}-28", currency={"£": "GBP", "€": "EUR"}[sign], net_total=net, tax_amount=tax, gross_total=net + tax)


def rental(seed, other=False):
    """Rented machines: from, to, days and the price of a day."""
    r, work, (y0, m, d), s, en, lang, names, any_of = begin("rental", seed)
    machines, number = [("Mini-pelle", "Mini excavator"), ("Bétonnière", "Concrete mixer"), ("Échafaudage", "Scaffolding"), ("Nacelle élévatrice", "Boom lift"), ("Compresseur", "Air compressor"), ("Remorque plateau", "Flatbed trailer")], f"{any_of(['R'], ['L'])}{r.randint(1000, 99999)}"
    s.write(553, 55, names[0], side="right", bold=True, size=15); s.write(42, 55, any_of(["Rental invoice"], ["Facture de location"]), bold=True, size=15)
    for n, (label, value) in enumerate([(any_of(["Invoice #", "Invoice no"], ["Facture no", "Numéro de facture"]), number), (any_of(["Invoice date", "Date"], ["Date de facturation", "Date"]), f"{y0}-{m:02d}-28"), (any_of(["Customer"], ["Client"]), names[1])]):
        s.write(42, 85 + 14 * n, label); s.write(140, 85 + 14 * n, value, bold=True)
    s.write(553, 85, any_of(["88 Dock Road, Calgary AB T2P 1A1"], ["88 rue du Quai, Trois-Rivières QC G9A 1A1"]), side="right", size=8)
    places, y, items = ((46, "left"), (270, "right"), (345, "right"), (395, "right"), (470, "right"), (549, "right")), 160, []
    s.fill(42, y - 12, 553, y + 5, (0.3, 0.3, 0.3))
    table_head(s, y, places, (any_of(["Equipment", "Description"], ["Équipement", "Description"]), any_of(["From"], ["Du", "Début"]), any_of(["To"], ["Au", "Fin"]), any_of(["Days"], ["Jours"]), any_of(["Rate/day", "Daily rate"], ["Tarif/jour", "Prix par jour"]), any_of(["Total", "Amount"], ["Total", "Montant"])), dark=True)
    for machine in r.sample(machines, r.randint(1, 5)):
        a = r.randint(1, 14); b = r.randint(a, 27); q, p = D(b - a + 1), D(r.randint(2000, 45000)) / 100; y += 18
        items.append(dict(description=machine[1 if en else 0], quantity=q, unit_price=p, line_total=q * p))
        for (x, side), text in zip(places, (items[-1]["description"], f"{y0}-{m:02d}-{a:02d}", f"{y0}-{m:02d}-{b:02d}", plain(q, lang), amount(p, lang, "$"), amount(q * p, lang, "$"))):
            s.write(x, y, text, side=side)
    net = sum(i["line_total"] for i in items); rates = [("GST 5%", D(5))] if en else [("TPS 5 %", D(5)), ("TVQ 9,975 %", D("9.975"))]; taxes = [cents(net * rate / 100) for _, rate in rates]
    s.line(42, y + 8, 553, y + 8)
    totals_block(s, y + 26, [(any_of(["Subtotal"], ["Sous-total"]), net), *((label, t) for (label, _), t in zip(rates, taxes)), (any_of(["Total", "Total due"], ["Total", "Total à payer"]), net + sum(taxes))], lang, "$")
    return s.done(), answers(items, "VALID", document_number=number, document_date=f"{y0}-{m:02d}-28", currency="CAD", net_total=net, tax_amount=sum(taxes), gross_total=net + sum(taxes))


def deposit(seed, other=False):
    """The final bill after a deposit: the total, what was paid before, and the rest."""
    r, work, (y0, m, d), s, en, lang, names, any_of = begin("deposit", seed)
    number, sign = f"{any_of(['F', 'INV'], ['FA', 'F'])}{y0}{r.randint(1, 999):03d}", r.choice(["£", "€"]) if en else "€"
    s.write(42, 58, names[0], bold=True, size=14); s.write(42, 100, any_of(["Final invoice", "Invoice"], ["Facture de solde", "Facture"]) + f" {number}", bold=True, size=14)
    s.write(42, 118, any_of([f"Date of invoice: {written(lang, y0, m, d)}", f"Issued on {written(lang, y0, m, d)}"], [f"Date de la facture : {written(lang, y0, m, d)}", f"Émise le {written(lang, y0, m, d)}"])); s.write(553, 100, names[1], side="right", bold=True)
    places, y, items = ((46, "left"), (350, "right"), (450, "right"), (549, "right")), 160, []
    s.line(42, y - 13, 553, y - 13); table_head(s, y, places, (any_of(["Description", "Work"], ["Désignation", "Travaux"]), any_of(["Qty", "Quantity"], ["Quantité", "Qté"]), any_of(["Unit price"], ["Prix unitaire HT", "PU HT"]), any_of(["Total", "Net amount"], ["Total HT", "Montant HT"]))); s.line(42, y + 6, 553, y + 6)
    for name in r.sample(work, r.randint(2, 6)):
        q, p = D(r.randint(1, 30)), D(r.randint(1000, 90000)) / 100; y += 19
        items.append(dict(description=name[1 if en else 0], quantity=q, unit_price=p, line_total=q * p))
        for (x, side), text in zip(places, (items[-1]["description"], plain(q, lang), amount(p, lang, sign), amount(q * p, lang, sign))):
            s.write(x, y, text, side=side)
    net = sum(i["line_total"] for i in items); tax = cents(net * 20 / 100); paid = cents((net + tax) * r.choice([30, 40, 50]) / 100)
    s.line(42, y + 8, 553, y + 8)
    before = f"{r.randint(1, 28):02d}/{m:02d}/{y0 - 1}"
    totals_block(s, y + 28, [(any_of(["Total excl. VAT", "Subtotal"], ["Total HT"]), net), (any_of(["VAT 20%"], ["TVA 20 %"]), tax), (any_of(["Total incl. VAT", "Total"], ["Total TTC"]), net + tax), (any_of(["Deposit received", f"Deposit paid on {before}"], ["Acompte versé", f"Acompte reçu le {before}"]), -paid), (any_of(["Balance due", "Remaining balance"], ["Solde à payer", "Reste à payer"]), net + tax - paid)], lang, sign)
    return s.done(), answers(items, "VALID", document_number=number, document_date=f"{y0}-{m:02d}-{d:02d}", currency={"£": "GBP", "€": "EUR"}[sign], net_total=net, tax_amount=tax, gross_total=net + tax)


def membership(seed, other=False):
    """A club or a school: one to three lines with only an amount, no tax."""
    r, work, (y0, m, d), s, en, lang, names, any_of = begin("membership", seed)
    number, sign = str(r.randint(100, 99999)), r.choice(["£", "€"]) if en else "€"
    s.write(297, 60, any_of(["Harbour Rowing Club", "Hill School of Music"], ["Club d'aviron du Port", "École de musique de la Colline"]), side="middle", bold=True, size=16)
    s.write(297, 100, any_of(["Invoice"], ["Facture"]), side="middle", size=16)
    s.write(42, 135, any_of([f"Invoice number: {number}"], [f"Numéro de facture : {number}"])); s.write(553, 135, any_of([f"Date: {written(lang, y0, m, d)}"], [f"Date : {written(lang, y0, m, d)}"]), side="right"); s.write(42, 150, any_of([f"Member: {names[1]}"], [f"Membre : {names[1]}"]))
    y, things = 185, [("Cotisation annuelle", "Annual membership"), ("Licence sportive", "Sports licence"), ("Location de casier", "Locker rental"), ("Stage de printemps", "Spring course"), ("Assurance", "Insurance")]
    s.box(42, y, 440, y + 18); s.box(440, y, 553, y + 18); s.write(47, y + 12, any_of(["Description", "Details"], ["Description", "Libellé"]), bold=True); s.write(548, y + 12, any_of(["Amount"], ["Montant"]), side="right", bold=True)
    items = []
    for name in r.sample(things, r.randint(1, 3)):
        y += 18; items.append(dict(description=name[1 if en else 0], quantity=None, unit_price=None, line_total=D(r.randint(10, 400))))
        s.box(42, y, 440, y + 18); s.box(440, y, 553, y + 18); s.write(47, y + 12, items[-1]["description"]); s.write(548, y + 12, amount(items[-1]["line_total"], lang, sign), side="right")
    y += 18; total = sum(i["line_total"] for i in items)
    s.box(42, y, 440, y + 18); s.box(440, y, 553, y + 18); s.write(435, y + 12, any_of(["Total", "Total to pay"], ["Total", "Total à payer"]), side="right", bold=True); s.write(548, y + 12, amount(total, lang, sign), side="right", bold=True)
    s.write(42, y + 45, any_of(["No VAT is charged. Thank you for paying within 30 days."], ["Association non assujettie à la TVA. Merci de régler sous 30 jours."]))
    return s.done(), answers(items, "VALID", document_number=number, document_date=f"{y0}-{m:02d}-{d:02d}", currency={"£": "GBP", "€": "EUR"}[sign], net_total=None, tax_amount=None, gross_total=total)


LAYOUTS = {"two_pages": two_pages, "wholesale": wholesale, "timesheet": timesheet, "rental": rental, "deposit": deposit, "membership": membership, "generator": generator, "contractor": contractor, "minimal": minimal, "workshop": workshop, "subscription": subscription, "consultant": consultant, "line_taxes": line_taxes, "sections": sections}
TEMPLATES = {"banner": banner, "legal": legal, "letterhead": letterhead, "freelance": freelance}


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--first", type=int, default=1)
    parser.add_argument("--count", type=int, default=5, help="how many bills of each form")
    parser.add_argument("--words", type=int, choices=range(6), default=0, help="1 to 5: other words, fonts and details")
    parser.add_argument("--more", action="store_true", help="the further layouts instead of the four templates")
    args = parser.parse_args()
    args.folder.mkdir(parents=True, exist_ok=True)
    for form, make in (LAYOUTS if args.more else TEMPLATES).items():
        for seed in range(args.first, args.first + args.count):
            name = f"{form}_{args.words}_{seed}"
            pdf, right = make(seed, args.words)
            (args.folder / f"{name}.pdf").write_bytes(pdf)
            (args.folder / f"{name}.json").write_text(json.dumps({"trick": form, "documents": [right]}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
