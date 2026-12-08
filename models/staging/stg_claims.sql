select
    claim_id,
    patient_key,
    provider_id,
    primary_member_key,
    secondary_member_key,
    service_date::date as service_date,
    (event_month || '-01')::date as month_start,
    diagnosis_code,
    claim_status
from {{ source('silver', 'claims') }}
