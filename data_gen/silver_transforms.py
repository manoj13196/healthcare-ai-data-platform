"""Pure Spark transformations from accepted Synthea rows to Silver tables."""

from __future__ import annotations

from pyspark.sql import DataFrame
from pyspark.sql import functions as F

PATIENT_PII_COLUMNS = (
    "DEATHDATE", "SSN", "DRIVERS", "PASSPORT", "PREFIX", "FIRST", "MIDDLE", "LAST",
    "SUFFIX", "MAIDEN", "BIRTHPLACE", "ADDRESS", "CITY", "STATE", "COUNTY", "FIPS",
    "ZIP", "LAT", "LON",
)


def _patient_key(source_id: F.Column, salt: str) -> F.Column:
    """Create a stable salted pseudonym without retaining the source ID."""
    return F.when(
        source_id.isNull() | (F.trim(source_id) == ""),
        F.lit(None).cast("string"),
    ).otherwise(F.sha2(F.concat(F.lit(salt), source_id), 256))


def _member_key(source_id: F.Column, salt: str) -> F.Column:
    """Pseudonymize payer membership IDs while preserving cross-table joins."""
    return _patient_key(source_id, salt)


def transform_patients(raw: DataFrame, salt: str) -> tuple[DataFrame, DataFrame]:
    """Split patient snapshots into de-identified attributes and restricted identifiers."""
    month_end = F.last_day(F.to_date(F.concat(F.col("snapshot_month"), F.lit("-01"))))
    age = F.floor(F.months_between(month_end, F.to_date("BIRTHDATE")) / 12).cast("int")
    keyed = raw.withColumn("patient_key", _patient_key(F.col("Id"), salt))

    core = keyed.select(
        "patient_key",
        "snapshot_month",
        age.alias("age_at_snapshot"),
        F.col("GENDER").alias("gender"),
        F.col("RACE").alias("race"),
        F.col("ETHNICITY").alias("ethnicity"),
        F.col("MARITAL").alias("marital_status"),
    ).dropDuplicates(["patient_key", "snapshot_month"])

    private = keyed.select(
        F.col("patient_key"),
        F.col("snapshot_month"),
        F.col("Id").alias("source_patient_id"),
        F.to_date("BIRTHDATE").alias("birthdate"),
        *[F.col(name).alias(name.lower()) for name in PATIENT_PII_COLUMNS],
    ).dropDuplicates(["patient_key", "snapshot_month"])
    return core, private


def transform_encounters(
    raw: DataFrame,
    patient_birthdates: DataFrame,
    salt: str,
) -> DataFrame:
    """Type encounter dates/costs, attach age, and remove the raw patient identifier."""
    encounters = raw.dropDuplicates(["Id"]).alias("enc")
    patients = patient_birthdates.dropDuplicates(["Id"]).alias("pat")
    joined = encounters.join(patients, F.col("enc.PATIENT") == F.col("pat.Id"), "left")
    return joined.select(
        F.col("enc.Id").alias("encounter_id"),
        _patient_key(F.col("enc.PATIENT"), salt).alias("patient_key"),
        F.col("enc.ORGANIZATION").alias("organization_id"),
        F.col("enc.PROVIDER").alias("provider_id"),
        F.col("enc.PAYER").alias("payer_id"),
        F.col("enc.ENCOUNTERCLASS").alias("encounter_class"),
        F.col("enc.CODE").alias("code"),
        F.col("enc.DESCRIPTION").alias("description"),
        F.to_timestamp(F.col("enc.START")).alias("start_ts"),
        F.to_timestamp(F.col("enc.STOP")).alias("stop_ts"),
        F.col("enc.BASE_ENCOUNTER_COST").cast("decimal(18,2)").alias("base_cost"),
        F.col("enc.TOTAL_CLAIM_COST").cast("decimal(18,2)").alias("total_claim_cost"),
        F.col("enc.PAYER_COVERAGE").cast("decimal(18,2)").alias("payer_coverage"),
        F.floor(
            F.months_between(
                F.to_date(F.col("enc.START")),
                F.to_date(F.col("pat.BIRTHDATE")),
            )
            / 12
        ).cast("int").alias("age_at_encounter"),
        F.date_format(F.to_timestamp(F.col("enc.START")), "yyyy-MM").alias("event_month"),
    )


def transform_claims(raw: DataFrame, salt: str) -> DataFrame:
    """Standardize claim identity, patient key, service date, and diagnosis fields."""
    return raw.dropDuplicates(["Id"]).select(
        F.col("Id").alias("claim_id"),
        _patient_key(F.col("PATIENTID"), salt).alias("patient_key"),
        F.col("PROVIDERID").alias("provider_id"),
        _member_key(F.col("PRIMARYPATIENTINSURANCEID"), salt).alias("primary_member_key"),
        _member_key(F.col("SECONDARYPATIENTINSURANCEID"), salt).alias("secondary_member_key"),
        F.to_date("SERVICEDATE").alias("service_date"),
        F.date_format(F.to_date("SERVICEDATE"), "yyyy-MM").alias("event_month"),
        F.col("DIAGNOSIS1").alias("diagnosis_code"),
        F.col("STATUS1").alias("claim_status"),
    )


def transform_claim_transactions(raw: DataFrame, salt: str) -> DataFrame:
    """Type monetary/count fields and hash patient IDs in transaction records."""
    return raw.dropDuplicates(["ID"]).select(
        F.col("ID").alias("transaction_id"),
        F.col("CLAIMID").alias("claim_id"),
        _patient_key(F.col("PATIENTID"), salt).alias("patient_key"),
        _member_key(F.col("PATIENTINSURANCEID"), salt).alias("member_key"),
        F.col("TYPE").alias("transaction_type"),
        F.col("AMOUNT").cast("decimal(18,2)").alias("amount"),
        F.col("PAYMENTS").cast("decimal(18,2)").alias("payments"),
        F.col("ADJUSTMENTS").cast("decimal(18,2)").alias("adjustments"),
        F.col("TRANSFERS").cast("decimal(18,2)").alias("transfers"),
        F.col("UNITS").cast("int").alias("units"),
        F.col("UNITAMOUNT").cast("decimal(18,2)").alias("unit_amount"),
        F.to_date("FROMDATE").alias("from_date"),
        F.to_date("TODATE").alias("to_date"),
        F.col("PROCEDURECODE").alias("procedure_code"),
        F.date_format(F.to_date("FROMDATE"), "yyyy-MM").alias("event_month"),
    )


def transform_reference(raw: DataFrame, table_name: str, salt: str) -> DataFrame:
    """Rename and type reference tables while pseudonymizing payer-transition patients."""
    if table_name == "providers":
        return raw.select(
            F.col("Id").alias("provider_id"),
            F.col("ORGANIZATION").alias("organization_id"),
            F.col("GENDER").alias("gender"),
            F.col("SPECIALITY").alias("specialty"),
            F.col("ENCOUNTERS").cast("int").alias("encounter_count"),
            F.col("PROCEDURES").cast("int").alias("procedure_count"),
        ).dropDuplicates(["provider_id"])
    if table_name == "payers":
        return raw.select(
            F.col("Id").alias("payer_id"),
            F.col("NAME").alias("payer_name"),
            F.col("OWNERSHIP").alias("ownership"),
            F.col("REVENUE").cast("decimal(18,2)").alias("revenue"),
            F.col("COVERED_ENCOUNTERS").cast("int").alias("covered_encounters"),
            F.col("UNCOVERED_ENCOUNTERS").cast("int").alias("uncovered_encounters"),
        ).dropDuplicates(["payer_id"])
    if table_name == "organizations":
        return raw.select(
            F.col("Id").alias("organization_id"),
            F.col("NAME").alias("organization_name"),
            F.col("STATE").alias("state"),
            F.col("REVENUE").cast("decimal(18,2)").alias("revenue"),
            F.col("UTILIZATION").cast("decimal(12,4)").alias("utilization"),
        ).dropDuplicates(["organization_id"])
    if table_name == "payer_transitions":
        return raw.select(
            _patient_key(F.col("PATIENT"), salt).alias("patient_key"),
            _member_key(F.col("MEMBERID"), salt).alias("member_key"),
            F.to_date("START_DATE").alias("start_date"),
            F.to_date("END_DATE").alias("end_date"),
            F.col("PAYER").alias("payer_id"),
            F.col("SECONDARY_PAYER").alias("secondary_payer_id"),
            F.col("PLAN_OWNERSHIP").alias("plan_ownership"),
        ).dropDuplicates(["member_key", "start_date"])
    raise ValueError(f"Unsupported reference table: {table_name}")


def transform_clinical_events(raw: DataFrame, table_name: str, salt: str) -> DataFrame:
    """Pseudonymize event patient links and standardize dates and known numeric fields."""
    frame = raw
    if "PATIENT" in frame.columns:
        frame = frame.withColumn("patient_key", _patient_key(F.col("PATIENT"), salt)).drop(
            "PATIENT"
        )

    if "START" in frame.columns:
        frame = frame.withColumn("START", F.to_timestamp("START"))
    if "STOP" in frame.columns:
        frame = frame.withColumn("STOP", F.to_timestamp("STOP"))
    if "DATE" in frame.columns:
        frame = frame.withColumn("DATE", F.to_date("DATE"))

    if table_name in {"immunizations", "medications", "procedures"}:
        for column in ("BASE_COST", "PAYER_COVERAGE", "TOTALCOST"):
            if column in frame.columns:
                frame = frame.withColumn(column, F.col(column).cast("decimal(18,2)"))
    if table_name == "medications" and "DISPENSES" in frame.columns:
        frame = frame.withColumn("DISPENSES", F.col("DISPENSES").cast("int"))
    if table_name == "supplies" and "QUANTITY" in frame.columns:
        frame = frame.withColumn("QUANTITY", F.col("QUANTITY").cast("int"))

    date_column = "START" if "START" in frame.columns else "DATE"
    if date_column in frame.columns:
        frame = frame.withColumn(
            "event_month",
            F.date_format(F.to_timestamp(F.col(date_column)), "yyyy-MM"),
        )
    for column in frame.columns:
        frame = frame.withColumnRenamed(column, column.lower())
    return frame.dropDuplicates()
