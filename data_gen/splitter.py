"""Split the local Synthea export into reference files and monthly event drops."""

from __future__ import annotations

import argparse
import csv
import shutil
import tempfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import TextIO

REFERENCE_FILES = (
    "organizations.csv",
    "providers.csv",
    "payers.csv",
    "payer_transitions.csv",
)
MONTHLY_SNAPSHOT_FILES = ("patients.csv",)

EVENT_DATE_COLUMNS = {
    "allergies.csv": "START",
    "careplans.csv": "START",
    "claims.csv": "SERVICEDATE",
    "claims_transactions.csv": "FROMDATE",
    "conditions.csv": "START",
    "devices.csv": "START",
    "encounters.csv": "START",
    "imaging_studies.csv": "DATE",
    "immunizations.csv": "DATE",
    "medications.csv": "START",
    "observations.csv": "DATE",
    "procedures.csv": "START",
    "supplies.csv": "DATE",
}


@dataclass(frozen=True)
class SplitSummary:
    """Counts written to each month and to the undated holding area."""

    rows_by_month: dict[str, int]
    undated_rows_by_file: dict[str, int]
    skipped_rows: int


def _month_partition(value: str | None) -> str | None:
    """Return YYYY-MM, or None so a missing/bad date can be retained for review."""
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10]).strftime("%Y-%m")
    except ValueError:
        return None


def _validate_month_window(start_month: str | None, end_month: str | None) -> None:
    """Require a valid, inclusive YYYY-MM range when either bound is provided."""
    if (start_month is None) != (end_month is None):
        raise ValueError("provide both --start-month and --end-month, or neither")
    if start_month is None or end_month is None:
        return

    try:
        date.fromisoformat(f"{start_month}-01")
        date.fromisoformat(f"{end_month}-01")
    except ValueError as error:
        raise ValueError("month bounds must use YYYY-MM format") from error
    if start_month > end_month:
        raise ValueError("start month must be before or equal to end month")


def _open_partition(
    root: Path,
    file_name: str,
    fieldnames: list[str],
    month: str | None,
    writers: dict[str | None, tuple[TextIO, csv.DictWriter[str]]],
) -> csv.DictWriter[str]:
    """Open a monthly CSV only when its first row arrives, then reuse its writer."""
    if month not in writers:
        folder = root / (f"month={month}" if month else "undated")
        folder.mkdir(parents=True, exist_ok=True)
        handle = (folder / file_name).open("w", newline="", encoding="utf-8")
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writers[month] = (handle, writer)
    return writers[month][1]


def _split_event_file(
    source_file: Path,
    output_root: Path,
    date_column: str,
    start_month: str | None,
    end_month: str | None,
) -> tuple[dict[str, int], int, int]:
    """Stream one source CSV into month partitions without loading it all in RAM."""
    rows_by_month: dict[str, int] = {}
    undated_rows = 0
    skipped_rows = 0
    writers: dict[str | None, tuple[TextIO, csv.DictWriter[str]]] = {}

    try:
        with source_file.open("r", newline="", encoding="utf-8-sig") as source:
            reader = csv.DictReader(source)
            if reader.fieldnames is None or date_column not in reader.fieldnames:
                raise ValueError(f"{source_file.name} must contain {date_column!r}")

            for row in reader:
                month = _month_partition(row.get(date_column))
                if (
                    month
                    and start_month
                    and end_month
                    and not (start_month <= month <= end_month)
                ):
                    skipped_rows += 1
                    continue
                _open_partition(
                    output_root, source_file.name, reader.fieldnames, month, writers
                ).writerow(row)
                if month is None:
                    undated_rows += 1
                else:
                    rows_by_month[month] = rows_by_month.get(month, 0) + 1
    finally:
        for handle, _ in writers.values():
            handle.close()
    return rows_by_month, undated_rows, skipped_rows


def split_synthea_csvs(
    source_dir: Path,
    output_dir: Path,
    *,
    start_month: str | None = None,
    end_month: str | None = None,
) -> SplitSummary:
    """Create reference files and monthly event CSVs, optionally within a date window."""
    _validate_month_window(start_month, end_month)
    # Resolve relative destinations before publishing the temporary folder on Windows.
    output_dir = output_dir.resolve()
    expected_files = set(REFERENCE_FILES) | set(MONTHLY_SNAPSHOT_FILES) | set(EVENT_DATE_COLUMNS)
    missing = sorted(name for name in expected_files if not (source_dir / name).is_file())
    if missing:
        raise FileNotFoundError(f"Synthea export is missing expected CSVs: {', '.join(missing)}")
    if output_dir.exists():
        raise FileExistsError(f"Output already exists; choose a fresh path: {output_dir}")

    output_dir.parent.mkdir(parents=True, exist_ok=True)
    total_rows_by_month: dict[str, int] = {}
    undated_rows_by_file: dict[str, int] = {}
    total_skipped_rows = 0
    # Build in a temporary sibling so a failed split never looks like a complete drop.
    with tempfile.TemporaryDirectory(prefix=".landing-", dir=output_dir.parent) as temp_dir:
        staging_dir = Path(temp_dir)
        reference_dir = staging_dir / "reference"
        reference_dir.mkdir()
        for file_name in REFERENCE_FILES:
            shutil.copy2(source_dir / file_name, reference_dir / file_name)

        for file_name, date_column in EVENT_DATE_COLUMNS.items():
            rows_by_month, undated_rows, skipped_rows = _split_event_file(
                source_dir / file_name,
                staging_dir,
                date_column,
                start_month,
                end_month,
            )
            total_skipped_rows += skipped_rows
            for month, row_count in rows_by_month.items():
                total_rows_by_month[month] = total_rows_by_month.get(month, 0) + row_count
            if undated_rows:
                undated_rows_by_file[file_name] = undated_rows

        # A monthly patient snapshot lets later runs represent demographic changes over time.
        for month in total_rows_by_month:
            month_dir = staging_dir / f"month={month}"
            month_dir.mkdir(exist_ok=True)
            for file_name in MONTHLY_SNAPSHOT_FILES:
                shutil.copy2(source_dir / file_name, month_dir / file_name)

        staging_dir.rename(output_dir)

    return SplitSummary(total_rows_by_month, undated_rows_by_file, total_skipped_rows)


def main() -> None:
    """Expose the splitter as a simple command users can run locally."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_dir", type=Path, help="Path to Synthea's csv directory")
    parser.add_argument("output_dir", type=Path, help="New landing directory to create")
    parser.add_argument("--start-month", help="Inclusive first month, YYYY-MM")
    parser.add_argument("--end-month", help="Inclusive last month, YYYY-MM")
    args = parser.parse_args()

    summary = split_synthea_csvs(
        args.source_dir,
        args.output_dir,
        start_month=args.start_month,
        end_month=args.end_month,
    )
    months = sorted(summary.rows_by_month)
    if months:
        total_rows = sum(summary.rows_by_month.values())
        print(
            f"Created {len(months)} event months "
            f"({months[0]} to {months[-1]}): {total_rows:,} rows"
        )
    else:
        print("Created no dated event months in the selected range")
    if summary.skipped_rows:
        print(f"Skipped dated event rows outside range: {summary.skipped_rows:,}")
    if summary.undated_rows_by_file:
        print(f"Undated rows kept for validation: {summary.undated_rows_by_file}")


if __name__ == "__main__":
    main()
