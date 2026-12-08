select provider_id, organization_id, gender, specialty, encounter_count, procedure_count
from {{ ref('stg_providers') }}
