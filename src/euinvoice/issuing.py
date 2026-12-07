"""Issuing: a number is drawn only for a document that can already exist."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from typing import Sequence

from .documents import DocumentKind
from .invoice import Invoice, InvoiceLine
from .numbering import SequentialNumbering
from .parties import Party
from .payment import PaymentDetails
from .vat import SupplyKind

__all__ = ["InvoiceIssuer"]

_DRAFT_NUMBER = "DRAFT"


@dataclass(frozen=True, slots=True)
class InvoiceIssuer:
    """A seller, the series it numbers from, and the account it is paid into.

    The document is built and validated before a number is drawn, so a draft
    that cannot exist never consumes a counter value and the series keeps no
    gap where a refused document would have been. One issuer stands for one
    series: give credit notes their own rather than sharing a counter.
    """

    seller: Party
    numbering: SequentialNumbering
    payment: PaymentDetails | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.seller, Party):
            raise TypeError("seller must be a Party")
        if not isinstance(self.numbering, SequentialNumbering):
            raise TypeError("numbering must be a SequentialNumbering")
        if self.payment is not None and not isinstance(self.payment, PaymentDetails):
            raise TypeError("payment must be a PaymentDetails")

    def issue(
        self,
        issue_date: date,
        buyer: Party,
        lines: Sequence[InvoiceLine],
        *,
        due_date: date | None = None,
        supply_date: date | None = None,
        notes: str | None = None,
        supply_kind: SupplyKind = SupplyKind.SERVICES,
        kind: DocumentKind = DocumentKind.INVOICE,
        corrects: str | None = None,
        payment: PaymentDetails | None = None,
    ) -> Invoice:
        """Build the document, then give it the next number of the series."""
        draft = Invoice(
            number=_DRAFT_NUMBER,
            issue_date=issue_date,
            seller=self.seller,
            buyer=buyer,
            lines=lines,
            due_date=due_date,
            supply_date=supply_date,
            notes=notes,
            supply_kind=supply_kind,
            kind=kind,
            corrects=corrects,
            payment=self.payment if payment is None else payment,
        )
        issued = self.numbering.next_number(issue_date)
        return replace(draft, number=issued.number)
