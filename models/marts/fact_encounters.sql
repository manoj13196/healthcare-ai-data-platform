{{
    config(
      materialized='incremental',
      incremental_strategy='merge',
      unique_key='encounter_id'
    )
}}

with source_rows as (
    select
        encounter_id,
        patient_key,
        organization_id,
        provider_id,
        payer_id,
        encounter_class,
        encounter_code,
        encounter_description,
        start_at,
        stop_at,
        month_start,
        base_cost,
        total_claim_cost,
        payer_coverage,
        patient_responsibility,
        age_at_encounter,
        md5(concat_ws('|', patient_key, organization_id, provider_id, payer_id,
            encounter_class, encounter_code, start_at::text, stop_at::text,
            total_claim_cost::text, payer_coverage::text)) as record_hash
    from {{ ref('stg_encounters') }}
)
select source_rows.*
from source_rows
{% if is_incremental() %}
where not exists (
    select 1 from {{ this }} existing
    where existing.encounter_id = source_rows.encounter_id
      and existing.record_hash = source_rows.record_hash
)
{% endif %}
