import pandas as pd
import pytest

from data_gen.profile import profile_dataframe


@pytest.fixture
def profile_rows() -> pd.DataFrame:
    # Cover numeric, text, partly missing, and entirely missing columns.
    return pd.DataFrame(
        {
            "age": [23, None, 41],
            "visit_type": ["CHARGE", None, "PAYMENT"],
            "optional": [None, None, None],
        }
    )


def test_profile_reports_null_rate_and_min_max_without_mutating_input(
    profile_rows: pd.DataFrame,
) -> None:
    original = profile_rows.copy(deep=True)

    result = profile_dataframe(profile_rows)

    assert result.columns.tolist() == ["column", "null_rate", "min", "max"]
    assert result["column"].tolist() == ["age", "visit_type", "optional"]
    by_column = result.set_index("column")

    assert by_column.at["age", "null_rate"] == pytest.approx(1 / 3)
    assert by_column.at["age", "min"] == pytest.approx(23)
    assert by_column.at["age", "max"] == pytest.approx(41)
    assert by_column.at["visit_type", "null_rate"] == pytest.approx(1 / 3)
    assert by_column.at["visit_type", "min"] == "CHARGE"
    assert by_column.at["visit_type", "max"] == "PAYMENT"
    assert by_column.at["optional", "null_rate"] == pytest.approx(1.0)
    assert pd.isna(by_column.at["optional", "min"])
    assert pd.isna(by_column.at["optional", "max"])
    pd.testing.assert_frame_equal(profile_rows, original)
