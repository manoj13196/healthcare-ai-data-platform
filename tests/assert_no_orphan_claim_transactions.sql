select transaction_id
from {{ ref('stg_claim_transactions') }}
where claim_id is null
