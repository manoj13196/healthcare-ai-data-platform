"""Check that seeded faults are visible, repeatable, and isolated from clean input."""

import csv
import json
from pathlib import Path

import pytest

from data_gen.fault_injector import inject_faults


def _write_csv(path: Path, columns: list[str], rows: list[list[str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(columns)
        writer.writerows(rows)


def _make_clean_drops(root: Path) -> None:
    # Two months let the seeded selector choose among separate source drops.
    for month in ("2024-01", "2024-02"):
        month_dir = root / f"month={month}"
        _write_csv(
            month_dir / "encounters.csv",
            ["Id", "PATIENT", "PAYER", "PROVIDER"],
            [[f"E-{month}-1", "P1", "PAY1", "PROV1"], [f"E-{month}-2", "P2", "PAY2", "PROV2"]],
        )
        _write_csv(
            month_dir / "claims_transactions.csv",
            ["ID", "TYPE", "AMOUNT"],
            [[f"T-{month}", "CHARGE", "100.00"]],
        )


def _csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def test_injects_four_manifested_faults_without_changing_clean_input(tmp_path: Path) -> None:
    clean_dir = tmp_path / "clean"
    output_dir = tmp_path / "faulted"
    _make_clean_drops(clean_dir)
    original_files = {
        path.relative_to(clean_dir): path.read_bytes() for path in clean_dir.rglob("*.csv")
    }

    manifest = inject_faults(clean_dir, output_dir, seed=2718)

    assert manifest["seed"] == 2718
    assert {fault["type"] for fault in manifest["faults"]} == {
        "duplicate_encounter",
        "missing_payer_reference",
        "orphan_provider_reference",
        "negative_charge_amount",
    }
    assert json.loads((output_dir / "fault_manifest.json").read_text()) == manifest
    assert {
        path.relative_to(clean_dir): path.read_bytes() for path in clean_dir.rglob("*.csv")
    } == original_files

    encounters = [
        row
        for path in output_dir.glob("month=*/encounters.csv")
        for row in _csv_rows(path)
    ]
    transactions = [
        row
        for path in output_dir.glob("month=*/claims_transactions.csv")
        for row in _csv_rows(path)
    ]
    assert len(encounters) == 5
    assert sum(not row["PAYER"] for row in encounters) == 1
    assert sum(row["PROVIDER"] == "UNKNOWN_PROVIDER" for row in encounters) == 1
    assert sum(float(row["AMOUNT"]) < 0 for row in transactions) == 1


def test_same_seed_produces_identical_faulted_files_and_manifest(tmp_path: Path) -> None:
    clean_dir = tmp_path / "clean"
    _make_clean_drops(clean_dir)

    first_manifest = inject_faults(clean_dir, tmp_path / "first", seed=7)
    second_manifest = inject_faults(clean_dir, tmp_path / "second", seed=7)

    assert first_manifest == second_manifest
    first_files = {
        path.relative_to(tmp_path / "first"): path.read_bytes()
        for path in (tmp_path / "first").rglob("*")
        if path.is_file()
    }
    second_files = {
        path.relative_to(tmp_path / "second"): path.read_bytes()
        for path in (tmp_path / "second").rglob("*")
        if path.is_file()
    }
    assert first_files == second_files


def test_refuses_to_overwrite_existing_faulted_output(tmp_path: Path) -> None:
    clean_dir = tmp_path / "clean"
    output_dir = tmp_path / "faulted"
    _make_clean_drops(clean_dir)
    output_dir.mkdir()
    marker = output_dir / "keep.txt"
    marker.write_text("existing", encoding="utf-8")

    with pytest.raises(FileExistsError, match="choose a fresh path"):
        inject_faults(clean_dir, output_dir, seed=1)

    assert marker.read_text(encoding="utf-8") == "existing"
