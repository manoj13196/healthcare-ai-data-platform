"""Test input fingerprints, completed-run skips, and retry after failure."""

import csv
import hashlib
import json
import sqlite3
from pathlib import Path

import pytest

from data_gen import run_log
from data_gen.schema_validation import EXPECTED_HEADERS


def _write_table(
    root: Path,
    relative_path: str,
    file_name: str,
    rows: list[dict[str, str]],
) -> None:
    path = root / relative_path / file_name
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=EXPECTED_HEADERS[file_name])
        writer.writeheader()
        writer.writerows(rows)


def _make_bronze(root: Path) -> None:
    for file_name, row in (
        ("organizations.csv", {}),
        ("providers.csv", {"Id": "PROV-1"}),
        ("payers.csv", {"Id": "PAY-1"}),
        ("payer_transitions.csv", {"MEMBERID": "MEM-1"}),
    ):
        _write_table(root, "reference", file_name, [row] if row else [])
    _write_table(root, "month=2024-01", "patients.csv", [])
    _write_table(
        root,
        "month=2024-01",
        "encounters.csv",
        [
            {"Id": "E-1", "PROVIDER": "PROV-1", "PAYER": "PAY-1"},
            {"Id": "E-2", "PROVIDER": "PROV-1", "PAYER": ""},
        ],
    )
    _write_table(
        root,
        "month=2024-01",
        "claims_transactions.csv",
        [{"ID": "T-1", "TYPE": "CHARGE", "AMOUNT": "10.00", "PATIENTINSURANCEID": "MEM-1"}],
    )


def _add_bronze_manifest(bronze_dir: Path) -> None:
    files = []
    for path in sorted(item for item in bronze_dir.rglob("*") if item.is_file()):
        content = path.read_bytes()
        files.append(
            {
                "path": path.relative_to(bronze_dir).as_posix(),
                "size_bytes": len(content),
                "sha256": hashlib.sha256(content).hexdigest(),
            }
        )
    (bronze_dir / "bronze_manifest.json").write_text(
        json.dumps(
            {
                "file_count": len(files),
                "total_size_bytes": sum(item["size_bytes"] for item in files),
                "files": files,
            }
        ),
        encoding="utf-8",
    )


def test_skips_completed_identical_input_and_records_counts(tmp_path: Path) -> None:
    bronze_dir = tmp_path / "bronze"
    _make_bronze(bronze_dir)
    _add_bronze_manifest(bronze_dir)
    log_path = tmp_path / "ops" / "run_log.sqlite"

    first = run_log.run_logged_validation(bronze_dir, tmp_path / "validated", log_path)
    second = run_log.run_logged_validation(bronze_dir, tmp_path / "other-output", log_path)

    assert first["skipped"] is False
    assert second["skipped"] is True
    assert second["output_dir"] == str((tmp_path / "validated").resolve())
    with sqlite3.connect(log_path) as connection:
        status, accepted, quarantined = connection.execute(
            "SELECT status, accepted_rows, quarantined_rows FROM run_log"
        ).fetchone()
    assert (status, accepted, quarantined) == ("succeeded", 5, 1)


def test_failed_attempt_can_be_retried_without_partial_output(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bronze_dir = tmp_path / "bronze"
    _make_bronze(bronze_dir)
    _add_bronze_manifest(bronze_dir)
    output_dir = tmp_path / "validated"
    log_path = tmp_path / "ops" / "run_log.sqlite"

    def fail_before_publish(*_args: object, **_kwargs: object) -> dict[str, object]:
        raise RuntimeError("simulated interruption")

    with monkeypatch.context() as patch:
        patch.setattr(run_log, "validate_drop", fail_before_publish)
        with pytest.raises(RuntimeError, match="simulated interruption"):
            run_log.run_logged_validation(bronze_dir, output_dir, log_path)

    assert not output_dir.exists()
    with sqlite3.connect(log_path) as connection:
        status = connection.execute("SELECT status FROM run_log").fetchone()[0]
    assert status == "failed"

    result = run_log.run_logged_validation(bronze_dir, output_dir, log_path)

    assert result["skipped"] is False
    assert result["quarantined_rows"] == 1


def test_rejects_bronze_file_changed_after_capture(tmp_path: Path) -> None:
    bronze_dir = tmp_path / "bronze"
    _make_bronze(bronze_dir)
    _add_bronze_manifest(bronze_dir)
    patient_path = bronze_dir / "month=2024-01" / "patients.csv"
    with patient_path.open("a", newline="", encoding="utf-8") as file:
        csv.writer(file).writerow([])

    with pytest.raises(ValueError, match="Bronze integrity check failed"):
        run_log.bronze_fingerprint(bronze_dir)
