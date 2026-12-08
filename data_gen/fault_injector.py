"""Create a reproducible, faulted copy of the clean monthly landing data."""

from __future__ import annotations

import argparse
import csv
import json
import random
import shutil
import tempfile
from collections.abc import Callable
from decimal import Decimal, InvalidOperation
from pathlib import Path

Row = dict[str, str | None]


def _read_csv(path: Path) -> tuple[list[str], list[Row]]:
    with path.open("r", newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        if reader.fieldnames is None:
            raise ValueError(f"CSV has no header: {path}")
        return reader.fieldnames, list(reader)


def _write_csv(path: Path, columns: list[str], rows: list[Row]) -> None:
    temporary_path = path.with_name(f".{path.name}.tmp")
    try:
        with temporary_path.open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=columns)
            writer.writeheader()
            writer.writerows(rows)
        temporary_path.replace(path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def _row_id(row: Row) -> str | None:
    return row.get("Id") or row.get("ID")


def _set_value(row: Row, column: str, new_value: str) -> dict[str, dict[str, str | None]]:
    old_value = row.get(column)
    row[column] = new_value
    return {column: {"from": old_value, "to": new_value}}


def _change_one_row(
    root: Path,
    file_name: str,
    rng: random.Random,
    fault_type: str,
    eligible: Callable[[Row], bool],
    mutate: Callable[[Row], dict[str, dict[str, str | None]]],
) -> dict[str, object]:
    """Choose a matching row reproducibly, change it, and describe the change."""
    paths = sorted(root.glob(f"month=*/{file_name}"))
    rng.shuffle(paths)
    for path in paths:
        columns, rows = _read_csv(path)
        candidates = [index for index, row in enumerate(rows) if eligible(row)]
        if not candidates:
            continue

        row = rows[rng.choice(candidates)]
        changes = mutate(row)
        _write_csv(path, columns, rows)
        return {
            "type": fault_type,
            "file": path.relative_to(root).as_posix(),
            "record_id": _row_id(row),
            "changes": changes,
        }
    raise ValueError(f"No eligible row found for injected fault: {fault_type}")


def _duplicate_encounter(root: Path, rng: random.Random) -> dict[str, object]:
    """Append a second copy of one encounter to simulate duplicate delivery."""
    paths = sorted(root.glob("month=*/encounters.csv"))
    rng.shuffle(paths)
    for path in paths:
        columns, rows = _read_csv(path)
        if rows:
            row = dict(rng.choice(rows))
            rows.append(row)
            _write_csv(path, columns, rows)
            return {
                "type": "duplicate_encounter",
                "file": path.relative_to(root).as_posix(),
                "record_id": _row_id(row),
                "rows_added": 1,
            }
    raise ValueError("No encounter row found for duplicate injection")


def _positive_charge(row: Row) -> bool:
    if row.get("TYPE") != "CHARGE" or not row.get("AMOUNT"):
        return False
    try:
        return Decimal(row["AMOUNT"] or "0") > 0
    except InvalidOperation:
        return False


def inject_faults(clean_dir: Path, output_dir: Path, seed: int) -> dict[str, object]:
    """Copy clean drops, inject four seeded defects, and write their manifest."""
    clean_dir = clean_dir.resolve()
    output_dir = output_dir.resolve()
    if not clean_dir.is_dir():
        raise FileNotFoundError(f"Clean landing directory not found: {clean_dir}")
    if output_dir.exists():
        raise FileExistsError(f"Output already exists; choose a fresh path: {output_dir}")

    output_dir.parent.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    manifest: dict[str, object] = {"seed": seed, "faults": []}
    faults: list[dict[str, object]] = []

    with tempfile.TemporaryDirectory(prefix=".faulted-", dir=output_dir.parent) as temp_dir:
        staging_dir = Path(temp_dir)
        shutil.copytree(clean_dir, staging_dir, dirs_exist_ok=True)

        faults.append(_duplicate_encounter(staging_dir, rng))
        faults.append(
            _change_one_row(
                staging_dir,
                "encounters.csv",
                rng,
                "missing_payer_reference",
                lambda row: bool(row.get("PAYER")),
                lambda row: _set_value(row, "PAYER", ""),
            )
        )
        faults.append(
            _change_one_row(
                staging_dir,
                "encounters.csv",
                rng,
                "orphan_provider_reference",
                lambda row: bool(row.get("PROVIDER")) and bool(row.get("PAYER")),
                lambda row: _set_value(row, "PROVIDER", "UNKNOWN_PROVIDER"),
            )
        )
        faults.append(
            _change_one_row(
                staging_dir,
                "claims_transactions.csv",
                rng,
                "negative_charge_amount",
                _positive_charge,
                lambda row: _set_value(
                    row, "AMOUNT", str(-Decimal(row.get("AMOUNT") or "0"))
                ),
            )
        )

        manifest["faults"] = faults
        with (staging_dir / "fault_manifest.json").open("w", encoding="utf-8") as file:
            json.dump(manifest, file, indent=2)
            file.write("\n")
        staging_dir.rename(output_dir)

    return manifest


def main() -> None:
    """Expose seeded fault injection as a local command."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clean_dir", type=Path, help="Clean monthly landing directory")
    parser.add_argument("output_dir", type=Path, help="New directory for faulted drops")
    parser.add_argument(
        "--seed", type=int, required=True, help="Seed for repeatable row selection"
    )
    args = parser.parse_args()

    manifest = inject_faults(args.clean_dir, args.output_dir, args.seed)
    print(f"Created {len(manifest['faults'])} seeded faults in {args.output_dir}")
    print(f"Manifest: {args.output_dir / 'fault_manifest.json'}")


if __name__ == "__main__":
    main()
