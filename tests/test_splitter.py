"""Check monthly routing, preserved reference files, and safe failure behavior."""

import csv
from pathlib import Path

import pytest

from data_gen.splitter import (
    EVENT_DATE_COLUMNS,
    MONTHLY_SNAPSHOT_FILES,
    REFERENCE_FILES,
    split_synthea_csvs,
)


def _write_csv(path: Path, columns: list[str], rows: list[list[str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(columns)
        writer.writerows(rows)


def _make_source(source_dir: Path, *, bad_observations_header: bool = False) -> None:
    for file_name in (*REFERENCE_FILES, *MONTHLY_SNAPSHOT_FILES):
        _write_csv(source_dir / file_name, ["Id", "NAME"], [["R1", "synthetic"]])

    for file_name, date_column in EVENT_DATE_COLUMNS.items():
        if bad_observations_header and file_name == "observations.csv":
            _write_csv(source_dir / file_name, ["DATE_WRONG", "PATIENT"], [])
            continue

        rows = [["2025-01-15", "P1"]]
        if file_name == "encounters.csv":
            rows.extend([["2025-02-01", "P1"], ["", "P1"]])
        if file_name == "observations.csv":
            rows.append(["", "P1"])
        _write_csv(source_dir / file_name, [date_column, "PATIENT"], rows)


def test_splits_events_by_month_and_copies_reference_files_unchanged(
    tmp_path: Path,
) -> None:
    source_dir = tmp_path / "source"
    output_dir = tmp_path / "landing"
    _make_source(source_dir)
    original_patient_bytes = (source_dir / "patients.csv").read_bytes()
    original_organization_bytes = (source_dir / "organizations.csv").read_bytes()

    summary = split_synthea_csvs(source_dir, output_dir)

    assert summary.rows_by_month == {"2025-01": 13, "2025-02": 1}
    assert summary.undated_rows_by_file == {"encounters.csv": 1, "observations.csv": 1}
    assert (output_dir / "reference" / "organizations.csv").read_bytes() == (
        original_organization_bytes
    )
    for snapshot_file in MONTHLY_SNAPSHOT_FILES:
        assert (output_dir / "month=2025-01" / snapshot_file).read_bytes() == (
            original_patient_bytes
        )
        assert (output_dir / "month=2025-02" / snapshot_file).read_bytes() == (
            original_patient_bytes
        )
    assert (output_dir / "month=2025-01" / "encounters.csv").is_file()
    assert (output_dir / "month=2025-02" / "encounters.csv").is_file()
    assert (output_dir / "undated" / "observations.csv").is_file()


def test_rejects_missing_source_files_without_creating_output(tmp_path: Path) -> None:
    output_dir = tmp_path / "landing"

    with pytest.raises(FileNotFoundError, match="missing expected CSVs"):
        split_synthea_csvs(tmp_path / "missing-source", output_dir)

    assert not output_dir.exists()


def test_failed_split_does_not_publish_a_partial_landing_directory(tmp_path: Path) -> None:
    source_dir = tmp_path / "source"
    output_dir = tmp_path / "landing"
    _make_source(source_dir, bad_observations_header=True)

    with pytest.raises(ValueError, match="must contain 'DATE'"):
        split_synthea_csvs(source_dir, output_dir)

    assert not output_dir.exists()


def test_does_not_overwrite_an_existing_landing_directory(tmp_path: Path) -> None:
    source_dir = tmp_path / "source"
    output_dir = tmp_path / "landing"
    _make_source(source_dir)
    output_dir.mkdir()
    marker = output_dir / "keep.txt"
    marker.write_text("existing output", encoding="utf-8")

    with pytest.raises(FileExistsError, match="choose a fresh path"):
        split_synthea_csvs(source_dir, output_dir)

    assert marker.read_text(encoding="utf-8") == "existing output"


def test_publishes_to_a_relative_output_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source_dir = tmp_path / "source"
    _make_source(source_dir)
    monkeypatch.chdir(tmp_path)

    split_synthea_csvs(source_dir, Path("landing"))

    assert (tmp_path / "landing" / "month=2025-01" / "encounters.csv").is_file()


def test_filters_to_an_inclusive_month_window_and_counts_skipped_rows(
    tmp_path: Path,
) -> None:
    source_dir = tmp_path / "source"
    output_dir = tmp_path / "landing"
    _make_source(source_dir)

    summary = split_synthea_csvs(
        source_dir, output_dir, start_month="2025-01", end_month="2025-01"
    )

    assert summary.rows_by_month == {"2025-01": 13}
    assert summary.skipped_rows == 1
    assert not (output_dir / "month=2025-02").exists()
    assert (output_dir / "undated" / "observations.csv").is_file()


def test_requires_both_month_bounds_together(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="provide both"):
        split_synthea_csvs(
            tmp_path / "source", tmp_path / "landing", start_month="2025-01"
        )
