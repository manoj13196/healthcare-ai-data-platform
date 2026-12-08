"""Export Silver Parquet tables to one headered CSV each for PostgreSQL COPY."""

from __future__ import annotations

import argparse
import json
import shutil
import tempfile
from pathlib import Path

from pyspark.sql import SparkSession


def export_csv(silver_dir: Path, output_dir: Path) -> dict[str, int]:
    """Create a complete CSV export in a temporary folder, then publish it atomically."""
    silver_dir = silver_dir.resolve()
    output_dir = output_dir.resolve()
    manifest_path = silver_dir / "silver_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    tables = manifest.get("tables")
    if not isinstance(tables, dict) or not tables:
        raise ValueError("Silver manifest contains no tables")
    if output_dir.exists():
        raise FileExistsError(f"CSV export path already exists: {output_dir}")
    spark = SparkSession.builder.master("local[2]").appName("silver-csv-export").getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(prefix=".csv-export-", dir=output_dir.parent) as tmp:
            staging = Path(tmp) / "result"
            staging.mkdir()
            row_counts: dict[str, int] = {}
            for table, details in tables.items():
                frame = spark.read.parquet(str(silver_dir / table))
                count = frame.count()
                expected = int(details["rows"])
                if count != expected:
                    raise ValueError(f"Silver count changed for {table}: {count} != {expected}")
                frame.coalesce(1).write.mode("errorifexists").option("header", "true").csv(
                    str(staging / table)
                )
                parts = list((staging / table).glob("part-*.csv"))
                if len(parts) != 1:
                    raise ValueError(f"Expected one CSV part for {table}, found {len(parts)}")
                parts[0].replace(staging / f"{table}.csv")
                shutil.rmtree(staging / table)
                row_counts[table] = count
            (staging / "export_manifest.json").write_text(
                json.dumps({"silver_manifest": manifest_path.name, "tables": row_counts}, indent=2)
                + "\n",
                encoding="utf-8",
            )
            staging.rename(output_dir)
            return row_counts
    finally:
        spark.stop()


def main() -> None:
    """Run the export against Silver Parquet."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("silver_dir", type=Path)
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args()
    counts = export_csv(args.silver_dir, args.output_dir)
    print(f"Exported {len(counts)} Silver tables for PostgreSQL COPY to {args.output_dir}")


if __name__ == "__main__":
    main()
