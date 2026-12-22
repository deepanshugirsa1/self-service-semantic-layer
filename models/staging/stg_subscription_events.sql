select
    event_id,
    customer_id,
    cast(event_date as date) as event_date,
    event_type,
    plan,
    cast(mrr_after as double) as mrr_after
from read_csv_auto('{{ var("raw_dir") }}/subscription_events.csv', header = true)
