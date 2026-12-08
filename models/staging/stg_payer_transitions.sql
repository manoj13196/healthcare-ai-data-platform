select
    patient_key,
    member_key,
    start_date::date as start_date,
    end_date::date as end_date,
    payer_id,
    secondary_payer_id,
    plan_ownership
from {{ source('silver', 'payer_transitions') }}
