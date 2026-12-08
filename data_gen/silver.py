"""Build source-shaped, privacy-aware Silver Parquet datasets with local Spark."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from data_gen.silver_transforms import (
    transform_claim_transactions,
    transform_claims,
    transform_clinical_events,
    transform_encounters,
    transform_patients,
    transform_reference,
)

TRANSFORM_VERSION = "silver-v2"
CLINICAL_TABLES = (
    "allergies", "careplans", "conditions", "devices", "imaging_studies",
    "immunizations", "medications", "observations", "procedures", "supplies",
)


def _env_value(name: str, repo_root: Path) -> str | None:
    """Read one local setting without printing other private environment values."""
    current = os.environ.get(name)
    if current:
        return current
    env_path = repo_root / ".env"
    if not env_path.is_file():
        return None
    prefix = f"{name}="
    for line in env_path.read_text(encoding="utf-8-sig").splitlines():
        if line.startswith(prefix):
            return line[len(prefix):]
    return None


def _read_csv(spark: SparkSession, paths: list[Path]) -> DataFrame:
    """Read multiple accepted CSV files as strings; transformations cast fields explicitly."""
    if not paths:
        raise FileNotFoundError("No accepted CSV files were found for a required table")
    return (
        spark.read.option("header", "true")
        .option("encoding", "UTF-8")
        .option("mode", "FAILFAST")
        .csv([str(path) for path in paths])
    )


def _monthly_paths(accepted_dir: Path, file_name: str) -> list[Path]:
    """Collect the month-partitioned inputs for one Synthea event table."""
    return sorted(accepted_dir.glob(f"month=*/{file_name}"))


def _table_paths(accepted_dir: Path, file_name: str) -> list[Path]:
    """Collect the single reference-file input."""
    path = accepted_dir / "reference" / file_name
    return [path] if path.is_file() else []


def _read_patients(spark: SparkSession, accepted_dir: Path) -> DataFrame:
    """Read every monthly patient snapshot and attach the snapshot month from its path."""
    snapshots = _read_csv(spark, _monthly_paths(accepted_dir, "patients.csv"))
    return snapshots.withColumn(
        "snapshot_month",
        F.regexp_extract(F.input_file_name(), r"month=(\d{4}-\d{2})", 1),
    )


def _assert_required_values(frame: DataFrame, table: str, column: str) -> int:
    """Fail the Silver write instead of silently persisting null business keys."""
    bad_rows = frame.filter(F.col(column).isNull() | (F.trim(F.col(column).cast("string")) == ""))
    if bad_rows.limit(1).count():
        raise ValueError(f"{table} contains a blank required value in {column}")
    return frame.count()


def _accepted_count(validation_manifest: dict[str, object], file_name: str) -> int:
    """Read the accepted row count for an event table from Phase 2 evidence."""
    files = validation_manifest.get("files", {})
    if not isinstance(files, dict):
        raise ValueError("Validation manifest has no per-file counts")
    return sum(
        int(counts["accepted"])
        for path, counts in files.items()
        if path.endswith(f"/{file_name}") and isinstance(counts, dict)
    )


def _write_table(
    frame: DataFrame, table_path: Path
) -> tuple[int, list[dict[str, str]], int | None]:
    """Write one compact Parquet set and return its schema and partition metadata."""
    columns = frame.columns
    partition_column = next(
        (name for name in ("event_month", "snapshot_month") if name in columns),
        None,
    )
    count = frame.count()
    writer = frame.coalesce(1).write.mode("errorifexists")
    if partition_column:
        writer.partitionBy(partition_column).parquet(str(table_path))
    else:
        writer.parquet(str(table_path))
    schema = [{"name": field.name, "type": field.dataType.simpleString()} for field in frame.schema]
    size_bytes = sum(path.stat().st_size for path in table_path.rglob("*.parquet"))
    return count, schema, size_bytes


def build_silver(accepted_dir: Path, output_dir: Path, repo_root: Path) -> dict[str, object]:
    """Create Silver tables with direct identifiers split or pseudonymized."""
    accepted_dir = accepted_dir.resolve()
    output_dir = output_dir.resolve()
    validation_manifest_path = accepted_dir.parent / "validation_manifest.json"
    if not validation_manifest_path.is_file():
        raise FileNotFoundError(f"Validation manifest not found: {validation_manifest_path}")
    validation_manifest = json.loads(validation_manifest_path.read_text(encoding="utf-8"))
    validation_run_key = validation_manifest.get("run_key")
    if not validation_run_key:
        raise ValueError("Accepted input is missing its completed validation run key")

    salt = _env_value("PATIENT_ID_SALT", repo_root)
    if not salt:
        raise ValueError("PATIENT_ID_SALT is missing from the local environment")
    salt_fingerprint = hashlib.sha256(salt.encode()).hexdigest()
    if output_dir.exists():
        previous_path = output_dir / "silver_manifest.json"
        if not previous_path.is_file():
            raise FileExistsError(f"Silver output exists without a manifest: {output_dir}")
        previous = json.loads(previous_path.read_text(encoding="utf-8"))
        if (
            previous.get("validation_run_key") == validation_run_key
            and previous.get("transform_version") == TRANSFORM_VERSION
            and previous.get("patient_salt_fingerprint") == salt_fingerprint
        ):
            previous["skipped"] = True
            return previous
        raise FileExistsError(
            f"Silver output belongs to a different input or transform: {output_dir}"
        )

    spark = (
        SparkSession.builder.master("local[2]")
        .appName("healthcare-silver")
        .config("spark.driver.host", "127.0.0.1")
        .config("spark.driver.bindAddress", "127.0.0.1")
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.shuffle.partitions", "4")
        .config("spark.sql.adaptive.enabled", "true")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("ERROR")

    output_dir.parent.mkdir(parents=True, exist_ok=True)
    try:
        patient_raw = _read_patients(spark, accepted_dir)
        patient_birthdates = patient_raw.select("Id", "BIRTHDATE").dropDuplicates(["Id"])
        patient_core, patient_private = transform_patients(patient_raw, salt)

        encounter_raw = _read_csv(spark, _monthly_paths(accepted_dir, "encounters.csv"))
        encounters = transform_encounters(encounter_raw, patient_birthdates, salt)
        claims = transform_claims(
            _read_csv(spark, _monthly_paths(accepted_dir, "claims.csv")), salt
        )
        transactions = transform_claim_transactions(
            _read_csv(spark, _monthly_paths(accepted_dir, "claims_transactions.csv")), salt
        )

        tables: dict[str, DataFrame] = {
            "patients": patient_core,
            "restricted_patients": patient_private,
            "encounters": encounters,
            "claims": claims,
            "claims_transactions": transactions,
        }
        for name in ("organizations", "providers", "payers", "payer_transitions"):
            tables[name] = transform_reference(
                _read_csv(spark, _table_paths(accepted_dir, f"{name}.csv")), name, salt
            )

        for name in CLINICAL_TABLES:
            raw = _read_csv(spark, _monthly_paths(accepted_dir, f"{name}.csv"))
            tables[name] = transform_clinical_events(raw, name, salt)

        for table_name, key_column in (
            ("patients", "patient_key"),
            ("restricted_patients", "patient_key"),
            ("encounters", "encounter_id"),
            ("claims", "claim_id"),
            ("claims_transactions", "transaction_id"),
            ("providers", "provider_id"),
            ("payers", "payer_id"),
            ("organizations", "organization_id"),
        ):
            _assert_required_values(tables[table_name], table_name, key_column)

        for name, source_file in (
            ("encounters", "encounters.csv"),
            ("claims_transactions", "claims_transactions.csv"),
        ):
            actual = tables[name].count()
            expected = _accepted_count(validation_manifest, source_file)
            if actual != expected:
                raise ValueError(
                    f"Reconciliation failed for {name}: accepted={expected}, silver={actual}"
                )

        with tempfile.TemporaryDirectory(prefix=".silver-", dir=output_dir.parent) as temp_dir:
            staging_dir = Path(temp_dir) / "result"
            staging_dir.mkdir()
            table_metadata: dict[str, dict[str, object]] = {}
            for name, frame in tables.items():
                count, schema, size_bytes = _write_table(frame, staging_dir / name)
                table_metadata[name] = {
                    "rows": count,
                    "size_bytes": size_bytes,
                    "schema": schema,
                }

            manifest: dict[str, object] = {
                "transform_version": TRANSFORM_VERSION,
                "spark_version": spark.version,
                "validation_run_key": validation_run_key,
                "patient_salt_fingerprint": salt_fingerprint,
                "patient_key_algorithm": "SHA-256(salt || source_patient_id)",
                "restricted_table": "restricted_patients",
                "tables": table_metadata,
            }
            with (staging_dir / "silver_manifest.json").open("w", encoding="utf-8") as file:
                json.dump(manifest, file, indent=2, sort_keys=True)
                file.write("\n")
            staging_dir.rename(output_dir)
        manifest["skipped"] = False
        return manifest
    finally:
        spark.stop()


def main() -> None:
    """Run Spark transformations from the validated accepted folder to Silver Parquet."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("validated_dir", type=Path, help="Validated output folder with accepted/")
    parser.add_argument("output_dir", type=Path, help="New Silver output folder")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parents[1]
    manifest = build_silver(args.validated_dir / "accepted", args.output_dir, repo_root)
    if manifest.get("skipped"):
        print("Skipped: this validation run, transform version, and salt already exist in Silver")
        return
    table_rows = {
        name: detail["rows"] for name, detail in manifest["tables"].items()
    }
    print(f"Wrote {len(table_rows)} Silver Parquet tables to {args.output_dir}")
    for name, count in sorted(table_rows.items()):
        print(f"{name}: {count:,} rows")


if __name__ == "__main__":
    main()
