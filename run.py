"""python3 run.py  -- stdlib only, about a second. Loads three ERPs into SQLite, builds the canonical
receivable, runs a tiered cash-application engine over a quarter of payments in date order, and
scores every application against the truth."""
import itertools
import pathlib
import re
import sqlite3
import time
from collections import Counter, defaultdict

import world as W

T0 = time.time()
ROOT = pathlib.Path(__file__).parent
raw, _ = W.build()
db = sqlite3.connect(":memory:")
for name, rows in raw.items():
    cols = list(rows[0])
    db.execute(f"create table raw_{name} ({', '.join(cols)})")
    db.executemany(f"insert into raw_{name} values ({', '.join('?' * len(cols))})", [tuple(r[c] for c in cols) for r in rows])
for m in ["stg_erp_a", "stg_erp_b", "stg_erp_c", "fct_invoices"]:
    db.execute(f"create view {m} as " + (ROOT / "models" / f"{m}.sql").read_text())


def money(x):
    return f"${x / 1e6:,.2f}M" if abs(x) >= 1e6 else f"${x / 1e3:,.0f}K"


inv = {}  # canonical invoice -> fields
for erp, ref, digits, cust, amt, issue, due, company, name, parent in db.execute(
        "select erp, invoice_ref, ref_digits, customer_id, amount, issue_date, due_date, company, customer_name, parent_payer from fct_invoices"):
    key = int(digits) - 100000 if erp == "a" else int(digits)  # only the scoring needs the truth key
    inv[key] = dict(erp=erp, ref=ref, digits=digits, cust=cust, amount=round(amt, 2), due=due, company=company, name=name, parent=parent)
by_company_digits = {(v["company"], v["digits"]): k for k, v in inv.items()}
truth = defaultdict(set)
kind = {}
for p, k, kd in db.execute("select payment_id, invoice_key, kind from raw_truth_payment_invoices"):
    truth[p].add(k)
    kind[p] = kd
payments = db.execute("select payment_id, company, received_date, amount, payer_name, remittance_text "
                      "from raw_bank_payments order by received_date, payment_id").fetchall()


def run(normalize=True, amount_rules=True):
    """Apply each payment in date order. Returns {payment_id: (tier, set of invoice keys)}."""
    open_ = set(inv)
    out = {}
    for pid, company, d, amt, payer, memo in payments:
        cands = [k for k in open_ if inv[k]["company"] == company and payer in (inv[k]["name"], inv[k]["parent"])]
        if normalize:
            tokens = [t.lstrip("0") for t in re.findall(r"\d{4,}", memo)]
            hits = [by_company_digits.get((company, t)) for t in tokens]
            hits = [h for h in hits if h in open_]
        else:
            hits = [k for k in open_ if inv[k]["company"] == company and inv[k]["ref"] in memo]
        tier, chosen = "unmatched", set()
        if hits:
            total = sum(inv[h]["amount"] for h in hits)
            if abs(total - amt) < 0.01:
                tier, chosen = ("reference" if len(hits) == 1 else "reference, several invoices"), set(hits)
            elif len(hits) == 1 and 0.8 * total <= amt < total:
                tier, chosen = "reference, short pay", set(hits)
        elif amount_rules and cands:
            same = sorted([k for k in cands if abs(inv[k]["amount"] - amt) < 0.01], key=lambda k: inv[k]["due"])
            if same:
                tier, chosen = "amount, one invoice", {same[0]}  # oldest due first when several are equal
            else:
                pool = sorted(cands, key=lambda k: inv[k]["due"])[:18]
                for r in range(2, 7):
                    combo = next((c for c in itertools.combinations(pool, r)
                                  if abs(sum(inv[k]["amount"] for k in c) - amt) < 0.01), None)
                    if combo:
                        tier, chosen = "amount, several invoices", set(combo)
                        break
        open_ -= chosen
        out[pid] = (tier, chosen)
    return out


def score(out):
    n = len(payments)
    dollars = sum(p[3] for p in payments)
    matched = [p for p in payments if out[p[0]][1]]
    right = [p for p in matched if out[p[0]][1] == truth[p[0]]]
    return dict(n=n, matched_n=len(matched), matched_d=sum(p[3] for p in matched), right_n=len(right),
                right_d=sum(p[3] for p in right), dollars=dollars)


print("=" * 86)
print("Cash application across three ERPs: what 'matched' means (synthetic)")
print("=" * 86)
n_inv = len(inv)
print(f"3 companies on 3 ERPs, {len(raw['customers'])} customers, {n_inv:,} invoices, "
      f"{len(payments):,} payments received Apr-Jun 2026 ({money(sum(p[3] for p in payments))})")

# 1. the headline rate, three ways ----------------------------------------------------------------
full = run()
s = score(full)
print("\n1. 'WHAT SHARE OF PAYMENTS DID WE MATCH?': BY COUNT, BY DOLLARS, AND CORRECTLY")
print(f"   matched, by payment count  {s['matched_n'] / s['n'] * 100:5.1f}%")
print(f"   matched, by dollars        {s['matched_d'] / s['dollars'] * 100:5.1f}%")
print(f"   matched CORRECTLY, count   {s['right_n'] / s['n'] * 100:5.1f}%")
print(f"   matched CORRECTLY, dollars {s['right_d'] / s['dollars'] * 100:5.1f}%")

# 2. the canonical model ------------------------------------------------------------------------
print("\n2. THE CANONICAL MODEL IS THE MATCHING ENGINE")
for label, kw in [("raw ERP ids, exact text in the memo", dict(normalize=False, amount_rules=False)),
                  ("canonical ids (prefixes, leading zeros, cents, tax)", dict(normalize=True, amount_rules=False)),
                  ("canonical ids + amount rules", dict(normalize=True, amount_rules=True))]:
    sc = score(run(**kw))
    print(f"   {sc['right_n'] / sc['n'] * 100:5.1f}% correct by count, {sc['right_d'] / sc['dollars'] * 100:5.1f}% by dollars  <- {label}")

# 3. confidently wrong ---------------------------------------------------------------------------
print("\n3. MATCHED, AND WRONG")
wrong = [p for p in payments if full[p[0]][1] and full[p[0]][1] != truth[p[0]]]
by_tier = Counter(full[p[0]][0] for p in wrong)
wd = defaultdict(float)
for p in wrong:
    wd[full[p[0]][0]] += p[3]
for t, c in by_tier.most_common():
    print(f"   {c:>4} payments, {money(wd[t]):>8}  applied to the wrong invoice by '{t}'")
# a wrong application leaves the invoice the customer actually paid open, and past due
paid_but_open = set()
applied = set().union(*[v[1] for v in full.values()])
for p in wrong:
    paid_but_open |= truth[p[0]] - applied
dunned = [k for k in paid_but_open if inv[k]["due"] < "2026-06-30"]
print(f"   invoices the customer paid that still show open and past due: {len(dunned)} "
      f"({money(sum(inv[k]['amount'] for k in dunned))}). Each is a collections email to a customer who already paid.")
amounts = defaultdict(set)
for k, v in inv.items():
    amounts[v["cust"]].add(v["amount"])
one_wrong = [p for p in wrong if full[p[0]][0] == "amount, one invoice"]
subs = sum(1 for p in one_wrong if len(amounts[inv[next(iter(truth[p[0]]))]["cust"]]) == 1)
same_amt = sum(1 for p in one_wrong if inv[next(iter(full[p[0]][1]))]["amount"] == inv[next(iter(truth[p[0]]))]["amount"])
print(f"   of the {len(one_wrong)} wrong one-invoice amount matches: {same_amt} picked an invoice with the same amount as the right one, "
      f"{subs} of them for customers billed the same amount every month")
# errors cascade: a clean, correctly referenced payment fails because an earlier wrong match took its invoice
taken = {}
for p in payments:
    for k in full[p[0]][1]:
        taken[k] = p[0]
casc = [p for p in payments if kind[p[0]] in ("clean", "typed reference") and full[p[0]][1] != truth[p[0]]
        and any(taken.get(k) not in (None, p[0]) for k in truth[p[0]])]
print(f"   {len(casc)} payments with a correct reference still failed: an earlier wrong match had already taken their invoice")

# 4. why dollars lag count -------------------------------------------------------------------------
print("\n4. WHERE THE DOLLARS ARE")
agg = defaultdict(lambda: [0, 0.0, 0, 0.0])
for p in payments:
    a = agg[kind[p[0]]]
    a[0] += 1
    a[1] += p[3]
    if full[p[0]][1] == truth[p[0]]:
        a[2] += 1
        a[3] += p[3]
for k, (n, d, rn, rd) in sorted(agg.items(), key=lambda x: -x[1][1]):
    print(f"   {k:<16} {n:>5} payments ({n / len(payments) * 100:4.1f}%), {money(d):>8} ({d / s['dollars'] * 100:4.1f}% of $)  correct {rn / n * 100:5.1f}%")

# 5. deductions ------------------------------------------------------------------------------------
print("\n5. SHORT PAYS: MATCHED IS NOT COLLECTED")
ded = raw["truth_deductions"]
tot = sum(x["amount"] for x in ded)
inval = sum(x["amount"] for x in ded if not x["valid"])
caught = [x for x in ded if full[x["payment_id"]][0] == "reference, short pay"]
print(f"   {len(ded)} short pays, {money(tot)} deducted; {money(inval)} ({inval / tot * 100:.0f}%) for reasons that don't hold up")
print(f"   matched as short pays: {len(caught)} of {len(ded)}. Closing them as 'matched' writes off {money(inval)} nobody disputed")

print(f"\nran in {time.time() - T0:.1f}s")
