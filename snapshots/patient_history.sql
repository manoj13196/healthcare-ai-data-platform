{% snapshot patient_history %}
{{
    config(
      target_schema='gold',
      unique_key='patient_key',
      strategy='check',
      check_cols=['gender', 'race', 'ethnicity', 'marital_status', 'payer_id', 'plan_ownership'],
      updated_at='snapshot_date'
    )
}}

with patient_month as (
    select *
    from {{ ref('stg_patients') }}
    where snapshot_month = to_date('{{ var("snapshot_month", "2025-01") }}', 'YYYY-MM')
),
coverage_candidates as (
    select
        p.patient_key,
        t.payer_id,
        t.plan_ownership,
        row_number() over (
            partition by p.patient_key
            order by t.start_date desc nulls last, t.member_key
        ) as coverage_rank
    from patient_month p
    left join {{ ref('stg_payer_transitions') }} t
      on t.patient_key = p.patient_key
     and t.start_date <= (p.snapshot_month + interval '1 month - 1 day')::date
     and (t.end_date is null or t.end_date >= p.snapshot_month)
),
latest_coverage as (
    select patient_key, payer_id, plan_ownership
    from coverage_candidates
    where coverage_rank = 1
)
select
    p.patient_key,
    p.snapshot_month as snapshot_date,
    p.gender,
    p.race,
    p.ethnicity,
    p.marital_status,
    c.payer_id,
    c.plan_ownership
from patient_month p
left join latest_coverage c using (patient_key)
{% endsnapshot %}
