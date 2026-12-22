-- A customer may hold only one subscription state on a given day. Two rows means
-- overlapping event spans, which would double count that customer's MRR.

select date_day, customer_id, count(*) as states
from {{ ref('int_customer_daily') }}
group by date_day, customer_id
having count(*) > 1
