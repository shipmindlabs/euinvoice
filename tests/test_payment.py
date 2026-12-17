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
SHORT_IBAN = "NO9386011117947"

# Twenty characters where Germany registered twenty-two, with check digits
# worked out around the shorter number.
SHORTENED_DE_IBAN = "DE863704004405320130"
# The United Kingdom is neither in the EU nor in the EEA, so its length is not
# in the table.
UNTABLED_IBAN = "GB82WEST12345698765432"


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


class TestIbanShape:
    def test_the_shortest_ibans_are_accepted(self):
        assert is_valid_iban(SHORT_IBAN)

    def test_a_group_shorter_than_four_is_printed_as_it_falls(self):
        assert PaymentDetails(iban=SHORT_IBAN).formatted_iban == "NO93 8601 1117 947"

    def test_what_is_printed_still_passes_the_check(self):
        details = PaymentDetails(iban=IBAN)
        assert details.formatted_iban != details.iban
        assert is_valid_iban(details.formatted_iban)

    def test_any_whitespace_is_ignored(self):
        assert is_valid_iban("de89\t3704 0044\n0532 0130 00")

    def test_other_separators_are_not_ignored(self):
        assert not is_valid_iban("DE89-3704-0044-0532-0130-00")

    def test_the_country_code_must_be_two_letters(self):
        assert not is_valid_iban("1289370400440532013000")

    def test_the_check_digits_must_be_digits(self):
        assert not is_valid_iban("DEXX370400440532013000")

    def test_digits_outside_ascii_do_not_count_as_digits(self):
        assert not is_valid_iban("DE8937040044053201300Ω")

    def test_too_long_is_not_an_iban(self):
        assert not is_valid_iban("DE893704004405320130003704004405320")

    def test_nothing_is_not_an_identifier(self):
        assert not is_valid_iban("")
        assert not is_valid_iban("   ")
        assert not is_valid_bic("")


class TestRegisteredLength:
    """A country that registered a length has its IBANs measured against it."""

    def test_the_registered_length_passes(self):
        assert len(IBAN) == 22
        assert is_valid_iban(IBAN)

    def test_another_length_fails_though_the_check_digits_agree(self):
        assert len(SHORTENED_DE_IBAN) == 20
        assert not is_valid_iban(SHORTENED_DE_IBAN)

    def test_the_details_refuse_it_too(self):
        with pytest.raises(ValueError):
            PaymentDetails(iban=SHORTENED_DE_IBAN)

    def test_a_country_outside_the_table_keeps_the_range_check(self):
        assert is_valid_iban(UNTABLED_IBAN)
        assert PaymentDetails(iban=UNTABLED_IBAN).iban == UNTABLED_IBAN

    def test_an_eea_country_outside_the_union_is_in_the_table(self):
        assert is_valid_iban(SHORT_IBAN)
        assert not is_valid_iban("NO938601111794712")


class TestBicShape:
    def test_a_location_code_may_contain_digits(self):
        assert is_valid_bic("COBADE33")

    def test_the_institution_code_must_be_letters(self):
        assert not is_valid_bic("COB1DEFFXXX")

    def test_the_country_code_must_be_letters(self):
        assert not is_valid_bic("COBA2EFFXXX")

    def test_nine_or_ten_characters_are_neither_shape(self):
        assert not is_valid_bic("COBADEFFX")
        assert not is_valid_bic("COBADEFFXX")


class TestTheOtherDetails:
    def test_a_blank_detail_is_not_a_detail(self):
        with pytest.raises(ValueError):
            PaymentDetails(account_holder="   ")

    def test_a_blank_iban_is_refused_before_the_check_digits(self):
        with pytest.raises(ValueError):
            PaymentDetails(iban="   ")

    def test_every_text_detail_must_be_text(self):
        for field in ("account_holder", "bank_name", "reference", "terms"):
            with pytest.raises(TypeError):
                PaymentDetails(**{field: 4711})

    def test_every_text_detail_is_stripped(self):
        details = PaymentDetails(
            account_holder=" Nordwind GmbH ",
            bank_name=" Commerzbank ",
            reference=" CUST-4711 ",
            terms=" Payable on receipt. ",
        )
        assert details.account_holder == "Nordwind GmbH"
        assert details.bank_name == "Commerzbank"
        assert details.reference == "CUST-4711"
        assert details.terms == "Payable on receipt."

    def test_a_bic_alone_is_detail_enough(self):
        assert PaymentDetails(bic="COBADEFFXXX").iban is None

    def test_details_that_normalise_to_the_same_account_are_equal(self):
        assert PaymentDetails(iban=SPACED_IBAN.lower()) == PaymentDetails(iban=IBAN)

    def test_details_can_be_put_in_a_set(self):
        together = {PaymentDetails(iban=IBAN), PaymentDetails(iban=SPACED_IBAN)}
        assert len(together) == 1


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
