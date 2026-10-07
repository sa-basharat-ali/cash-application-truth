"""A synthetic order-to-cash book: three companies on three ERPs, one quarter of incoming payments.

Each ERP stores invoices its own way:
  erp_a  invoice ids like 'INV-104233', amounts in dollars
  erp_b  10-digit document numbers with leading zeros, amounts in cents, a company code
  erp_c  ids like 'SI-0071512', net and tax in separate columns
Payments arrive from the bank with whatever remittance the payer bothered to send: a clean reference,
a reference typed by hand, several invoices in one payment, a short pay with a deduction, no
reference at all, or a parent company paying for a subsidiary.

Every payment carries its true invoices in truth_payment_invoices, which only the scoring reads.
Fixed seed. No real company, customer or invoice.
"""
import random
from datetime import date, timedelta

SEED = 2024  # the year AR teams started asking agents to read remittance emails
Q_START, Q_END = date(2026, 4, 1), date(2026, 6, 30)


def build():
    rng = random.Random(SEED)
    raw = {"erp_a_invoices": [], "erp_b_bsid": [], "erp_c_sales_invoices": [], "customers": [],
           "bank_payments": [], "truth_payment_invoices": [], "truth_deductions": []}
    invoices = []  # canonical truth: (key, company, customer, amount, issue, due, raw_ref)
    cust_id = 0
    for company, erp, n_cust in [("Northwind Industrial", "a", 140), ("Helios Medical", "b", 90), ("Tidewater Foods", "c", 160)]:
        for _ in range(n_cust):
            cust_id += 1
            parent = None
            if rng.random() < 0.12 and cust_id > 5:
                parent = f"{rng.choice(['Apex', 'Summit', 'Meridian', 'Keystone'])} Holdings"
            subscription = rng.random() < 0.25  # bills the same amount every month
            size = rng.lognormvariate(8.3, 1.2)
            raw["customers"].append({"customer_id": cust_id, "company": company, "erp": erp,
                                     "customer_name": f"Customer {cust_id:04d}", "parent_payer": parent})
            n_inv = rng.randint(3, 14)
            fixed = round(size, 2)
            for k in range(n_inv):
                issue = Q_START - timedelta(days=60) + timedelta(days=rng.randint(0, 120))
                due = issue + timedelta(days=rng.choice([30, 30, 45, 60]))
                amt = fixed if subscription else round(size * rng.uniform(0.3, 2.5), 2)
                n = len(invoices) + 1
                if erp == "a":
                    ref = f"INV-{100000 + n}"
                    raw["erp_a_invoices"].append({"tranid": ref, "entity_id": cust_id, "amount": amt,
                                                  "trandate": issue.isoformat(), "duedate": due.isoformat()})
                elif erp == "b":
                    ref = f"{n:010d}"
                    raw["erp_b_bsid"].append({"belnr": ref, "bukrs": "1000", "kunnr": f"{cust_id:010d}",
                                              "wrbtr_cents": int(round(amt * 100)), "bldat": issue.strftime("%Y%m%d"),
                                              "zfbdt": due.strftime("%Y%m%d")})
                else:
                    ref = f"SI-{n:07d}"
                    net = round(amt / 1.08, 2)
                    raw["erp_c_sales_invoices"].append({"invoice_no": ref, "cust_account": f"C{cust_id}",
                                                        "net_amount": net, "tax_amount": round(amt - net, 2),
                                                        "invoice_date": issue.isoformat(), "due_date": due.isoformat()})
                invoices.append({"key": n, "erp": erp, "customer_id": cust_id, "amount": amt, "issue": issue,
                                 "due": due, "ref": ref, "parent": parent, "paid": False})

    # payments over the quarter
    by_cust = {}
    for inv in invoices:
        by_cust.setdefault(inv["customer_id"], []).append(inv)
    pid = 0

    def pay(invs, amount, ref_text, payer, d, kind):
        nonlocal pid
        pid += 1
        company = raw["customers"][invs[0]["customer_id"] - 1]["company"]
        raw["bank_payments"].append({"payment_id": pid, "company": company, "received_date": d.isoformat(), "amount": round(amount, 2),
                                     "payer_name": payer, "remittance_text": ref_text})
        for i in invs:
            raw["truth_payment_invoices"].append({"payment_id": pid, "invoice_key": i["key"], "kind": kind})
            i["paid"] = True

    def mangle(ref, erp):
        # how a person types an invoice number into a bank memo field
        if erp == "b":
            return rng.choice([ref.lstrip("0"), ref, "DOC " + ref.lstrip("0")])
        core = ref.split("-")[1]
        return rng.choice([ref, ref.replace("-", ""), core.lstrip("0"), ref.lower(), f"#{core}"])

    for cid, invs in by_cust.items():
        c = raw["customers"][cid - 1]
        payer = c["parent_payer"] or c["customer_name"]
        open_ = [i for i in invs if i["due"] - timedelta(days=20) <= Q_END]
        rng.shuffle(open_)
        while open_:
            i = open_.pop()
            d = min(Q_END, max(Q_START, i["due"] + timedelta(days=rng.randint(-10, 40))))
            if d < Q_START or rng.random() < 0.12:
                continue  # still open at quarter end
            r = rng.random()
            if r < 0.50:
                pay([i], i["amount"], i["ref"], payer, d, "clean")
            elif r < 0.62:
                pay([i], i["amount"], mangle(i["ref"], i["erp"]), payer, d, "typed reference")
            elif r < 0.74 and open_:
                group = [i] + [open_.pop() for _ in range(min(len(open_), rng.randint(1, 5)))]
                memo = ", ".join(mangle(g["ref"], g["erp"]) for g in group) if rng.random() < 0.6 else "see remittance email"
                pay(group, sum(g["amount"] for g in group), memo, payer, d, "multi-invoice")
            elif r < 0.84:
                ded = round(i["amount"] * rng.uniform(0.02, 0.18), 2)
                reason = rng.choice(["promotional allowance", "shortage", "pricing dispute", "freight", "damaged goods"])
                raw["truth_deductions"].append({"payment_id": pid + 1, "invoice_key": i["key"], "amount": ded,
                                                "reason": reason, "valid": reason in ("promotional allowance", "freight")})
                pay([i], i["amount"] - ded, f"{i['ref']} less {reason}", payer, d, "short pay")
            else:
                pay([i], i["amount"], "", payer, d, "no reference")
    return raw, invoices
