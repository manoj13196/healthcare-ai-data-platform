"""Track local validation attempts and skip completed identical Bronze inputs."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from data_gen.row_processor import validate_drop

VALIDATION_VERSION = "row-validation-v2"
CHUNK_SIZE = 1024 * 1024


def _utc_now() -> str:
    """Return a sortable UTC timestamp for the operational ledger."""
    return datetime.now(UTC).isoformat()


def bronze_fingerprint(bronze_dir: Path) -> str:
    """Verify Bronze files against their manifest and fingerprint the input."""
    bronze_dir = bronze_dir.resolve()
    manifest_path = bronze_dir / "bronze_manifest.json"
    with manifest_path.open(encoding="utf-8") as file:
        manifest = json.load(file)

    entries = manifest.get("files")
    if not isinstance(entries, list) or not entries:
        raise ValueError("Bronze manifest has no file entries")

    actual_entries: list[dict[str, object]] = []
    for item in entries:
        relative = Path(str(item["path"]))
        file_path = (bronze_dir / relative).resolve()
        if not file_path.is_relative_to(bronze_dir) or not file_path.is_file():
            raise ValueError(f"Bronze manifest file is missing or outside Bronze: {relative}")

        digest = hashlib.sha256()
        size_bytes = 0
        with file_path.open("rb") as source:
            while chunk := source.read(CHUNK_SIZE):
                digest.update(chunk)
                size_bytes += len(chunk)

        if size_bytes != item.get("size_bytes") or digest.hexdigest() != item.get("sha256"):
            raise ValueError(f"Bronze integrity check failed: {relative}")
        actual_entries.append(
            {"path": relative.as_posix(), "size_bytes": size_bytes, "sha256": digest.hexdigest()}
        )

    actual_entries.sort(key=lambda item: str(item["path"]))
    encoded = json.dumps(
        {"validation_version": VALIDATION_VERSION, "files": actual_entries},
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    return hashlib.sha256(encoded).hexdigest()


def _initialize_ledger(connection: sqlite3.Connection) -> None:
    """Create the local ops.run_log table once, with durable attempt state."""
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS run_log (
            run_key TEXT PRIMARY KEY,
            source_drop TEXT NOT NULL,
            input_fingerprint TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('running', 'succeeded', 'failed')),
            output_dir TEXT NOT NULL,
            started_at TEXT NOT NULL,
            finished_at TEXT,
            process_id INTEGER,
            accepted_rows INTEGER,
            quarantined_rows INTEGER,
            error TEXT
        )
        """
    )


def _process_is_running(process_id: int | None) -> bool:
    """Check whether a recorded local attempt still owns its run key."""
    if process_id is None:
        return False
    try:
        os.kill(process_id, 0)
    except OSError:
        return False
    return True


def run_logged_validation(
    bronze_dir: Path,
    output_dir: Path,
    run_log_path: Path,
) -> dict[str, object]:
    """Run validation once per identical input, recording failures for retries."""
    bronze_dir = bronze_dir.resolve()
    output_dir = output_dir.resolve()
    run_log_path = run_log_path.resolve()
    fingerprint = bronze_fingerprint(bronze_dir)
    run_key = hashlib.sha256(f"{VALIDATION_VERSION}:{fingerprint}".encode()).hexdigest()
    run_log_path.parent.mkdir(parents=True, exist_ok=True)

    with closing(sqlite3.connect(run_log_path, timeout=30)) as connection, connection:
        connection.execute("PRAGMA busy_timeout = 30000")
        _initialize_ledger(connection)
        connection.execute("BEGIN IMMEDIATE")
        existing = connection.execute(
            "SELECT status, output_dir, process_id FROM run_log WHERE run_key = ?",
            (run_key,),
        ).fetchone()
        if existing and existing[0] == "succeeded" and Path(existing[1]).is_dir():
            manifest_path = Path(existing[1]) / "validation_manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["skipped"] = True
            manifest["output_dir"] = existing[1]
            connection.commit()
            return manifest
        if existing and existing[0] == "running" and _process_is_running(existing[2]):
            connection.rollback()
            raise RuntimeError("This identical Bronze input is already being processed")

        previous_output = Path(existing[1]) if existing else output_dir
        previous_manifest_path = previous_output / "validation_manifest.json"
        if previous_output.is_dir():
            if not previous_manifest_path.is_file():
                connection.rollback()
                raise FileExistsError(
                    f"Output exists without a completed manifest: {previous_output}"
                )
            previous_manifest = json.loads(previous_manifest_path.read_text(encoding="utf-8"))
            if previous_manifest.get("run_key") != run_key:
                connection.rollback()
                raise FileExistsError(
                    f"Output belongs to a different or unlogged run: {previous_output}"
                )
            connection.execute(
                """
                UPDATE run_log SET status = 'succeeded', finished_at = ?, process_id = NULL,
                    accepted_rows = ?, quarantined_rows = ?, error = NULL WHERE run_key = ?
                """,
                (
                    _utc_now(),
                    previous_manifest["accepted_rows"],
                    previous_manifest["quarantined_rows"],
                    run_key,
                ),
            )
            connection.commit()
            previous_manifest["skipped"] = True
            previous_manifest["output_dir"] = str(previous_output)
            return previous_manifest

        now = _utc_now()
        connection.execute(
            """
            INSERT INTO run_log (
                run_key, source_drop, input_fingerprint, status, output_dir,
                started_at, process_id, error
            ) VALUES (?, ?, ?, 'running', ?, ?, ?, NULL)
            ON CONFLICT(run_key) DO UPDATE SET
                status = 'running', output_dir = excluded.output_dir,
                started_at = excluded.started_at, finished_at = NULL,
                process_id = excluded.process_id, accepted_rows = NULL,
                quarantined_rows = NULL, error = NULL
            """,
            (run_key, bronze_dir.name, fingerprint, str(output_dir), now, os.getpid()),
        )
        connection.commit()

    try:
        manifest = validate_drop(bronze_dir, output_dir, run_key, fingerprint)
    except Exception as error:
        with closing(sqlite3.connect(run_log_path)) as connection, connection:
            connection.execute(
                """
                UPDATE run_log SET status = 'failed', finished_at = ?, process_id = NULL,
                    error = ? WHERE run_key = ?
                """,
                (_utc_now(), f"{type(error).__name__}: {error}"[:1000], run_key),
            )
        raise

    with closing(sqlite3.connect(run_log_path)) as connection, connection:
        connection.execute(
            """
            UPDATE run_log SET status = 'succeeded', finished_at = ?, process_id = NULL,
                accepted_rows = ?, quarantined_rows = ?, error = NULL WHERE run_key = ?
            """,
            (_utc_now(), manifest["accepted_rows"], manifest["quarantined_rows"], run_key),
        )
    manifest["skipped"] = False
    manifest["run_key"] = run_key
    manifest["output_dir"] = str(output_dir)
    return manifest
