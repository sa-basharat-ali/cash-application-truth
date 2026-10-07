-- the canonical receivable: one row per invoice, whatever ERP it came from
select i.*, c.company, c.customer_name, c.parent_payer
from (select * from stg_erp_a union all select * from stg_erp_b union all select * from stg_erp_c) i
join raw_customers c using (customer_id)
