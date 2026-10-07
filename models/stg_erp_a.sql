-- erp_a: 'INV-104233', dollars
select 'a' as erp, tranid as invoice_ref, ltrim(substr(tranid, 5), '0') as ref_digits, entity_id as customer_id,
       amount, trandate as issue_date, duedate as due_date
from raw_erp_a_invoices
