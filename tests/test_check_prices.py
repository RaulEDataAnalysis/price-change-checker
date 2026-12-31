import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from check_prices import compare, load_prices

COLS = ["item_number", "item_description", "pack", "bottle_volume_ml", "cost", "retail"]


def prices(*changes):
    """Ten normal items at $10 cost and $15 retail; changes = (row, column, value)."""
    df = pd.DataFrame([[str(i), f"ITEM {i}", 12, 750, 10.0, 15.0] for i in range(10)], columns=COLS)
    for row, col, value in changes:
        df.loc[row, col] = value
    return df


def flags(new, old=None):
    df, _, _ = compare(prices() if old is None else old, new)
    return df.reasons.iloc[0], df.severity.iloc[0], (df.severity != "").sum()


def test_identical_lists_have_no_flags():
    assert flags(prices())[2] == 0


@pytest.mark.parametrize("changes, reason, severity", [
    ([(0, "retail", None)], "Missing or zero price", "High"),
    ([(0, "cost", 0)], "Missing or zero price", "High"),
    ([(0, "retail", 10.0)], "Retail at or below cost", "High"),
    ([(0, "cost", 12.0), (0, "retail", 18.0)], "Large retail change", "Medium"),
    ([(0, "cost", 20.0), (0, "retail", 30.0)], "Large retail change", "High"),
    ([(0, "cost", 10.1)], "Cost up, retail not raised", "Medium"),
    ([(0, "retail", 16.0)], "Markup out of line", "Medium"),
    ([(0, "pack", 10)], "Pack or size changed", "Low"),
])
def test_each_rule(changes, reason, severity):
    reasons, level, count = flags(prices(*changes))
    assert reason in reasons and level == severity and count == 1


def test_change_exactly_at_limit_is_not_flagged():
    assert flags(prices((0, "cost", 11.5), (0, "retail", 17.25)))[2] == 0


def test_duplicates_flag_both_rows_without_multiplying():
    new = pd.concat([prices(), prices().head(1)], ignore_index=True)
    old = pd.concat([prices(), prices().head(1)], ignore_index=True)
    df, _, _ = compare(old, new)
    assert len(df) == 11 and (df.reasons == "Duplicate item").sum() == 2


def test_added_and_dropped():
    df, added, dropped = compare(prices().iloc[1:], prices().iloc[:-1])
    assert list(added.item_number) == ["0"] and list(dropped.item_number) == ["9"]
    assert (df.severity != "").sum() == 0


def test_load_cleans_text_prices_and_keeps_leading_zeros(tmp_path):
    f = tmp_path / "p.csv"
    f.write_text(",".join(COLS) + '\n007,X,12,750,"$1,000.50",n/a\n')
    df = load_prices(f)
    assert df.item_number[0] == "007" and df.cost[0] == 1000.5 and pd.isna(df.retail[0])


def test_missing_column_is_reported(tmp_path):
    f = tmp_path / "p.csv"
    f.write_text("item_number,cost\n1,2\n")
    with pytest.raises(ValueError, match="retail"):
        load_prices(f)
