import re
from collections import Counter
from .. import labels
from ..labels import fold
from .constants import CURRENCIES, SYMBOLS
from .fields import findLabelled
from .values import CANADA

SIGN_ONLY = "only a sign, no code"

def findCurrency(blocks, values, texts, scanned=False):
    labelled = findLabelled(blocks, values, labels.currencyLabel, lambda t, inline: values.currency(t.split()[0]) if t.split() and values.number(t) is None else None)
    if labelled:
        return labelled[0].value, None
    joined = "  ".join(texts)
    other = "  ".join(t for t in texts if "rate" in labels.ideas(t)[0] or re.search(r"\b(?:rate|taux|cours|exchange|change)\b", fold(t)))  # "Total in USD at a rate of 1.0835"
    find = lambda text: Counter(c for c in re.findall(r"(?<![A-Za-z])([A-Z]{3})(?![A-Za-z])", text) if c in CURRENCIES)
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
            return (values.dollar, f"Only '$' is printed. {values.dollar} was taken from the {'taxes' if values.dollar == 'CAD' and CANADA.search(joined) else 'addresses'}") if values.dollar else (None, "Only '$' is printed, and nothing tells which dollar it is")
        if sign == "¥":
            return None, "Only '¥' is printed. That can be JPY or CNY"
        return SYMBOLS[sign], SIGN_ONLY
    return None, None
