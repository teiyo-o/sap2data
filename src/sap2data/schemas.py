"""The output contract, and the check of the amounts, which always has the last word."""

import re
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

TOLERANCE = 0.02
# Without these a document is INCOMPLETE. vendor_id and tax_amount are not here, because many correct documents print none
REQUIRED = ("document_number", "document_date", "currency")

Tier = Literal["VECTOR_HEURISTIC", "OCR_HEURISTIC", "TINY_LLM_FALLBACK"]
Status = Literal["VALID", "MATH_MISMATCH", "INCOMPLETE"]

Kind = Literal["INVOICE", "PURCHASE_ORDER", "PAYMENT_ADVICE", "STOCK_LIST", "UNKNOWN"]

class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

UNREADABLE = (
    "Not readable on the scan"  # a note that begins like one of these keeps a document from being VALID
)
UNSURE = "Not certain"

def slack(quantity, price):
    """How far quantity x price may be from the total: a printed price is often rounded, at its last decimal place."""
    places = max(2, len(f"{price:.6f}".rstrip("0").partition(".")[2]))
    return max(TOLERANCE, 0.51 * 10**-places * abs(quantity))

TAX_INSIDE = "The prices of the items include the tax"

class LineItem(Model):
    item_no: str | None = None
    material: str | None = None
    description: str | None = None
    quantity: float | None = None
    unit: str | None = None
    unit_price: float | None = None
    price_per: float | None = None  # the price is for this many units
    discount_percent: float | None = None
    discount: float | None = None  # an amount
    line_total: float | None = None
    reference: str | None = None  # on a payment advice: the invoice that is paid
    reference_date: str | None = None

    def addsUp(self):
        """Is quantity x price, less the discount, the total of the line? None if that cannot be told."""
        if None in (self.quantity, self.unit_price, self.line_total):
            return None

        per = self.price_per or 1
        got = self.quantity * self.unit_price / per * (1 - (self.discount_percent or 0) / 100) - abs(
            self.discount or 0
        )
        return abs(got - self.line_total) <= slack(self.quantity / per, self.unit_price)

    adds_up = addsUp

class Metadata(Model):
    source_file: str
    pages: int = Field(ge=1)
    first_page: int = Field(1, ge=1)  # a file can hold several documents
    extraction_tier: Tier
    audit_status: Status = "INCOMPLETE"
    confidence_notes: list[str] = []

class SapDocument(Model):
    document_number: str | None = None
    document_type: Kind = "UNKNOWN"
    document_date: str | None = None
    vendor_id: str | None = None
    currency: str | None = Field(None, pattern=r"^[A-Z]{3}$")
    net_total: float | None = None
    tax_amount: float | None = None
    other_charges: float | None = None  # shipping, discounts and rounding outside the items, together
    gross_total: float | None = None
    items: list[LineItem] = []
    metadata: Metadata

    @field_validator("document_date")
    @classmethod
    def isoDate(cls, value):
        if value is not None and (not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) or not date.fromisoformat(value)):
            raise ValueError("not a date like YYYY-MM-DD")

        return value

    @model_validator(mode="after")
    def audit(self):
        """Decides audit_status, whatever was claimed. The rule: items + tax + other charges = gross total, and quantity x price = every line."""
        meta, kind = self.metadata, self.document_type
        totals = [i.line_total for i in self.items if i.line_total is not None]
        missing = [
            name
            for name in REQUIRED
            if getattr(self, name) is None and not (kind == "STOCK_LIST" and name != "document_date")
        ]
        if kind == "UNKNOWN":
            missing.append("document_type")

        wrong = [str(n) for n, i in enumerate(self.items, 1) if i.addsUp() is False]
        if wrong:
            self._note(
                f"Quantity x price is not the total of the line in item {', '.join(wrong[:10])}{' and more' if len(wrong) > 10 else ''}"
            )

        priced = sum(i.unit_price is not None for i in self.items) * 2 > len(self.items)
        parts = [
            str(n)
            for n, i in enumerate(self.items, 1)
            if i.line_total is not None
            and (i.quantity is None) != (i.unit_price is None)
            and (i.quantity is None or priced)
        ]
        if parts and kind not in ("STOCK_LIST", "PAYMENT_ADVICE"):
            missing.append(
                f"quantity or price of item {', '.join(parts[:10])}{' and more' if len(parts) > 10 else ''}"
            )

        if kind == "STOCK_LIST":
            if not self.items or any(i.quantity is None or not (i.material or i.description) for i in self.items):
                missing.append("items")

            if self.gross_total is None and meta.extraction_tier != "VECTOR_HEURISTIC":
                missing.append("a total to check the numbers of a scan")
        else:
            if not totals:
                missing.append("items")

            if self.gross_total is None and self.net_total is None:
                missing.append("gross_total")

        if totals and (self.gross_total is not None or self.net_total is not None):
            if problem := self._difference(round(sum(totals), 2)):
                self._note(problem)
                wrong.append(problem)
        elif kind == "STOCK_LIST" and not missing:
            self._note("No total is printed, so the amounts could not be checked")

        if missing:
            self._note(f"Not found: {', '.join(missing)}")

        meta.audit_status = (
            "MATH_MISMATCH"
            if wrong
            else "INCOMPLETE"
            if missing or any(n.startswith((UNREADABLE, UNSURE)) for n in meta.confidence_notes)
            else "VALID"
        )
        return self

    def _difference(self, items):
        """What does not add up, or None."""

        def same(a, b):
            return abs(a - b) <= TOLERANCE + 1e-9

        net, tax, charges, gross = (
            self.net_total,
            self.tax_amount or 0,
            self.other_charges or 0,
            self.gross_total,
        )
        if self.document_type == "PAYMENT_ADVICE" and gross is not None:
            discounts = sum(abs(i.discount or 0) for i in self.items)
            return (
                None
                if same(items, gross) or same(items - discounts, gross)
                else f"Items {items:.2f}, but gross_total is {gross:.2f}"
            )

        if gross is None:
            self._note("No gross total is printed. The items were checked against net_total")
            return (
                None
                if same(items, net) or same(items + charges, net)
                else f"Items {items:.2f}, but net_total is {net:.2f}"
            )

        if (
            tax
            and same(items + charges, gross)
            and (same(net + tax, gross) if net is not None else TAX_INSIDE in self.metadata.confidence_notes)
        ):
            self._note(TAX_INSIDE)
            return None

        if not same(items + tax + charges, gross):
            parts = "".join(
                f" + {name} {value:.2f}"
                for name, value in (("tax", tax), ("other charges", charges))
                if value
            )
            return f"Items {items:.2f}{parts} = {items + tax + charges:.2f}, but gross_total is {gross:.2f}"

        if net is not None and not same(items, net) and not same(items + charges, net):
            return f"Items {items:.2f}, but net_total is {net:.2f}"

        return None

    def _note(self, text):
        if text not in self.metadata.confidence_notes:
            self.metadata.confidence_notes.append(text)
