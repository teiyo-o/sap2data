"""What a label means: every word is translated into an idea ("Valeur nette totale hors TVA" -> net value, total, without tax),
and the ideas together tell the field. So a label can have words in any order and extra words around it.

Values are never translated. The words come from general business language, never from a document in tests/pdfs/.
"""

import re
import unicodedata
from functools import lru_cache, wraps

IDEAS = {
    "number": "numerotation numbering identifier identifiant no nr num number numbers numero numeros n # code codes id",
    "date": "date dated dates dt",
    "issued": "issuance issuing delivrance delivree etablissement made fait faite generated issued issue run printed created prepared emission emise emis etablie etabli creation creee cree imprimee imprime edition edite editee",
    "invoice": "facturez invoice inv invoiced invoices invoicing billing billed bill bills facture factures facturation facturee facturees facturer",
    "order": "order orders po purchase purchasing commande commandes achat achats",
    "document": "document documents doc docs piece pieces voucher vouchers",
    "payment": "payment payments remittance paiement paiements avis advice notification reglement reglements",
    "vendor": "vendor vendors supplier suppliers creditor fournisseur fournisseurs vendeur",
    "customer": "customer customers client clients buyer cliente acheteur debtor",
    "account": "account accounts acct compte comptes",
    "delivery": "delivery deliver delivered livraison livraisons livre livree livres livrees shipment ship shipped arrival receipt expedie expediee expedition reception",
    "due": "owing owed outstanding due echeance until exigible",
    "balance": "balance solde",
    "reference": "reference references ref refs",
    "currency": "currency currencies curr devise devises monnaie",
    "total": "total totals totale totaux totales ttl sum somme sommes general generale",
    "amount": "amount amounts value values montant montants valeur valeurs amt",
    "goods": "goods merchandise marchandise marchandises",
    "item": "item items position positions pos poste postes line lines ligne lignes",
    "product": "article articles material materials materiel materiels materiale product products produit produits sku part parts",
    "text": "travail description descriptions desc designation designations denomination libelle libelles details detail particulars service services short prestation prestations travaux work",
    "net": "net nets nette ht",
    "subtotal": "partiel partial subtotal subtotals soustotal",
    "base": "base basis taxable imposable",
    "tax": "tax taxes vat gst hst pst qst rst tps tvq tvp tvh tva taxe sgst cgst igst",
    "without": "without excl exclusive excluding excluded ex before hors avant sans",
    "with": "comprises with incl includes include including inclusive included avec dont compris comprise incluse inclus incluses",
    "gross": "gross brut brute bruts ttc",
    "final": "final finale grand end",
    "pay": "pay payable payables payer regler verser remit",
    "paid": "paid paye payee payes payees regle reglee regles verse versee transfer transferred virement vire viree",
    "deposit": "deposit prepaid prepayment advance downpayment acompte acomptes",
    "discount": "discount discounts disc rebate rebates reduction reductions deduction deductions less allowance remise remises rem rabais escompte esc ristourne moins",
    "charge": "shipping handling freight postage packing packaging carriage charges charge surcharge surcharges insurance port transport emballage frais supplement manutention assurance fee fees ecofrais",
    "rounding": "rounding rounded round arrondi arrondis",
    "difference": "difference adjustment ajustement ecart",
    "price": "price prices prix cost costs cout couts pu",
    "unit": "unit units uom um unite unites uq mesure measure",
    "unitary": "unitaire unitaires",
    "quantity": "quantity quantities qty quantite quantites qte qtes nombre ordered commandee commandees hours heures hrs",
    "stock": "stock stocks unrestricted hand inventory inventories available onhand libre disponible disponibles inventaire inventaires",
    "place": "warehouse warehouses location locations loc stor storage sloc plant bin division magasin magasins entrepot entrepots mag emplacement emplacements lieu",
    "movement": "movement mvmt mvt moved mouvement mouvements entree entrees last dernier derniere dern sortie open remaining backorder backordered reste restant restante ouvert",
    "per": "per par pour each",
    "group": "group groupe section category categorie page carried",
    "weight": "weight weights poids volume volumes",
    "rate": "rate rates percent percentage taux cours",
    "plus": "plus additional",
    "modifier": "unique sequential blanket frame framework sales output cash special speciale trade promo promotional promotionnelle commercial commerciale pro forma proforma bon cadre ouverte cumulative recapitulative harmonized harmonised harmonisee vente ventes federal federale provincial provinciale quebec collected collectee",
    "list": "list lists liste listes catalogue report overview etat bordereau specification releve",
    "serial": "serial serie series lot lots batch batches",
    "added": "added ajoutee",  # "value added tax"
}
FILLERS = set(
    "vendue vendues or ou done effectue effectues effectuee effectuees realise realises nature please dela the for of our your you we us this my to be at in on a an is as from by and with all o s p le la les l de du des d en un une au aux sur chez votre vos notre nos nous vous ce cette et tous toutes par a fr mois euro euros dollar dollars canadian canadien canadiens aed ars aud bgn brl cad chf clp cny cop czk dkk eur gbp hkd huf idr ils inr jpy krw mxn myr nok nzd pen php pln ron rsd rub sar sek sgd thb try twd uah usd vnd zar".split()
)
# Small words that OCR glues to their neighbours
GLUED = "of the for and your our to de du des la le les chez nous vous votre notre par no nr".split()
SHORT = "qty qte vat tva tps tvq gst qst hst net ttc tax pos ref doc sku sum".split()
MONTHS = "jan feb mar apr may jun jul aug sep sept oct nov dec janv fev fevr mars avr avril mai juin juil aout january february march april june july august september october november december janvier fevrier juillet septembre octobre novembre decembre".split()

def fold(text):
    """Lower case without accents, and exactly as long as the text, so that positions stay the same."""
    return "".join(
        (unicodedata.normalize("NFKD", c)[:1] or c).lower()[:1]
        for c in text.replace("°", "o").replace("’", "'")
    )

KNOWN = {}
for _idea, _words in IDEAS.items():
    for _word in _words.split():
        KNOWN.setdefault(_word, _idea)

# Long words that lost one letter: OCR reads "artile" for "article", and "foumisseur" for "fournisseur"
SHORTENED = {}
for _word_, _idea in KNOWN.items():
    if len(_word_) > 6:
        for _n in range(1, len(_word_)):
            SHORTENED.setdefault(_word_[:_n] + _word_[_n + 1:], (_idea,))

    for _two, _one in (("rn", "m"), ("m", "rn")) if len(_word_) > 5 else ():
        if _two in _word_:
            SHORTENED.setdefault(_word_.replace(_two, _one), (_idea,))

@lru_cache(4096)
def _unglue(word):
    """The ideas in several words without the spaces between them, "yourvendorno". Only if all of it is known."""
    if not word:
        return ()

    for end in range(len(word), 1, -1):
        part = word[:end]
        found = (
            (KNOWN[part],)
            if part in KNOWN and (end > 3 or part in SHORT)
            else ()
            if part in GLUED
            or len(part) > 4
            and part in FILLERS
            or part in ("with", "us", "by", "on", "in", "all")
            else None
        )
        if found is None and end > 4 and part.endswith("s") and part[:-1] in KNOWN:  # "sumofitems"
            found = (KNOWN[part[:-1]],)

        if part in ("no", "nr"):
            found = ("number",)

        if found is not None and (rest := _unglue(word[end:])) is not None:
            return found + rest

    return None

@lru_cache(4096)
def _word(word):
    """The ideas in one word. None if it is unknown."""
    if word in KNOWN:
        return (KNOWN[word],)

    if word in ("redaction", "redactions"):
        return None  # writing, and not a misread "réduction"

    if word in FILLERS:
        return ()

    if word.endswith("s") and word[:-1] in KNOWN:
        return (KNOWN[word[:-1]],)

    if found := _unglue(word):
        return found

    for small in GLUED:  # OCR can lose a space: "ofdocument", "fournisseurchez"
        for rest in (
            word[len(small):] if word.startswith(small) else "",
            word[:-len(small)] if word.endswith(small) else "",
        ):
            if len(rest) > 3 and rest in KNOWN:
                return (KNOWN[rest],)

    if len(word) > 6 and word[0] in "dl" and word[1] in "aeiouh" and word[1:] in KNOWN:  # OCR: "Date démission" for "d'émission"
        return (KNOWN[word[1:]],)

    if len(word) > 5 and word[-1] in "li" and word[:-1] in KNOWN:  # OCR: a "/" at the end, "referencel"
        return (KNOWN[word[:-1]],)

    if word in SHORTENED:
        return SHORTENED[word]

    if len(word) > 8:  # OCR: one letter too many, "foumnisseur"
        for n in range(1, len(word)):
            part = word[:n] + word[n + 1:]
            if part in KNOWN or part in SHORTENED:
                return (KNOWN[part],) if part in KNOWN else SHORTENED[part]

    return None

@lru_cache(4096)
def ideas(text):
    """([the ideas in their order], number of unknown words)."""
    text = re.sub(
        r"(?:(?<=[a-z)])|(?<=GST|HST|PST|QST|VAT|TVA|TPS|TVQ|TVH))(?=(?:EUR|USD|GBP|CAD|CHF)\b)", " ", text
    )  # OCR: "Total netGBP"
    text = re.sub(r"\b[dD][ûÛ][eE]?[sS]?\b", "due", text)  # without its accent, "dû" would be "du"
    text = re.sub(
        r"\bn\W{0,2}o\b\.?",
        "no ",
        re.sub(r"\bq\.?\s?t(e|y)\b", r"qt\1", fold(re.sub(r"[nN][°º]s\b", "no", text))),
    )
    text = re.sub(r"\b\d{9}\s?rt\s?\d{4}\b|\b\d{10}\s?tq\s?\d{4}\b", " ", text)  # the numbers under which a Canadian company collects GST and QST
    text = re.sub(r"\bfact\b(?=\.|\W*n)", "facture ", text)
    text = re.sub(r"\binc\b\.?(?=\s*(?:vat|tax|gst|hst)\b)", "incl ", text)
    text = re.sub(r"to ?be ?paid\b", "payable", text)
    text = re.sub(r"\bnote d'honoraires\b", "facture", text)
    text = re.sub(r"\bpre[ -]?tax(?:es)?\b", "before tax", text)
    text = re.sub(r"\b(?:after|apres) (?=tax|vat|gst|tva|tps)", "incl ", text)  # "Total after tax" is no tax
    text = re.sub(r"\byou owe\b", "amount due", re.sub(r"\breste (?:due|du)(?=\W*$)", "reste a payer", text))
    text = re.sub(r"\b(solde|montant|total|somme) du(?=\W*$)", r"\1 due", text)  # OCR: "Solde du"
    text = re.sub(r"\brou[a-z]d(?:ed|ing)?[ -]?off\b", "rounding", text)
    text = re.sub(r"\b[il1][nra]voice\b", "invoice", text)  # OCR: "lnvoice", "Iavoice"
    text = re.sub(r"\bi'(?=[aeiouh])", "l'", text)  # OCR: "I'article"
    text = re.sub(r"\blssue", "issue", re.sub(r"(?<=\bdate)(?=d'[aeiouh])", " ", text))  # OCR: "Dated'émission/lssuedate"
    text = re.sub(r"\ba(?=payer\b|regler\b|verser\b)", "a ", text)  # OCR: "Apayer"
    text = re.sub(r"\bv\.?a\.?t\b\.?", "vat", text)
    text = re.sub(r"(?<!non\W)(?<!not\W)\bapplicables?\b", " ", text)
    text = re.sub(r"\bsous[ -]total|\bsub[ -]total", "subtotal", text)
    text = re.sub(r"\bp\.\s?o\.?(?![a-z])", "po", re.sub(r"\bp\.\s?u\.?(?![a-z])", "pu", text))
    text = re.sub(
        r"\bt\.\s?t\.\s?c\b\.?",
        "ttc",
        re.sub(
            r"\bh\.\s?t\b\.?",
            "ht",
            re.sub(
                r"\bt\s?\.\s?(v\s?\.\s?a|p\s?\.\s?s|v\s?\.\s?q|v\s?\.\s?h)\b(?:\s?\.)?",
                lambda m: "t" + re.sub(r"\W", "", m[1]),
                text,
            ),
        ),
    )
    text = re.sub(r"\b([ghqp])\.\s?s\.\s?t\b\.?", r"\1st", text)
    found, unknown = [], 0
    for word in re.findall(r"[a-z]+|#", text):
        meaning = _word(word)
        if meaning is None:
            unknown += 1
        else:
            found += meaning

    return found, unknown

def twoLanguages(function):
    """A label can stand there in two languages: "Quantité / Quantity". Both must mean the same."""

    @wraps(function)
    def read(text, *more):
        parts = [p for p in re.split(r"\s+/\s+|\s+\|\s+", text) if p.strip()]
        if len(parts) == 1 or len(parts) > 3:
            return function(text, *more)

        found = [function(p, *more) for p in parts]
        if set(found) in ({"unit", "quantity"}, {"material", "description"}):  # one of the words has two meanings
            return "quantity" if "unit" in found else "description"

        same = {f[0] if isinstance(f, tuple) else f if isinstance(f, str) else f is not None for f in found}
        return found[0] if len(same) == 1 and found[0] is not None else function(text, *more)

    return read

@twoLanguages
def amountLabel(text):
    """(field, rank) of a label beside an amount: net_total, tax_amount, gross_total, paid, charge, discount, rounding or group. Rank 0 is certain."""
    found, unknown = ideas(text)
    if {"price", "total"} <= set(found):  # "Prix total (HT)": what counts is the total
        found = [f for f in found if f != "price"]

    have = set(found)
    if re.search(r"\b(?:until|jusqu|avant le|no later than)\b", fold(text)):
        return None  # "Payable until" is the label of a date

    if found == ["tax", "invoice"] or re.search(
        r"\b\d+\W{0,2}(?:days?|jours?)\b|^\W*net\W{0,2}\d+\W*$", fold(text)
    ):
        return None  # "Tax invoice" is a title, and "14 days net" says when to pay

    if have == {"price", "net"} and not unknown:
        return "net_total", 1  # "Prix HT"

    if have in ({"price", "gross"}, {"price", "final"}) and not unknown:
        return "gross_total", 1  # "Prix TTC", "Final price"

    if re.search(r"\bintracom", fold(text)):
        return None  # "TVA intracommunautaire : FR..." is a number of the seller

    if (
        unknown > 1
        or not found
        or have
        & {
            "weight",
            "quantity",
            "stock",
            "customer",
            "vendor",
            "number",
            "account",
            "date",
            "price",
            "place",
            "unit",
            "deposit",
            "reference",
        }
    ):
        return None

    rank, first = unknown, found[1] if found[0] == "plus" and len(found) > 1 else found[0]
    big = have & {"total", "amount", "gross", "pay", "final", "invoice", "net"}
    if "balance" in have:  # what is still to be paid. A total that is printed, too, goes first
        return (
            ("gross_total", rank + 0.5)
            if have & {"due", "pay"}
            and have <= {"balance", "due", "pay", "total", "amount", "invoice", "currency", "final"}
            else None
        )

    if "rounding" in have:
        return "rounding", rank

    if "group" in have:
        return ("group", rank) if big | have & {"subtotal", "item"} else None

    if "tax" in have:
        if "added" in have:  # "value added tax": the value is not an amount here
            return "tax_amount", rank

        if have == {"tax", "final", "total"} and re.search(r"\b(?:and|et)\b|&", fold(text)):
            return "gross_total", rank  # "Taxes and final total"

        if first == "tax" or "plus" in have:
            return "tax_amount", rank

        if "without" in have:
            return "net_total", rank

        if "with" in have:
            return (
                ("gross_total", rank)
                if have & {"total", "amount", "gross", "pay", "final", "invoice", "order"}
                else ("tax_amount", rank)
            )

        if "base" in have:
            return "net_total", rank

        if have & {"gross", "pay"}:
            return "gross_total", rank

        return "tax_amount", rank

    if "charge" in have and not have & {"with", "without"}:
        return "charge", rank

    if (
        "delivery" in have
        and have <= {"delivery", "price", "amount", "total", "charge"}
        and not unknown
        and re.match(r"\W*(?:livraison|delivery|expedition)\b", fold(text))
    ):
        return "charge", rank + 1  # "Livraison : 12,50 €"

    if "discount" in have and not have & {"with", "without", "base"} and found.count("discount") <= 3:
        return "discount", rank

    if "paid" in have:
        return "paid", rank

    if "pay" in have or "due" in have and big or "payment" in have and have & {"total", "amount"}:
        return "gross_total", rank

    if {"gross", "net"} <= have and re.search(r"\bbrute?s?\b.*\bh\W?t\b", fold(text)):
        return "net_total", rank + 1  # "Total brut HT"

    if "gross" in have or "final" in have and have & {"total", "amount", "invoice"}:
        return "gross_total", rank

    if have & {"net", "base"} and (have & {"total", "amount", "item", "goods", "order"} or have <= {"net", "base"}):
        return "net_total", rank

    if "subtotal" in have:
        return "net_total", rank + 0.5

    if have & {"item", "goods", "product"} and have & {"total", "amount"}:
        return "net_total", rank + 0.5

    if have & {"invoice", "order", "document"} and have & {"total", "amount"}:
        return "gross_total", rank + 0.2

    if "total" in have:
        return "gross_total", rank + 1

    return None

@twoLanguages
def numberLabel(text, kind):
    """The rank of a label for the number of a document of this kind, or None."""
    found, unknown = ideas(text)
    have, own = (
        set(found) - {"modifier"},
        {"INVOICE": "invoice", "PURCHASE_ORDER": "order", "PAYMENT_ADVICE": "payment"}.get(kind),
    )
    if (own == "order" and {"order", "vendor"} <= have and found.index("order") < found.index("vendor")):  # "commande fournisseur"
        have.remove("vendor")

    if kind == "INVOICE" and re.fullmatch(
        r"\W*(?:receipt|recu|statement|note d'honoraires)\s*(?:number|no|nr|n[o\u00b0]?|#|numero)\W*",
        fold(text),
    ):
        return 1.5

    if own == "invoice" and own in have and "number" in have:
        have.discard("serial")

    if (
        unknown
        or not have
        or have
        - {
            own,
            "document",
            "number",
            "reference",
            *(("paid",) if kind == "PAYMENT_ADVICE" else ()),
            *(("text", "tax") if own in have else ()),
        }
        or own is None
    ):
        return None

    if own in have:
        return 0 if "number" in have else 1 if have & {"document", "reference"} else 2

    return (
        1
        if have == {"document", "number"}
        else 1.5
        if have == {"document"}
        else 3
        if have == {"number"}
        else None
    )

@twoLanguages
def dateLabel(text, kind=None):
    """The rank of a label for the date of the document, or None."""
    found, unknown = ideas(text)
    have = set(found)
    other = {"INVOICE": {"order"}, "PURCHASE_ORDER": {"invoice"}}.get(kind, set())
    if kind != "PURCHASE_ORDER" and re.fullmatch(
        r"\W*(?:facturee? le|facture du|invoiced on|invoice (?:of|from)|billed on)\W*", fold(text)
    ):
        return 0.5  # only a date can follow

    if kind != "PURCHASE_ORDER" and re.fullmatch(
        r"\W*(?:invoiced|facture datee du|datee du|(?:date )?raised(?: on)?|(?:date )?sent(?: on)?|(?:statement|receipt) date|tax (?:date|point)(?: date)?|date d'envoi|envoyee? le|date du (?:jour|recu))\W*",
        fold(text),
    ):
        return 2.5  # a better label goes first

    if re.fullmatch(r"\W*le\s*:\s*", fold(text) + (":" if text.strip().lower() == "le" else "")):
        return 3

    if (
        unknown
        or not have & {"date", "issued"}
        or have - {"date", "issued", "invoice", "order", "document", "payment", "number"}
        or have & other
    ):
        return None

    if have & {"invoice", "order", "document", "payment"}:
        return 0

    return 0.5 if have == {"date", "issued"} else 1 if "date" in have else 2

@twoLanguages
def vendorLabel(text, kind=None):
    found, unknown = ideas(text)
    have = set(found)
    if unknown or "vendor" not in have or have - {"vendor", "number", "account", "with"}:
        return None

    return 0 if len(have) > 1 else 1

@twoLanguages
def currencyLabel(text, kind=None):
    found, unknown = ideas(text)
    return (
        0
        if not unknown
        and "currency" in found
        and not set(found) - {"currency", "document", "order", "invoice", "payment"}
        else None
    )

@twoLanguages
def columnLabel(text):
    """The column of a table that a heading names, "other" for a known one that nobody asked for, or None."""
    found, unknown = ideas(text)
    have = set(found)
    if unknown or not have:
        return None

    if {"without", "tax"} < have and have <= {
        "without",
        "tax",
        "total",
        "amount",
        "price",
        "unitary",
        "unit",
        "net",
        "item",
    }:  # "Total hors taxes" is the same as "Total HT"
        found = [idea for idea in found if idea not in ("without", "tax")]
        have = set(found)

    words = re.findall(r"[a-z]+", fold(text))
    if len(words) > 3 and len(set(words)) <= len(words) / 2:
        return None  # "Unit price Price unit" are two headings

    if re.fullmatch(r"\W*(?:a )?la piece\W*", fold(text)):  # "4.50 la pièce"
        return "unit_price"

    if re.fullmatch(r"\W*(?:price unit|per unit|unite de prix)\W*", fold(text)):
        return "price_per"

    if len(text.split()) > 1 and (
        {"quantity", "unit"} <= have
        or {"text", "number"} <= have
        or {"text", "unit"} <= have
        or {"tax", "number", "price"} <= have
        or found[0] == "quantity"
        and have & {"product", "item", "text", "price"}
        or {"movement", "unit"} <= have
        or found[0] == "per"
        and have & {"amount", "total"}
    ):  # two headings close together
        return None

    if "quantity" in have and have <= {"quantity", "delivery", "order", "invoice", "stock"}:
        return "quantity"

    if {"rate", "product"} <= have:
        return None  # "Rate Article number" are two headings

    if have == {"discount", "rate"}:
        return "discount"

    if have & {"place", "movement", "delivery", "customer", "tax", "weight", "currency", "rate"}:
        return "other"

    if have == {"order"}:  # "Commandé": how many, or a number of an order. The math tells
        return "other"

    if "discount" in have:
        return "discount" if "price" not in have else None  # two headings

    if "base" in have and have & {"price", "quantity"} or have == {"per"}:
        return "price_per"

    if found[-1] == "per" and have == {"price", "per"}:
        return "price_per"

    if "price" in have or have == {"unitary"}:
        if have & {"product", "text", "number", "date"}:
            return None

        return "line_total" if have & {"total", "item"} else "unit_price"

    if "date" in have:
        return "date"

    if have & {"amount", "total", "net", "gross", "subtotal"} and not have & {
        "number",
        "text",
        "quantity",
        "invoice",
        "document",
    } - ({"invoice"} if "amount" in have else set()):
        return "line_total"

    if have & {"quantity", "stock"}:
        return "quantity" if "unit" not in have else None

    if "text" in have:
        return "description"

    if have == {"unit"}:
        return "unit"

    if have & {"invoice", "document"} and have <= {"invoice", "document", "number", "reference"}:
        return "reference"

    if have <= {"product", "number", "reference"} and "product" in have or have == {"reference"}:
        return "material"

    if have <= {"item", "number"}:
        return "material" if re.search(r"\bcodes?\b", fold(text)) else "item_no"

    return None

# Documents that look like an invoice or an order, but are none
OTHER_TITLES = re.compile(
    r"\b(?:credit (?:memo|note|invoice)|debit (?:memo|note)|(?:facture d'|note d'|note de credit|facture de credit)?avoir|note de (?:credit|debit)|(?:order|sales) (?:confirmation|acknowledge?ment)"
    r"|(?:confirmation|accuse de reception) de (?:la )?commande|delivery (?:note|slip)|sales order|commande client|packing (?:list|slip)|bill of lading|connaissement"
    r"|(?:bon|bordereau) (?:de livraison|d'expedition|de reception|de transport)|liste de colisage|quotation|quote|estimate|devis|soumission|estimation|goods receipt|request for (?:quotation|quote|proposal)"
    r"|appel d'offres|demande de (?:prix|devis|soumission)|statement(?: of account)?|(?:releve|etat) de compte|reminder|rappel|relance|mise en demeure|pro ?-?forma(?: invoice)?|facture pro ?-?forma"
    r"|contract|contrat|pay ?(?:slip|stub|check)|bulletin de (?:paie|salaire)|fiche de paie|talon de paie|time ?sheet|feuille de temps)\b"
)

@twoLanguages
def titleLabel(text):
    """The kind of document that a title names: a type of the result, "OTHER", or None if it is no title."""
    if match := OTHER_TITLES.search(fold(text)):
        return "OTHER" if len(match[0]) * 2 > len(text.strip()) else None

    found, unknown = ideas(text)
    have = set(found) - {"modifier"}
    if unknown > 1 or unknown and len(found) > 2 or not have:
        return None

    if (
        "stock" in have
        and have <= {"stock", "list", "place", "product", "item", "amount", "goods"}
        and not unknown
    ):
        return "STOCK_LIST"

    if (
        have & {"payment", "paid"}
        and have <= {"payment", "paid", "list", "document"}
        and "payment" in have
        and not unknown
        and (found != ["payment"] or "avis" in fold(text))
    ):
        return "PAYMENT_ADVICE"

    if "invoice" in have and have <= {"invoice", "tax", "text", "final", "total", "list"}:
        return "INVOICE"

    if (
        "invoice" in have
        and len(have) == 2
        and have & {"balance", "deposit", "place", "charge"}
        and re.search(r"^\W*facture d(?:e |')|\binvoice\W*$", fold(text))
    ):
        return "INVOICE"  # "Facture de solde", "Facture de location", "Freight invoice"

    if "order" in have and have <= {"order", "vendor", "text", "goods"}:
        return "PURCHASE_ORDER"

    return None
