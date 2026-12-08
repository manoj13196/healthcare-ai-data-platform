"""Small profiling helpers for exploring generated Synthea data."""

import pandas as pd


def profile_dataframe(frame: pd.DataFrame) -> pd.DataFrame:
    """Return each column's null rate and non-null minimum and maximum."""
    rows: list[dict[str, object]] = []

    for name in frame.columns:
        values = frame[name]
        # Keep each field's quick quality summary together for the data-contract review.
        rows.append(
            {
                "column": name,
                "null_rate": values.isna().mean(),
                "min": values.min(),
                "max": values.max(),
            }
        )

    return pd.DataFrame(rows, columns=["column", "null_rate", "min", "max"])
