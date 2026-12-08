select
    month_start,
    payer_id,
    count(*) as encounter_count,
    sum(total_claim_cost)::numeric(18, 2) as total_claim_cost,
    sum(payer_coverage)::numeric(18, 2) as payer_coverage,
    sum(patient_responsibility)::numeric(18, 2) as patient_responsibility
from {{ ref('fact_encounters') }}
group by month_start, payer_id
