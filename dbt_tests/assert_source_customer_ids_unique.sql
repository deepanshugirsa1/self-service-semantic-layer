-- Verify customer IDs before staging, including the null group.
select customer_id
from read_csv_auto('{{ var("raw_dir") }}/customers.csv', header = true)
group by customer_id
having customer_id is null or count(*) > 1
