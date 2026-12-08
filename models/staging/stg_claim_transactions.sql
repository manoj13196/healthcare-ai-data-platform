select
    transaction_id,
    claim_id,
    patient_key,
    member_key,
    transaction_type,
    amount::numeric(18, 2) as amount,
    payments::numeric(18, 2) as payments,
    adjustments::numeric(18, 2) as adjustments,
    transfers::numeric(18, 2) as transfers,
    units::integer as units,
    unit_amount::numeric(18, 2) as unit_amount,
    from_date::date as from_date,
    to_date::date as to_date,
    procedure_code,
    (event_month || '-01')::date as month_start
from {{ source('silver', 'claims_transactions') }}
