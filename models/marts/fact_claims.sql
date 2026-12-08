{{
    config(
      materialized='incremental',
      incremental_strategy='merge',
      unique_key='claim_id'
    )
}}

with transaction_totals as (
    select
        claim_id,
        count(*) as transaction_count,
        sum(amount) as billed_amount,
        sum(payments) as payments_amount,
        sum(adjustments) as adjustments_amount,
        sum(transfers) as transfers_amount
    from {{ ref('stg_claim_transactions') }}
    group by claim_id
),
source_rows as (
    select
        c.claim_id,
        c.patient_key,
        c.provider_id,
        c.service_date,
        c.month_start,
        c.diagnosis_code,
        c.claim_status,
        coalesce(t.transaction_count, 0) as transaction_count,
        coalesce(t.billed_amount, 0)::numeric(18, 2) as billed_amount,
        coalesce(t.payments_amount, 0)::numeric(18, 2) as payments_amount,
        coalesce(t.adjustments_amount, 0)::numeric(18, 2) as adjustments_amount,
        coalesce(t.transfers_amount, 0)::numeric(18, 2) as transfers_amount,
        md5(concat_ws('|', c.patient_key, c.provider_id, c.service_date::text,
            c.diagnosis_code, c.claim_status, t.transaction_count::text,
            t.billed_amount::text, t.payments_amount::text,
            t.adjustments_amount::text, t.transfers_amount::text)) as record_hash
    from {{ ref('stg_claims') }} c
    left join transaction_totals t using (claim_id)
)
select source_rows.*
from source_rows
{% if is_incremental() %}
where not exists (
    select 1 from {{ this }} existing
    where existing.claim_id = source_rows.claim_id
      and existing.record_hash = source_rows.record_hash
)
{% endif %}
