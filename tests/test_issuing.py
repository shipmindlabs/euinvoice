"""Issuing: the document is accepted before it is given a number."""

from dataclasses import FrozenInstanceError
from datetime import date
from decimal import Decimal

import pytest

from euinvoice import (
    Address,
    CounterKey,
    CurrencyMismatch,
    DocumentKind,
    InMemoryCounterStore,
    InvoiceDocument,
    InvoiceIssuer,
    InvoiceLine,
    MissingRequiredField,
    Money,
    NumberSeries,
    NumberingError,
    Party,
    PaymentDetails,
    Period,
    RegimeMismatch,
    SequentialNumbering,
    SupplyKind,
    VatCategory,
    VatRegime,
)

IBAN = "DE89370400440532013000"
ISSUE_DATE = date(2026, 3, 1)
DOMESTIC_NOTE = "Reverse charge - the recipient accounts for the VAT."


class FixedStore:
    """A store that hands out prepared values, however wrong."""

    def __init__(self, values) -> None:
        self._values = list(values)

    def next_count(self, key):
        return self._values.pop(0)


def party(country: str, vat_id: str | None = None, validated: bool = False) -> Party:
    return Party(
        name=f"Party {country}",
        address=Address(
            line1="Main 1", postal_code="10000", city="Town", country=country
        ),
        vat_id=vat_id,
        vat_id_validated=validated,
    )


SELLER = party("DE", "DE123456789")


def line(
    rate: str = "19",
    category: VatCategory = VatCategory.STANDARD,
    currency: str = "EUR",
) -> InvoiceLine:
    return InvoiceLine(
        description="Consulting",
        quantity=Decimal(1),
        unit_price=Money("100.00", currency),
        vat_rate=Decimal(rate),
        vat_category=category,
    )


def issuer(prefix: str = "INV", store=None, **kwargs) -> InvoiceIssuer:
    return InvoiceIssuer(
        seller=SELLER,
        numbering=SequentialNumbering(
            NumberSeries(prefix, Period.YEARLY),
            store if store is not None else InMemoryCounterStore(),
        ),
        **kwargs,
    )


class TestTheNumber:
    def test_the_number_comes_from_the_series(self):
        invoice = issuer().issue(ISSUE_DATE, party("DE", "DE987654321"), [line()])
        assert invoice.number == "INV-2026-0001"

    def test_the_series_counts_up(self):
        one = issuer()
        buyer = party("DE", "DE987654321")
        numbers = [one.issue(ISSUE_DATE, buyer, [line()]).number for _ in range(3)]
        assert numbers == ["INV-2026-0001", "INV-2026-0002", "INV-2026-0003"]

    def test_the_counter_store_is_advanced(self):
        store = InMemoryCounterStore()
        issuer(store=store).issue(ISSUE_DATE, party("DE", "DE987654321"), [line()])
        assert store.current(CounterKey("INV", "2026")) == 1

    def test_the_period_of_the_issue_date_picks_the_counter(self):
        one = issuer()
        buyer = party("DE", "DE987654321")
        one.issue(date(2026, 12, 31), buyer, [line()])
        later = one.issue(date(2027, 1, 2), buyer, [line()])
        assert later.number == "INV-2027-0001"


class TestTheSellerAndTheAccount:
    def test_the_seller_comes_from_the_issuer(self):
        invoice = issuer().issue(ISSUE_DATE, party("DE", "DE987654321"), [line()])
        assert invoice.seller == SELLER

    def test_the_account_is_printed_on_every_document(self):
        details = PaymentDetails(iban=IBAN)
        invoice = issuer(payment=details).issue(
            ISSUE_DATE, party("DE", "DE987654321"), [line()]
        )
        assert invoice.payment == details

    def test_a_document_may_be_paid_somewhere_else(self):
        other = PaymentDetails(terms="Settled against the deposit.")
        invoice = issuer(payment=PaymentDetails(iban=IBAN)).issue(
            ISSUE_DATE, party("DE", "DE987654321"), [line()], payment=other
        )
        assert invoice.payment == other

    def test_without_details_nothing_is_added(self):
        invoice = issuer().issue(ISSUE_DATE, party("DE", "DE987654321"), [line()])
        assert invoice.payment is None

    def test_no_account_for_one_document_keeps_the_issuer_account(self):
        details = PaymentDetails(iban=IBAN)
        invoice = issuer(payment=details).issue(
            ISSUE_DATE, party("DE", "DE987654321"), [line()], payment=None
        )
        assert invoice.payment == details

    def test_an_issuer_without_an_account_can_still_be_paid_once(self):
        invoice = issuer().issue(
            ISSUE_DATE,
            party("DE", "DE987654321"),
            [line()],
            payment=PaymentDetails(terms="Settled against the deposit."),
        )
        assert invoice.payment.terms == "Settled against the deposit."


class TestARefusedDraftKeepsItsNumber:
    def test_lines_that_contradict_the_regime_take_no_number(self):
        store = InMemoryCounterStore()
        one = issuer(store=store)
        with pytest.raises(RegimeMismatch):
            one.issue(ISSUE_DATE, party("FR", "FR12345678901", True), [line()])
        assert store.current(CounterKey("INV", "2026")) == 0
        assert (
            one.issue(ISSUE_DATE, party("DE", "DE987654321"), [line()]).number
            == "INV-2026-0001"
        )

    def test_a_missing_required_field_takes_no_number(self):
        store = InMemoryCounterStore()
        one = issuer(store=store)
        with pytest.raises(MissingRequiredField):
            one.issue(
                ISSUE_DATE,
                party("DE", "DE987654321"),
                [line(rate="0", category=VatCategory.REVERSE_CHARGE)],
            )
        assert store.current(CounterKey("INV", "2026")) == 0

    def test_a_document_without_lines_takes_no_number(self):
        store = InMemoryCounterStore()
        with pytest.raises(ValueError):
            issuer(store=store).issue(ISSUE_DATE, party("DE", "DE987654321"), [])
        assert store.current(CounterKey("INV", "2026")) == 0


class TestEveryRefusalKeepsTheCounter:
    def test_a_credit_note_without_a_reference_takes_no_number(self):
        store = InMemoryCounterStore()
        with pytest.raises(MissingRequiredField):
            issuer("CN", store=store).issue(
                ISSUE_DATE,
                party("DE", "DE987654321"),
                [line()],
                kind=DocumentKind.CREDIT_NOTE,
            )
        assert store.current(CounterKey("CN", "2026")) == 0

    def test_an_invoice_that_corrects_something_takes_no_number(self):
        store = InMemoryCounterStore()
        with pytest.raises(MissingRequiredField):
            issuer(store=store).issue(
                ISSUE_DATE,
                party("DE", "DE987654321"),
                [line()],
                corrects="INV-2026-0001",
            )
        assert store.current(CounterKey("INV", "2026")) == 0

    def test_a_due_date_before_the_issue_date_takes_no_number(self):
        store = InMemoryCounterStore()
        with pytest.raises(ValueError):
            issuer(store=store).issue(
                ISSUE_DATE,
                party("DE", "DE987654321"),
                [line()],
                due_date=date(2026, 2, 1),
            )
        assert store.current(CounterKey("INV", "2026")) == 0

    def test_mixed_currencies_take_no_number(self):
        store = InMemoryCounterStore()
        with pytest.raises(CurrencyMismatch):
            issuer(store=store).issue(
                ISSUE_DATE,
                party("DE", "DE987654321"),
                [line(), line(currency="USD")],
            )
        assert store.current(CounterKey("INV", "2026")) == 0

    def test_a_supply_kind_that_is_not_one_takes_no_number(self):
        store = InMemoryCounterStore()
        with pytest.raises(TypeError):
            issuer(store=store).issue(
                ISSUE_DATE,
                party("DE", "DE987654321"),
                [line()],
                supply_kind="goods",
            )
        assert store.current(CounterKey("INV", "2026")) == 0

    def test_a_kind_that_is_not_a_document_kind_takes_no_number(self):
        store = InMemoryCounterStore()
        with pytest.raises(TypeError):
            issuer(store=store).issue(
                ISSUE_DATE,
                party("DE", "DE987654321"),
                [line()],
                kind="credit-note",
            )
        assert store.current(CounterKey("INV", "2026")) == 0

    def test_the_series_is_unbroken_after_a_run_of_refusals(self):
        one = issuer()
        buyer = party("DE", "DE987654321")
        for lines in ([], [line(), line(currency="USD")]):
            with pytest.raises(ValueError):
                one.issue(ISSUE_DATE, buyer, lines)
        with pytest.raises(MissingRequiredField):
            one.issue(
                ISSUE_DATE,
                buyer,
                [line(rate="0", category=VatCategory.REVERSE_CHARGE)],
            )
        numbers = [one.issue(ISSUE_DATE, buyer, [line()]).number for _ in range(2)]
        assert numbers == ["INV-2026-0001", "INV-2026-0002"]


class TestTheDraftNumber:
    def test_the_draft_number_never_reaches_the_document(self):
        invoice = issuer().issue(ISSUE_DATE, party("DE", "DE987654321"), [line()])
        assert "DRAFT" not in invoice.number

    def test_the_payment_reference_is_the_issued_number(self):
        invoice = issuer(payment=PaymentDetails(iban=IBAN)).issue(
            ISSUE_DATE, party("DE", "DE987654321"), [line()]
        )
        document = InvoiceDocument.from_invoice(invoice)
        assert document.payment_reference == "INV-2026-0001"


class TestCountersThatAreShared:
    def test_two_issuers_on_one_series_interleave_their_numbers(self):
        store = InMemoryCounterStore()
        buyer = party("DE", "DE987654321")
        first = issuer(store=store).issue(ISSUE_DATE, buyer, [line()])
        second = issuer(store=store).issue(ISSUE_DATE, buyer, [line()])
        assert [first.number, second.number] == ["INV-2026-0001", "INV-2026-0002"]

    def test_two_series_over_one_store_count_apart(self):
        store = InMemoryCounterStore()
        buyer = party("DE", "DE987654321")
        issuer(store=store).issue(ISSUE_DATE, buyer, [line()])
        note = issuer("CN", store=store).issue(
            ISSUE_DATE,
            buyer,
            [line()],
            kind=DocumentKind.CREDIT_NOTE,
            corrects="INV-2026-0001",
        )
        assert note.number == "CN-2026-0001"

    def test_one_issuer_shares_its_counter_between_both_kinds(self):
        one = issuer()
        buyer = party("DE", "DE987654321")
        invoice = one.issue(ISSUE_DATE, buyer, [line()])
        note = one.issue(
            ISSUE_DATE,
            buyer,
            [line()],
            kind=DocumentKind.CREDIT_NOTE,
            corrects=invoice.number,
        )
        assert note.number == "INV-2026-0002"


class TestAStoreThatBreaks:
    def test_a_repeated_counter_is_reported(self):
        one = issuer(store=FixedStore([1, 1]))
        buyer = party("DE", "DE987654321")
        assert one.issue(ISSUE_DATE, buyer, [line()]).number == "INV-2026-0001"
        with pytest.raises(NumberingError):
            one.issue(ISSUE_DATE, buyer, [line()])

    def test_an_accepted_document_can_still_fail_on_its_number(self):
        with pytest.raises(NumberingError):
            issuer(store=FixedStore([0])).issue(
                ISSUE_DATE, party("DE", "DE987654321"), [line()]
            )


class TestWhatItPassesThrough:
    def test_the_dates_and_the_note_reach_the_document(self):
        invoice = issuer().issue(
            ISSUE_DATE,
            party("DE", "DE987654321"),
            [line(rate="0", category=VatCategory.REVERSE_CHARGE)],
            due_date=date(2026, 3, 15),
            supply_date=date(2026, 2, 28),
            notes=DOMESTIC_NOTE,
        )
        assert invoice.due_date == date(2026, 3, 15)
        assert invoice.supply_date == date(2026, 2, 28)
        assert invoice.notes == DOMESTIC_NOTE
        assert invoice.is_reverse_charge

    def test_the_supply_kind_decides_the_regime_as_usual(self):
        invoice = issuer().issue(
            ISSUE_DATE,
            party("FR", "FR12345678901", True),
            [line(rate="0", category=VatCategory.ZERO_RATED)],
            supply_kind=SupplyKind.GOODS,
        )
        assert invoice.vat_regime is VatRegime.INTRA_COMMUNITY_SUPPLY
        assert invoice.total_vat == Money.zero("EUR")

    def test_a_credit_note_is_drawn_from_its_own_series(self):
        note = issuer("CN").issue(
            ISSUE_DATE,
            party("DE", "DE987654321"),
            [line()],
            kind=DocumentKind.CREDIT_NOTE,
            corrects="INV-2026-0001",
        )
        assert note.number == "CN-2026-0001"
        assert note.is_credit_note
        assert note.corrects == "INV-2026-0001"


class TestTheIssuerItself:
    def test_the_seller_must_be_a_party(self):
        with pytest.raises(TypeError):
            InvoiceIssuer(
                seller="Nordwind GmbH",
                numbering=SequentialNumbering(
                    NumberSeries("INV"), InMemoryCounterStore()
                ),
            )

    def test_the_numbering_must_be_a_sequential_numbering(self):
        with pytest.raises(TypeError):
            InvoiceIssuer(seller=SELLER, numbering=NumberSeries("INV"))

    def test_a_numbering_look_alike_is_not_accepted(self):
        class Numbering:
            def next_number(self, issue_date):
                raise AssertionError("never reached")

        with pytest.raises(TypeError):
            InvoiceIssuer(seller=SELLER, numbering=Numbering())

    def test_the_account_must_be_payment_details(self):
        with pytest.raises(TypeError):
            issuer(payment=IBAN)

    def test_is_frozen(self):
        one = issuer()
        with pytest.raises(FrozenInstanceError):
            one.seller = party("FR", "FR12345678901")
