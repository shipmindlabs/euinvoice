"""Payment details: where the money goes, and how the page prints it."""

from dataclasses import FrozenInstanceError
from datetime import date
from decimal import Decimal

import pytest

from euinvoice import (
    Address,
    Invoice,
    InvoiceDocument,
    InvoiceLine,
    Money,
    Party,
    PaymentDetails,
    VatCategory,
    is_valid_bic,
    is_valid_iban,
    render_html,
)

IBAN = "DE89370400440532013000"
SPACED_IBAN = "DE89 3704 0044 0532 0130 00"
BROKEN_IBAN = "DE89370400440532013001"


def party(name: str, vat_id: str) -> Party:
    return Party(
        name=name,
        address=Address(
            line1="Main 1", postal_code="10000", city="Town", country="DE"
        ),
        vat_id=vat_id,
    )


def invoice(payment: PaymentDetails | None = None) -> Invoice:
    return Invoice(
        number="INV-2026-0001",
        issue_date=date(2026, 3, 1),
        seller=party("Nordwind GmbH", "DE123456789"),
        buyer=party("Suedlicht AG", "DE987654321"),
        lines=[
            InvoiceLine(
                description="Consulting",
                quantity=Decimal(1),
                unit_price=Money("100.00", "EUR"),
                vat_rate=Decimal("19"),
                vat_category=VatCategory.STANDARD,
            )
        ],
        payment=payment,
    )


class TestTheAccount:
    def test_an_iban_is_stored_compacted_and_upper_cased(self):
        assert PaymentDetails(iban="de89 3704 0044 0532 0130 00").iban == IBAN

    def test_check_digits_that_do_not_match_are_refused(self):
        with pytest.raises(ValueError):
            PaymentDetails(iban=BROKEN_IBAN)

    def test_something_too_short_is_not_an_iban(self):
        with pytest.raises(ValueError):
            PaymentDetails(iban="DE89 3704")

    def test_an_iban_must_be_text(self):
        with pytest.raises(TypeError):
            PaymentDetails(iban=89370400440532013000)

    def test_a_bic_is_normalised(self):
        assert PaymentDetails(bic="coba deff xxx").bic == "COBADEFFXXX"

    def test_an_eight_character_bic_is_accepted(self):
        assert PaymentDetails(bic="COBADEFF").bic == "COBADEFF"

    def test_a_malformed_bic_is_refused(self):
        with pytest.raises(ValueError):
            PaymentDetails(bic="COB1DEFF")

    def test_an_iban_is_printed_in_groups_of_four(self):
        assert PaymentDetails(iban=IBAN).formatted_iban == SPACED_IBAN

    def test_without_an_iban_there_is_nothing_to_print(self):
        assert PaymentDetails(terms="Payable on receipt.").formatted_iban is None

    def test_details_must_carry_something(self):
        with pytest.raises(ValueError):
            PaymentDetails()

    def test_terms_alone_are_details_enough(self):
        assert PaymentDetails(terms=" Payable within 14 days. ").terms == (
            "Payable within 14 days."
        )

    def test_is_frozen(self):
        details = PaymentDetails(iban=IBAN)
        with pytest.raises(FrozenInstanceError):
            details.iban = BROKEN_IBAN


class TestCheckingADraft:
    def test_a_valid_iban_passes(self):
        assert is_valid_iban(SPACED_IBAN)
        assert is_valid_iban("GB82 WEST 1234 5698 7654 32")

    def test_a_mistyped_iban_fails(self):
        assert not is_valid_iban(BROKEN_IBAN)

    def test_anything_that_is_not_text_fails(self):
        assert not is_valid_iban(None)
        assert not is_valid_bic(None)

    def test_a_bic_is_checked_by_shape(self):
        assert is_valid_bic("cobadeffxxx")
        assert not is_valid_bic("COBADEFFXX")


class TestOnTheInvoice:
    def test_an_invoice_carries_no_payment_details_unless_given(self):
        assert invoice().payment is None
        document = InvoiceDocument.from_invoice(invoice())
        assert document.payment is None
        assert document.payment_reference is None

    def test_the_details_travel_to_the_document(self):
        details = PaymentDetails(iban=IBAN, bic="COBADEFFXXX")
        assert InvoiceDocument.from_invoice(invoice(details)).payment == details

    def test_the_reference_defaults_to_the_document_number(self):
        document = InvoiceDocument.from_invoice(invoice(PaymentDetails(iban=IBAN)))
        assert document.payment_reference == "INV-2026-0001"

    def test_a_stated_reference_wins(self):
        document = InvoiceDocument.from_invoice(
            invoice(PaymentDetails(iban=IBAN, reference="CUST-4711"))
        )
        assert document.payment_reference == "CUST-4711"

    def test_the_details_must_be_payment_details(self):
        with pytest.raises(TypeError):
            invoice(payment=IBAN)


class TestPrinting:
    def test_the_page_prints_the_account_and_the_reference(self):
        html = render_html(
            InvoiceDocument.from_invoice(
                invoice(
                    PaymentDetails(
                        account_holder="Nordwind GmbH",
                        iban=SPACED_IBAN,
                        bic="COBADEFFXXX",
                        bank_name="Commerzbank",
                        terms="Payable within 14 days.",
                    )
                )
            )
        )
        assert "<h2>Payment</h2>" in html
        assert SPACED_IBAN in html
        assert "COBADEFFXXX" in html
        assert "<tr><th>Reference</th><td>INV-2026-0001</td></tr>" in html
        assert "Payable within 14 days." in html

    def test_a_detail_that_was_not_given_leaves_no_row(self):
        html = render_html(
            InvoiceDocument.from_invoice(invoice(PaymentDetails(iban=IBAN)))
        )
        assert "BIC" not in html
        assert "Account holder" not in html

    def test_an_invoice_without_details_prints_no_payment_block(self):
        html = render_html(InvoiceDocument.from_invoice(invoice()))
        assert "<h2>Payment</h2>" not in html
        assert "IBAN" not in html
