"""Exercise Silver Spark transformations on tiny synthetic DataFrames."""

from __future__ import annotations

import hashlib
import os

import pytest
from pyspark.sql import SparkSession

from data_gen.silver_transforms import (
    PATIENT_PII_COLUMNS,
    transform_claim_transactions,
    transform_claims,
    transform_clinical_events,
    transform_encounters,
    transform_patients,
)

pytestmark = pytest.mark.skipif(
    os.name == "nt",
    reason="Run PySpark filesystem tests through scripts/spark-module.ps1 on Windows",
)


@pytest.fixture(scope="module")
def spark() -> SparkSession:
    """Share one small local Spark session across transformation fixtures."""
    session = (
        SparkSession.builder.master("local[2]")
        .appName("silver-transform-tests")
        .config("spark.driver.host", "127.0.0.1")
        .config("spark.driver.bindAddress", "127.0.0.1")
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.shuffle.partitions", "2")
        .getOrCreate()
    )
    session.sparkContext.setLogLevel("ERROR")
    yield session
    session.stop()


def test_patient_transform_hashes_key_and_splits_restricted_fields(spark: SparkSession) -> None:
    record = {column: "" for column in PATIENT_PII_COLUMNS}
    record.update(
        {
            "Id": "P-1",
            "BIRTHDATE": "2000-01-15",
            "SSN": "synthetic-ssn",
            "FIRST": "Synthetic",
            "GENDER": "F",
            "RACE": "race-a",
            "ETHNICITY": "ethnicity-a",
            "MARITAL": "S",
            "snapshot_month": "2024-01",
        }
    )
    raw = spark.createDataFrame([record])

    core, restricted = transform_patients(raw, "test-salt")

    patient = core.first()
    assert patient.patient_key == hashlib.sha256(b"test-saltP-1").hexdigest()
    assert patient.age_at_snapshot == 24
    assert "source_patient_id" not in core.columns
    assert "ssn" not in core.columns
    assert restricted.first().source_patient_id == "P-1"
    assert restricted.first().ssn == "synthetic-ssn"


def test_encounter_transform_derives_age_and_typed_cost_without_raw_patient_id(
    spark: SparkSession,
) -> None:
    encounters = spark.createDataFrame(
        [
            {
                "Id": "E-1",
                "PATIENT": "P-1",
                "ORGANIZATION": "ORG-1",
                "PROVIDER": "PROV-1",
                "PAYER": "PAY-1",
                "ENCOUNTERCLASS": "ambulatory",
                "CODE": "C-1",
                "DESCRIPTION": "synthetic visit",
                "START": "2024-01-10T08:00:00Z",
                "STOP": "2024-01-10T08:30:00Z",
                "BASE_ENCOUNTER_COST": "12.30",
                "TOTAL_CLAIM_COST": "25.50",
                "PAYER_COVERAGE": "10.00",
            }
        ]
    )
    birthdates = spark.createDataFrame([{"Id": "P-1", "BIRTHDATE": "2000-06-15"}])

    result = transform_encounters(encounters, birthdates, "test-salt").first()

    assert result.encounter_id == "E-1"
    assert result.patient_key == hashlib.sha256(b"test-saltP-1").hexdigest()
    assert result.age_at_encounter == 23
    assert str(result.base_cost) == "12.30"
    assert result.event_month == "2024-01"
    assert "PATIENT" not in transform_encounters(encounters, birthdates, "test-salt").columns


def test_clinical_event_transform_pseudonymizes_patient_and_types_date(spark: SparkSession) -> None:
    raw = spark.createDataFrame(
        [{"PATIENT": "P-1", "DATE": "2024-03-05", "CODE": "C-1", "VALUE": "text"}]
    )

    result = transform_clinical_events(raw, "observations", "test-salt")

    row = result.first()
    assert row.patient_key == hashlib.sha256(b"test-saltP-1").hexdigest()
    assert row.event_month == "2024-03"
    assert row.date.isoformat() == "2024-03-05"
    assert "patient" not in result.columns


def test_claim_membership_identifiers_are_hashed(spark: SparkSession) -> None:
    claims = spark.createDataFrame(
        [{
            "Id": "C-1", "PATIENTID": "P-1", "PROVIDERID": "PROV-1",
            "PRIMARYPATIENTINSURANCEID": "MEM-1", "SECONDARYPATIENTINSURANCEID": "MEM-2",
            "SERVICEDATE": "2024-01-02", "DIAGNOSIS1": "D-1", "STATUS1": "closed",
        }]
    )
    transactions = spark.createDataFrame(
        [{
            "ID": "T-1", "CLAIMID": "C-1", "PATIENTID": "P-1",
            "PATIENTINSURANCEID": "MEM-1", "TYPE": "CHARGE", "AMOUNT": "1.00",
            "PAYMENTS": "0.00", "ADJUSTMENTS": "0.00", "TRANSFERS": "0.00",
            "UNITS": "1", "UNITAMOUNT": "1.00", "FROMDATE": "2024-01-02",
            "TODATE": "2024-01-02", "PROCEDURECODE": "P-1",
        }]
    )

    claim = transform_claims(claims, "test-salt").first()
    transaction = transform_claim_transactions(transactions, "test-salt").first()

    expected_key = hashlib.sha256(b"test-saltMEM-1").hexdigest()
    assert claim.primary_member_key == expected_key
    assert transaction.member_key == expected_key
    assert "primary_member_id" not in claim.asDict()
    assert "member_id" not in transaction.asDict()
