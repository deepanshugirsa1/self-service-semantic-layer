select
    customer_id,
    cast(signup_date as date)                      as signup_date,
    date_trunc('month', cast(signup_date as date)) as signup_month,
    region,
    cast(is_internal as boolean)                   as is_internal
from read_csv_auto('{{ var("raw_dir") }}/customers.csv', header = true)
