"""Resolve currency symbols, names and conflicting evidence."""

import re
from collections import Counter

from .. import labels
from ..labels import fold
from .constants import CURRENCIES, SYMBOLS
from .fields import findLabelled
from .values import CANADA, PLACES, RATE

SIGN_ONLY = "only a sign, no code"
DOLLAR_OPEN = (
    "Only '$' is printed, and nothing tells which dollar it is"  # dollar.py can answer the first two
)
DOLLAR_IN_CANADA = "Only '$' is printed. A place in Canada is named, but that does not prove that it is CAD"
DOLLAR_UNCLEAR = (
    "Only '$' stands beside the amounts, but countries or currencies with different dollars are named"
)

DOLLARS = set("USD CAD AUD NZD HKD SGD MXN ARS CLP COP TWD".split())
_SIGNED = re.compile(r"(US\$|CA?\$|A\$|R\$|[€£$₹¥]|zł)\s?-?\d|\d[.,](?:\d\d|-)-?\s?(US\$|CA?\$|A\$|R\$|[€£$₹¥]|zł)")

def otherMoney(currency, texts, scanned):
    """The sign of another currency that stands beside two amounts or more, or None. Then nobody can know which one counts."""
    signs = Counter(m[1] or m[2] for t in texts if not RATE.search(fold(t)) for m in _SIGNED.finditer(t))
    for sign, times in signs.most_common():
        if (
            times > 1
            and SYMBOLS[sign] != currency
            and not (sign == "$" and currency in DOLLARS)
            and not (sign == "¥" and currency == "CNY")
        ):
            if not scanned or "$" in sign or currency in DOLLARS:  # OCR takes a £ for a €
                return sign

def findCurrency(blocks, values, texts, scanned=False):
    """(currency, note). None if it is not certain."""
    currency, note = _findCurrency(blocks, values, texts, scanned)
    if currency and (sign := otherMoney(currency, texts, scanned)):
        return None, f"Two currencies are printed beside the amounts: {currency} and '{sign}'"

    if note in (DOLLAR_OPEN, DOLLAR_IN_CANADA) and (sign := otherMoney("USD", texts, scanned)):
        return None, f"Two currencies are printed beside the amounts: '$' and '{sign}'"

    return currency, note

def _whichNote(text, codes, signs):
    """Why a lone "$" is not certain, and with that, whether a choice of the reader can settle it."""
    named = {name for name, place in PLACES.items() if place.search(text)}
    if named - {"CAD"} or codes or len([s for s in signs if s.endswith("$")]) > 1:
        return DOLLAR_UNCLEAR

    return DOLLAR_IN_CANADA if named else DOLLAR_OPEN

def _findCurrency(blocks, values, texts, scanned=False):
    labelled = findLabelled(
        blocks,
        values,
        labels.currencyLabel,
        lambda t, inline: values.currency(t.split()[0]) if t.split() and values.number(t) is None else None,
    )
    if labelled:
        return labelled[0].value, None

    joined = "  ".join(texts)
    other = "  ".join(
        t
        for t in texts
        if "rate" in labels.ideas(t)[0] or re.search(r"\b(?:rate|taux|cours|exchange|change)\b", fold(t))
    )  # "Total in USD at a rate of 1.0835"
    find = lambda text: Counter(
        c for c in re.findall(r"(?<![A-Za-z])([A-Z]{3})(?![A-Za-z])", text) if c in CURRENCIES
    )
    codes = find(joined) - find(other)
    signs = Counter(SYMBOLS[s] for s in re.findall(r"[€£₹]|zł", joined))
    if scanned and signs and codes and set(signs) != set(codes) and "$" not in joined:  # OCR takes a £ for a €, but not GBP for EUR
        return codes.most_common(1)[0][0], SIGN_ONLY

    if signs and signs.most_common(1)[0][1] > 2 * sum(codes.values()):
        return signs.most_common(1)[0][0], None

    if codes and not (len(codes) > 1 and "$" in joined):
        (best, times), *more = codes.most_common(2)
        if more and more[0][1] == times:
            return None, f"Two currencies are printed equally often: {best} and {more[0][0]}"

        return best, None

    signs = Counter(re.findall(r"US\$|CA?\$|A\$|R\$|[€£$₹¥]|zł", joined))
    if signs:
        sign = signs.most_common(1)[0][0]
        if sign == "$":
            return (
                (
                    values.dollar,
                    f"Only '$' is printed. {values.dollar} was taken from the {'taxes' if values.dollar == 'CAD' and CANADA.search(joined) else 'addresses'}",
                )
                if values.dollar
                else (None, _whichNote(joined, codes, signs))
            )

        if sign == "¥":
            return None, "Only '¥' is printed. That can be JPY or CNY"

        return SYMBOLS[sign], SIGN_ONLY

    return None, None
