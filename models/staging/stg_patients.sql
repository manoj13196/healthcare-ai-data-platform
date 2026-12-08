select
    patient_key,
    (snapshot_month || '-01')::date as snapshot_month,
    age_at_snapshot::integer as age_at_snapshot,
    gender,
    race,
    ethnicity,
    marital_status
from {{ source('silver', 'patients') }}
