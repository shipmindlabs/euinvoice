"""The invoice document: parties, lines, and totals derived from the lines."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Sequence

from .compliance import MissingRequiredField, check_required_fields
from .documents import DocumentKind
from .money import CurrencyMismatch, Money, to_decimal
from .parties import Party
from .payment import PaymentDetails
from .vat import (
    EU_COUNTRIES,
    RegimeMismatch,
    SupplyKind,
    VatCategory,
    VatDecision,
    VatRegime,
    decide_vat_regime,
)

__all__ = ["Invoice", "InvoiceLine", "VatBreakdownRow", "VatCategory"]

_HUNDRED = Decimal(100)


@dataclass(frozen=True, slots=True)
class VatBreakdownRow:
    """One rate bucket of an invoice, as printed under the totals."""

    category: VatCategory
    rate: Decimal
    net: Money
    vat: Money

    @property
    def gross(self) -> Money:
        return self.net + self.vat


@dataclass(frozen=True, slots=True)
class InvoiceLine:
    """A single billed position. Its totals are derived, not supplied."""

    description: str
    quantity: Decimal
    unit_price: Money
    vat_rate: Decimal = Decimal(0)
    vat_category: VatCategory = VatCategory.STANDARD
    unit: str = "unit"

    def __post_init__(self) -> None:
        if not isinstance(self.description, str) or not self.description.strip():
            raise ValueError("description must be a non-empty string")
        object.__setattr__(self, "description", self.description.strip())

        if not isinstance(self.unit, str) or not self.unit.strip():
            raise ValueError("unit must be a non-empty string")
        object.__setattr__(self, "unit", self.unit.strip())

        quantity = to_decimal(self.quantity)
        if quantity <= 0:
            raise ValueError("quantity must be positive")
        object.__setattr__(self, "quantity", quantity)

        if not isinstance(self.unit_price, Money):
            raise TypeError("unit_price must be a Money")
        if self.unit_price.amount < 0:
            raise ValueError("unit_price must not be negative")

        if not isinstance(self.vat_category, VatCategory):
            raise TypeError("vat_category must be a VatCategory")

        rate = to_decimal(self.vat_rate)
        if not Decimal(0) <= rate <= _HUNDRED:
            raise ValueError("vat_rate must be a percentage between 0 and 100")
        if self.vat_category.is_taxable and rate == 0:
            raise ValueError(
                f"a {self.vat_category.value} line needs a positive VAT rate"
            )
        if not self.vat_category.is_taxable and rate != 0:
            raise ValueError(
                f"a {self.vat_category.value} line must carry a zero VAT rate"
            )
        object.__setattr__(self, "vat_rate", rate)

    @property
    def currency(self) -> str:
        return self.unit_price.currency

    @property
    def net(self) -> Money:
        return (self.unit_price * self.quantity).rounded()

    @property
    def vat(self) -> Money:
        return Money(self.net.amount * self.vat_rate / _HUNDRED, self.currency).rounded()

    @property
    def gross(self) -> Money:
        return self.net + self.vat


def _check_lines_against_regime(
    seller: Party,
    buyer: Party,
    lines: Sequence[InvoiceLine],
    supply_kind: SupplyKind,
) -> None:
    # A seller outside the EU has no regime to check the lines against.
    if seller.country not in EU_COUNTRIES:
        return
    decision = decide_vat_regime(seller, buyer, supply_kind)
    if decision.regime is VatRegime.INTRA_COMMUNITY_SUPPLY and any(
        line.vat_category is VatCategory.REVERSE_CHARGE for line in lines
    ):
        raise ValueError(
            "an intra-Community supply of goods is exempt under Art. 138 "
            "rather than shifted under Art. 196, so its lines are zero-rated "
            "and not reverse-charge"
        )
    if decision.charges_seller_vat:
        return
    taxable: list[VatCategory] = []
    for line in lines:
        if line.vat_category.is_taxable and line.vat_category not in taxable:
            taxable.append(line.vat_category)
    if taxable:
        raise RegimeMismatch(decision, taxable)


@dataclass(frozen=True, slots=True)
class Invoice:
    """An invoice. Every total is computed from ``lines`` on access."""

    number: str
    issue_date: date
    seller: Party
    buyer: Party
    lines: Sequence[InvoiceLine]
    due_date: date | None = None
    supply_date: date | None = None
    notes: str | None = None
    supply_kind: SupplyKind = SupplyKind.SERVICES
    kind: DocumentKind = DocumentKind.INVOICE
    corrects: str | None = None
    payment: PaymentDetails | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.number, str) or not self.number.strip():
            raise ValueError("number must be a non-empty string")
        object.__setattr__(self, "number", self.number.strip())

        if not isinstance(self.issue_date, date):
            raise TypeError("issue_date must be a date")
        if not isinstance(self.seller, Party):
            raise TypeError("seller must be a Party")
        if not isinstance(self.buyer, Party):
            raise TypeError("buyer must be a Party")
        if not isinstance(self.supply_kind, SupplyKind):
            raise TypeError("supply_kind must be a SupplyKind")
        if not isinstance(self.kind, DocumentKind):
            raise TypeError("kind must be a DocumentKind")
        if self.payment is not None and not isinstance(self.payment, PaymentDetails):
            raise TypeError("payment must be a PaymentDetails")

        if self.corrects is not None:
            if not isinstance(self.corrects, str):
                raise TypeError("corrects must be a string")
            object.__setattr__(self, "corrects", self.corrects.strip() or None)

        lines = tuple(self.lines)
        if not lines:
            raise ValueError("an invoice needs at least one line")
        for line in lines:
            if not isinstance(line, InvoiceLine):
                raise TypeError("every line must be an InvoiceLine")
        currency = lines[0].currency
        for line in lines:
            if line.currency != currency:
                raise CurrencyMismatch(
                    f"invoice lines mix {currency} and {line.currency}"
                )
        object.__setattr__(self, "lines", lines)

        if self.due_date is not None:
            if not isinstance(self.due_date, date):
                raise TypeError("due_date must be a date")
            if self.due_date < self.issue_date:
                raise ValueError("due_date cannot precede issue_date")
        if self.supply_date is not None and not isinstance(self.supply_date, date):
            raise TypeError("supply_date must be a date")

        if self.notes is not None:
            if not isinstance(self.notes, str):
                raise TypeError("notes must be a string")
            object.__setattr__(self, "notes", self.notes.strip() or None)

        categories = {line.vat_category for line in lines}
        if VatCategory.REVERSE_CHARGE in categories and any(
            category.is_taxable for category in categories
        ):
            raise ValueError("reverse-charge lines cannot be mixed with taxable lines")

        _check_lines_against_regime(self.seller, self.buyer, lines, self.supply_kind)

        missing = check_required_fields(
            self.seller,
            self.buyer,
            lines,
            self.notes,
            self.supply_kind,
            self.kind,
            self.corrects,
        )
        if missing:
            raise MissingRequiredField(missing)

    @property
    def currency(self) -> str:
        return self.lines[0].currency

    @property
    def is_credit_note(self) -> bool:
        return self.kind is DocumentKind.CREDIT_NOTE

    @property
    def total_net(self) -> Money:
        total = Money.zero(self.currency)
        for line in self.lines:
            total = total + line.net
        return total

    @property
    def total_vat(self) -> Money:
        total = Money.zero(self.currency)
        for line in self.lines:
            total = total + line.vat
        return total

    @property
    def total_gross(self) -> Money:
        return self.total_net + self.total_vat

    @property
    def vat_breakdown(self) -> tuple[VatBreakdownRow, ...]:
        """Net and VAT per rate bucket, in the order the rates first appear."""
        buckets: dict[tuple[VatCategory, Decimal], list[Money]] = {}
        zero = Money.zero(self.currency)
        for line in self.lines:
            key = (line.vat_category, line.vat_rate)
            bucket = buckets.setdefault(key, [zero, zero])
            bucket[0] = bucket[0] + line.net
            bucket[1] = bucket[1] + line.vat
        return tuple(
            VatBreakdownRow(category=category, rate=rate, net=net, vat=vat)
            for (category, rate), (net, vat) in buckets.items()
        )

    @property
    def vat_decision(self) -> VatDecision:
        """The regime the parties fall under, with the facts behind it."""
        return decide_vat_regime(self.seller, self.buyer, self.supply_kind)

    @property
    def vat_regime(self) -> VatRegime:
        return self.vat_decision.regime

    @property
    def is_reverse_charge(self) -> bool:
        return any(
            line.vat_category is VatCategory.REVERSE_CHARGE for line in self.lines
        )
