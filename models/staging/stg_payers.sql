select
    payer_id,
    payer_name,
    ownership,
    revenue::numeric(18, 2) as revenue,
    covered_encounters::integer as covered_encounters,
    uncovered_encounters::integer as uncovered_encounters
from {{ source('silver', 'payers') }}
