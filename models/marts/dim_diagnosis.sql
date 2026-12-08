select distinct diagnosis_code
from {{ ref('stg_claims') }}
where diagnosis_code is not null and diagnosis_code <> ''
