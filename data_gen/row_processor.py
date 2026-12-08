"""Stream a Bronze drop into accepted CSVs and a reason-coded quarantine."""

from __future__ import annotations

import argparse
import csv
import json
import tempfile
from collections import Counter
from pathlib import Path

from data_gen.row_validation import Row, validate_claim_transaction, validate_encounter
from data_gen.schema_validation import validate_bronze_headers

QUARANTINE_COLUMNS = ("source_file", "row_number", "reason_codes", "original_row")


def _reference_ids(bronze_dir: Path, file_name: str, column: str) -> set[str]:
    """Load only reference keys needed for in-memory foreign-key checks."""
    path = bronze_dir / "reference" / file_name
    with path.open("r", newline="", encoding="utf-8-sig") as file:
        return {row[column] for row in csv.DictReader(file) if row.get(column)}


def _check_row(
    relative_path: str,
    row: Row,
    provider_ids: set[str],
    payer_ids: set[str],
    member_ids: set[str],
    seen_encounters: set[str],
) -> list[str]:
    """Apply the relevant pure rules and the stateful encounter de-duplication."""
    reasons: list[str] = []
    if relative_path.endswith("/encounters.csv"):
        encounter_id = row.get("Id") or ""
        if not encounter_id:
            reasons.append("missing_encounter_id")
        elif encounter_id in seen_encounters:
            reasons.append("duplicate_encounter_id")
        if encounter_id:
            seen_encounters.add(encounter_id)
        reasons.extend(validate_encounter(row, provider_ids, payer_ids))
    elif relative_path.endswith("/claims_transactions.csv"):
        reasons.extend(validate_claim_transaction(row, member_ids))
    return reasons


def validate_drop(
    bronze_dir: Path,
    output_dir: Path,
    run_key: str | None = None,
    input_fingerprint: str | None = None,
) -> dict[str, object]:
    """Publish accepted rows, quarantined originals, and a count manifest."""
    bronze_dir = bronze_dir.resolve()
    output_dir = output_dir.resolve()
    if output_dir.exists():
        raise FileExistsError(f"Output already exists; choose a fresh path: {output_dir}")
    if output_dir == bronze_dir or output_dir.is_relative_to(bronze_dir):
        raise ValueError("Validation output must be outside the Bronze directory")

    schema_report = validate_bronze_headers(bronze_dir)
    if not schema_report.valid:
        details = "; ".join(f"{issue.path}: {issue.code}" for issue in schema_report.issues)
        raise ValueError(f"Bronze schema check failed: {details}")

    provider_ids = _reference_ids(bronze_dir, "providers.csv", "Id")
    payer_ids = _reference_ids(bronze_dir, "payers.csv", "Id")
    member_ids = _reference_ids(bronze_dir, "payer_transitions.csv", "MEMBERID")
    csv_files = sorted(bronze_dir.rglob("*.csv"))
    file_counts: dict[str, dict[str, int]] = {}
    reason_counts: Counter[str] = Counter()
    seen_encounters: set[str] = set()
    accepted_rows = 0
    quarantined_rows = 0

    output_dir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".validated-", dir=output_dir.parent) as temp_dir:
        staging_dir = Path(temp_dir) / "result"
        accepted_dir = staging_dir / "accepted"
        accepted_dir.mkdir(parents=True)
        quarantine_path = staging_dir / "quarantine" / "records.csv"
        quarantine_path.parent.mkdir(parents=True)

        with quarantine_path.open("w", newline="", encoding="utf-8") as quarantine_file:
            quarantine_writer = csv.DictWriter(quarantine_file, fieldnames=QUARANTINE_COLUMNS)
            quarantine_writer.writeheader()
            for source_path in csv_files:
                relative_path = source_path.relative_to(bronze_dir).as_posix()
                accepted_path = accepted_dir / relative_path
                accepted_path.parent.mkdir(parents=True, exist_ok=True)
                counts = {"accepted": 0, "quarantined": 0}

                with source_path.open("r", newline="", encoding="utf-8-sig") as source_file:
                    reader = csv.reader(source_file)
                    columns = next(reader)
                    with accepted_path.open("w", newline="", encoding="utf-8") as accepted_file:
                        accepted_writer = csv.writer(accepted_file)
                        accepted_writer.writerow(columns)
                        for row_number, values in enumerate(reader, start=2):
                            if len(values) != len(columns):
                                row_reasons = ["malformed_row_width"]
                                original_row: object = {"columns": columns, "values": values}
                            else:
                                record = dict(zip(columns, values, strict=True))
                                row_reasons = _check_row(
                                    relative_path,
                                    record,
                                    provider_ids,
                                    payer_ids,
                                    member_ids,
                                    seen_encounters,
                                )
                                original_row = record

                            if row_reasons:
                                quarantine_writer.writerow(
                                    {
                                        "source_file": relative_path,
                                        "row_number": row_number,
                                        "reason_codes": json.dumps(row_reasons),
                                        "original_row": json.dumps(original_row, sort_keys=True),
                                    }
                                )
                                counts["quarantined"] += 1
                                quarantined_rows += 1
                                reason_counts.update(row_reasons)
                            else:
                                accepted_writer.writerow(values)
                                counts["accepted"] += 1
                                accepted_rows += 1

                file_counts[relative_path] = counts

        manifest: dict[str, object] = {
            "source_bronze": bronze_dir.name,
            "checked_csv_files": schema_report.checked_files,
            "row_rules_applied_to": ["encounters.csv", "claims_transactions.csv"],
            "scope_note": "Other CSV tables are copied after row-width checks only.",
            "accepted_rows": accepted_rows,
            "quarantined_rows": quarantined_rows,
            "reason_counts": dict(sorted(reason_counts.items())),
            "files": file_counts,
        }
        if run_key is not None:
            manifest["run_key"] = run_key
        if input_fingerprint is not None:
            manifest["input_fingerprint"] = input_fingerprint
        with (staging_dir / "validation_manifest.json").open("w", encoding="utf-8") as file:
            json.dump(manifest, file, indent=2, sort_keys=True)
            file.write("\n")
        staging_dir.rename(output_dir)

    return manifest


def main() -> None:
    """Run row validation from Bronze into a new output directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bronze_dir", type=Path, help="Bronze directory to validate")
    parser.add_argument("output_dir", type=Path, help="New accepted/quarantine output directory")
    args = parser.parse_args()

    from data_gen.run_log import run_logged_validation

    manifest = run_logged_validation(
        args.bronze_dir,
        args.output_dir,
        Path("data/ops/run_log.sqlite"),
    )
    if manifest.get("skipped"):
        print(f"Skipped completed identical input; existing output: {manifest['output_dir']}")
        return
    print(
        f"Processed {manifest['checked_csv_files']} CSV files: "
        f"{manifest['accepted_rows']} accepted rows, "
        f"{manifest['quarantined_rows']} quarantined rows"
    )
    print(f"Output: {args.output_dir}")


if __name__ == "__main__":
    main()
