# euinvoice

Invoice PDFs for EU sellers: domestic VAT, private buyers and reverse charge, with sequential numbering.

## Installation

```bash
pip install euinvoice
```

## Usage

```python
from datetime import date
from decimal import Decimal

from euinvoice import Address, Invoice, InvoiceLine, Money, Party, VatCategory

seller = Party(
    name="Nordwind GmbH",
    address=Address(
        line1="Hafenstrasse 1", postal_code="20359", city="Hamburg", country="DE"
    ),
    vat_id="DE123456789",
)
buyer = Party(
    name="Suedlicht AG",
    address=Address(
        line1="Maximilianstrasse 4", postal_code="80539", city="Munich", country="DE"
    ),
    vat_id="DE987654321",
)

invoice = Invoice(
    number="2026-0001",
    issue_date=date(2026, 3, 1),
    seller=seller,
    buyer=buyer,
    lines=[
        InvoiceLine(
            description="Consulting",
            quantity=Decimal("7.5"),
            unit_price=Money("120.00", "EUR"),
            vat_rate=Decimal("19"),
            vat_category=VatCategory.STANDARD,
            unit="hour",
        ),
    ],
)

print(invoice.total_net)    # 900.00 EUR
print(invoice.total_vat)    # 171.00 EUR
print(invoice.total_gross)  # 1071.00 EUR
```

All models are frozen dataclasses and every amount is a `Decimal` bound to a
currency. Line and invoice totals are computed from the lines on access, so a
stored total can never drift away from what it is made of. VAT is rounded per
line, which keeps `invoice.vat_breakdown` adding up exactly to `total_vat`.

A line with `VatCategory.REVERSE_CHARGE` shifts the tax to the buyer: such
lines carry a zero rate, require the buyer's VAT identifier, and cannot be
mixed with taxable lines on the same invoice.

An invoice also says what it covers. `Invoice(supply_kind=SupplyKind.GOODS)`
marks a supply of goods, and goods sent to a validated buyer in another member
state are an exempt intra-Community supply rather than a reverse charge;
`SupplyKind.SERVICES` is the default and keeps today's treatment.

## Issuing invoices in the EU without surprises

An invoice goes wrong in two directions: it can state something the rules do
not allow, or it can state something the seller never checked. The package
draws that line in one place. What follows from the data is derived and cannot
be overridden; what needs a fact from outside is asked for by name and refused
until it arrives.

### What it decides for you

- **The regime.** Seller country, buyer country, whether the buyer's
  identifier was validated and whether goods or services are supplied give one
  of `DOMESTIC`, `PRIVATE_BUYER`, `REVERSE_CHARGE`, `INTRA_COMMUNITY_SUPPLY`
  or `EXPORT`, together with the facts behind it and the article it rests on.
- **Every total.** Line net, line VAT, the breakdown per rate bucket and the
  three invoice totals are properties, never fields. There is no way to write
  a total that disagrees with its lines, because there is nothing to write to.
- **Where the rounding falls.** VAT is taken per line, half up, at the minor
  unit of the currency: two places for EUR, none for JPY, three for TND. Ten
  lines of 0.10 EUR at 19% carry 0.20 EUR of VAT, not the 0.19 EUR that the
  same rate on the total would give, and the breakdown adds up either way.
- **Which fields the treatment requires.** Shifting the tax needs the buyer's
  identifier and a note in words; an exempt line needs a reason; a credit note
  needs the number it corrects. `Invoice` runs that check on itself and
  refuses to exist with a gap in it.
- **Whether the lines agree with the regime.** A regime that charges no seller
  VAT and a line that charges it contradict each other, and `Invoice` refuses
  the combination rather than printing a note against its own totals.
- **When the statutory note is already implied.** A cross-border supply to a
  validated buyer and an export print their note by themselves; a domestic
  reverse charge has to write it out, and a payment term does not pass for it.
- **The next number in a series.** One counter per series and period, restarted
  when the period rolls over, checked against the number before it so that a
  store which skips or repeats is reported rather than believed.

### What it refuses to guess

- **The VAT rate.** Rates differ by member state and by what is being sold,
  and they change. The package takes the rate you pass and only checks it
  against the category: a taxable line needs a positive rate, an untaxed one
  needs zero. There is no rate table here, and a stale rate table is worse
  than none.
- **Whether an identifier is real.** `vat_id_validated` records a check you
  made against VIES or whatever your process is; nothing in this package
  touches the network. An identifier nobody verified leaves the tax with the
  seller, which is the safe direction to be wrong in.
- **Whether the goods actually left.** The exemption for an intra-Community
  supply stands on evidence that the goods were dispatched to the other
  member state. The package takes the supply kind you pass and records the
  exemption it leads to; keeping the transport documents is yours.
- **Where the place of supply moved to.** Distance selling and the One Stop
  Shop can put the supply in the buyer's country. That follows from how you
  are registered and what you sell, so the decision notes it as a fact and
  stops.
- **Why a line is exempt.** It insists on a reason and prints what you wrote;
  the provision depends on the supply, and choosing one for you would be
  guessing at the part an auditor actually reads.
- **Which invoice a correction belongs to.** A credit note has to name the
  number it corrects, and that number comes from your records; the package
  checks that one is there, not that it ever existed.
- **Currencies.** `Money` is bound to one currency and two currencies never
  combine. There are no exchange rates and no conversion.
- **How the page is printed.** The HTML is plain and the styling is one sheet
  you can replace; no PDF engine ships with the package, so the caller brings
  the renderer. What comes out is a human-readable document, not a structured
  e-invoice in UBL, Factur-X or XRechnung.

### Not tax advice

What is encoded here are the ordinary cases of the VAT Directive: a supply
between two parties, taxed where the Directive puts it, documented the way
Art. 226 asks for. Member states derogate, and the special schemes — margin
schemes, triangulation, construction services, distance-selling thresholds,
local registration duties — are not modelled at all. The legal references a
decision carries are there so an invoice can be defended, not so it can be
issued unread.

This is a library, and the output is a document rather than an opinion. Have
the treatment confirmed by someone accountable for it before you issue at
scale, and read the warranty clause in the licence for what is promised here:
nothing.

## VAT regimes

The regime follows from the seller country, the buyer country, whether the
buyer's VAT identifier has been validated (`Party(vat_id_validated=True)`) and
what is being supplied (`SupplyKind`):

| Seller | Buyer | Buyer VAT id | Supply | Regime |
| --- | --- | --- | --- | --- |
| DE | DE | anything | either | `DOMESTIC` |
| DE | FR | validated | services | `REVERSE_CHARGE` |
| DE | FR | validated | goods | `INTRA_COMMUNITY_SUPPLY` |
| DE | FR | missing or unvalidated | either | `PRIVATE_BUYER` |
| DE | US | anything | either | `EXPORT` |

```python
from euinvoice import SupplyKind, decide_vat_regime

decision = decide_vat_regime(seller, buyer)

print(decision.regime)        # VatRegime.DOMESTIC
print(decision.vat_category)  # VatCategory.STANDARD
print(decision.supply_kind)   # SupplyKind.SERVICES
print(decision.invoice_note)  # text for the invoice footer, or None
print(decision.explain())     # facts and legal basis, line by line
```

A decision carries the facts it was made from and the article it rests on, so
an invoice can still be defended in an audit years after it was issued.
`invoice.vat_decision` runs the same rules on the invoice's own parties and
its own supply kind.

### Goods cross a border differently from services

A border means something else to goods than to work, so `decide_vat_regime`
and `Invoice` take a supply kind. It defaults to `SupplyKind.SERVICES`, and
nothing changes for an invoice that does not mention it.

Services to a validated buyer in another member state remain a reverse charge
under Art. 44 and Art. 196: the lines are `REVERSE_CHARGE` and the note says
the recipient accounts for the VAT. Goods going to that same buyer are an
exempt intra-Community supply under Art. 138 instead: the lines are
`ZERO_RATED`, the dispatch bears no VAT here, and the buyer is taxed on the
acquisition at home. Anywhere else the supply kind decides nothing — a
domestic supply stays domestic, a buyer without a validated identifier is
still charged seller VAT, and anything leaving the Union is an export.

```python
from euinvoice import SupplyKind

shipped = Invoice(
    number="2026-0003",
    issue_date=date(2026, 3, 1),
    seller=seller,
    buyer=french_buyer,
    lines=[rotor_blades],
    supply_kind=SupplyKind.GOODS,
)

print(shipped.vat_regime)                 # VatRegime.INTRA_COMMUNITY_SUPPLY
print(shipped.vat_decision.vat_category)  # VatCategory.ZERO_RATED
print(shipped.total_vat)                  # 0.00 EUR
```

The two treatments rest on different articles and their lines are therefore
not interchangeable: a reverse-charge line on an intra-Community supply of
goods is refused rather than printed under the Art. 138 note.

### Lines that contradict the regime

A reverse charge and an export charge no seller VAT, so a taxable line on such
an invoice would print a note saying the seller charges nothing against totals
that charge something. `Invoice` refuses to be built in that state and raises
`RegimeMismatch`, which carries the decision and repeats `decision.explain()`
in its message, so the reason is already in the traceback.

```python
from euinvoice import RegimeMismatch

try:
    Invoice(number="2026-0002", issue_date=date(2026, 3, 1), seller=seller,
            buyer=french_buyer, lines=[standard_rate_line])
except RegimeMismatch as error:
    print(error.decision.regime)  # VatRegime.REVERSE_CHARGE
    print(error.categories)       # (VatCategory.STANDARD,)
```

The other direction stays open: a domestic invoice may carry an exempt or
zero-rated line, because a seller that charges VAT in general can still have a
supply that bears none — it only has to state the reason.

## Required fields

A treatment asks for more than the amounts it is printed on. Shifting the tax
needs the buyer's VAT identifier, verified when it comes from another member
state, and a note saying that the recipient accounts for the VAT; an exempt or
zero-rated line needs the reason it bears none. `Invoice` runs the check on
itself and refuses to be built with anything missing, so a gap shows up at
issuing time rather than at the auditor's desk.

```python
from euinvoice import MissingRequiredField, check_required_fields

for field in check_required_fields(seller, buyer, lines, notes):
    print(field)
# notes: the invoice must state that the recipient accounts for the VAT; ...
#        (Directive 2006/112/EC, Art. 226(11a))
```

Run it on a draft and it lists everything that is still missing at once, each
with the rule that asks for it; `MissingRequiredField` carries the same list in
`error.missing`. The supply kind belongs to the draft as well, so pass it on
(`check_required_fields(seller, buyer, lines, notes, SupplyKind.GOODS)`) to see
the fields the treatment of goods asks for.

The note is only required where the parties do not already imply it: a
cross-border supply to a validated buyer prints the statutory note by itself,
while a domestic reverse charge has to write it out. A note counts when it
states the shift in one of the wordings in `REVERSE_CHARGE_WORDINGS`, the
official languages of the Union, compared with accents, case and hyphens
ignored. A payment term sitting in `notes` therefore does not pass for it.

```python
from euinvoice import states_reverse_charge

states_reverse_charge("Steuerschuldnerschaft des Leistungsempfängers")  # True
states_reverse_charge("Payment within 14 days")                         # False
```

### Article 226 item by item

An auditor reads Art. 226 as a checklist, so here is that checklist against
the API: what each item asks for, the field or property that carries it, and
when it is required. Where the answer is that the package does not model the
item, it says so instead of pointing at a field that would not satisfy it.

| Item | What Art. 226 asks for | What carries it | Required under |
| --- | --- | --- | --- |
| 1 | The date of issue | `Invoice.issue_date` | always |
| 2 | A sequential number identifying the document uniquely | `Invoice.number`, drawn from `SequentialNumbering` | always |
| 3 | The supplier's VAT identification number | `Invoice.seller.vat_id` | every regime that charges or shifts VAT |
| 4 | The customer's VAT identification number, where it is liable for the tax or receives an Art. 138 supply | `Invoice.buyer.vat_id`, with `Party.vat_id_validated` as the evidence behind it | `REVERSE_CHARGE`, `INTRA_COMMUNITY_SUPPLY` |
| 5 | Full name and address of both parties | `Party.name` and `Party.address` on seller and buyer | always |
| 6 | Quantity and nature of the goods, extent and nature of the services | `InvoiceLine.quantity`, `InvoiceLine.unit`, `InvoiceLine.description` | always |
| 7 | The date of the supply, where it can be determined and differs from the issue date | `Invoice.supply_date` | when it differs; left out otherwise |
| 7a | The mention of cash accounting, where the tax becomes chargeable on receipt of payment | not modelled | — |
| 8 | The taxable amount per rate or exemption, the unit price excluding VAT, and discounts not already in that price | `InvoiceLine.unit_price` and `InvoiceLine.net` per line, `VatBreakdownRow.net` per bucket; discounts are not modelled, so a discounted price goes into `unit_price` | always |
| 9 | The VAT rate applied | `InvoiceLine.vat_rate`, `VatBreakdownRow.rate` | every taxable line |
| 10 | The VAT amount payable | `InvoiceLine.vat`, `VatBreakdownRow.vat`, `Invoice.total_vat` | every regime that charges seller VAT |
| 10a | The mention of self-billing, where the customer issues the invoice | not modelled | — |
| 11 | For an exemption, the provision it rests on or another statement of the exemption | `Invoice.notes`, or the note `VatDecision.invoice_note` derives | any `EXEMPT` or `ZERO_RATED` line |
| 11a | The mention that the recipient accounts for the VAT | `Invoice.notes`, read by `states_reverse_charge`; implied by `VatDecision.invoice_note` across a border | `REVERSE_CHARGE` |
| 12 | The details of a new means of transport | not modelled | — |
| 13 | The mention of the margin scheme for travel agents | not modelled | — |
| 14 | The mention of a margin scheme for second-hand goods, works of art, collectors' items or antiques | not modelled | — |
| 15 | Name, address and VAT identification number of a tax representative | not modelled | — |

Items 1, 2, 5, 6, 8 and 9 are structural: a document cannot exist without
them, because `Invoice`, `Party` and `InvoiceLine` refuse an empty number, a
party without an address, or a line without a description, a quantity or a
price. Items 3, 4, 11 and 11a depend on the treatment, and those are the ones
`check_required_fields` reports. Item 10 falls away by itself where the regime
charges no seller VAT, and item 7 only applies when the supply date is not the
issue date.

Two of these are narrower than they look. Item 2 asks for a number that is
unique, and `SequentialNumbering` checks only the numbers it issued itself
against the counter store: uniqueness over the whole series is the store's
property, not the library's. Item 4 asks for the identifier under which the
customer received the supply, and whether that identifier was ever verified is
the fact `vat_id_validated` records rather than one the package can establish.

The items marked not modelled are the special schemes and arrangements this
package does not encode. Nothing stops you from putting the statutory mention
in `notes`, where it prints under the totals, but the package will not write it
for you and will not notice that it is absent.

## Credit notes

An invoice that was wrong is not rewritten; it is corrected by a second
document that says which invoice it corrects. `DocumentKind` names the two
kinds, and a credit note carries the corrected number in `corrects`:

```python
from euinvoice import DocumentKind, InvoiceDocument

credit_note = Invoice(
    number="CN-2026-0007",
    issue_date=date(2026, 4, 1),
    seller=seller,
    buyer=buyer,
    lines=[consulting],
    kind=DocumentKind.CREDIT_NOTE,
    corrects="2026-0001",
)

print(credit_note.is_credit_note)                       # True
print(credit_note.total_gross)                          # 1071.00 EUR
print(InvoiceDocument.from_invoice(credit_note).title)  # Credit note CN-2026-0007
```

Art. 219 treats the correction as part of the invoice it amends, which it can
only be if it refers to that invoice specifically and unambiguously. The
reference is therefore a required field on a credit note and a forbidden one on
an invoice, checked the same way as the rest: a credit note without it and an
invoice with it both raise `MissingRequiredField` naming `corrects`. Pass
`kind` and `corrects` to `check_required_fields` to see that on a draft.

Amounts stay positive. What a document does follows from its kind, not from a
minus sign in front of its totals, and a credit note whose lines were negated
would print a VAT breakdown that no accounting system reads the same way. The
regime rules apply unchanged as well: a domestic credit note charges the
seller's VAT, a cross-border one shifts or exempts exactly as the invoice it
corrects did, and the same required fields come with that treatment.

The page prints `Credit note` with the document number and the corrected
number beside the dates; an invoice prints neither. Give credit notes their own
number series (`NumberSeries("CN")`) so that one counter is not shared between
two kinds of document.

## Sequential numbering

Numbers are drawn per series and per period: the counter restarts at one when
the period rolls over and never restarts inside one.

```python
from datetime import date

from euinvoice import (
    InMemoryCounterStore,
    NumberSeries,
    Period,
    SequentialNumbering,
)

numbering = SequentialNumbering(
    NumberSeries("INV", Period.YEARLY), InMemoryCounterStore()
)

issued = numbering.next_number(date(2026, 3, 1))

print(issued.number)   # INV-2026-0001
print(issued.counter)  # 1
print(issued.key)      # CounterKey(series='INV', period='2026')
```

The counter store is a port, so the caller owns the transaction: keep one row
per `CounterKey` and update it in the same transaction that writes the
invoice, and a rolled back invoice gives its number back instead of leaving a
gap. `InMemoryCounterStore` is there for tests and single-process use.

```python
class PostgresCounterStore:
    def __init__(self, connection):
        self._connection = connection

    def next_count(self, key):
        with self._connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO invoice_counters (series, period, count) "
                "VALUES (%s, %s, 1) "
                "ON CONFLICT (series, period) DO UPDATE "
                "SET count = invoice_counters.count + 1 "
                "RETURNING count",
                (key.series, key.period),
            )
            return cursor.fetchone()[0]
```

A store returns the stored count plus one, starting at one, and never hands
the same value out twice. `SequentialNumbering` checks every value against the
one before it and raises `NumberingError` on a skip or a repeat, so a broken
adapter fails at the first bad number rather than at the next audit.

### Numbers that count up while the dates go down

A number says when the document was issued as well as where it sits in the
series, and the two are read together: a higher number carrying an earlier
date is what backdating looks like from the outside.

```python
numbering = SequentialNumbering(
    NumberSeries("INV"), InMemoryCounterStore(), chronological=True
)

numbering.next_number(date(2026, 3, 10))
numbering.next_number(date(2026, 3, 9))  # NumberingError
```

With `chronological=True`, `next_number` raises `NumberingError` when the
issue date precedes the last date numbered under the same counter, and it
raises before the store is asked, so the refused document costs no counter
value and leaves no gap. The same date passes, because the invoices of one day
have no order between them, and each period is compared on its own: the first
number of a new counter has no date to go back from. The flag is off by
default and it only sees the dates this instance numbered itself, so a process
that restarts starts comparing again from its first number.

### Issuing a document and its number together

A number drawn for a document that then turns out to be invalid is a gap in
the series, and a gap is what an audit asks about. `InvoiceIssuer` holds the
seller, the series and the account the seller is paid into, and hands out a
number only once the document has been accepted:

```python
from euinvoice import InvoiceIssuer, PaymentDetails

issuer = InvoiceIssuer(
    seller=seller,
    numbering=numbering,
    payment=PaymentDetails(iban="DE89 3704 0044 0532 0130 00", bic="COBADEFFXXX"),
)

invoice = issuer.issue(date(2026, 3, 1), buyer, [consulting])

print(invoice.number)       # INV-2026-0001
print(invoice.total_gross)  # 1071.00 EUR
```

`issue` takes the optional arguments of `Invoice` as keywords — `due_date`,
`supply_date`, `notes`, `supply_kind`, `kind`, `corrects` and `payment` — and
fills in the seller and the payment details it was built with, so passing
`payment` overrides them for that one document. Everything `Invoice` refuses
it refuses too, and the counter stays where it was when it does: a draft that
raises `RegimeMismatch` or `MissingRequiredField` leaves the next number to
the document that gets it right. One issuer stands for one series, so credit
notes get their own (`NumberSeries("CN")`) rather than sharing a counter.

## Rendering

`InvoiceDocument` is the print view of an invoice: parties as address blocks,
lines with their totals worked out, the VAT breakdown and the note the regime
asks for. `render_html` turns it into one standalone page.

```python
from euinvoice import InvoiceDocument, render_html, render_pdf

document = InvoiceDocument.from_invoice(invoice)
html = render_html(document)
```

The markup is plain and all styling sits in one sheet, so a different look is
`render_html(document, stylesheet=my_css)` rather than a fork of the template;
`DEFAULT_STYLESHEET` is a starting point to copy from.

Turning that HTML into PDF is a plugin: the package ships no engine, so
installing it never drags a browser into your image. A renderer is anything
with `render(html) -> bytes`.

```python
class WeasyPrintRenderer:
    def render(self, html: str) -> bytes:
        from weasyprint import HTML

        return HTML(string=html).write_pdf()


pdf = render_pdf(invoice, WeasyPrintRenderer())
```

`render_pdf` accepts an `Invoice` or a prepared `InvoiceDocument` and checks
the PDF header on the way out, so a renderer that hands back an error page or
a file path raises `RenderingError` here instead of at the point where someone
opens the file.

## Development

```bash
pip install -e .
pytest
```

## License

MIT

---

Maintained by [Shipmind Labs](https://shipmindlabs.com).
