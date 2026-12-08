"""Load Silver Parquet tables into local PostgreSQL with bulk COPY."""

from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
from pathlib import Path


def _env_value(name: str, repo_root: Path) -> str | None:
    """Read a project setting without printing credentials."""
    value = os.environ.get(name)
    if value:
        return value
    env_file = repo_root / ".env"
    if not env_file.is_file():
        return None
    prefix = f"{name}="
    for line in env_file.read_text(encoding="utf-8-sig").splitlines():
        if line.startswith(prefix):
            return line[len(prefix):]
    return None


def _psql_path() -> Path:
    """Locate the PostgreSQL client installed with the local server."""
    found = shutil.which("psql")
    if found:
        return Path(found)
    roots = Path("C:/Program Files/PostgreSQL")
    clients = sorted(roots.glob("*/bin/psql.exe"), reverse=True)
    if not clients:
        raise FileNotFoundError("psql.exe not found; install PostgreSQL client tools first")
    return clients[0]


def _db_settings(repo_root: Path) -> dict[str, str]:
    """Build libpq settings from .env without exposing the password in args."""
    names = {
        "host": "DATABASE_HOST",
        "port": "DATABASE_PORT",
        "user": "DATABASE_USER",
        "password": "DATABASE_PASSWORD",
        "database": "DATABASE_NAME",
    }
    settings = {key: _env_value(value, repo_root) or "" for key, value in names.items()}
    if any(not value for value in settings.values()):
        raise ValueError("PostgreSQL settings are incomplete; check the local .env file")
    return settings


def _run_psql(
    sql: str,
    repo_root: Path,
    csv_paths: list[tuple[str, Path, list[str]]],
    verification_sql: str,
) -> None:
    """Apply DDL and COPY all tables in a single rollback-safe transaction."""
    settings = _db_settings(repo_root)
    psql = _psql_path()
    env = os.environ.copy()
    env["PGPASSWORD"] = settings.pop("password")
    env.update({f"PG{key.upper()}": value for key, value in settings.items()})
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", suffix=".sql", delete=False
    ) as script:
        script_path = Path(script.name)
        script.write("\\set ON_ERROR_STOP on\nBEGIN;\n")
        script.write(sql)
        for table, path, columns in csv_paths:
            escaped_path = str(path).replace("'", "''")
            schema = "restricted" if table == "restricted_patients" else "staging"
            target = "patient_identifiers" if table == "restricted_patients" else table
            column_list = ", ".join(f'"{column}"' for column in columns)
            script.write(
                f"\\copy {schema}.{target} ({column_list}) FROM '{escaped_path}' "
                "WITH (FORMAT csv, HEADER true)\n"
            )
        script.write(verification_sql)
        script.write("COMMIT;\n")
    try:
        result = subprocess.run(
            [str(psql), "--no-psqlrc", "--quiet", "--file", str(script_path)],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode:
            raise RuntimeError(f"PostgreSQL load failed: {result.stderr.strip()}")
    finally:
        script_path.unlink(missing_ok=True)
        env.pop("PGPASSWORD", None)


def _sql_literal(value: str) -> str:
    """Escape a text value as a PostgreSQL string literal."""
    return "'" + value.replace("'", "''") + "'"


def _csv_header(path: Path, expected_columns: set[str]) -> list[str]:
    """Use the actual CSV header order and reject missing or unexpected columns."""
    with path.open("r", newline="", encoding="utf-8-sig") as source:
        header = next(csv.reader(source), None)
    if header is None or len(header) != len(set(header)) or set(header) != expected_columns:
        raise ValueError(f"CSV header does not match the Silver schema: {path.name}")
    return header


def load_silver(silver_dir: Path, csv_dir: Path, repo_root: Path) -> dict[str, int]:
    """Bulk-load a complete Spark CSV export into PostgreSQL staging schemas."""
    silver_dir = silver_dir.resolve()
    manifest = json.loads((silver_dir / "silver_manifest.json").read_text(encoding="utf-8"))
    tables = manifest.get("tables")
    if not isinstance(tables, dict) or not tables:
        raise ValueError("Silver manifest contains no table schemas")
    csv_dir = csv_dir.resolve()
    export_manifest_path = csv_dir / "export_manifest.json"
    if not export_manifest_path.is_file():
        raise FileNotFoundError(f"Spark CSV export manifest not found: {export_manifest_path}")
    export_manifest = json.loads(export_manifest_path.read_text(encoding="utf-8"))
    if export_manifest.get("tables") != {
        name: int(details["rows"]) for name, details in tables.items()
    }:
        raise ValueError("CSV export manifest does not match the Silver row counts")
    ddl = [
        "CREATE SCHEMA IF NOT EXISTS staging;\n",
        "CREATE SCHEMA IF NOT EXISTS restricted;\n",
        "CREATE SCHEMA IF NOT EXISTS ops;\n",
        "REVOKE ALL ON SCHEMA restricted FROM PUBLIC;\n",
        "REVOKE ALL ON ALL TABLES IN SCHEMA restricted FROM PUBLIC;\n",
        "CREATE TABLE IF NOT EXISTS ops.run_log ("
        "run_key TEXT PRIMARY KEY, source_drop TEXT NOT NULL, input_fingerprint TEXT NOT NULL, "
        "status TEXT NOT NULL CHECK (status IN ('succeeded')), silver_rows BIGINT NOT NULL, "
        "accepted_rows BIGINT NOT NULL, quarantined_rows BIGINT NOT NULL, "
        "finished_at TIMESTAMPTZ NOT NULL DEFAULT now());\n",
    ]
    verification = []
    for table, details in tables.items():
        if not isinstance(details, dict):
            raise ValueError(f"Silver schema missing for {table}")
        schema = "restricted" if table == "restricted_patients" else "staging"
        target = "patient_identifiers" if table == "restricted_patients" else table
        columns = details.get("schema")
        if not isinstance(columns, list) or not columns:
            raise ValueError(f"Silver columns missing for {table}")
        column_defs = []
        for column in columns:
            name = str(column["name"])
            if not name.replace("_", "").isalnum() or not name[0].isalpha():
                raise ValueError(f"Unsafe generated column name: {name}")
            column_defs.append(f'"{name}" TEXT')
        ddl.append(
            f"CREATE TABLE IF NOT EXISTS {schema}.{target} ({', '.join(column_defs)});\n"
        )
        for column in columns:
            ddl.append(
                f'ALTER TABLE {schema}.{target} ADD COLUMN IF NOT EXISTS "{column["name"]}" TEXT;\n'
            )
        for sensitive_column in (
            "member_id", "primary_member_id", "secondary_member_id"
        ):
            ddl.append(
                f"ALTER TABLE {schema}.{target} DROP COLUMN IF EXISTS {sensitive_column};\n"
            )
        ddl.append(f"TRUNCATE TABLE {schema}.{target};\n")
        verification.append(
            f"DO $$ BEGIN IF (SELECT count(*) FROM {schema}.{target}) <> "
            f"{int(details['rows'])} THEN RAISE EXCEPTION 'row count mismatch for {target}'; "
            "END IF; END $$;\n"
        )
    csv_paths = []
    for table, details in tables.items():
        path = csv_dir / f"{table}.csv"
        expected_columns = {str(column["name"]) for column in details["schema"]}
        csv_paths.append((table, path, _csv_header(path, expected_columns)))
    missing = [str(path) for _, path, _ in csv_paths if not path.is_file()]
    if missing:
        raise FileNotFoundError(f"Silver CSV export is incomplete: {', '.join(missing)}")
    run_key = str(manifest["validation_run_key"])
    ledger_path = repo_root / "data" / "ops" / "run_log.sqlite"
    with sqlite3.connect(ledger_path) as ledger:
        run = ledger.execute(
            "SELECT source_drop, input_fingerprint, status, accepted_rows, quarantined_rows "
            "FROM run_log WHERE run_key = ?",
            (run_key,),
        ).fetchone()
    if not run or run[2] != "succeeded":
        raise ValueError("Silver input does not have a successful Phase 2 run-log entry")
    source_drop, fingerprint, status, accepted, quarantined = run
    silver_rows = sum(int(details["rows"]) for details in tables.values())
    ddl.extend(
        [
            "INSERT INTO ops.run_log (run_key, source_drop, input_fingerprint, status, "
            "silver_rows, accepted_rows, quarantined_rows) VALUES (",
            ", ".join(
                [
                    _sql_literal(run_key),
                    _sql_literal(str(source_drop)),
                    _sql_literal(str(fingerprint)),
                    _sql_literal(str(status)),
                    str(silver_rows),
                    str(int(accepted or 0)),
                    str(int(quarantined or 0)),
                ]
            ),
            ") ON CONFLICT (run_key) DO UPDATE SET source_drop=EXCLUDED.source_drop, "
            "input_fingerprint=EXCLUDED.input_fingerprint, status=EXCLUDED.status, "
            "silver_rows=EXCLUDED.silver_rows, accepted_rows=EXCLUDED.accepted_rows, "
            "quarantined_rows=EXCLUDED.quarantined_rows, finished_at=now();\n",
        ]
    )
    _run_psql("".join(ddl), repo_root, csv_paths, "".join(verification))
    return {table: int(details["rows"]) for table, details in tables.items()}


def main() -> None:
    """CLI for a pre-exported Silver CSV directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("silver_dir", type=Path)
    parser.add_argument("csv_dir", type=Path, help="Spark export directory with one CSV per table")
    args = parser.parse_args()
    repo_root = Path(__file__).resolve().parents[1]
    rows = load_silver(args.silver_dir, args.csv_dir, repo_root)
    print(f"Loaded {len(rows)} Silver tables into PostgreSQL")
    for table, count in sorted(rows.items()):
        print(f"{table}: {count:,} rows")


if __name__ == "__main__":
    main()
