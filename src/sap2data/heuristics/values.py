"""Read dates, amounts and addresses using the conventions of each document."""

import re
from collections import Counter
from datetime import date

from ..labels import fold
from .constants import CURRENCIES, MONEY_NAMES, MONTHS, SYMBOLS

def month(name):
    """The number of a month, also of a shortened one, or 0."""
    return MONTHS.get(name) or MONTHS.get(name[:4]) or MONTHS.get(name[:3], 0)

_SIGN = rf"(?:(?:{'|'.join(sorted(CURRENCIES))})(?![A-Za-z])|US\$|CA?\$|A\$|R\$|[€£$₹¥]|zł)"
_NUMBER = re.compile(
    rf"\(?\s*([-−]?)\s*{_SIGN}?\s*\(?\s*([-−+]?)\s*(\d[\d.,'’\s]*?)\s*([-−]?)\s*\)?\s*{_SIGN}?\s*([-−]?)\s*\)?\*?"
)
_ID = re.compile(r"(?=[^\s]*\d)[A-Za-z0-9][A-Za-z0-9/_.\-]*[A-Za-z0-9]")
_DATES = [
    re.compile(p)
    for p in (
        r"(\d{4})[-./](\d{1,2})[-./](\d{1,2})(?!\d)",
        r"(\d{1,2})\s?[-./]\s?(\d{1,2})\s?[-./]\s?(\d{4}|\d{2})(?!\d)",
        r"(\d{1,2})(?:st|nd|rd|th|er|\.)?[\s-]*([a-z]{3,10})\.?,?[\s-]*(?:')?(\d{4}|\d{2})(?![\d:.,])",
        r"([a-z]{3,10})\.?\s*(\d{1,2})(?:st|nd|rd|th)?,?\s*(\d{4})(?!\d)",
    )
]
_TWO_MONTHS = re.compile(r"\b([a-z]{3,10})\.?\s?/\s?([a-z]{3,10})\b")

# "Sunday, 24 May 2026"
WEEKDAY = re.compile(
    r"(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day|lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|"
    r"mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun|lun|mar(?=\.?,? \d{1,2}(?:[-./]| [a-z]))|mer|jeu|ven|sam|dim)\b[.,]*\s+(?=\d|[a-z]{3,9}\.? \d)"
)

RATE = re.compile(r"\b(?:rate|taux|cours|exchange|change)\b")
CANADA = re.compile(r"\b(?:HST|QST|TPS|TVQ|TVH|TVP)\b|\bT\.\s?(?:P\.\s?S|V\.\s?[QH])\b|\bRT ?0001\b")
PLACES = {
    "CAD": re.compile(r"\b[ABCEGHJ-NPR-TVXY]\d[A-Z] ?\d[A-Z]\d\b|\bCanada\b", re.I),
    "USD": re.compile(
        r"\b(?:A[KLRZ]|C[AOT]|D\.?C|DE(?=\.? 19[789])|FL|GA|HI|I[ADLN]|K[SY]|LA|M[ADEINOST]|N[CDEHJMVY]|O[HKR]|PA|RI|S[CD]|T[NX]|UT|V[AT]|W[AIVY])(?:\.? |\.)\d{5}(?:-\d{4})?\b|\bU\.?S\.?A\b|\bUnited States\b|États-Unis"
    ),
    "other": re.compile(
        r"\b(?:Australi[ae]|New Zealand|Nouvelle-Zélande|Singap(?:ore|our)|Hong ?Kong|Taiwan|M[eé]xi(?:co|que)|Brazil|Brésil|Argentin[ae]|Chil[ei]|Colomb[i]?[ae]|Jamai(?:ca|que)|Barbad(?:os|e)|Bahamas)\b",
        re.I,
    ),
}

BROKEN_PLACE = re.compile(r"(?:\b(?:United|New|Hong|[EÉ]tats)-?|,\s*[A-Z]{2})$")  # the rest of the name or the postal code stands on the next line
TO_READER = re.compile(
    r"\b(?:thanks?|merci|please|veuillez|we|us|you|yours?|our|nous|vous|votre|vos|notre|nos)\b"
)  # words of a sentence to the customer, and not of goods
DELIVER_TO = re.compile(
    r"\W*(?:ship(?:ped)? to|deliver(?:ed|y)? to|(?:delivery|shipping) address|livr(?:er|e|aison) a|adresse de (?:livraison|l'expedition)|destinataire de la livraison)\b"
)

def whichDollar(text, sure=None):
    """ "$" is used in many countries. The taxes or the addresses must tell which one it is: "CAD", "USD", or None if nothing proves it.

    sure: the text without the address of the delivery. Shops outside of Canada also deliver there, and keep their own dollar.
    """
    if CANADA.search(text):
        return "CAD"

    found = [name for name, place in PLACES.items() if place.search(text)]
    if found == ["CAD"] and sure is not None and not PLACES["CAD"].search(sure):
        return None

    return found[0] if len(found) == 1 and found != ["other"] else None

def linesBelow(rows, index, cell):
    """The cells that continue this one: each starts at the same place, on the next line."""
    last = rows[index]
    for row in rows[index + 1:]:
        if row.top - last.bottom > 1.2 * last.height:
            return

        if below := next((c for c in row.cells if abs(c.x0 - cell.x0) < 0.5 * row.height), None):
            yield below
            last = row

def addresses(pages):
    """(places that are printed on two lines, ids of the cells with the address of the delivery)."""
    whole, delivery = [], set()
    for page in pages:
        for index, row in enumerate(page.rows):
            for cell in row.cells:
                if BROKEN_PLACE.search(cell.text) and (below := next(linesBelow(page.rows, index, cell), None)):
                    if not cell.text[-3:].strip().isupper() or re.fullmatch(r"\d{5}(?:-\d{4})?", below.text):  # "Springfield, IL" and "62704"
                        whole.append(cell.text + ("" if cell.text.endswith("-") else " ") + below.text)

                if DELIVER_TO.match(fold(cell.text)):
                    delivery.add(id(cell))
                    for below in linesBelow(page.rows, index, cell):
                        if below.text.endswith(":"):
                            break

                        delivery.add(id(below))

    return whole, delivery

def readValues(pages):
    """The Values of these pages."""
    cells = [c for p in pages for r in p.rows for c in r.cells]
    whole, delivery = addresses(pages)
    return Values(
        [c.text for c in cells],
        whole,
        "  ".join(c.text for c in cells if id(c) not in delivery) if delivery else None,
    )

class Values:
    """How this document writes numbers and dates. Decided once, from everything in it."""

    def __init__(self, texts, whole=(), sure=None):
        """whole: places that are printed on two lines. sure: all texts without the address of the delivery."""
        joined = "  ".join(texts)
        amounts = re.sub(r"(?<!\d)\d{1,4}([-./])\d{1,2}\1\d{2,4}(?!\d)", "", joined)  # without the dates
        marks = Counter(m[-3] for m in re.findall(r"(?<![\d.,])\d[\d.,' ]*[.,]\d\d(?![\d.,])", amounts))
        marks.update(re.findall(r"\d([.,])(?:--?|[–—])(?![\w-])", joined))
        marks.update(
            m[1] and {",": ".", ".": ","}[m[1]]
            for m in re.finditer(r"(?<![\d.,])\d{1,3}([.,])\d{3}\1\d{3}(?![\d.,])", joined)
        )
        self.mark = "," if marks[","] > marks["."] else "."
        numeric = [
            (int(a), int(b)) for a, b in re.findall(r"(?<!\d)(\d{1,2})[-./](\d{1,2})[-./]\d{4}(?!\d)", joined)
        ]
        first, second = any(a > 12 for a, _ in numeric), any(b > 12 for _, b in numeric)
        self.dollar, plain = (
            whichDollar("  ".join([joined, *whole]), sure),
            "  ".join(fold(t) for t in texts if len(t.split()) < 8),
        )  # the labels, not the small print
        local = "  ".join(t for t in texts if not RATE.search(fold(t)))  # without "Total in USD at a rate of 1.0835"
        europe = not re.search(r"\$|\b(?:USD|CAD)\b", local) and (
            re.search(r"[€£₹]|\b(?:VAT|TVA)\b|T\.V\.A", joined)
            or any(code in CURRENCIES for code in re.findall(r"\b[A-Z]{3}\b", local))
        )
        french = len(
            re.findall(
                r"\b(?:facture|commande|montant|quantite|qte|prix|fournisseur|livraison|numero|taxes|paiement|unitaire|du|des|le|la|les|sur|et)\b",
                plain,
            )
        )
        english = len(
            re.findall(
                r"\b(?:invoice|order|amount|quantity|qty|price|supplier|vendor|delivery|number|tax|payment|unit|of|the|on|and|for)\b",
                plain,
            )
        )
        # Whether 05/06 is in May or June: from another date in the document, or from the country. Otherwise nobody can know
        self.pounds = "£" in joined
        self.month_first = second and not first or not first and self.dollar == "USD" and french <= english
        self.sure_order = (
            first != second or not first and bool(europe or self.dollar == "USD" or french > 2 * english)
        )
        self.long_years = {int(y) for y in re.findall(r"(?<!\d)(20\d\d)(?!\d)", joined)}
        self.year_last = bool(europe) or self.dollar == "USD"

    def number(self, text, other=False):
        """The number that a text is, with or without a currency, or None. other: read a lone "1.234" the other way round."""
        text = re.sub(r"(?<=\d)[.,](?:-{1,2}|[–—])(?![\d-])", "", text.strip())  # "120,--"
        text = re.sub(r"(?<=\d)\s?([.,])\s?(?=\d)", r"\1", text)  # OCR puts spaces around points and commas
        match = _NUMBER.fullmatch(text)
        if not match:
            return None

        minus = "(" in text or any(match[i] in ("-", "−") and match[i] for i in (1, 2, 4, 5))
        digits = re.sub(r"[\s'’]", "", match[3])
        if re.search(r"\d\s+\d", match[3]) and not re.fullmatch(
            r"\d{1,3}(?:\s\d{3})+(?:[.,]\d*)?", match[3].strip()
        ):
            return None

        marks = [c for c in digits if c in ".,"]
        if len(set(marks)) == 2:
            decimal = marks[-1]
        elif len(marks) == 1:
            grouped = re.fullmatch(r"[1-9]\d{0,2}[.,]\d{3}", digits)
            decimal = (self.mark if not other else {",": ".", ".": ","}[self.mark]) if grouped else marks[0]
        else:
            decimal = None

        if marks and decimal != marks[-1]:
            decimal = None

        if marks.count(decimal) > 1:
            return None

        whole, _, part = digits.partition(decimal) if decimal else (digits, "", "")
        if re.search(r"[.,]", whole) and not re.fullmatch(r"\d{1,3}(?:[.,]\d{2,3})*[.,]\d{3}", whole):
            return None  # not thousands: "1.2.3"

        whole = re.sub(r"[.,]", "", whole)
        value = float(f"{whole or 0}.{part or 0}")
        return -value if minus else value

    def date(self, text, whole=True):
        """(YYYY-MM-DD, is the order of day and month certain) or None."""
        folded = re.sub(r"([-./]\d) (\d[-./])", r"\1\2", fold(text))  # OCR: "18/1 1/2026"
        folded = re.sub(r"(?<=\d)(st|nd|rd|th)\s?of\s?(?=[a-z]{3})", r"\1 ", folded)  # OCR: "21stofApril 2027"
        folded = re.sub(r"(?<=[a-z\d])\s(?=[.,]\s)", "", folded)  # OCR: "18 September , 2024"
        folded = WEEKDAY.sub("", re.sub(r"(?<=[a-z][.,])(?=\d)", " ", folded.strip()))
        if re.search(r"\d[a-z]{3}|[a-z]{3}\d", folded):  # OCR: "lundi,28septembre 2026"
            folded = WEEKDAY.sub(
                "", re.sub(r"(?<=[a-z])(?=\d)|(?<=\d)(?=[a-z]{3})|(?<=[,.])(?=[a-z\d])", " ", folded)
            )

        folded = re.sub(r"(?<=\d)(st|nd|rd|th)\s*of\s*(?=[a-z]{3})", r"\1 ", folded)  # "18th of June 2021"
        folded = _TWO_MONTHS.sub(lambda m: m[1] if month(m[1]) and month(m[1]) == month(m[2]) else m[0], folded)  # "30 AOÛT/AUG 2024"
        folded = re.sub(r"^(\d{1,2}[-./]\d{1,2}[-./]20\d\d)(?=[0-2]\d\W[0-5]\d\b)", r"\1 ", folded.strip())  # OCR: "11/04/202611:24"
        for n, pattern in enumerate(_DATES):
            match = pattern.match(folded.strip())
            if not match:
                continue

            a, b, c = match.groups()
            sure = True
            if n == 0:
                y, m, d = int(a), int(b), int(c)
            elif n == 1:
                first, second, y = int(a), int(b), int(c) + (2000 if len(c) == 2 else 0)
                d, m = ((second, first) if (self.month_first or second > 12) and first <= 12 else (first, second))
                sure = self.sure_order or first == second or max(first, second) > 12 or "." in match[0]
                if (
                    len(c) == 2
                    and not self.year_last
                    and 20 <= first <= 31
                    and int(c) <= 31
                    and first != int(c)
                    and not (y in self.long_years and 2000 + first not in self.long_years)
                ):
                    sure = False  # "24/05/26" can begin with the year
            else:
                day, name = (a, b) if n == 2 else (b, a)
                d, m, y = int(day), month(name), int(c) + (2000 if len(c) == 2 else 0)

            try:
                return date(y, m, d).isoformat(), sure
            except ValueError:
                continue

        return None

    def id(self, text):
        match = _ID.fullmatch(text.strip().rstrip(".,;:"))
        if (
            match
            and len(match[0]) >= 3
            and not self.date(match[0])
            and not re.fullmatch(r"[\d.,]*[.,]\d\d", match[0])
        ):
            return match[0]

    def currency(self, text):
        text = text.strip()
        inner = re.search(r"\b([A-Z]{3})\b", text)
        if inner and inner[1] in CURRENCIES:
            return inner[1]

        return SYMBOLS.get(text) or MONEY_NAMES.get(re.sub(r"\W", "", fold(text)))
