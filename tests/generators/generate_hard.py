"""Make difficult synthetic PDFs, each with one or more tricks that real forms use. Made to break the parser.

    python -m tests.generators.generate_hard FOLDER [--first SEED] [--count N] [--trick NAME ...] [--mix N]

For every NAME.pdf there is a NAME.json: {"trick": ..., "documents": [the right answers]}. No real document was used.
"""
import argparse
import datetime
import io
import json
import random
from decimal import Decimal
from pathlib import Path

from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

from .generate_synthetic import CENT, CITIES, MORE, NAMES, PARTS, PLACES, SIGNS, STREETS, UNITS, scan

MONTHS = {
    "en": "January February March April May June July August September October November December".split(),
    "fr": "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split(),
}
SHORT = {
    "en": "Jan Feb Mar Apr May Jun Jul Aug Sept Oct Nov Dec".split(),
    "fr": "janv. févr. mars avr. mai juin juil. août sept. oct. nov. déc.".split(),
}
# {c} is the currency, {r} the rate of the tax
W = {
    "en": dict(
        INVOICE=["Invoice", "Tax Invoice", "Service Invoice"], PURCHASE_ORDER=["Purchase Order", "Blanket Purchase Order", "Order"],
        PAYMENT_ADVICE=["Payment Advice", "Remittance Advice", "Advice of Payment", "Payment Notification"], STOCK_LIST=["Stock Overview", "Warehouse Stock", "Inventory List", "Stock on Hand"],
        no_INVOICE=["Invoice no.", "Our invoice number", "Bill number", "Number"], no_PURCHASE_ORDER=["Our order no.", "PO number", "Order reference no.", "Number"],
        no_PAYMENT_ADVICE=["Payment document", "Payment reference", "Voucher no."], date=["Date", "Invoice dated", "Date of document", "Printed on"], vendor=["Your vendor no. with us", "Supplier account no."],
        net=["Total value excluding VAT {c}", "Net value of all items", "Sum of items without tax", "Amount before tax in {c}", "Items total", "Total net {c}"],
        tax=["plus {r}% VAT", "VAT {r}% on net value", "Value added tax {r} %", "Tax ({r}%) {c}", "Output tax {r}%"],
        gross=["Total including {r}% VAT", "Final amount", "Total invoiced {c}", "Amount to be paid", "Total payable in {c}", "Invoice amount", "Final total {c}"],
        paid=["Amount paid", "Payment amount", "Total payment", "Transfer amount"], shipping=["Shipping and handling", "Freight charges", "Postage & packing"], discount=["Discount 5%", "Special discount", "Less 5 % rebate"],
        rounding=["Rounding", "Rounding difference"], subtotal=["Subtotal group", "Section total"], group=["Workshop", "Office", "Site B"], incl=["including {r}% VAT", "VAT {r}% included"],
        item_no=["Item", "Pos", "No."], material=["Material", "Article no.", "Item code"], description=["Description", "Product", "Designation"], quantity=["Quantity", "Qty", "Qty ordered"], unit=["Unit", "UM"],
        unit_price=["Unit price", "Net price", "Price/unit", "Price ({c})"], line_total=["Net amount", "Amount ({c})", "Total ({c})", "Line value"], price_per=["Per", "Price unit", "per"], discount_percent=["Disc. %", "Discount %", "Rebate %"],
        reference=["Invoice number", "Document number", "Your invoice", "Invoice"], reference_date=["Date", "Invoice date", "Doc. date"], cash=["Cash discount", "Discount", "Deduction"], stock=["Stock", "Unrestricted", "Stock qty", "On hand"],
        value=["Value", "Stock value", "Value ({c})"], sloc=["SLoc", "Stor. loc.", "Location"], moved=["Last movement", "Last mvmt", "Last receipt"], place="{city}, {d} {month} {y}", intro="We thank you for your order and invoice you as follows:",
        intro_po="Please deliver the following goods:", intro_pay="We have transferred the following items to your account:", price="Price", per="per", final="Items total", slip=["Receipt", "Payment part", "Account / Payable to", "Reference", "Payable by", "Currency", "Amount", "Additional information"],
        due="Payable until", customer="Customer no.", phone="Phone", page="Page {n} of {m}", weight=["Net weight", "Gross weight"], batch="Batch"),
    "fr": dict(
        INVOICE=["Facture", "Facture de services", "Facture commerciale"], PURCHASE_ORDER=["Bon de commande", "Commande d'achat", "Commande"],
        PAYMENT_ADVICE=["Avis de paiement", "Avis de virement", "Bordereau de paiement"], STOCK_LIST=["État des stocks", "Liste des stocks", "Inventaire"],
        no_INVOICE=["Facture no", "Notre numéro de facture", "N° facture", "Numéro"], no_PURCHASE_ORDER=["Notre commande n°", "Commande no", "N° commande", "Numéro"],
        no_PAYMENT_ADVICE=["Pièce de paiement", "N° de pièce", "Référence de paiement"], date=["Date", "Date du document", "Établie le", "Date d'émission"], vendor=["Votre n° fournisseur chez nous", "Compte fournisseur"],
        net=["Total hors TVA {c}", "Valeur nette de tous les articles", "Total articles", "Montant avant taxes", "Total net HT {c}"],
        tax=["TVA {r} % sur valeur nette", "plus TVA {r} %", "Taxe sur la valeur ajoutée {r} %", "TVA ({r} %) {c}", "Taxe collectée {r} %"],
        gross=["Total facturé {c}", "Montant final", "Total TVA comprise", "Montant à régler", "Total à payer {c}", "Total général TTC"],
        paid=["Montant payé", "Montant du virement", "Total du paiement", "Montant réglé"], shipping=["Frais de port", "Frais d'expédition", "Transport et emballage"], discount=["Remise 5 %", "Remise spéciale", "Rabais 5 %"],
        rounding=["Arrondi", "Différence d'arrondi"], subtotal=["Sous-total groupe", "Total section"], group=["Atelier", "Bureau", "Site B"], incl=["dont TVA {r} %", "TVA {r} % incluse"],
        item_no=["Pos.", "Ligne", "N°"], material=["Référence", "Code article", "Article"], description=["Désignation", "Libellé", "Description de l'article"], quantity=["Quantité", "Qté", "Nombre"], unit=["Unité", "UQ"],
        unit_price=["Prix unitaire", "Prix HT", "P.U. HT", "Prix/unité"], line_total=["Montant ({c})", "Total ({c})", "Valeur nette", "Montant net"], price_per=["par", "Base prix", "pour"], discount_percent=["Remise %", "Rem. %", "% remise"],
        reference=["Votre facture", "N° de facture", "Pièce", "Facture"], reference_date=["Date", "Date facture", "Date pièce"], cash=["Escompte", "Déduction", "Remise"], stock=["Stock", "Quantité en stock", "Stock libre", "Stock disponible"],
        value=["Valeur", "Valeur du stock", "Valeur ({c})"], sloc=["Magasin", "Emplacement", "Mag."], moved=["Dernier mouvement", "Dernière entrée", "Dern. mvt"], place="{city}, le {d} {month} {y}", intro="Nous vous facturons les prestations suivantes :",
        intro_po="Veuillez livrer les articles suivants :", intro_pay="Nous avons réglé les factures suivantes par virement :", price="Prix", per="par", final="Total articles", slip=["Récépissé", "Section paiement", "Compte / Payable à", "Référence", "Payable par", "Monnaie", "Montant", "Informations supplémentaires"],
        due="Payable jusqu'au", customer="N° client", phone="Téléphone", page="Page {n} sur {m}", weight=["Poids net", "Poids brut"], batch="Lot"),
}

# Words that only some tricks need
EXTRA = {
    "en": dict(currency="Currency", ordered="Ordered", delivered="Delivered", open="Open", net_price="Net price", list_price="List price", tax_rate="VAT %", line_tax="VAT", line_gross="Gross", serial="Serial no.", carry=("Carried forward", "Brought forward"),
               deposit="Deposit received", balance="Balance due", foreign="Total in {f} at a rate of {k}", pay="Please transfer the amount of {a} {c} by {d}.", worth="The total value of this order is {a} {c}.", taxes=("VAT rate", "Net value", "VAT amount", "Gross value"),
               refs=[("Contract no.", "46"), ("Delivery note", "80"), ("Our VAT ID", "XX"), ("Contact", "Robin Vale"), ("Delivery date", None)]),
    "fr": dict(currency="Devise", ordered="Commandé", delivered="Livré", open="Reste", net_price="Prix net", list_price="Prix catalogue", tax_rate="TVA %", line_tax="TVA", line_gross="TTC", serial="N° de série", carry=("À reporter", "Report"),
               deposit="Acompte versé", balance="Solde à payer", foreign="Total en {f} au taux de {k}", pay="Merci de virer la somme de {a} {c} avant le {d}.", worth="La valeur totale de cette commande est de {a} {c}.", taxes=("Taux TVA", "Valeur nette", "Montant TVA", "Valeur brute"),
               refs=[("N° de contrat", "46"), ("Bon de livraison", "80"), ("Notre n° TVA", "XX"), ("Interlocuteur", "Robin Vale"), ("Date de livraison", None)]),
}
SIGNS = SIGNS | {"CHF": "CHF", "INR": "INR"}
WEEKDAYS = {
    "en": "Monday Tuesday Wednesday Thursday Friday Saturday Sunday",
    "fr": "lundi mardi mercredi jeudi vendredi samedi dimanche",
}
# Goods with names that look like labels
TRAPS = {
    "en": ["Total station TS-06", "Tax stamp roll", "Invoice paper A4", "Discount tags, red", "Net 50 x 50 cm", "Order book, 100 pages", "Date stamp"],
    "fr": ["Station totale TS-06", "Papier facture A4", "Timbre dateur", "Filet net 50 cm", "Carnet de commande"],
}
COVER = {
    "en": "Dear Sir or Madam, please find the document on the next page. Kind regards",
    "fr": "Madame, Monsieur, veuillez trouver le document à la page suivante. Cordialement",
}
LAST = {
    "en": ("Total quantity", "Total weight", "Previous balance", "Payment received", "Amount in words: as printed above, only", "Copy", "Bank", "Account no.", "Registered under no. 04820011. Any invoice total not paid within 30 days is charged 8.5 % interest. Orders below 250.00 are charged 15.00."),
    "fr": ("Quantité totale", "Poids total", "Solde précédent", "Paiement reçu", "En toutes lettres : comme ci-dessus", "Copie", "Banque", "N° de compte", "Inscrit sous le n° 04820011. Toute facture non payée sous 30 jours porte 8,5 % d'intérêt. Commande minimale 250,00."),
}
# Dates, numbers and amounts that belong to something else
OTHER = {
    "en": dict(event=["Collected on", "Inspected on", "Site opened on"], yours=[("Your order no.", "Your order dated"), ("Your purchase order", "Purchase order date"), ("Quotation no.", "Date of quotation")],
               replaces="This document replaces no. {n} of {d}.", payments=("Payments received", "Date", "Method", "Amount"), ways=["Card", "Bank transfer", "Cheque"], instalments=("Payable in instalments", "Instalment", "Due", "Amount"),
               recap=("Summary by category", "Category", "Amount"), beside=["Northbank", "Account 0048 2210 77", "Sort code 20-14-46", "Quote 4711.50 when paying", "Office hours 8.00 - 17.30"]),
    "fr": dict(event=["Enlevé le", "Contrôlé le", "Chantier ouvert le"], yours=[("Votre commande n°", "Votre commande du"), ("N° de devis", "Date du devis")],
               replaces="Ce document remplace le n° {n} du {d}.", payments=("Paiements reçus", "Date", "Mode", "Montant"), ways=["Carte", "Virement", "Chèque"], instalments=("Payable en plusieurs fois", "Échéance", "Date limite", "Montant"),
               recap=("Résumé par catégorie", "Catégorie", "Montant"), beside=["Northbank", "Compte 0048 2210 77", "Guichet 20146", "Rappeler 4711,50 au paiement", "Ouvert de 8.00 à 17.30"]),
}
TERMS = ["1. Delivery is made ex works. Claims must be made in writing within 14 days, at the latest 30 days after receipt.", "2. The goods remain our property until they are paid in full (section 449). Interest of 9.00 % p.a. is charged after the due date.",
         "3. A flat fee of 40.00 is due for every reminder. Place of jurisdiction is Springfield, court register HRB 20481.", "4. Prices are subject to change. Orders below 150.00 carry a surcharge of 12.50."]

LOCAL = {"CAD": {5: ("Goods and services tax", "Taxe sur les produits et services", "GST", "TPS"), 13: ("Harmonized sales tax", "Taxe de vente harmonisée", "HST", "TVH")},
         "USD": {8: ("Sales tax", "Taxe de vente", "sales tax", "taxe")}}

# Every trick sets some choices of the form. The choices that it does not set stay plain
TRICKS = {
    # --- known problems
    "odd_totals": dict(),
    "totals_one_row": dict(totals="row"),
    "place_and_date": dict(date="place"),
    "short_month": dict(date="short"),
    "blocks": dict(items="blocks"),
    "slip": dict(slip=True, kind="INVOICE"),
    "payment_advice": dict(kind="PAYMENT_ADVICE"),
    "payment_advice_discount": dict(kind="PAYMENT_ADVICE", cash=True),
    "stock_list": dict(kind="STOCK_LIST"),
    "stock_pipes": dict(kind="STOCK_LIST", items="pipes"),
    "several": dict(several=3, kind="INVOICE"),
    "line_discount": dict(line_discount=True),
    "price_per": dict(per=True),
    "shipping": dict(charge="shipping"),
    "discount": dict(charge="discount"),
    "rounding": dict(charge="rounding"),
    "no_number": dict(number="none"),
    "no_items": dict(items="none", kind="INVOICE"),
    # --- other tricks of real forms
    "two_level": dict(items="two_level"),
    "groups": dict(groups=True, rows=9),
    "swiss_numbers": dict(numbers="swiss"),
    "dash_numbers": dict(numbers="dash"),
    "tax_included": dict(tax="included", kind="INVOICE"),
    "two_taxes": dict(tax="two", kind="INVOICE"),
    "zero_tax": dict(tax="zero", kind="INVOICE"),
    "returns": dict(returns=True),
    "free_item": dict(free=True),
    "number_in_title": dict(number="title"),
    "number_in_sentence": dict(number="sentence"),
    "spaced_title": dict(title="spaced"),
    "fake_bold": dict(title="double"),
    "watermark": dict(watermark=True),
    "long_text": dict(wrap=3),
    "numbers_in_text": dict(texts="numbers"),
    "landscape": dict(wide=True),
    "pipes": dict(items="pipes"),
    "totals_in_table": dict(totals="table"),
    "totals_above": dict(totals="above"),
    "many_pages": dict(rows=70, counter=True),
    "small_letters": dict(size=6),
    "times_form": dict(items="times"),
    # --- rarer tricks
    "two_languages": dict(both=True),
    "indian_numbers": dict(numbers="indian", lang="en"),
    "boxes": dict(meta="boxes"),
    "broken_item": dict(breaks=True, rows=24, wrap=3),
    "rotated": dict(rotated=True),
    "total_in_sentence": dict(spoken=True),
    "deposit": dict(deposit=True, kind="INVOICE"),
    "line_tax": dict(line_tax=True, kind="INVOICE"),
    "tax_table": dict(tax_table=True, kind="INVOICE"),
    "ordered_delivered": dict(ordered=True),
    "list_price": dict(list_price=True, line_discount=True),
    "iso_date": dict(date="iso"),
    "short_year": dict(date="short_year"),
    "foreign_total": dict(foreign=True, kind="INVOICE"),
    "serial_numbers": dict(serial=True),
    "side_text": dict(side_text=True),
    "terms": dict(terms=True),
    "many_references": dict(refs=True),
    "advice_without_title": dict(kind="PAYMENT_ADVICE", title="none"),
    "parentheses": dict(numbers="parens", returns=True, charge="discount"),
    "sign_before": dict(sign="before"),
    "capitals": dict(caps=True),
    "other_order": dict(reorder=True),
    "totals_left": dict(totals="left"),
    "carried_forward": dict(rows=60, carry=True),
    # --- made to mislead
    "misleading_goods": dict(texts="traps"),
    "misleading_company": dict(trap_name=True),
    "dotted_lines": dict(meta="dotted"),
    "weekday": dict(date="weekday"),
    "date_and_time": dict(date="time"),
    "code_after": dict(sign="code"),
    "quantity_one": dict(amounts="one"),
    "same_items": dict(amounts="same", rows=4),
    "tiny_prices": dict(amounts="tiny"),
    "huge_amounts": dict(amounts="huge"),
    "cover_letter": dict(cover=True),
    "money_column": dict(money_column=True),
    "no_spaces": dict(meta="tight"),
    "wide_rows": dict(wide_rows=True, wrap=1),
    "address_block": dict(address=True),
    "ship_to": dict(address=True, refs=True),
    # --- the last round
    "original_and_copy": dict(copy=True),
    "no_headings": dict(headless=True, rows=4),
    "fields_left": dict(mirror=True),
    "title_right": dict(title="right"),
    "small_print": dict(small_print=True),
    "free_item": dict(amounts="gift", rows=4),
    "long_codes": dict(codes="long"),
    "codes_with_spaces": dict(codes="spaces"),
    "sub_items": dict(codes="sub"),
    "tax_base": dict(tax_base=True, kind="INVOICE", tax="one"),
    "bank_table": dict(bank=True),
    "in_words": dict(in_words=True),
    "previous_balance": dict(balance=True, kind="INVOICE"),
    "named_month_dashes": dict(date="dash"),
    "numbered_goods": dict(texts="years"),
    "total_quantity": dict(counts=True),
    # --- Canada, and what nobody can know for certain
    "canada": dict(canada=True, kind="INVOICE", tax="two", sign="before"),
    "quebec": dict(canada=True, lang="fr", kind="INVOICE", tax="two", sign="after"),
    "canada_order": dict(canada=True, kind="PURCHASE_ORDER"),
    "which_dollar": dict(dollar=True, lang="en", money="USD", kind="INVOICE", tax="one", rotated=False),
    "unclear_date": dict(unclear=True, lang="en", money="CAD", date="label", canada=True, kind="INVOICE"),
    # --- seen as a kind of problem in real documents, and rebuilt here
    "summary_row": dict(summary=True, kind="PAYMENT_ADVICE"),
    "untitled_invoice": dict(title="none", kind="INVOICE", number="label"),
    "vendor_heading": dict(address="vendor", kind="PURCHASE_ORDER"),
    "short_vendor_number": dict(short_vendor=True),
    "wrong_total": dict(error=Decimal("30.00")),
    "wrong_line": dict(line_error=True),
    "number_beside_quantity": dict(beside=True, items="table"),
    "slash_headings": dict(slash=True, kind="PAYMENT_ADVICE"),
    "two_moneys": dict(two_moneys=True, lang="en", money="GBP", sign="after", items="table", rows=3),
    "drawn_boxes": dict(boxed=True, items="table"),
    "price_conditions": dict(items="blocks", conditions=True),
    "number_with_space": dict(number="label", spaced_number=True),
    # --- values that belong to something else
    "other_event": dict(event=True),
    "no_date": dict(event=True, no_date=True, date="label"),
    "your_order": dict(yours=True, kind="INVOICE"),
    "replaces_another": dict(replaces=True),
    "payments_received": dict(payments=True, kind="INVOICE"),
    "instalments": dict(instalments=True, kind="INVOICE"),
    "recap_before": dict(recap="before", kind="INVOICE"),
    "recap_after": dict(recap="after", kind="INVOICE"),
    "beside_the_totals": dict(beside_sums=True, totals="stack"),
    "numbers_left": dict(left_numbers=True, items="table"),
    # --- bills of small shops
    "marked_number": dict(number="mark"),
    "marked_number_right": dict(number="mark", title="right"),
    "glued_mark": dict(number="label", mark=True),
    "glued_mark_title": dict(number="title", mark=True),
    "short_number": dict(number="label", short_number=True),
    "short_number_title": dict(number="title", short_number=True, mark=True),
    "short_number_below": dict(number="mark", short_number=True),
    "joined_headings": dict(joined=True, items="table"),
    "joined_headings_advice": dict(joined=True, kind="PAYMENT_ADVICE"),
    "goods_as_item": dict(goods="item", items="table"),
    "more_below": dict(more_below=True, items="table"),
    "text_below_code": dict(goods="code", items="table"),
    "shop_bill": dict(number="mark", title="right", goods="item", more_below=True, items="table", kind="INVOICE"),
    "address_on_two_lines": dict(dollar=True, buyer="USD", lang="en", money="USD", kind="INVOICE", tax="one", rotated=False),
    "delivery_to_canada": dict(dollar=True, buyer="CAD", lang="en", money="USD", kind="INVOICE", tax="one", rotated=False),
}


class Form:
    """One made-up form and its answers. Everything not given is drawn from the seed."""

    def __init__(self, seed, **given):
        self.r = r = random.Random(f"hard {seed}")
        plain = dict(lang=r.choice(["en", "fr"]), kind=r.choice(["INVOICE", "INVOICE", "PURCHASE_ORDER"]), totals="stack", date="label", items="table", slip=False,
                     cash=False, several=1, line_discount=False, per=False, charge=None, number="label", groups=False, numbers="plain", tax="one", returns=False, free=False, title="plain",
                     watermark=False, wrap=0, texts="plain", wide=False, counter=False, size=r.choice([8, 9, 9, 10]), rows=r.choice([1, 2, 3, 5, 9]), error=Decimal(0), line_error=False,
                     font=r.choice(["Helvetica", "Helvetica", "Times-Roman"]), meta=r.choice(["inline", "right", "right"]), ruled=r.choice([False, True]), colon=r.choice([":", ":", ""]), sign=r.choice(["", "", "after"]))
        rare = dict(both=False, breaks=False, rotated=False, spoken=False, deposit=False, line_tax=False, tax_table=False, ordered=False, list_price=False, foreign=False, serial=False, side_text=False, terms=False,
                    refs=False, caps=False, reorder=False, carry=False, trap_name=False, amounts="plain", cover=False, money_column=False, wide_rows=False, address=False, copy=False, summary=False, headless=False, mirror=False, small_print=False, codes="plain", tax_base=False,
                    short_vendor=False, canada=False, dollar=False, unclear=False, early=r.random() < 0.4, bank=False, in_words=False, balance=False, counts=False,
                    beside=False, slash=False, two_moneys=False, boxed=False, conditions=False, spaced_number=False,
                    event=False, no_date=False, yours=False, replaces=False, payments=False, instalments=False, recap=None, beside_sums=False, left_numbers=False,
                    goods=None, more_below=False, buyer=None, mark=False, short_number=False, joined=False)
        for name, value in {**plain, **rare, **given}.items():
            setattr(self, name, value)
        if self.kind in ("PAYMENT_ADVICE", "STOCK_LIST") and self.items not in ("table", "pipes"):
            self.items = "table"
        if self.kind == "PURCHASE_ORDER" and self.charge == "rounding":
            self.kind = "INVOICE"
        if self.items in ("times", "two_level"):
            self.wrap = min(self.wrap, 1)
        if self.items == "times":  # it has no place to print these
            self.line_discount = self.per = False
        if self.items not in ("table", "pipes") or self.kind in ("PAYMENT_ADVICE", "STOCK_LIST"):
            if self.list_price:
                self.line_discount = False
            self.breaks = self.line_tax = self.ordered = self.list_price = self.serial = self.reorder = self.carry = self.money_column = self.wide_rows = self.headless = False
            self.early = self.early and not self.two_moneys
            self.beside = self.boxed = self.two_moneys = False
        if self.summary:  # it prints the date
            self.no_date = False
        if self.counts or self.items == "none":  # the same place on the page
            self.beside_sums = False
        if self.beside:  # "No. Quantity" stand so close that they look like one heading
            self.ordered = self.reorder = self.headless = self.wide = False
        if self.boxed:  # drawn lines around every cell, and headings that fill them
            self.wrap, self.breaks, self.carry, self.groups, self.serial, self.wide_rows, self.headless = min(self.wrap, 1), False, False, False, False, False, False
        if self.kind in ("PAYMENT_ADVICE", "STOCK_LIST") or self.items != "table":
            self.goods, self.more_below = None, False
        if self.goods or self.more_below:  # these print the text of an item in their own way
            self.breaks = self.serial = self.headless = self.beside = self.boxed = self.reorder = self.both = False
            self.wrap = min(self.wrap, 1)
            self.texts = "plain" if self.goods == "code" else self.texts
        if self.buyer:
            self.address = False
        if self.joined:  # "No. Description" is one text above two columns
            self.goods = None
            self.beside = self.boxed = self.reorder = self.both = self.slash = self.headless = False
            self.joined = self.items == "table" and self.kind != "STOCK_LIST"
        if self.number == "mark" and (self.title == "none" or self.date == "place"):  # it stands below the title
            self.title, self.date = "plain" if self.title == "none" else self.title, "label" if self.date == "place" else self.date
        if self.two_moneys:  # prices in one currency, totals in another: nobody can know which one counts
            self.both = self.foreign = self.spoken = self.bank = self.money_column = self.slip = self.canada = self.dollar = self.early = False
        if self.conditions:
            self.line_discount = False
        if self.items in ("blocks", "two_level") and self.codes == "long":  # no place for them
            self.codes = "plain"
        if self.title == "right" and self.date == "place":  # they would stand on each other
            self.title = "plain"
        if self.headless:  # nobody could tell these columns apart
            self.ordered = self.list_price = self.line_tax = self.per = self.line_discount = False
        if self.kind in ("PAYMENT_ADVICE", "STOCK_LIST"):
            self.amounts = self.codes = "plain"
            self.tax_base = self.counts = self.balance = False
        self.last = LAST[self.lang]
        if self.money_column:
            self.sign = ""
        self.w, self.more = W[self.lang], EXTRA[self.lang]
        if self.canada:
            given["money"] = "CAD"
        self.money = "INR" if self.numbers == "indian" else r.choice(["USD", "GBP", "EUR", "CAD"]) if self.lang == "en" else "CHF" if self.numbers == "swiss" else r.choice(["EUR", "EUR", "CAD", "CAD"])
        if self.money in ("CHF", "INR") and self.sign == "after":
            self.sign = ""
        self.money = given.get("money", "CAD" if self.tax == "two" else self.money)
        self.rate = {"CHF": Decimal("8.1"), "USD": 8, "CAD": r.choice([5, 13])}.get(self.money, 20)
        if self.money in LOCAL:  # the names of the taxes there
            local = lambda v: [local(x) for x in v] if isinstance(v, list) else tuple(local(x) for x in v) if isinstance(v, tuple) else v if not isinstance(v, str) else (
                v.replace("Value added tax", LOCAL[self.money][self.rate][0]).replace("Taxe sur la valeur ajoutée", LOCAL[self.money][self.rate][1]).replace("VAT", LOCAL[self.money][self.rate][2]).replace("TVA", LOCAL[self.money][self.rate][3]))
            self.w, self.more = ({k: local(v) for k, v in d.items()} for d in (self.w, self.more))
        if self.dollar:  # nothing tells which dollar it is
            self.both = self.foreign = self.spoken = self.bank = self.money_column = self.early = False
            self.items = "table" if self.items == "blocks" else self.items
            self.sign = r.choice(["before", "after"])
        if self.dollar or self.two_moneys:
            self.w = {k: [x for x in v if "{c}" not in x] if isinstance(v, list) and all(isinstance(x, str) for x in v) else v for k, v in W[self.lang].items()}
        if self.slash:
            self.sign, self.both = "", False
        self.usa = self.money == "USD"
        self.words = {k: r.choice(v) if isinstance(v, list) and k not in ("slip", "group") else v for k, v in self.w.items()}
        if self.kind != "INVOICE":  # no other document prints an "invoice date" as its own
            self.words["date"] = r.choice([d for d in self.w["date"] if not any(x in d for x in ("nvoice", "acture"))])
        if self.both:  # "Quantité / Quantity"
            other = W["fr" if self.lang == "en" else "en"]
            for name, word in self.words.items():
                if isinstance(self.w[name], list) and name not in ("slip", "group") and word != (second := r.choice([d for d in other[name] if name != "date" or not any(x in d for x in ("nvoice", "acture"))])):
                    self.words[name] = f"{word} / {second}"
        if self.kind == "STOCK_LIST" and self.words["value"] == self.words["stock"]:
            self.words["value"] = self.w["value"][0]
        self.company, self.street, self.city = r.choice(["Invoice Solutions Ltd", "Total Order Partners", "Facture Express SARL", "Tax & Net Consulting", "Page Totals Inc."] if self.trap_name else NAMES), r.choice(STREETS), r.choice(CITIES if self.dollar else PLACES.get(self.money, CITIES))

    # --- how it writes values
    def say(self, name):
        return self.words[name].replace("{c}", self.money).replace("{r}", self.num(self.rate, 0 if self.rate == int(self.rate) else 1))

    def num(self, value, places=2):
        text = f"{value:,.{places}f}"
        if self.numbers == "indian" and abs(value) >= 100_000:
            whole, _, rest = f"{abs(value):.{places}f}".partition(".")
            head, tail = whole[:-3], [whole[-3:]]
            while head:
                tail.insert(0, head[-2:]); head = head[:-2]
            return ("-" if value < 0 else "") + ",".join(tail) + ("." + rest if rest else "")
        if self.numbers == "swiss":
            return text.replace(",", "'")
        if self.lang != "en":
            text = text.translate(str.maketrans(",.", " ,"))
        if self.numbers == "dash" and places == 2 and text[-2:] == "00":
            text = text[:-2] + "-"
        return text

    def left(self, name):
        """Does this column start on its left side?"""
        return name not in self.NUMERIC or self.beside and name == "quantity" or self.left_numbers

    def amount(self, value):
        text = f"({self.num(abs(value))})" if self.numbers == "parens" and value < 0 else self.num(value)
        if self.sign == "code":
            return f"{text} {self.money}"
        if self.two_moneys:
            return f"{text} {SIGNS['GBP'] if value in [x['unit_price'] for x in self.lines] else '$'}"
        return SIGNS[self.money] + " " + text if self.sign == "before" else text + (" " + SIGNS[self.money] if self.sign == "after" else "")

    def day(self):
        day = datetime.date(2026, self.r.randint(1, 12), self.r.randint(13, 28))
        if self.unclear:
            return day.replace(day=day.month % 12 + 1)
        if self.date == "short_year" and (self.money == "CAD" or self.two_moneys):  # in Canada, "24/09/26" can begin with the year
            return day.replace(day=13 + day.day % 7)
        return day.replace(day=day.day - 12) if self.early and not (self.money == "CAD" and (self.lang == "en" or self.both)) else day

    def show(self, day, style="label"):
        d, m, y = day.day, day.month, day.year
        if style == "place":
            return self.w["place"].format(city=(self.city.split()[0] if not self.city.split()[0].isdigit() else self.city.split()[-1]).strip(","), d=d, month=MONTHS[self.lang][m - 1], y=y)
        if style == "short":
            name = SHORT[self.lang][m - 1]
            return f"{name} {d}, {y}" if self.usa else f"{d} {name} {y % 100:02d}" if self.lang == "fr" else f"{d} {name} {y}"
        if style == "weekday":
            return f"{WEEKDAYS[self.lang].split()[day.weekday()]}, " + (f"{MONTHS['en'][m - 1]} {d}, {y}" if self.usa else f"{d} {MONTHS[self.lang][m - 1]} {y}")
        if style == "dash":
            return f"{d:02d}-{SHORT[self.lang][m - 1].strip('.').upper()}-{y}"
        if style == "time":
            return self.show(day) + f" {d:02d}:{m + 20:02d}"
        if style == "iso":
            return f"{y}-{m:02d}-{d:02d}"
        if style == "short_year":
            y = y % 100
        return f"{m:02d}/{d:02d}/{y}" if self.usa else f"{d:02d}/{m:02d}/{y}"

    # --- the content
    def content(self):
        r, kind = self.r, self.kind
        self.number_text = r.choice({"INVOICE": ["9{:07d}", "INV-{:06d}", "26/{:05d}"], "PURCHASE_ORDER": ["45{:08d}", "PO{:07d}"], "PAYMENT_ADVICE": ["20{:08d}"], "STOCK_LIST": ["{:06d}"]}[kind]).format(r.randint(1000, 99999))
        if self.spaced_number:
            self.number_text = f"{r.randint(1000, 9999)} {r.randint(1000, 9999)}"
        if self.kind in ("PAYMENT_ADVICE", "STOCK_LIST"):
            self.mark = self.short_number = False
        if self.short_number:
            self.number_text = str(r.randint(2, 99))
        self.when, self.vendor_text = self.day(), str(r.randint(100_000, 999_999) if not self.short_vendor else r.randint(3, 99))
        rows = []
        for n in range(1, self.rows + 1):
            if kind == "PAYMENT_ADVICE":
                total = Decimal(r.randint(1000, 900_000)) / 100
                cash = (total * Decimal("0.02")).quantize(CENT) if self.cash else None
                rows.append(dict(item_no=str(n), reference=r.choice(["{:08d}", "RE-{:06d}", "{:06d}"]).format(r.randint(1000, 99999)), reference_date=self.day(), discount=cash, line_total=total))
                continue
            quantity, price = Decimal(r.randint(1, 900)), Decimal(r.randint(120, 60_000)) / 100
            if self.numbers == "dash" and r.random() < 0.7:
                price = price.quantize(Decimal(1))
            if kind == "STOCK_LIST":
                quantity = Decimal(r.randint(1, 900_000)) / 1000 * (-1 if r.random() < 0.05 else 1)
            text = r.choice(PARTS[self.lang])
            if self.texts == "numbers":
                text = r.choice(["Cable 2,50 mm 100 m", "Pipe 12 x 1.5", "Kit 24V 3.15 A", "DIN 933 M8x40", "Oil 5W-30 4 L"])
            if self.texts == "traps":
                text = r.choice(TRAPS[self.lang])
            if self.texts == "years":
                text = r.choice(["Calendar 2026", "Model 2024, 19.5 V", "Set 3/4 1.250", "Type 100.00 B", "Filter 2025-10"])
            if self.amounts == "gift" and n == 2:
                price = Decimal("0.00")
            if self.amounts == "one":
                quantity = Decimal(1)
            elif self.amounts == "same" and rows:
                quantity, price, text = rows[0]["quantity"], rows[0]["unit_price"], rows[0]["description"].split(", " + MORE[self.lang])[0]
            elif self.amounts == "tiny":
                quantity, price = Decimal(r.randint(1, 90)) * 1000, Decimal(r.randint(12, 990)) / 10000
            elif self.amounts == "huge":
                quantity, price = Decimal(r.randint(900, 9000)), Decimal(r.randint(1_000_000, 90_000_000)) / 100
            if self.wrap:
                text += ", " + " ".join([MORE[self.lang]] * self.wrap)
            per = Decimal(100) if self.per and r.random() < 0.7 else Decimal(1) if self.per else None
            cut = Decimal(r.choice([5, 10, 15] if self.list_price else [0, 5, 10])) if self.line_discount else None
            if self.returns and n == self.rows and n > 1:
                quantity = -Decimal(r.randint(1, 5))
            if self.free and n == max(1, self.rows - 1) and self.rows > 1:
                price = Decimal("0.00")
            total = (quantity * price / (per or 1) * (1 - (cut or Decimal(0)) / 100)).quantize(CENT)
            net_price = (price * (1 - (cut or Decimal(0)) / 100)).quantize(CENT if self.amounts != "tiny" else Decimal("0.0001"))
            if self.list_price and not self.per:
                total = (quantity * net_price).quantize(CENT)
            rows.append(dict(item_no=str(n * 10 if kind == "PURCHASE_ORDER" else n), material=f"{r.choice(['A', 'MX', '10'])}{r.randint(10000, 99999)}", description=text, quantity=quantity,
                             unit=r.choice(UNITS[self.lang]), unit_price=price, price_per=per, discount_percent=cut, line_total=total, sloc=f"{r.randint(1, 9):04d}", moved=self.day(), net_price=net_price, ordered=abs(quantity) + 7 * (n % 3), open=Decimal(7 * (n % 3)),
                             tax_rate=Decimal(self.rate), line_tax=(total * Decimal(self.rate) / 100).quantize(CENT), line_gross=total + (total * Decimal(self.rate) / 100).quantize(CENT)))
        if self.returns and self.rows > 1 and sum(x["line_total"] for x in rows) <= 0:
            rows[0]["quantity"], rows[0]["line_total"] = Decimal(900), (900 * rows[0]["unit_price"] / (rows[0]["price_per"] or 1) * (1 - (rows[0]["discount_percent"] or Decimal(0)) / 100)).quantize(CENT)
        if self.items == "blocks" and all(x.get("price_per") == 1 for x in rows):  # "per 1 PC" says nothing
            for x in rows:
                x["price_per"] = None
        for n, row in enumerate(rows):
            if self.codes == "long":
                row["material"] = f"{r.randint(100_000, 9_999_999):018d}"
            elif self.codes == "spaces":
                row["material"] = f"{r.randint(100, 999)} {r.randint(100, 999)} {r.choice('ABCD')}{r.randint(10, 99)}"
            elif self.codes == "sub":
                row["item_no"] = f"{n // 3 + 1}.{n % 3 + 1}"
        for row in rows if self.more_below or self.goods == "code" else []:
            kinds = {"en": ["Chairs, Furniture", "Tools, Workshop", "Phones, Technology", "Paper, Office Supplies"], "fr": ["Chaises, Mobilier", "Outils, Atelier", "Papier, Fournitures"]}[self.lang]
            row["below"] = [row["description"]] if self.goods == "code" else [r.choice(kinds) + f", {r.choice(['FUR-CH', 'TEC-PH', 'OFF-PA'])}-{r.randint(1000, 9999)}"]
            row["description"] = row["description"] if self.goods == "code" else f"{row['description']} {row['below'][0]}"
        self.lines = rows
        lines = sum(x["line_total"] for x in rows)
        if self.line_error:  # one quantity is printed wrong
            rows[0]["quantity"] += 3
        self.charge_value = {None: None, "shipping": Decimal(r.randint(500, 9000)) / 100, "discount": -(lines * Decimal("0.05")).quantize(CENT), "rounding": None}[self.charge]
        base = lines + (self.charge_value or 0)
        rate = Decimal(self.rate) / 100
        self.net, self.taxes, self.gross = lines, [], base
        if kind == "INVOICE":
            if self.tax == "included":
                self.taxes = [(lines - lines / (1 + rate)).quantize(CENT)]
                self.net, self.gross = lines - self.taxes[0], lines
                self.charge = self.charge_value = None
            elif self.tax == "two":
                self.taxes = [(base * Decimal("0.05")).quantize(CENT), (base * Decimal("0.09975")).quantize(CENT)]
            elif self.tax == "zero":
                self.taxes = [Decimal("0.00")]
            else:
                self.taxes = [(base * rate).quantize(CENT)]
            if self.tax != "included":
                self.gross = base + sum(self.taxes)
        if self.charge == "rounding":
            rounded = (self.gross * 20).quantize(Decimal(1)) / 20
            if rounded == self.gross:
                rounded += Decimal("0.05")
            self.charge_value, self.gross = rounded - self.gross, rounded
        if kind == "PAYMENT_ADVICE":
            self.gross = lines - sum(x["discount"] or 0 for x in rows)
        self.gross += self.error

    def answers(self):
        kind, shown = self.kind, {name for name, *_ in self.columns}
        if self.items in ("blocks",):
            shown = {"item_no", "material", "description", "quantity", "unit", "unit_price", "line_total"} | ({"price_per"} if self.per else set()) | ({"discount_percent"} if self.line_discount else set())
            if self.conditions:
                shown -= {"discount_percent"}
        elif self.items == "times":
            shown = {"description", "quantity", "unit_price", "line_total"}
        elif self.items == "two_level":
            shown |= {"item_no", "material", "description"}
        if self.beside:
            shown |= {"unit"}
        if self.goods == "code":
            shown |= {"description"}
        if kind == "PAYMENT_ADVICE":
            keys = ("item_no", "reference", "reference_date", "discount", "line_total")
        else:
            keys = ("item_no", "material", "description", "quantity", "unit", "unit_price", "price_per", "discount_percent", "line_total")

        def value(line, key):
            v = line.get(key)
            if key not in shown or v is None or key == "discount_percent" and not v and self.items == "blocks":
                return None
            return float(v) if isinstance(v, Decimal) else v.isoformat() if isinstance(v, datetime.date) else v
        items = [] if self.items == "none" else [{k: value(line, k) for k in keys} for line in self.lines]
        full = kind == "INVOICE"
        f = lambda v: None if v is None else float(v)
        wrong = self.error or self.line_error
        complete = self.number != "none" and not self.no_date and items and (not self.dollar or self.buyer == "USD") and not self.unclear and not self.two_moneys
        return dict(document_number=self.number_text if self.number != "none" and kind != "STOCK_LIST" else None, document_type=kind, document_date=None if self.no_date or self.unclear and self.date in ("label", "place") else self.when.isoformat(), vendor_id=self.vendor_text if self.show_vendor else None,
                    currency=None if self.dollar and self.buyer != "USD" or self.two_moneys else self.money if kind != "STOCK_LIST" or self.show_currency or "{c}" in self.words["value"] else None, net_total=f(self.net) if full or self.charge_value is not None else None,
                    tax_amount=f(sum(self.taxes)) if full else None, other_charges=f(self.charge_value), gross_total=f(self.gross) if kind != "STOCK_LIST" else None, items=items,
                    status="MATH_MISMATCH" if wrong and items else "VALID" if complete else "INCOMPLETE")

    # --- drawing
    def draw(self, target):
        """Write the PDF. Returns the answers of every document in it."""
        self.page_size = landscape(A4) if self.wide or self.kind == "STOCK_LIST" else A4
        self.c = canvas.Canvas(target, pagesize=self.page_size[::-1] if self.rotated else self.page_size, invariant=1)
        if self.rotated:
            self.c.setPageRotation(90)
        self.right, self.top = self.page_size[0] - 40, self.page_size[1] - 40
        self.bold = {"Helvetica": "Helvetica-Bold", "Times-Roman": "Times-Bold"}[self.font]
        self.step = self.size + 3
        result = []
        for _ in range(self.several):
            self.content()
            self.show_vendor, self.show_currency = self.kind not in ("STOCK_LIST",) and self.r.random() < 0.6, self.sign == ""
            self.choose_columns()
            self.page, state = 1, self.r.getstate()
            self.start_page()
            if self.cover:  # a letter without any data
                self.y = self.top
                for line in [self.company, self.street, self.city, "", *self.split(COVER[self.lang], 380), "", "Robin Vale"]:
                    self.text(40, self.y, line); self.y -= self.step + 4
                self.new_page()
            self.head()
            {"table": self.table, "pipes": self.table, "blocks": self.blocks, "two_level": self.two_level, "times": self.times, "none": lambda: None}[self.items]()
            if self.kind != "STOCK_LIST":
                self.sums()
            if self.slip:
                self.pay_slip()
            self.foot()
            self.c.showPage()
            result.append(self.answers())
            if self.copy:  # the same once more. It is one document, not two
                self.page = 1
                self.r.setstate(state); self.start_page(); self.text(self.right, self.top + 14, self.last[5], "right", True); self.head()
                {"table": self.table, "pipes": self.table, "blocks": self.blocks, "two_level": self.two_level, "times": self.times, "none": lambda: None}[self.items]()
                if self.kind != "STOCK_LIST":
                    self.sums()
                self.foot(); self.c.showPage()
        self.c.save()
        return result

    def start_page(self):
        if self.rotated:  # the page is stored lying on its side, and shown upright
            self.c.transform(0, 1, -1, 0, self.page_size[1], 0)
        if self.side_text:
            self.c.saveState(); self.c.translate(20, 200); self.c.rotate(90); self.c.setFont(self.font, 6); self.c.drawString(0, 0, "Form 4711-20 / Rev. 03 / 2026   HRB 20481   1,250.00"); self.c.restoreState()

    def text(self, x, y, value, align="left", bold=False, size=None):
        value = value.upper() if self.caps else value
        self.c.setFont(self.bold if bold else self.font, size or self.size)
        {"left": self.c.drawString, "right": self.c.drawRightString, "center": self.c.drawCentredString}[align](x, y, value)

    def foot(self):
        self.text(40, 34, f"{self.company}, {self.street}, {self.city}")
        self.text(40, 22, f"{self.w['phone']}: 555 0134 2288   IBAN: XX12 3456 7890 1234 5678 90   BIC: XXBKDEFF")
        if self.counter:
            self.text(self.right, 34, self.w["page"].format(n=self.page, m=self.last_page), "right")

    last_page = 3

    def head(self):
        r, w = self.r, self.words
        self.y = self.top
        for n, line in enumerate([self.company, self.street, self.city]):
            self.text(self.right - 150 if self.mirror and self.meta != "boxes" else 40, self.y - n * self.step, line)
        if self.watermark:
            self.c.saveState(); self.c.translate(300, 420); self.c.rotate(40); self.c.setFillGray(0.85); self.c.setFont(self.bold, 70); self.c.drawCentredString(0, 0, {"en": "COPY", "fr": "COPIE"}[self.lang]); self.c.restoreState()
        fields = []
        if self.number == "label" and self.kind != "STOCK_LIST":
            if self.mark:  # "Invoice #4711", "Invoice no.: #4711"
                fields.append(r.choice([({"en": {"INVOICE": "Invoice", "PURCHASE_ORDER": "Order"}, "fr": {"INVOICE": "Facture", "PURCHASE_ORDER": "Commande"}}[self.lang][self.kind], f"#{self.number_text}"), (w[f"no_{self.kind}"], f"#{self.number_text}")]))
            elif self.short_number:
                fields.append(({"en": {"INVOICE": "Invoice no.", "PURCHASE_ORDER": "Order number"}, "fr": {"INVOICE": "Facture n°", "PURCHASE_ORDER": "Commande n°"}}[self.lang][self.kind], self.number_text))
            else:
                fields.append((w[f"no_{self.kind}"], self.number_text))
        if self.date != "place" and not self.no_date:
            fields.append((w["date"], self.show(self.when, self.date)))
        if self.show_vendor:
            fields.append((w["vendor"], self.vendor_text))
        if self.show_currency:
            fields.append((self.more["currency"], self.money))
        if self.kind == "INVOICE":
            fields += [(w["customer"], str(r.randint(10_000, 99_999))), (w["due"], self.show(self.day()))]
        if self.refs:
            fields += [(label, start if start and " " in start else f"{start}{r.randint(10**7, 10**8 - 1)}" if start else self.show(self.day())) for label, start in self.more["refs"]]
        other = OTHER[self.lang]
        if self.event:
            fields.append((r.choice(other["event"]), self.show(self.day())))
        if self.yours:
            number, date = r.choice(other["yours"])
            fields += [(number, f"{r.randint(10**6, 10**7)}"), (date, self.show(self.day()))]
        r.shuffle(fields)
        if self.summary:  # the labels in one row, and the values below them
            w["no_PAYMENT_ADVICE"] = {}.get(self.lang, w["no_PAYMENT_ADVICE"])
            fields = [(self.say("paid"), self.amount(self.gross)), (w["no_PAYMENT_ADVICE"], self.number_text), (w["date"], self.show(self.when)), (self.more["currency"], self.money)]
            y, wide = self.top - 5 * self.step, (self.right - 40) / 4
            for n, (label, value) in enumerate(fields):
                self.text(40 + n * wide, y, label, bold=True, size=min(self.size, self.size * (wide - 12) / stringWidth(label.upper(), self.bold, self.size))); self.text(40 + n * wide, y - self.step - 1, value)
            self.y, fields, self.show_vendor = y - 2 * self.step, [], False
        if self.meta == "boxes" and fields:  # every value stands below its label, in a box
            wide = (self.right - 40) / 4
            for n, (label, value) in enumerate(fields):
                x, y = 40 + n % 4 * wide, self.top - 5 * self.step - n // 4 * 30
                self.c.rect(x, y - 16, wide, 28); self.text(x + 4, y + 2, label, size=min(7, 7 * (wide - 8) / stringWidth(label, self.font, 7))); self.text(x + 4, y - 10, value, size=min(self.size, self.size * (wide - 8) / stringWidth(value.upper(), self.font, self.size)))
            self.y, fields = self.top - 5 * self.step - (len(fields) - 1) // 4 * 30 - 20, []
        x = 40 if self.mirror else self.right - 230
        y = self.y
        for label, value in fields:
            if self.meta == "tight":
                self.text(x, y, f"{label}:{value}")
            elif self.meta == "dotted":
                self.text(x, y, label + " " + "." * max(3, int((min(140, 220 - stringWidth(value.upper(), self.font, self.size)) - stringWidth(label, self.font, self.size)) / stringWidth(".", self.font, self.size))) + " " + value)
            elif self.meta == "inline":
                self.text(x, y, f"{label}: {value}")
            else:
                self.text(x, y, label + self.colon); self.text(x + max(130, stringWidth((label + self.colon).upper() if self.caps else label + self.colon, self.font, self.size) + 8), y, value)
            y -= self.step + 1
        self.y = min(y, self.y, self.top - 4 * self.step) - 12
        if self.address:  # who gets the document, and who gets the goods
            for n, label in enumerate({"en": ("Bill to:", "Ship to:"), "fr": ("Adresse de facturation :", "Adresse de livraison :")}[self.lang] if self.address != "vendor" else
                                      {"en": ("Vendor", "Ship to"), "fr": ("Fournisseur", "Livrer à")}[self.lang]):
                for k, line in enumerate([label, "Harrow & Pike", f"{17 + n} Canal Street", "20146 Hamburg"]):
                    self.text(40 + 260 * n, self.y - k * self.step, line, bold=not k)
            self.y -= 5 * self.step + 6
        if self.buyer:  # narrow columns: the country or the postal code stands alone on the last line
            place = r.choice({"USD": [["98103, Seattle,", "Washington, United", "States"], ["Dayton, Ohio, United", "States"], ["17 Canal Street", "Springfield, IL", "62704"]],
                              "CAD": [["17 Canal Street", "Toronto, ON", "M5V 2T6"], ["Montreal,", "Quebec, Canada"]]}[self.buyer])
            for n, lines in enumerate([["Bill To:", "Sam Ortega"], [r.choice(["Ship To:", "Deliver to:", "Delivery address"]), *place]]):
                for k, line in enumerate(lines):
                    self.text(40 + 130 * n, self.y - k * self.step, line, bold=not k)
            self.y -= 6 * self.step
        if self.balance:  # an older debt that is already paid
            for label, value in ((self.last[2], Decimal("1250.40")), (self.last[3], Decimal("-1250.40"))):
                self.text(40, self.y, label + self.colon); self.text(330, self.y, self.num(value), "right"); self.y -= self.step
            self.y -= self.step
        title = w[self.kind]
        if self.number == "title":
            title += (r.choice([" #", " #", " No.", " n°"]) if self.mark else " ") + self.number_text
        if self.title == "spaced":
            title = "  ".join(" ".join(word) for word in title.upper().split())
        if self.title == "right":
            self.text(self.right, self.y, title, "right", True, 15)
        elif self.title != "none":
            self.text(40, self.y, title, bold=True, size=15)
        if self.title == "double":
            self.text(40.4, self.y, title, bold=True, size=15)
        if self.date == "place":
            self.text(self.right, self.y, self.show(self.when, "place"), "right")
        if self.number == "mark":
            self.y -= 2 * self.step
            self.text(self.right if self.title == "right" else 40, self.y, r.choice(["# ", "# ", "#", "No. ", "N° "]) + self.number_text, "right" if self.title == "right" else "left", size=r.choice([self.size, 12]))
        self.y -= 2 * self.step
        intro = w[{"INVOICE": "intro", "PURCHASE_ORDER": "intro_po", "PAYMENT_ADVICE": "intro_pay", "STOCK_LIST": "page"}[self.kind]]
        if self.kind != "STOCK_LIST":
            if self.number == "sentence":
                title = w[self.kind]
                intro = {
    "en": f"This is our {title.lower()} no. {self.number_text} for you.",
    "fr": f"Voici notre {title.lower()} n° {self.number_text} :",
}[self.lang]
            self.text(40, self.y, intro)
            self.y -= 2 * self.step
        if self.replaces:
            self.text(40, self.y, other["replaces"].format(n=f"9{r.randint(10**6, 10**7)}", d=self.show(self.day()))); self.y -= 2 * self.step
        if self.recap == "before":
            self.small_table(*other["recap"][:1], other["recap"][1:], self.categories())

    def small_table(self, title, heads, rows):
        """A few rows with an amount at the end, which are no items."""
        if self.y < 90 + (len(rows) + 3) * self.step:
            self.new_page()
        self.text(40, self.y, title, bold=True); self.y -= self.step + 2
        for bold, cells in [(True, heads), *((False, row) for row in rows)]:
            for n, cell in enumerate(cells):
                last = n == len(cells) - 1
                self.text(330 if last else 40 + 95 * n, self.y, cell, "right" if last else "left", bold)
            self.y -= self.step
        self.y -= self.step

    def categories(self):
        half = (len(self.lines) + 1) // 2
        return [(name, self.amount(sum(x["line_total"] for x in part))) for name, part in zip(self.w["group"], (self.lines[:half], self.lines[half:])) if part]

    def new_page(self):
        self.foot(); self.c.showPage(); self.page += 1
        self.y = self.top
        self.start_page()

    def choose_columns(self):
        r = self.r
        if self.kind == "PAYMENT_ADVICE":
            columns = ["item_no", "reference", "reference_date"] + (["discount"] if self.cash else []) + ["line_total"]
            if self.slash:
                columns = ["reference_date", "reference", "ours", "line_total"]
        elif self.kind == "STOCK_LIST":
            columns = ["material", "description", "sloc", "quantity", "unit", "line_total", "moved"]
        else:
            columns = ["item_no", "material", "description", "quantity", "unit", "unit_price"] + (["price_per"] if self.per else []) + (["discount_percent"] if self.line_discount else []) + ["line_total"]
            if self.items == "two_level":
                columns = ["quantity", "unit", "unit_price"] + (["price_per"] if self.per else []) + (["discount_percent"] if self.line_discount else []) + ["line_total"]
            elif self.beside:
                columns = ["item_no", "quantity", "description", "unit_price", *(["price_per"] if self.per else []), *(["discount_percent"] if self.line_discount else []), "line_total"]
            elif not self.wide and r.random() < 0.5:
                columns.remove(r.choice(["item_no", "material", "unit"]))
            if self.goods:  # one column says what is sold: its name or its code
                columns = [c for c in columns if c not in ("item_no", "material", "description")]
                columns.insert(0, "description" if self.goods == "item" else "material")
        if self.list_price:
            columns.insert(columns.index("discount_percent") + 1, "net_price")
        if self.ordered:
            at = columns.index("quantity")
            columns[at:at + 1] = ["ordered", "quantity", "open"]
        if self.line_tax:
            columns += ["tax_rate", "line_tax", "line_gross"]
        if self.money_column:
            columns.append("money")
        if self.reorder:
            r.shuffle(columns)
        widths = dict(money=0.9, net_price=1.8, ordered=1.3, open=1.3, tax_rate=1.1, line_tax=1.7, line_gross=2, item_no=1, material=1.7, description=3.6, quantity=1.6, unit=1, unit_price=1.8, price_per=1.1, discount_percent=1.3, line_total=2, sloc=1.4, moved=1.8, reference=2, reference_date=2, discount=1.8, ours=2)
        if self.beside:
            widths["item_no"] = 0.62
        if self.goods == "code":
            widths["material"] = 3.6
        unit, x, self.columns = (self.right - 40) / sum(widths[c] for c in columns), 40, []
        for name in columns:
            self.columns.append((name, x, x + widths[name] * unit - 8))
            x += widths[name] * unit

    @property
    def total_x(self):
        return next(x1 for name, _, x1 in self.columns if name == "line_total")

    def heading(self, name):
        if name == "ours":
            return {"en": "Our reference", "fr": "Notre référence"}[self.lang]
        if self.slash:  # two lines, and a "/" at the end of the first one
            return {"en": {"reference_date": "Invoice|date", "reference": "Your reference/|Invoice number", "line_total": "Payable|{c}"},
                    "fr": {"reference_date": "Date de|facture", "reference": "Votre référence/|N° de facture", "line_total": "À payer|{c}"}}[self.lang][name].replace("{c}", self.money)
        if self.goods and name in ("description", "material"):
            return {"en": "Item", "fr": "Article"}[self.lang]
        if self.beside and name == "item_no":
            return {"en": "NR.", "fr": "N°"}[self.lang]
        if name == "money":
            return {"en": "Curr.", "fr": "Devise"}[self.lang]
        if name in ("net_price", "ordered", "open", "tax_rate", "line_tax", "line_gross"):
            return self.more[name]
        if name == "unit_price" and self.list_price:
            return self.more["list_price"]
        if name == "quantity" and self.ordered:
            return self.more["delivered"]
        key = {"discount": "cash", "sloc": "sloc", "moved": "moved"}.get(name, name)
        if self.kind == "STOCK_LIST":
            key = {"quantity": "stock", "line_total": "value"}.get(name, key)
        return self.say(key)

    def cell(self, name, line):
        value = line.get(name)
        if name == "ours":
            return str(200_000 + 7919 * int(line["item_no"]))
        if self.two_moneys and name == "line_total":
            return f"{self.num(value)} $"
        if self.beside and name == "quantity":
            return f"{self.num(value, 0)} {line['unit']}"
        if name == "money":
            return self.money
        if name in ("unit_price", "net_price") and self.amounts == "tiny":
            return self.num(value, 4) + (f" {self.money}" if self.sign == "code" else "")
        if name in ("line_total", "unit_price", "discount", "net_price", "line_tax", "line_gross"):
            return self.amount(value) if self.kind != "STOCK_LIST" else (self.num(abs(value)) + ("-" if value < 0 else ""))
        if name == "quantity":
            if self.kind == "STOCK_LIST":
                return self.num(abs(value), 3) + ("-" if value < 0 else "")
            return self.num(value, 0)
        if name in ("price_per", "ordered", "open", "tax_rate"):
            return self.num(value, 0 if value == int(value) else 1)
        if name == "discount_percent":
            return self.num(value, 1)
        return self.show(value) if isinstance(value, datetime.date) else value

    NUMERIC = ("quantity", "unit_price", "price_per", "discount_percent", "line_total", "discount", "net_price", "ordered", "open", "tax_rate", "line_tax", "line_gross")

    def table_head(self):
        if self.headless:
            return
        for n, (name, x0, x1) in enumerate(self.columns):
            label = self.heading(name)
            if self.joined and self.columns[0][0] == "item_no" and n < 2:
                if n == 1:
                    continue
                label, x1 = {"en": "No. ", "fr": "N° "}[self.lang] + self.heading(self.columns[1][0]), self.columns[1][2]
            if self.boxed and " " in label:  # as many lines as the box needs
                label = label.replace(" ", "|", 1)
            lines = label.split("|")
            size = min(self.size, *(self.size * (x1 - x0) / stringWidth(part.upper() if self.caps else part, self.bold, self.size) for part in lines if part))
            for k, part in enumerate(lines):
                self.text(x0 if self.left(name) else x1, self.y - k * self.step, part, "left" if self.left(name) else "right", True, size)
        if self.boxed or self.slash:
            self.y -= self.step
        if self.boxed:
            self.draw_boxes(self.y - 5, self.y + 2 * self.step - 1)
        elif self.ruled or self.items == "pipes":
            self.c.line(38, self.y - 4, self.right + 2, self.y - 4)
        self.y -= self.step + 5

    def draw_boxes(self, bottom, top):
        for name, x0, _ in self.columns:
            self.c.line(x0 - 4, bottom, x0 - 4, top)
        end = self.columns[-1][2] + 4
        self.c.line(end, bottom, end, top)
        for y in (bottom, top):
            self.c.line(36, y, end, y)

    def split(self, text, width):
        lines, now = [], ""
        for word in text.split():
            if now and stringWidth(f"{now} {word}".upper() if self.caps else f"{now} {word}", self.font, self.size) > width:
                lines.append(now); now = ""
            now = f"{now} {word}".strip()
        return [*lines, now]

    def table(self):
        self.table_head()
        groups, count = self.w["group"], 0
        for n, line in enumerate(self.lines):
            if self.groups and n % 3 == 0:
                self.text(40, self.y, groups[n // 3 % 3], bold=True); self.y -= self.step + 2
            text = [""] if self.goods == "code" else self.split(line.get("description", "").removesuffix(" " + line["below"][0] if self.more_below else ""), next((x1 - x0 for name, x0, x1 in self.columns if name == "description"), 200))
            space = int((self.y - 70) // self.step)
            if self.breaks and 1 <= space < len(text):  # the rest of the text stands on the next page
                text, rest = text[:space], text[space:]
            else:
                rest = []
                if self.y - (len(text) + self.carry + bool(line.get("below"))) * self.step < 70:
                    if self.carry:
                        self.text(85, self.y, self.more["carry"][0]); self.text(self.total_x, self.y, self.amount(count), "right")
                    self.new_page(); self.table_head()
                    if self.carry:
                        self.text(85, self.y, self.more["carry"][1]); self.text(self.total_x, self.y, self.amount(count), "right"); self.y -= self.step + 3
            for name, x0, x1 in self.columns:
                if name == "description":
                    for k, part in enumerate(text):
                        self.text(x0, self.y - k * self.step, part)
                    continue
                value = self.cell(name, line)
                size = min(self.size, self.size * (x1 - x0) / max(1, stringWidth(value, self.font, self.size)))
                self.text(x0 if self.left(name) else x1, self.y, value, "left" if self.left(name) else "right", size=size)
            if self.boxed:
                self.draw_boxes(self.y - (len(text) - 1) * self.step - 5, self.y + self.step - 1)
            if self.items == "pipes":
                for _, x0, _ in self.columns:
                    self.text(x0 - 5, self.y, "|")
                self.text(self.right + 3, self.y, "|")
            self.y -= len(text) * self.step + (4 if self.boxed else 3 if not self.wide_rows else 16)
            if rest:
                self.new_page(); self.table_head()
                for part in rest:
                    self.text(next(x0 for name, x0, _ in self.columns if name == "description"), self.y, part); self.y -= self.step
                self.y -= 3
            if line.get("below"):  # belongs to the item above it
                self.y += 16 if self.wide_rows else 3
                self.text(self.columns[0][1] if self.goods else next(x0 for name, x0, _ in self.columns if name == "description"), self.y - (3 if self.goods else 0), line["below"][0]); self.y -= self.step + (14 if self.goods else 6) + 13 * self.wide_rows
            if self.serial and n % 2 == 0:
                self.y += 3
                self.text(next(x0 for name, x0, _ in self.columns if name == "description"), self.y, f"{self.more['serial']}: {48210 + n}, {48310 + n}"); self.y -= self.step + 3
            count += line["line_total"]
            if self.groups and n % 3 == 2:
                self.text(self.columns[-1][1] - 40, self.y, self.say("subtotal"), "right"); self.text(self.right - 8, self.y, self.amount(count), "right")
                self.y -= self.step + 6; count = 0

    def blocks(self):
        """Every item takes several lines, with labels, as in the forms that print the price conditions."""
        w = self.w
        for line in self.lines:
            if self.y < 160:
                self.new_page()
            self.text(40, self.y, line["item_no"]); self.text(90, self.y, w["material"][0] + ":"); self.text(180, self.y, line["material"]); self.text(270, self.y, line["description"])
            self.y -= self.step
            self.text(90, self.y, w["batch"] + ":"); self.text(180, self.y, "C" + line["material"][1:4]); self.y -= self.step
            self.text(90, self.y, w["quantity"][0] + ":")
            if self.conditions:  # the unit stands apart, and the prices have headings that nobody knows
                self.text(200, self.y, self.num(line["quantity"], 0), "right"); self.text(212, self.y, line["unit"]); self.y -= self.step
                for x, side, label in ((90, "left", w["price"] + ":"), (180, "left", "Type"), (300, "right", {"en": "Rate", "fr": "Taux"}[self.lang]), (306, "left", "RU"), (350, "left", w["per"]), (420, "right", "CUD"), (self.right, "right", w["value"][0])):
                    self.text(x, self.y, label, side, x > 90, self.size * 0.85)
                self.y -= self.step
                self.text(180, self.y, w["price"]); self.text(330, self.y, f"{self.num(line['unit_price'], 4 if self.amounts == 'tiny' else 2)} {self.money}", "right")
                self.text(350, self.y, w["per"]); self.text(420, self.y, f"{self.num(line['price_per'] or 1, 0)} {line['unit']}", "right"); self.text(self.right, self.y, self.num(line["line_total"]), "right")
                self.y -= self.step + 8
                continue
            self.text(180, self.y, f"{self.num(line['quantity'], 0)} {line['unit']}"); self.y -= self.step
            self.text(90, self.y, w["price"]); self.text(330, self.y, f"{self.num(line['unit_price'], 4 if self.amounts == 'tiny' else 2)} {self.money}", "right")
            self.text(350, self.y, w["per"]); self.text(420, self.y, f"{self.num(line['price_per'] or 1, 0)} {line['unit']}", "right"); self.text(self.right, self.y, self.num(line["line_total"]), "right")
            if line["discount_percent"]:
                self.y -= self.step
                self.text(90, self.y, self.say("discount_percent").replace("%", "").strip() + ":"); self.text(180, self.y, f"{self.num(line['discount_percent'])} %")
            self.y -= self.step + 8

    def two_level(self):
        """The headings and the items take two lines: number, material and text above, amounts below."""
        places = [("item_no", 40), ("material", 85), ("description", 180)]

        def heads():
            for (name, x), end in zip(places, (80, 175, 400)):
                self.text(x, self.y, self.say(name), bold=True, size=min(self.size, self.size * (end - x) / stringWidth(self.say(name).upper(), self.bold, self.size)))
            self.y -= self.step
            for name, x0, x1 in shifted:
                self.text(x1 if name in self.NUMERIC else x0, self.y, self.heading(name), "right" if name in self.NUMERIC else "left", True, self.size * 0.9)
            self.c.line(38, self.y - 4, self.right, self.y - 4)
            self.y -= self.step + 5
        scale = (self.right - 85) / (self.right - 40)
        shifted = [(n, 85 + (a - 40) * scale, 85 + (b - 40) * scale) for n, a, b in self.columns]
        heads()
        for line in self.lines:
            if self.y < 110:
                self.new_page(); heads()
            for name, x in places:
                self.text(x, self.y, line[name])
            self.y -= self.step
            for name, x0, x1 in shifted:
                self.text(x1 if name in self.NUMERIC else x0, self.y, self.cell(name, line), "right" if name in self.NUMERIC else "left")
            self.y -= self.step + 5

    def times(self):
        """No headings: "5 x 12.00" and the total, as on a till receipt."""
        for line in self.lines:
            if self.y < 110:
                self.new_page()
            self.text(40, self.y, line["description"]); self.text(400, self.y, f"{self.num(line['quantity'], 0)} x {self.num(line['unit_price'], 4 if self.amounts == 'tiny' else 2)}", "right"); self.text(self.right, self.y, self.amount(line["line_total"]), "right")
            self.y -= self.step + 3

    def sums(self):
        if self.y < 60 + (8 + 4 * self.tax_table + 4 * self.terms + 2 * self.foreign + 2 * self.spoken + 2 * self.deposit + 2 * self.counts + 2 * self.in_words + 4 * self.bank + 3 * self.small_print) * self.step + (330 if self.slip else 0):
            self.new_page()
        rows = []
        if self.kind == "INVOICE":
            rows.append((self.say("net"), self.net))
            if self.charge in ("shipping", "discount"):
                rows.append((self.say(self.charge), self.charge_value))
            if self.tax == "two":
                first, second = self.r.choice([("GST (5%)", "QST (9.975%)"), ("GST 5 %", "PST 9.975 %"), ("TPS/GST 5%", "TVQ/QST 9.975%")] if self.lang == "en" else
                                              [("TPS (5 %)", "TVQ (9,975 %)"), ("T.P.S. 5,000 %", "T.V.Q. 9,975 %"), ("Montant TPS", "Montant TVQ"), ("TPS/GST 5 %", "TVQ/QST 9,975 %")])
                rows += [(first, self.taxes[0]), (second, self.taxes[1])]
            elif self.tax == "included":
                rows.append((self.say("incl"), self.taxes[0]))
            elif self.tax == "zero":
                rows.append((self.say("tax").replace(str(self.rate), "0"), self.taxes[0]))
            else:
                rows.append((self.say("tax"), self.taxes[0]))
            if self.charge == "rounding":
                rows.append((self.say("rounding"), self.charge_value))
            rows.append((self.say("gross"), self.gross))
        elif self.kind == "PURCHASE_ORDER":
            if self.charge_value is not None:
                rows += [(self.say("net"), self.net), (self.say(self.charge), self.charge_value)]
            rows.append((self.say("gross") if self.charge_value is not None or "{r}" not in self.words["gross"] else "Total", self.gross))
        elif not self.summary:
            rows.append((self.say("paid"), self.gross))
        if self.spoken and self.kind != "PAYMENT_ADVICE":
            rows.pop()
        if self.deposit:
            paid = (self.gross / 4).quantize(CENT)
            rows += [(self.more["deposit"], -paid), (self.more["balance"], self.gross - paid)]
        self.y -= 6
        if self.beside_sums:
            for n, text in enumerate(OTHER[self.lang]["beside"][:max(2, len(rows))]):
                self.text(40, self.y - n * (self.step + 3), text)
        if self.counts:  # more totals, but not of money
            for label, value in ((self.last[0], self.num(sum(x["quantity"] for x in self.lines), 0)), (self.last[1], self.num(Decimal(self.r.randint(1000, 90_000)) / 10, 1) + " KG")):
                self.text(40, self.y, label + self.colon); self.text(330, self.y, value, "right"); self.y -= self.step + 3
        if self.tax_base:
            rows = [(f"{dict(en='VAT', fr='TVA')[self.lang]} {self.num(self.rate, 1)} % x {self.num(self.net + (self.charge_value or 0 if self.charge != 'rounding' else 0))}" if value is self.taxes[0] else label, value) for label, value in rows]
        if self.totals == "row" and rows:
            x, width = 40, (self.right - 40) / len(rows)
            for label, value in rows:
                small = min(self.size, self.size * (width - 14) / stringWidth(f"{label.upper() if self.caps else label}  {self.amount(value)}", self.font, self.size))
                self.text(x, self.y, label, size=small); self.text(x + width - 10, self.y, self.amount(value), "right", size=small)
                x += width
            self.y -= self.step
        elif self.totals == "above" and rows:
            width = (self.right - 40) / len(rows)
            for n, (label, value) in enumerate(rows):
                small = min(self.size, self.size * (width - 12) / stringWidth(label.upper() if self.caps else label, self.bold, self.size))
                self.text(40 + (n + 1) * width - 10, self.y, label, "right", True, small); self.text(40 + (n + 1) * width - 10, self.y - self.step, self.amount(value), "right")
            self.y -= 2 * self.step
        elif self.totals == "table":  # like more items: label in the column of the text, amount in the last one
            for label, value in rows:
                self.text(next((x0 for name, x0, _ in self.columns if name == "description"), 85), self.y, label, bold=True); self.text(self.total_x if self.columns and self.items != "none" else self.right, self.y, self.amount(value), "right", True)
                self.y -= self.step + 3
        else:
            x, end = (40, 330) if self.totals == "left" else (self.right - 250, self.right)
            for label, value in rows:
                self.text(min(x, end - 80 - stringWidth(label.upper() if self.caps else label, self.font, self.size)) if x > 40 else x, self.y, label + self.colon); self.text(end, self.y, self.amount(value), "right")
                self.y -= self.step + 3
        self.y -= self.step
        if self.spoken and self.kind != "PAYMENT_ADVICE":
            self.text(40, self.y, self.more["pay" if self.kind == "INVOICE" else "worth"].format(a=self.num(self.gross), c=self.money, d=self.show(self.day()))); self.y -= 2 * self.step
        other, parts = OTHER[self.lang], [(self.gross * share).quantize(CENT) for share in (Decimal("0.3"), Decimal("0.3"))]
        parts.append(self.gross - sum(parts))
        if self.recap == "after":
            self.small_table(other["recap"][0], other["recap"][1:], self.categories())
        if self.payments:
            self.small_table(other["payments"][0], other["payments"][1:], [(self.show(self.day()), self.r.choice(other["ways"]), self.amount(part)) for part in parts])
        if self.instalments:
            self.small_table(other["instalments"][0], other["instalments"][1:], [(str(n), self.show(self.day()), self.amount(part)) for n, part in enumerate(parts, 1)])
        if self.in_words:
            self.text(40, self.y, self.last[4]); self.y -= 2 * self.step
        if self.bank:
            for bold, cells in ((True, (self.last[6], self.last[7], "SWIFT")), (False, ("Northbank", "0048 2210 77", "XXNBDEFF")), (False, ("Sparhaus", "7731 0045 12", "XXSPDEFF"))):
                for n, cell in enumerate(cells):
                    self.text(40 + 130 * n, self.y, cell, bold=bold)
                self.y -= self.step
            self.y -= self.step
        if self.small_print:
            for line in self.split(self.last[8], 300):
                self.text(40, self.y, line, size=6); self.y -= 8
        if self.foreign:
            other, rate = "USD" if self.money != "USD" else "EUR", Decimal("1.0835")
            self.text(40, self.y, self.more["foreign"].format(f=other, k=self.num(rate, 4))); self.text(self.right, self.y, self.num(self.gross * rate), "right"); self.y -= 2 * self.step
        if self.tax_table:
            for bold, cells in ((True, self.more["taxes"]), (False, (f"{self.num(self.rate, 1)} %", self.num(self.net + (self.charge_value or 0 if self.charge != "rounding" else 0)), self.num(sum(self.taxes)), self.num(self.gross)))):
                for n, cell in enumerate(cells):
                    self.text(140 + n * 100, self.y, cell, "right", bold)
                self.y -= self.step
            self.y -= self.step
        if self.terms:
            for line in TERMS:
                self.text(40, self.y, line, size=6); self.y -= 8

    def pay_slip(self):
        """A payment slip to cut off, below the invoice. It repeats the amount."""
        s, r = self.w["slip"], self.r
        self.y = min(self.y, 350)
        self.c.setDash(2, 2); self.c.line(0, self.y, self.page_size[0], self.y); self.c.setDash()
        y, code = self.y - 20, " ".join(str(r.randint(10000, 99999)) for _ in range(5))
        for x, wide in ((40, False), (220, True)):
            self.text(x, y, s[1] if wide else s[0], bold=True, size=11)
            left = 380 if wide else x
            lines = [(s[2], True), ("XX44 3199 9123 0008 8901 2", False), (self.company, False), (self.street, False), (self.city, False), ("", False), (s[3], True), (code, False), ("", False)]
            if wide:
                lines += [(s[7], True), (f"//S1/10/{self.number_text}/11/{self.when:%y%m%d}/30/{r.randint(10**8, 10**9)}", False), ("", False)]
            lines += [(s[4], True), ("Robin Vale", False), ("Lindenweg 8", False)]
            for n, (line, bold) in enumerate(lines):
                self.text(left, y - (n + (0 if wide else 2)) * 10, line, bold=bold, size=8 if not bold else 7)
            self.text(x, y - 190, s[5], bold=True, size=7); self.text(x + 50, y - 190, s[6], bold=True, size=7)
            self.text(x, y - 201, self.money); self.text(x + 50, y - 201, self.num(self.gross).replace("'", " ") if self.money == "CHF" else self.num(self.gross))


def make_hard(target, seed, tricks=(), scanned=None, **given):
    """Write one PDF with these tricks and return the answers of the documents in it."""
    options = {}
    for trick in tricks:
        options |= TRICKS[trick]
    form = Form(seed, **{**options, **given})
    if scanned is None:
        return form.draw(str(target))
    digital = io.BytesIO()
    answers = form.draw(digital)
    scan(digital.getvalue(), str(target), **scanned)
    return answers


def mixture(seed, count):
    """Some tricks that do not contradict each other."""
    r, chosen, used = random.Random(f"mix {seed}"), [], {}
    names = [n for n in TRICKS if not n.startswith("wrong")]
    r.shuffle(names)
    for name in names:
        if len(chosen) < count and not set(TRICKS[name]) & set(used):
            if (TRICKS[name] | used).get("kind") in ("PAYMENT_ADVICE", "STOCK_LIST") and set(TRICKS[name] | used) & {"charge", "tax", "line_discount", "per", "returns", "free", "groups", "wrap", "texts", "slip", "totals", "number", "breaks", "spoken", "deposit", "line_tax", "tax_table", "ordered", "list_price", "foreign", "serial", "carry", "reorder", "numbers", "terms", "amounts", "money_column", "wide_rows", "codes", "headless"}:
                continue
            chosen.append(name); used |= TRICKS[name]
    return chosen


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--first", type=int, default=1)
    parser.add_argument("--count", type=int, default=5, help="how many PDFs per trick, or how many mixtures")
    parser.add_argument("--trick", nargs="*", help="only these tricks")
    parser.add_argument("--mix", type=int, default=0, help="this many tricks at once")
    parser.add_argument("--scan", action="store_true", help="make scans instead of digital PDFs")
    args = parser.parse_args()
    args.folder.mkdir(parents=True, exist_ok=True)
    jobs = []
    if args.mix:
        jobs = [(mixture(args.first + n, args.mix), args.first + n) for n in range(args.count)]
    else:
        jobs = [([trick], args.first + n + 1000 * list(TRICKS).index(trick)) for trick in args.trick or TRICKS for n in range(args.count)]
    for tricks, seed in jobs:
        name = f"{'+'.join(tricks)}_{seed}"
        answers = make_hard(args.folder / f"{name}.pdf", seed, tricks, scanned={"angle": 0.7} if args.scan else None)
        (args.folder / f"{name}.json").write_text(json.dumps({"trick": "+".join(tricks), "documents": answers}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(jobs)} PDFs in {args.folder}")


if __name__ == "__main__":
    main()
