select encounter_id
from {{ ref('stg_encounters') }}
where stop_at < start_at
