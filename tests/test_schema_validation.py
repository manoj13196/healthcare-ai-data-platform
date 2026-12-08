"""Exercise Bronze file and header contract checks with tiny synthetic drops."""

from pathlib import Path

from data_gen.schema_validation import validate_bronze_headers


def _make_bronze(root: Path, patient_header: str = "Id,BIRTHDATE\n") -> None:
    """Create the minimum folder layout and files used by header validation."""
    reference = root / "reference"
    month = root / "month=2024-01"
    reference.mkdir(parents=True)
    month.mkdir()
    for name in ("organizations.csv", "providers.csv", "payers.csv", "payer_transitions.csv"):
        (reference / name).write_text("header\n", encoding="utf-8")
    (month / "patients.csv").write_text(patient_header, encoding="utf-8")


def test_reports_missing_and_unexpected_columns(tmp_path: Path) -> None:
    _make_bronze(tmp_path, "Id,WRONG\n")

    report = validate_bronze_headers(tmp_path)

    assert not report.valid
    assert report.checked_files == 5
    issue = next(issue for issue in report.issues if issue.code == "header_mismatch")
    assert issue.path == "month=2024-01/patients.csv"
    assert "BIRTHDATE" in issue.detail
    assert "WRONG" in issue.detail


def test_passes_when_required_files_and_headers_exist(tmp_path: Path) -> None:
    _make_bronze(tmp_path)
    # The other four files need their real contract headers for a passing result.
    from data_gen.schema_validation import EXPECTED_HEADERS

    for name in ("organizations.csv", "providers.csv", "payers.csv", "payer_transitions.csv"):
        (tmp_path / "reference" / name).write_text(
            ",".join(EXPECTED_HEADERS[name]) + "\n", encoding="utf-8"
        )
    (tmp_path / "month=2024-01" / "patients.csv").write_text(
        ",".join(EXPECTED_HEADERS["patients.csv"]) + "\n", encoding="utf-8"
    )

    report = validate_bronze_headers(tmp_path)

    assert report.valid
    assert report.checked_files == 5


def test_detects_duplicate_header_columns(tmp_path: Path) -> None:
    _make_bronze(tmp_path, "Id,Id\n")

    report = validate_bronze_headers(tmp_path)

    assert any(issue.code == "duplicate_columns" for issue in report.issues)
