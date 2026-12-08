select
    patient_key,
    gender,
    race,
    ethnicity,
    marital_status,
    payer_id,
    plan_ownership,
    dbt_valid_from as valid_from,
    dbt_valid_to as valid_to,
    (dbt_valid_to is null) as is_current
from {{ ref('patient_history') }}
