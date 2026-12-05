"""What a person corrects: the values they type and the doubts they settle. The math still has the last word."""

import re

from pydantic import ValidationError

from .heuristics import FOREIGN
from .llm_fallback import AUDIT_NOTES
from .schemas import UNREADABLE, UNSURE, LineItem, Metadata, SapDocument

HEADER = (
    "document_number",
    "document_type",
    "document_date",
    "vendor_id",
    "currency",
    "net_total",
    "tax_amount",
    "other_charges",
    "gross_total",
)
ITEM = tuple(LineItem.model_fields)
NUMBERS = {
    "net_total",
    "tax_amount",
    "other_charges",
    "gross_total",
    "quantity",
    "unit_price",
    "price_per",
    "discount_percent",
    "discount",
    "line_total",
}
CHANGED, SETTLED = "Changed by a person", "Checked by a person"

class ReviewError(Exception):
    """Typed values that cannot be used. problems: {"net_total" or "items.2.quantity": what is wrong}"""

    def __init__(self, problems):
        super().__init__("; ".join(f"{name}: {text}" for name, text in problems.items()))
        self.problems = problems

def number(text):
    """A typed number, with a comma or a point: "1 234,50", "1,234.50", "-3". One that has two meanings is refused."""
    plain = re.sub(r"[\s'’\u00a0\u202f]|[$€£%]", "", text)
    if not re.fullmatch(r"-?[0-9][0-9.,]*", plain) or plain[-1] in ".,":
        raise ValueError("This is not a number")

    signs = re.findall(r"[.,]", plain)
    if len(set(signs)) == 2:
        thousands, point = signs[0], signs[-1]
        if signs.count(point) > 1 or not re.fullmatch(
            rf"-?[0-9]{{1,3}}(\{thousands}[0-9]{{3}})+\{point}[0-9]+", plain
        ):
            raise ValueError("This is not a number")

        return float(plain.replace(thousands, "").replace(point, "."))

    if len(signs) > 1:
        if not re.fullmatch(r"-?[0-9]{1,3}([.,][0-9]{3})+", plain):
            raise ValueError("This is not a number")

        return float(re.sub(r"[.,]", "", plain))

    if signs and re.fullmatch(r"-?[1-9][0-9]{0,2}[.,][0-9]{3}", plain):
        whole, rest = re.split(r"[.,]", plain)
        raise ValueError(
            f"This can be {whole}{rest} or {whole}.{rest}. Please write {whole}{rest}.00 or {whole}.{rest}0"
        )

    return float(plain.replace(",", "."))

def toSettle(document):
    """The notes that keep this document from being VALID until a person has looked at them. Another language can not be settled, because it is not supported."""
    return [n for n in document.metadata.confidence_notes if n.startswith((UNREADABLE, UNSURE)) and n != FOREIGN]

def review(document, header=None, items=None, settled=()):
    """A new SapDocument with the corrections of a person, checked again.

    header: {name: typed text} of the changed fields. An empty text means that the value is not in the document.
    items: all lines in their new order, [{"was": place in document.items or None for a new line, "changes": {name: typed text}}]. None: as they are.
    settled: the notes of toSettle() that the person has compared with the original.
    """
    problems, changed = {}, []
    data = document.model_dump(exclude={"items", "metadata"})
    _change(data, header or {}, HEADER, "", "", problems, changed)
    lines, kept = [], []
    for n, item in enumerate([{"was": n} for n in range(len(document.items))] if items is None else items):
        was, changes = item.get("was"), item.get("changes") or {}
        if was is not None and (not isinstance(was, int) or not 0 <= was < len(document.items) or was in kept):
            raise ReviewError({f"items.{n}": "There is no such line"})

        line = document.items[was].model_dump() if was is not None else dict.fromkeys(ITEM)
        if was is None:
            _change(line, changes, ITEM, f"items.{n}.", "", problems, [])
            changed.append(f"item {n + 1} (added)")
        else:
            kept.append(was)
            _change(line, changes, ITEM, f"items.{n}.", f" of item {n + 1}", problems, changed)

        lines.append(line)

    changed += [f"item {n + 1} of the document (removed)" for n in range(len(document.items)) if n not in kept]
    if unknown := set(settled) - set(toSettle(document)):
        problems["settled"] = f"There is no such note: {sorted(unknown)[0]}"

    if problems:
        raise ReviewError(problems)

    notes = [n for n in document.metadata.confidence_notes if not n.startswith(AUDIT_NOTES)]
    notes = [f"{SETTLED}: {n}" if n in settled else n for n in notes]
    if changed:
        notes.append(f"{CHANGED}: {', '.join(changed)}")

    meta = {**document.metadata.model_dump(), "confidence_notes": notes, "audit_status": "INCOMPLETE"}
    return SapDocument(**data, items=lines, metadata=Metadata(**meta))

def _change(data, changes, allowed, place, where, problems, changed):
    """Put the typed texts into data, and note what they replace."""
    for name, text in changes.items():
        if name not in allowed or not isinstance(text, str):
            problems[place + name] = "There is no such field"
            continue

        try:
            value = _value(name, text.strip())
        except ValueError as e:
            problems[place + name] = str(e)
            continue

        if value != data[name]:
            changed.append(f"{name}{where} (was {'empty' if data[name] is None else data[name]})")
            data[name] = value

def _value(name, text):
    if name == "document_type":
        text = text or "UNKNOWN"
    elif not text:
        return None
    elif name in NUMBERS:
        return number(text)
    elif name == "currency":
        text = text.upper()

    if name in ("document_type", "document_date", "currency"):
        try:
            SapDocument(
                **{name: text}, metadata=Metadata(source_file="", pages=1, extraction_tier="VECTOR_HEURISTIC")
            )
        except ValidationError:
            raise ValueError(
                {
                    "document_type": "This kind of document is not known",
                    "document_date": "Please write the date as YYYY-MM-DD",
                    "currency": "Please write the three letters, such as CAD",
                }[name]
            ) from None

    return text
