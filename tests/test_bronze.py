"""Check Bronze copies are exact, checksummed, and never overwrite prior drops."""

import hashlib
import json
from pathlib import Path

import pytest

from data_gen.bronze import capture_bronze


def test_captures_files_unchanged_and_records_size_and_sha256(tmp_path: Path) -> None:
    source_dir = tmp_path / "delivery"
    source_file = source_dir / "month=2024-01" / "encounters.csv"
    source_file.parent.mkdir(parents=True)
    source_file.write_bytes(b"Id,PATIENT\r\nE1,P1\r\n")
    (source_dir / "fault_manifest.json").write_text('{"seed": 7}\n', encoding="utf-8")
    original_bytes = source_file.read_bytes()

    output_dir = tmp_path / "bronze"
    manifest = capture_bronze(source_dir, output_dir)

    copied_file = output_dir / "month=2024-01" / "encounters.csv"
    assert copied_file.read_bytes() == original_bytes
    assert manifest["file_count"] == 2
    assert manifest["total_size_bytes"] == sum(
        item["size_bytes"] for item in manifest["files"]
    )
    encounter_entry = next(
        item for item in manifest["files"] if item["path"].endswith("encounters.csv")
    )
    assert encounter_entry["sha256"] == hashlib.sha256(original_bytes).hexdigest()
    assert json.loads((output_dir / "bronze_manifest.json").read_text()) == manifest


def test_refuses_to_overwrite_an_existing_bronze_directory(tmp_path: Path) -> None:
    source_dir = tmp_path / "delivery"
    source_dir.mkdir()
    (source_dir / "file.csv").write_text("a\n1\n", encoding="utf-8")
    output_dir = tmp_path / "bronze"
    output_dir.mkdir()
    marker = output_dir / "keep.txt"
    marker.write_text("existing", encoding="utf-8")

    with pytest.raises(FileExistsError, match="already exists"):
        capture_bronze(source_dir, output_dir)

    assert marker.read_text(encoding="utf-8") == "existing"


def test_rejects_an_empty_delivery_directory(tmp_path: Path) -> None:
    source_dir = tmp_path / "delivery"
    source_dir.mkdir()

    with pytest.raises(ValueError, match="contains no files"):
        capture_bronze(source_dir, tmp_path / "bronze")
