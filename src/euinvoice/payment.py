"""How an invoice is paid: the account, the reference and the terms."""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["PaymentDetails", "is_valid_bic", "is_valid_iban"]

_TEXT_FIELDS = ("account_holder", "bank_name", "reference", "terms")

# The length each country registered with SWIFT for its IBANs: the EU member
# states plus the rest of the EEA.
_IBAN_LENGTHS = {
    "AT": 20,
    "BE": 16,
    "BG": 22,
    "CY": 28,
    "CZ": 24,
    "DE": 22,
    "DK": 18,
    "EE": 20,
    "ES": 24,
    "FI": 18,
    "FR": 27,
    "GR": 27,
    "HR": 21,
    "HU": 28,
    "IE": 22,
    "IS": 26,
    "IT": 27,
    "LI": 21,
    "LT": 20,
    "LU": 20,
    "LV": 21,
    "MT": 31,
    "NL": 18,
    "NO": 15,
    "PL": 28,
    "PT": 25,
    "RO": 24,
    "SE": 24,
    "SI": 19,
    "SK": 24,
}


def _compact(value: str) -> str:
    return "".join(value.split()).upper()


def _text(value: object, field: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{field} must be a string")
    text = value.strip()
    if not text:
        raise ValueError(f"{field} must not be empty")
    return text


def _mod_97(iban: str) -> int:
    total = 0
    for char in iban[4:] + iban[:4]:
        if char.isdigit():
            total = (total * 10 + int(char)) % 97
        else:
            total = (total * 100 + ord(char) - 55) % 97
    return total


def is_valid_iban(value: object) -> bool:
    """Whether ``value`` is an IBAN whose check digits agree with the rest.

    The mod-97 check catches a mistyped account number, and a country that
    registered a length has its IBANs measured against it, so a digit lost
    from a German account is refused even when the check digits were worked
    out around the shorter number. A country the table does not name keeps
    only the 15 to 34 characters the standard allows.

    What is still not checked is the structure a country gives its own account
    numbers: which characters are the bank, the branch and the account. And
    nothing here says that the account exists or whom it belongs to.
    """
    if not isinstance(value, str):
        return False
    iban = _compact(value)
    if not iban.isascii() or not iban.isalnum() or not 15 <= len(iban) <= 34:
        return False
    if not iban[:2].isalpha() or not iban[2:4].isdigit():
        return False
    registered = _IBAN_LENGTHS.get(iban[:2])
    if registered is not None and len(iban) != registered:
        return False
    return _mod_97(iban) == 1


def is_valid_bic(value: object) -> bool:
    """Whether ``value`` has the shape of a BIC.

    Eight or eleven characters: a four-letter institution code, a two-letter
    country code, then the location and the optional branch code.
    """
    if not isinstance(value, str):
        return False
    bic = _compact(value)
    if not bic.isascii() or not bic.isalnum() or len(bic) not in (8, 11):
        return False
    return bic[:4].isalpha() and bic[4:6].isalpha()


@dataclass(frozen=True, slots=True)
class PaymentDetails:
    """Where the money goes: the account, the reference and the terms."""

    iban: str | None = None
    bic: str | None = None
    account_holder: str | None = None
    bank_name: str | None = None
    reference: str | None = None
    terms: str | None = None

    def __post_init__(self) -> None:
        if self.iban is not None:
            iban = _compact(_text(self.iban, "iban"))
            if not is_valid_iban(iban):
                raise ValueError(f"not a valid IBAN: {self.iban!r}")
            object.__setattr__(self, "iban", iban)

        if self.bic is not None:
            bic = _compact(_text(self.bic, "bic"))
            if not is_valid_bic(bic):
                raise ValueError(f"not a valid BIC: {self.bic!r}")
            object.__setattr__(self, "bic", bic)

        for field in _TEXT_FIELDS:
            value = getattr(self, field)
            if value is not None:
                object.__setattr__(self, field, _text(value, field))

        if self.iban is None and not any(
            getattr(self, field) is not None for field in ("bic", *_TEXT_FIELDS)
        ):
            raise ValueError("payment details must carry at least one detail")

    @property
    def formatted_iban(self) -> str | None:
        """The IBAN in groups of four, the way it is printed and read out."""
        if self.iban is None:
            return None
        return " ".join(
            self.iban[start : start + 4] for start in range(0, len(self.iban), 4)
        )
