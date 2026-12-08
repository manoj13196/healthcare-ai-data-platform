"""Capture an immutable byte-for-byte copy of a delivered monthly drop."""

from __future__ import annotations

import argparse
import hashlib
import json
import tempfile
from pathlib import Path

CHUNK_SIZE = 1024 * 1024


def _copy_with_sha256(source: Path, destination: Path) -> dict[str, object]:
    """Copy one file in bounded memory and return its byte count and checksum."""
    digest = hashlib.sha256()
    size_bytes = 0
    destination.parent.mkdir(parents=True, exist_ok=True)

    with source.open("rb") as input_file, destination.open("xb") as output_file:
        while chunk := input_file.read(CHUNK_SIZE):
            output_file.write(chunk)
            digest.update(chunk)
            size_bytes += len(chunk)

    return {"path": str(source.name), "size_bytes": size_bytes, "sha256": digest.hexdigest()}


def capture_bronze(source_dir: Path, output_dir: Path) -> dict[str, object]:
    """Copy a delivered drop into Bronze and publish a file-level manifest."""
    source_dir = source_dir.resolve()
    output_dir = output_dir.resolve()
    if not source_dir.is_dir():
        raise FileNotFoundError(f"Delivery directory not found: {source_dir}")
    if output_dir.exists():
        raise FileExistsError(f"Bronze output already exists: {output_dir}")
    if output_dir == source_dir or output_dir.is_relative_to(source_dir):
        raise ValueError("Bronze output must be outside the source delivery directory")

    source_files = sorted(path for path in source_dir.rglob("*") if path.is_file())
    if not source_files:
        raise ValueError(f"Delivery directory contains no files: {source_dir}")

    output_dir.parent.mkdir(parents=True, exist_ok=True)
    file_entries: list[dict[str, object]] = []
    total_size_bytes = 0

    # Publish only after every source file is copied and checksummed successfully.
    with tempfile.TemporaryDirectory(prefix=".bronze-", dir=output_dir.parent) as temp_dir:
        staging_dir = Path(temp_dir)
        for source_file in source_files:
            relative_path = source_file.relative_to(source_dir)
            entry = _copy_with_sha256(source_file, staging_dir / relative_path)
            entry["path"] = relative_path.as_posix()
            file_entries.append(entry)
            total_size_bytes += int(entry["size_bytes"])

        manifest: dict[str, object] = {
            "source_drop": source_dir.name,
            "file_count": len(file_entries),
            "total_size_bytes": total_size_bytes,
            "files": file_entries,
        }
        with (staging_dir / "bronze_manifest.json").open("w", encoding="utf-8") as file:
            json.dump(manifest, file, indent=2, sort_keys=True)
            file.write("\n")
        staging_dir.rename(output_dir)

    return manifest


def main() -> None:
    """Expose Bronze capture as a local command."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_dir", type=Path, help="Faulted delivery to preserve")
    parser.add_argument("output_dir", type=Path, help="New Bronze directory to create")
    args = parser.parse_args()

    manifest = capture_bronze(args.source_dir, args.output_dir)
    print(
        f"Captured {manifest['file_count']} files "
        f"({manifest['total_size_bytes']:,} bytes) into {args.output_dir}"
    )
    print(f"Manifest: {args.output_dir / 'bronze_manifest.json'}")


if __name__ == "__main__":
    main()
