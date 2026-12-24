# Cash application truth

```
python3 run.py      # stdlib only, about 2 seconds
```

A synthetic order-to-cash book: three companies on three ERPs, one quarter of incoming payments.
Each ERP stores invoices its own way (`INV-104233` in dollars; 10-digit document numbers with leading
zeros, amounts in cents and dates as `YYYYMMDD`; `SI-0071512` with net and tax in separate columns).
Payments arrive with whatever remittance the payer sent: a clean reference, a reference typed by hand,
several invoices in one payment, a short pay with a deduction, no reference at all, or a parent
company paying for a subsidiary. 390 customers, 3,393 invoices, 2,377 payments, $31.16M.

`models/` holds the staging SQL for each ERP and the canonical receivable they union into. `run.py`
loads the ERPs into SQLite, builds the canonical model, runs a tiered cash-application engine over
the payments **in date order** (so a wrong application consumes an invoice, the way it does in real
life), and scores every application against the truth. Fixed seed, no real company or invoice.

## Five findings

### 1. "Matched" and "matched correctly" are different numbers

| | by payment count | by dollars |
|---|---|---|
| matched | 99.0% | 98.5% |
| matched **correctly** | 94.2% | 95.0% |

Almost five points of payments were applied confidently to the wrong invoice. A match rate that
counts applications, not correct applications, can't see them.

### 2. The canonical model is the matching engine

| engine | correct by count | correct by dollars |
|---|---|---|
| raw ERP ids, exact text in the memo | 64.6% | 49.6% |
| canonical ids (prefixes, leading zeros, cents, tax) | 79.8% | 76.6% |
| canonical ids + amount rules | 94.2% | 95.0% |

Normalizing three ERPs' invoice ids into one key is worth 15 points by count and 27 by dollars
before any clever matching. The data model is most of the product.

### 3. Matched, and wrong

96 payments ($720K) went to the wrong invoice on an amount match, every one of them a customer
billed the same amount every month, where the oldest open invoice is a guess. 19 more ($365K) went
wrong on multi-invoice amount combinations. The consequence: **38 invoices the customer already paid
($242K) still show open and past due.** For an agent that sends collections emails on its own, each
is an email asking a customer to pay an invoice they already paid.

### 4. Errors cascade

27 payments with a correct reference still failed, because an earlier wrong match had already taken
their invoice. Scored one at a time, those payments look fine. Scored in date order, one bad
application breaks a good one weeks later.

### 5. Short pays: matched is not collected

269 short pays deducted $276K. $183K of it (66%) was for reasons that don't hold up (shortage,
pricing dispute, damaged goods). The engine matched 265 of the 269 as short pays. If "matched" closes
the item, $183K is written off without anyone disputing it.

## The part I got wrong

I expected payments with a clean reference to be the safe 100%. They came in at 98.2%, and it took
a while to see why: the engine was right about them, but an earlier wrong amount match had already
consumed their invoice. I'd been treating each payment's accuracy as independent. It isn't, which is
why the scoring here runs in date order and counts the knock-on failures separately.

## Files

| | |
|---|---|
| `world.py` | three ERPs, customers (some paid by a parent), invoices, payments with realistic remittance, deductions, truth |
| `models/stg_erp_a.sql`, `stg_erp_b.sql`, `stg_erp_c.sql` | each ERP into one shape: id digits, customer, amount, dates |
| `models/fct_invoices.sql` | the canonical receivable |
| `run.py` | the tiered engine (reference, normalized reference, short pay, amount, multi-invoice amount), scored in date order |

Plain-language article: [Why paid invoices still show as past due](https://www.basharat.net/blog/paid-invoices-still-show-past-due)

Syed Ahmed Basharat Ali · sabasharat.ali@gmail.com · basharat.net
