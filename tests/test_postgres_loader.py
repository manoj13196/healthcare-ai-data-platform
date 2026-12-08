"""Small pure-function tests for PostgreSQL load-script safety."""

from pathlib import Path

import pytest

from data_gen.postgres_loader import _csv_header, _db_settings, _sql_literal


def test_sql_literal_escapes_quotes_without_changing_value() -> None:
    assert _sql_literal("synthetic patient's record") == "'synthetic patient''s record'"


def test_db_settings_reads_environment_file_without_printing_secrets(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text(
        "DATABASE_HOST=127.0.0.1\nDATABASE_PORT=5432\nDATABASE_USER=postgres\n"
        "DATABASE_PASSWORD=private-value\nDATABASE_NAME=healthcare-ai-data-platform\n",
        encoding="utf-8",
    )

    assert _db_settings(tmp_path) == {
        "host": "127.0.0.1",
        "port": "5432",
        "user": "postgres",
        "password": "private-value",
        "database": "healthcare-ai-data-platform",
    }


def test_db_settings_rejects_incomplete_environment(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("DATABASE_HOST=127.0.0.1\n", encoding="utf-8")

    with pytest.raises(ValueError, match="settings are incomplete"):
        _db_settings(tmp_path)


def test_csv_header_preserves_partition_column_order(tmp_path: Path) -> None:
    csv_path = tmp_path / "patients.csv"
    csv_path.write_text(
        "patient_key,age_at_snapshot,snapshot_month\n", encoding="utf-8"
    )

    assert _csv_header(csv_path, {"patient_key", "age_at_snapshot", "snapshot_month"}) == [
        "patient_key", "age_at_snapshot", "snapshot_month"
    ]


def test_csv_header_rejects_schema_drift(tmp_path: Path) -> None:
    csv_path = tmp_path / "patients.csv"
    csv_path.write_text("patient_key,age_at_snapshot\n", encoding="utf-8")

    with pytest.raises(ValueError, match="does not match"):
        _csv_header(csv_path, {"patient_key", "age_at_snapshot", "snapshot_month"})
