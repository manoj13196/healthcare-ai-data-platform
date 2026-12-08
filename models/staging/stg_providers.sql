select
    provider_id,
    organization_id,
    gender,
    specialty,
    encounter_count::integer as encounter_count,
    procedure_count::integer as procedure_count
from {{ source('silver', 'providers') }}
