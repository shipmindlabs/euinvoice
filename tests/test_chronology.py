"""Chronological numbering at its edges: failures, period borders and issuing."""

from datetime import date
from decimal import Decimal

import pytest

from euinvoice import (
    Address,
    CounterKey,
    DocumentKind,
    InMemoryCounterStore,
    InvoiceIssuer,
    InvoiceLine,
    MissingRequiredField,
    Money,
    NumberingError,
    NumberSeries,
    Party,
    Period,
    SequentialNumbering,
    VatCategory,
)

KEY = CounterKey("INV", "2026")


class ScriptedStore:
    """A store that plays back prepared outcomes, raising the exceptions."""

    def __init__(self, *outcomes) -> None:
        self._outcomes = list(outcomes)

    def next_count(self, key):
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def chronological(
    store=None, prefix: str = "INV", period: Period = Period.YEARLY
) -> SequentialNumbering:
    return SequentialNumbering(
        NumberSeries(prefix, period),
        store if store is not None else InMemoryCounterStore(),
        chronological=True,
    )


def party(name: str, vat_id: str) -> Party:
    return Party(
        name=name,
        address=Address(
            line1="Main 1", postal_code="10000", city="Town", country="DE"
        ),
        vat_id=vat_id,
    )


def line(rate: str = "19", category: VatCategory = VatCategory.STANDARD) -> InvoiceLine:
    return InvoiceLine(
        description="Consulting",
        quantity=Decimal(1),
        unit_price=Money("100.00", "EUR"),
        vat_rate=Decimal(rate),
        vat_category=category,
    )


def issuer(numbering: SequentialNumbering) -> InvoiceIssuer:
    return InvoiceIssuer(
        seller=party("Nordwind GmbH", "DE123456789"), numbering=numbering
    )


BUYER = party("Suedlicht AG", "DE987654321")


class TestRefusedDates:
    def test_a_refused_date_does_not_become_the_last_one(self):
        numbers = chronological()
        numbers.next_number(date(2026, 3, 10))
        for _ in range(2):
            with pytest.raises(NumberingError):
                numbers.next_number(date(2026, 3, 9))
        assert numbers.next_number(date(2026, 3, 10)).counter == 2

    def test_the_last_date_moves_forward_with_every_number(self):
        numbers = chronological()
        numbers.next_number(date(2026, 3, 1))
        numbers.next_number(date(2026, 3, 10))
        with pytest.raises(NumberingError):
            numbers.next_number(date(2026, 3, 5))

    def test_the_message_names_the_counter_and_both_dates(self):
        numbers = chronological()
        numbers.next_number(date(2026, 3, 10))
        with pytest.raises(NumberingError) as error:
            numbers.next_number(date(2026, 3, 9))
        message = str(error.value)
        assert str(KEY) in message
        assert "2026-03-10" in message
        assert "2026-03-09" in message

    def test_something_that_is_not_a_date_is_a_type_error(self):
        numbers = chronological()
        numbers.next_number(date(2026, 3, 10))
        with pytest.raises(TypeError):
            numbers.next_number("2026-03-11")
        assert numbers.next_number(date(2026, 3, 10)).counter == 2

    @pytest.mark.parametrize("flag", [1, 0, None])
    def test_a_truthy_or_falsy_flag_is_not_a_bool(self, flag):
        with pytest.raises(TypeError):
            SequentialNumbering(
                NumberSeries("INV"), InMemoryCounterStore(), chronological=flag
            )


class TestFailingStore:
    @pytest.mark.parametrize(
        ("outcome", "raised"),
        [
            (3, NumberingError),
            (1, NumberingError),
            ("2", NumberingError),
            (ConnectionError("store is down"), ConnectionError),
        ],
        ids=["skip", "repeat", "not-an-int", "store-error"],
    )
    def test_a_date_that_got_no_number_is_not_remembered(self, outcome, raised):
        numbers = chronological(ScriptedStore(1, outcome, 2))
        numbers.next_number(date(2026, 3, 10))
        with pytest.raises(raised):
            numbers.next_number(date(2026, 3, 20))
        assert numbers.next_number(date(2026, 3, 15)).counter == 2

    def test_a_failed_first_number_leaves_no_date_behind(self):
        numbers = chronological(ScriptedStore(0, 1))
        with pytest.raises(NumberingError):
            numbers.next_number(date(2026, 3, 10))
        assert numbers.next_number(date(2026, 3, 1)).counter == 1


class TestPeriodBorders:
    def test_a_continuous_series_compares_across_years(self):
        numbers = chronological(period=Period.CONTINUOUS)
        numbers.next_number(date(2027, 1, 2))
        with pytest.raises(NumberingError):
            numbers.next_number(date(2026, 12, 31))

    @pytest.mark.parametrize(
        ("period", "number"),
        [
            (Period.QUARTERLY, "INV-2026Q1-0001"),
            (Period.MONTHLY, "INV-202603-0001"),
        ],
    )
    def test_the_day_before_a_border_belongs_to_another_counter(self, period, number):
        numbers = chronological(period=period)
        numbers.next_number(date(2026, 4, 1))
        assert numbers.next_number(date(2026, 3, 31)).number == number

    def test_a_quarter_compares_across_its_months(self):
        numbers = chronological(period=Period.QUARTERLY)
        numbers.next_number(date(2026, 5, 1))
        with pytest.raises(NumberingError):
            numbers.next_number(date(2026, 4, 30))

    def test_a_period_keeps_its_last_date_while_another_is_numbered(self):
        numbers = chronological()
        numbers.next_number(date(2026, 12, 30))
        numbers.next_number(date(2027, 1, 2))
        with pytest.raises(NumberingError):
            numbers.next_number(date(2026, 12, 29))
        assert numbers.next_number(date(2026, 12, 31)).number == "INV-2026-0002"
        assert numbers.next_number(date(2027, 1, 2)).number == "INV-2027-0002"


class TestRestart:
    def test_a_new_instance_only_knows_the_dates_it_numbered(self):
        store = InMemoryCounterStore()
        chronological(store).next_number(date(2026, 3, 10))

        restarted = chronological(store)
        assert restarted.next_number(date(2026, 3, 5)).number == "INV-2026-0002"
        with pytest.raises(NumberingError):
            restarted.next_number(date(2026, 3, 4))
        assert store.current(KEY) == 2


class TestIssuing:
    def test_a_backdated_document_is_refused_and_leaves_no_gap(self):
        store = InMemoryCounterStore()
        invoices = issuer(chronological(store))
        invoices.issue(date(2026, 3, 10), BUYER, [line()])
        with pytest.raises(NumberingError):
            invoices.issue(date(2026, 3, 9), BUYER, [line()])
        assert store.current(KEY) == 1

        following = invoices.issue(date(2026, 3, 10), BUYER, [line()])
        assert following.number == "INV-2026-0002"

    def test_an_invalid_draft_does_not_move_the_last_date(self):
        invoices = issuer(chronological())
        invoices.issue(date(2026, 3, 10), BUYER, [line()])
        with pytest.raises(MissingRequiredField):
            invoices.issue(
                date(2026, 3, 20),
                BUYER,
                [line(rate="0", category=VatCategory.EXEMPT)],
            )

        following = invoices.issue(date(2026, 3, 15), BUYER, [line()])
        assert following.number == "INV-2026-0002"
        assert following.issue_date == date(2026, 3, 15)

    def test_credit_notes_keep_their_own_chronology_on_a_shared_store(self):
        store = InMemoryCounterStore()
        invoices = issuer(chronological(store))
        credit_notes = issuer(chronological(store, prefix="CN"))
        invoices.issue(date(2026, 3, 1), BUYER, [line()])
        invoices.issue(date(2026, 3, 20), BUYER, [line()])

        note = credit_notes.issue(
            date(2026, 3, 10),
            BUYER,
            [line()],
            kind=DocumentKind.CREDIT_NOTE,
            corrects="INV-2026-0001",
        )
        assert note.number == "CN-2026-0001"
        assert store.current(KEY) == 2
