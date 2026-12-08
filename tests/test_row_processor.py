"""Check streamed accepted and quarantined outputs using a small fake Bronze drop."""

import csv
import json
from pathlib import Path

import pytest

from data_gen.row_processor import validate_drop
from data_gen.schema_validation import EXPECTED_HEADERS


def _write_table(
    root: Path,
    relative_path: str,
    file_name: str,
    rows: list[dict[str, str]],
) -> None:
    path = root / relative_path / file_name
    path.parent.mkdir(parents=True, exist_ok=True)
    columns = EXPECTED_HEADERS[file_name]
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def _make_bronze(root: Path) -> None:
    for name in ("organizations.csv", "providers.csv", "payers.csv", "payer_transitions.csv"):
        rows: list[dict[str, str]] = []
        if name == "providers.csv":
            rows = [{"Id": "PROV-1"}]
        elif name == "payers.csv":
            rows = [{"Id": "PAY-1"}]
        elif name == "payer_transitions.csv":
            rows = [{"MEMBERID": "MEM-1"}]
        _write_table(root, "reference", name, rows)

    _write_table(root, "month=2024-01", "patients.csv", [])
    encounters = [
        {"Id": "E-1", "PROVIDER": "PROV-1", "PAYER": "PAY-1"},
        {"Id": "E-2", "PROVIDER": "PROV-1", "PAYER": ""},
        {"Id": "E-3", "PROVIDER": "UNKNOWN_PROVIDER", "PAYER": "PAY-1"},
        {"Id": "E-1", "PROVIDER": "PROV-1", "PAYER": "PAY-1"},
    ]
    _write_table(root, "month=2024-01", "encounters.csv", encounters)
    transactions = [
        {"ID": "T-1", "TYPE": "CHARGE", "AMOUNT": "10.00", "PATIENTINSURANCEID": "MEM-1"},
        {"ID": "T-2", "TYPE": "CHARGE", "AMOUNT": "-5.00", "PATIENTINSURANCEID": ""},
        {"ID": "T-3", "TYPE": "PAYMENT", "AMOUNT": "", "PATIENTINSURANCEID": "UNKNOWN"},
    ]
    _write_table(root, "month=2024-01", "claims_transactions.csv", transactions)


def test_streams_good_rows_and_quarantines_original_rows_with_reasons(tmp_path: Path) -> None:
    bronze_dir = tmp_path / "bronze"
    output_dir = tmp_path / "validated"
    _make_bronze(bronze_dir)

    manifest = validate_drop(bronze_dir, output_dir)

    assert manifest["accepted_rows"] == 5
    assert manifest["quarantined_rows"] == 5
    reasons = manifest["reason_counts"]
    assert reasons == {
        "duplicate_encounter_id": 1,
        "invalid_charge_amount": 1,
        "missing_payer_reference": 1,
        "unresolved_patient_insurance_reference": 1,
        "unresolved_provider_reference": 1,
    }
    accepted_path = output_dir / "accepted/month=2024-01/encounters.csv"
    with accepted_path.open(newline="", encoding="utf-8") as accepted_file:
        accepted_encounters = list(csv.DictReader(accepted_file))
    assert [row["Id"] for row in accepted_encounters] == ["E-1"]

    with (output_dir / "quarantine/records.csv").open(newline="", encoding="utf-8") as file:
        quarantined = list(csv.DictReader(file))
    negative_charge = next(
        row for row in quarantined if "invalid_charge_amount" in row["reason_codes"]
    )
    assert json.loads(negative_charge["original_row"])["AMOUNT"] == "-5.00"
    assert negative_charge["source_file"] == "month=2024-01/claims_transactions.csv"


def test_refuses_to_overwrite_a_prior_validation_output(tmp_path: Path) -> None:
    bronze_dir = tmp_path / "bronze"
    output_dir = tmp_path / "validated"
    _make_bronze(bronze_dir)
    output_dir.mkdir()
    marker = output_dir / "keep.txt"
    marker.write_text("existing", encoding="utf-8")

    with pytest.raises(FileExistsError, match="choose a fresh path"):
        validate_drop(bronze_dir, output_dir)

    assert marker.read_text(encoding="utf-8") == "existing"
