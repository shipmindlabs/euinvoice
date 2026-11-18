"""Supply kind: the edge cases where goods and services part ways."""

from datetime import date
from decimal import Decimal

import pytest

from euinvoice import (
    Address,
    DocumentKind,
    Invoice,
    InvoiceLine,
    MissingRequiredField,
    Money,
    Party,
    RegimeMismatch,
    SupplyKind,
    VatCategory,
    VatRegime,
    check_required_fields,
    decide_vat_regime,
)

EXEMPTION_NOTE = "Exempt under Directive 2006/112/EC, Art. 132(1)(c)."


def party(country: str, vat_id: str | None = None, validated: bool = False) -> Party:
    return Party(
        name=f"Party {country}",
        address=Address(
            line1="Main 1", postal_code="10000", city="Town", country=country
        ),
        vat_id=vat_id,
        vat_id_validated=validated,
    )


def line(rate: str = "19", category: VatCategory = VatCategory.STANDARD) -> InvoiceLine:
    return InvoiceLine(
        description="Rotor blades",
        quantity=Decimal(1),
        unit_price=Money("100.00", "EUR"),
        vat_rate=Decimal(rate),
        vat_category=category,
    )


def zero_rated_line() -> InvoiceLine:
    return line(rate="0", category=VatCategory.ZERO_RATED)


def shifted_line() -> InvoiceLine:
    return line(rate="0", category=VatCategory.REVERSE_CHARGE)


def exempt_line() -> InvoiceLine:
    return line(rate="0", category=VatCategory.EXEMPT)


SELLER = party("DE", "DE123456789")
VALIDATED_BUYER = party("FR", "FR12345678901", validated=True)


def issue(lines, buyer: Party | None = None, **kwargs) -> Invoice:
    return Invoice(
        number="INV-2026-0001",
        issue_date=date(2026, 3, 1),
        seller=SELLER,
        buyer=buyer if buyer is not None else VALIDATED_BUYER,
        lines=lines,
        **kwargs,
    )


def names(missing) -> list[str]:
    return [field.field for field in missing]


@pytest.mark.parametrize("kind", list(SupplyKind))
class TestWhereTheKindDecidesNothing:
    def test_a_domestic_supply_stays_domestic(self, kind):
        decision = decide_vat_regime(SELLER, party("DE", "DE987654321"), kind)
        assert decision.regime is VatRegime.DOMESTIC
        assert decision.supply_kind is kind

    def test_anything_leaving_the_union_is_an_export(self, kind):
        decision = decide_vat_regime(SELLER, party("US", "US123456789"), kind)
        assert decision.regime is VatRegime.EXPORT

    def test_a_buyer_without_an_identifier_is_private(self, kind):
        decision = decide_vat_regime(SELLER, party("FR"), kind)
        assert decision.regime is VatRegime.PRIVATE_BUYER

    def test_an_unvalidated_identifier_leaves_the_tax_with_the_seller(self, kind):
        decision = decide_vat_regime(SELLER, party("FR", "FR12345678901"), kind)
        assert decision.regime is VatRegime.PRIVATE_BUYER

    def test_an_identifier_without_a_member_state_proves_nothing(self, kind):
        decision = decide_vat_regime(
            SELLER, party("FR", "ZZ12345678", validated=True), kind
        )
        assert decision.regime is VatRegime.PRIVATE_BUYER


class TestTheGoodsBranch:
    def test_goods_to_a_validated_buyer_are_exempt(self):
        decision = decide_vat_regime(SELLER, VALIDATED_BUYER, SupplyKind.GOODS)
        assert decision.regime is VatRegime.INTRA_COMMUNITY_SUPPLY
        assert decision.vat_category is VatCategory.ZERO_RATED
        assert "Art. 138" in decision.legal_reference
        assert "Art. 138" in decision.invoice_note
        assert not decision.charges_seller_vat

    def test_services_to_the_same_buyer_are_shifted(self):
        decision = decide_vat_regime(SELLER, VALIDATED_BUYER, SupplyKind.SERVICES)
        assert decision.regime is VatRegime.REVERSE_CHARGE
        assert decision.vat_category is VatCategory.REVERSE_CHARGE
        assert "Art. 196" in decision.legal_reference

    def test_services_are_the_default(self):
        decision = decide_vat_regime(SELLER, VALIDATED_BUYER)
        assert decision.supply_kind is SupplyKind.SERVICES
        assert decision.regime is VatRegime.REVERSE_CHARGE

    def test_the_facts_name_the_supply(self):
        decision = decide_vat_regime(SELLER, VALIDATED_BUYER, SupplyKind.GOODS)
        assert decision.facts[0] == "The invoice covers a supply of goods."
        assert isinstance(decision.facts, tuple)
        assert "intra-community-supply" in decision.explain()
        assert "Art. 138" in decision.explain()

    def test_an_identifier_from_a_third_member_state_still_exempts(self):
        decision = decide_vat_regime(
            SELLER, party("FR", "DE987654321", validated=True), SupplyKind.GOODS
        )
        assert decision.regime is VatRegime.INTRA_COMMUNITY_SUPPLY
        assert any("issued by DE" in fact for fact in decision.facts)

    def test_a_greek_identifier_matches_its_country(self):
        decision = decide_vat_regime(
            SELLER, party("GR", "EL123456789", validated=True), SupplyKind.GOODS
        )
        assert decision.regime is VatRegime.INTRA_COMMUNITY_SUPPLY
        assert not any("issued by" in fact for fact in decision.facts)

    def test_the_supply_kind_must_be_an_enum(self):
        with pytest.raises(TypeError):
            decide_vat_regime(SELLER, VALIDATED_BUYER, "goods")

    def test_the_regime_charges_no_seller_vat(self):
        assert not VatRegime.INTRA_COMMUNITY_SUPPLY.charges_seller_vat


class TestInvoicesOfGoods:
    def test_zero_rated_lines_carry_no_vat(self):
        invoice = issue([zero_rated_line()], supply_kind=SupplyKind.GOODS)
        assert invoice.vat_regime is VatRegime.INTRA_COMMUNITY_SUPPLY
        assert invoice.vat_decision.supply_kind is SupplyKind.GOODS
        assert invoice.total_vat == Money.zero("EUR")
        assert invoice.total_gross == invoice.total_net
        assert not invoice.is_reverse_charge

    def test_an_exempt_line_rests_on_the_same_note(self):
        invoice = issue([exempt_line()], supply_kind=SupplyKind.GOODS)
        assert invoice.total_vat == Money.zero("EUR")

    def test_a_reverse_charge_line_is_refused(self):
        with pytest.raises(ValueError) as error:
            issue([shifted_line()], supply_kind=SupplyKind.GOODS)
        assert "Art. 138" in str(error.value)
        assert not isinstance(error.value, RegimeMismatch)

    def test_a_shifted_line_beside_a_zero_rated_one_is_refused_too(self):
        with pytest.raises(ValueError) as error:
            issue([zero_rated_line(), shifted_line()], supply_kind=SupplyKind.GOODS)
        assert "Art. 138" in str(error.value)

    def test_a_taxable_line_contradicts_the_exemption(self):
        with pytest.raises(RegimeMismatch) as error:
            issue([line()], supply_kind=SupplyKind.GOODS)
        assert error.value.decision.regime is VatRegime.INTRA_COMMUNITY_SUPPLY
        assert error.value.categories == (VatCategory.STANDARD,)
        assert "Art. 138" in str(error.value)

    def test_services_to_the_same_buyer_take_a_shifted_line(self):
        invoice = issue([shifted_line()])
        assert invoice.vat_regime is VatRegime.REVERSE_CHARGE
        assert invoice.is_reverse_charge

    def test_a_domestic_supply_of_goods_still_charges_vat(self):
        invoice = issue(
            [line()], buyer=party("DE", "DE987654321"), supply_kind=SupplyKind.GOODS
        )
        assert invoice.vat_regime is VatRegime.DOMESTIC
        assert invoice.total_vat == Money("19.00", "EUR")

    def test_a_domestic_zero_rate_still_needs_its_reason(self):
        with pytest.raises(MissingRequiredField) as error:
            issue(
                [zero_rated_line()],
                buyer=party("DE", "DE987654321"),
                supply_kind=SupplyKind.GOODS,
            )
        assert names(error.value.missing) == ["notes"]

        invoice = issue(
            [zero_rated_line()],
            buyer=party("DE", "DE987654321"),
            supply_kind=SupplyKind.GOODS,
            notes=EXEMPTION_NOTE,
        )
        assert invoice.total_vat == Money.zero("EUR")

    def test_goods_to_an_unvalidated_buyer_are_charged_seller_vat(self):
        invoice = issue(
            [line()],
            buyer=party("FR", "FR12345678901"),
            supply_kind=SupplyKind.GOODS,
        )
        assert invoice.vat_regime is VatRegime.PRIVATE_BUYER
        assert invoice.total_vat == Money("19.00", "EUR")

    def test_goods_leaving_the_union_stay_an_export(self):
        invoice = issue(
            [zero_rated_line()],
            buyer=party("US", "US123456789"),
            supply_kind=SupplyKind.GOODS,
        )
        assert invoice.vat_regime is VatRegime.EXPORT
        assert invoice.total_vat == Money.zero("EUR")

    def test_the_supply_kind_must_be_an_enum(self):
        with pytest.raises(TypeError):
            issue([zero_rated_line()], supply_kind="goods")


class TestRequiredFieldsForGoods:
    def test_a_validated_cross_border_supply_misses_nothing(self):
        missing = check_required_fields(
            SELLER, VALIDATED_BUYER, [zero_rated_line()], None, SupplyKind.GOODS
        )
        assert missing == ()

    def test_the_art_138_note_does_not_state_the_shift(self):
        missing = check_required_fields(
            SELLER, VALIDATED_BUYER, [shifted_line()], None, SupplyKind.GOODS
        )
        assert names(missing) == ["notes"]
        assert missing[0].legal_reference.endswith("Art. 226(11a)")

    def test_services_to_the_same_buyer_imply_that_note(self):
        missing = check_required_fields(
            SELLER, VALIDATED_BUYER, [shifted_line()], None, SupplyKind.SERVICES
        )
        assert missing == ()

    def test_goods_to_an_unvalidated_buyer_must_explain_a_zero_rate(self):
        missing = check_required_fields(
            SELLER,
            party("FR", "FR12345678901"),
            [zero_rated_line()],
            None,
            SupplyKind.GOODS,
        )
        assert names(missing) == ["notes"]
        assert missing[0].legal_reference.endswith("Art. 226(11)")

    def test_a_seller_outside_the_eu_derives_no_note(self):
        missing = check_required_fields(
            party("US", "US123456789"),
            VALIDATED_BUYER,
            [zero_rated_line()],
            None,
            SupplyKind.GOODS,
        )
        assert names(missing) == ["notes"]

    def test_the_supply_kind_must_be_an_enum(self):
        with pytest.raises(TypeError):
            check_required_fields(
                SELLER, VALIDATED_BUYER, [zero_rated_line()], None, "goods"
            )

    def test_a_draft_credit_note_of_goods_still_names_its_invoice(self):
        missing = check_required_fields(
            SELLER,
            VALIDATED_BUYER,
            [zero_rated_line()],
            None,
            SupplyKind.GOODS,
            DocumentKind.CREDIT_NOTE,
        )
        assert names(missing) == ["corrects"]

        complete = check_required_fields(
            SELLER,
            VALIDATED_BUYER,
            [zero_rated_line()],
            None,
            SupplyKind.GOODS,
            DocumentKind.CREDIT_NOTE,
            "INV-2026-0001",
        )
        assert complete == ()
