-- erp_c: 'SI-0071512', net and tax in separate columns, customer as 'C123'
select 'c' as erp, invoice_no as invoice_ref, ltrim(substr(invoice_no, 4), '0') as ref_digits,
       cast(substr(cust_account, 2) as integer) as customer_id,
       round(net_amount + tax_amount, 2) as amount, invoice_date as issue_date, due_date
from raw_erp_c_sales_invoices
