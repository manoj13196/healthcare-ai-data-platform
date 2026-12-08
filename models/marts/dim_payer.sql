select payer_id, payer_name, ownership, revenue, covered_encounters, uncovered_encounters
from {{ ref('stg_payers') }}
