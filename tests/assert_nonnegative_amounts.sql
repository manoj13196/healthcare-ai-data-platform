select transaction_id
from {{ ref('stg_claim_transactions') }}
where amount < 0 or payments < 0 or adjustments < 0 or transfers < 0
