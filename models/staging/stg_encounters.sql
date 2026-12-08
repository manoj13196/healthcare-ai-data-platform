select
    encounter_id,
    patient_key,
    organization_id,
    provider_id,
    payer_id,
    encounter_class,
    code as encounter_code,
    description as encounter_description,
    start_ts::timestamptz as start_at,
    stop_ts::timestamptz as stop_at,
    (event_month || '-01')::date as month_start,
    base_cost::numeric(18, 2) as base_cost,
    total_claim_cost::numeric(18, 2) as total_claim_cost,
    payer_coverage::numeric(18, 2) as payer_coverage,
    total_claim_cost::numeric(18, 2) - payer_coverage::numeric(18, 2)
        as patient_responsibility,
    age_at_encounter::integer as age_at_encounter
from {{ source('silver', 'encounters') }}
