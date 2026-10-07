-- erp_b: 10-digit document numbers with leading zeros, amounts in cents, dates as YYYYMMDD
select 'b' as erp, belnr as invoice_ref, ltrim(belnr, '0') as ref_digits, cast(kunnr as integer) as customer_id,
       wrbtr_cents / 100.0 as amount,
       substr(bldat, 1, 4) || '-' || substr(bldat, 5, 2) || '-' || substr(bldat, 7, 2) as issue_date,
       substr(zfbdt, 1, 4) || '-' || substr(zfbdt, 5, 2) || '-' || substr(zfbdt, 7, 2) as due_date
from raw_erp_b_bsid
