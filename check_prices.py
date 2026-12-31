"""Compare an old and a new price list and write an Excel exception report.

Usage:
    python check_prices.py data/old_prices.csv data/new_prices.csv
    python check_prices.py old.csv new.csv --out report.xlsx --change-limit 0.10
"""
import argparse
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

REQUIRED = ["item_number", "item_description", "pack", "bottle_volume_ml", "cost", "retail"]
CHANGE_LIMIT = 0.15     # flag a retail move of more than 15%
LARGE_CHANGE = 0.50     # a move of more than 50% is High severity
MARKUP_TOLERANCE = 0.02  # flag markup more than 2% away from the list's median

# rule name -> severity (a large retail change is raised to High in code)
RULES = {
    "Missing or zero price": "High",
    "Retail at or below cost": "High",
    "Duplicate item": "High",
    "Large retail change": "Medium",
    "Cost up, retail not raised": "Medium",
    "Markup out of line": "Medium",
    "Pack or size changed": "Low",
}
RANK = {"High": 0, "Medium": 1, "Low": 2}


def load_prices(path):
    """Read a price list. Text prices such as "$9.38" become numbers."""
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise ValueError(f"{path} is missing columns: {', '.join(missing)}")
    df["item_number"] = df["item_number"].str.strip()
    if (df["item_number"] == "").any():
        raise ValueError(f"{path} has rows with no item number")
    for col in ["cost", "retail"]:
        df[col] = pd.to_numeric(df[col].str.replace(r"[$,\s]", "", regex=True), errors="coerce")
    for col in ["pack", "bottle_volume_ml"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    return df[REQUIRED]


def compare(old, new, change_limit=CHANGE_LIMIT, markup_tolerance=MARKUP_TOLERANCE):
    """Return (all rows of the new list with flags, added items, dropped items)."""
    # One row per item on the old side, so a duplicate there cannot multiply rows.
    old = old.drop_duplicates("item_number", keep="last")
    prior = old.drop(columns="item_description").rename(
        columns={c: f"old_{c}" for c in ["pack", "bottle_volume_ml", "cost", "retail"]})
    df = new.merge(prior, on="item_number", how="left", indicator=True)

    good = (df["cost"] > 0) & (df["retail"] > 0)
    had_price = (df["old_cost"] > 0) & (df["old_retail"] > 0)
    df["cost_change"] = (df["cost"] / df["old_cost"] - 1).where(good & had_price)
    df["retail_change"] = (df["retail"] / df["old_retail"] - 1).where(good & had_price)
    df["markup"] = (df["retail"] / df["cost"]).where(good)
    typical = df["markup"].median()
    df.attrs["typical_markup"] = typical

    # Differences are rounded so that float noise cannot trip a rule.
    size_changed = pd.Series(False, index=df.index)
    for col in ["pack", "bottle_volume_ml"]:
        size_changed |= df[f"old_{col}"].notna() & (df[col] != df[f"old_{col}"])
    flags = {
        "Missing or zero price": ~good,
        "Retail at or below cost": good & (df["retail"] <= df["cost"]),
        "Duplicate item": df["item_number"].duplicated(keep=False),
        "Large retail change": df["retail_change"].abs().round(6) > change_limit,
        "Cost up, retail not raised": good & had_price
            & ((df["cost"] - df["old_cost"]).round(4) > 0)
            & ((df["retail"] - df["old_retail"]).round(4) <= 0),
        "Markup out of line": (df["markup"] / typical - 1).abs().round(6) > markup_tolerance,
        "Pack or size changed": size_changed,
    }
    huge = df["retail_change"].abs() > LARGE_CHANGE

    reasons, severity = [], []
    for i in df.index:
        hit = [rule for rule in RULES if flags[rule].at[i]]
        levels = [RULES[rule] for rule in hit]
        if huge.at[i] and "Large retail change" in hit:
            levels.append("High")
        reasons.append("; ".join(hit))
        severity.append(min(levels, key=RANK.get) if levels else "")
    df["reasons"], df["severity"] = reasons, severity

    added = new[~new["item_number"].isin(old["item_number"])]
    dropped = old[~old["item_number"].isin(new["item_number"])]
    return df.drop(columns="_merge"), added, dropped


def exceptions_only(df):
    """Flagged rows, worst first: severity, then size of the retail move."""
    out = df[df["severity"] != ""].copy()
    out["_rank"] = out["severity"].map(RANK)
    out["_move"] = out["retail_change"].abs().fillna(0)
    return out.sort_values(["_rank", "_move", "item_number"],
                           ascending=[True, False, True]).drop(columns=["_rank", "_move"])


# ---------- Excel report ----------
HEAD = PatternFill("solid", fgColor="1F3A4D")
FILLS = {"High": "F4C7C3", "Medium": "FCE8B2", "Low": "DCE6EC"}
MONEY, PCT = "$#,##0.00", "+0.0%;-0.0%;0.0%"


def write_table(ws, columns, frame):
    """columns: list of (header, frame column or None, width, number format)."""
    for c, (header, _, width, _) in enumerate(columns, 1):
        cell = ws.cell(1, c, header)
        cell.font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
        cell.fill = HEAD
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        ws.column_dimensions[get_column_letter(c)].width = width
    ws.row_dimensions[1].height = 32
    for r, row in enumerate(frame.to_dict("records"), 2):
        for c, (_, col, _, fmt) in enumerate(columns, 1):
            value = row[col] if col else None
            cell = ws.cell(r, c, None if pd.isna(value) else value)
            cell.font = Font(name="Arial", size=10)
            if fmt:
                cell.number_format = fmt
            if col == "severity" and value in FILLS:
                cell.fill = PatternFill("solid", fgColor=FILLS[value])
            if col == "reasons":
                cell.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{max(len(frame) + 1, 2)}"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True


def write_report(df, added, dropped, path, change_limit, markup_tolerance, names=("old", "new")):
    exc = exceptions_only(df)
    moved = df[(df["retail_change"].round(6).abs() > 0) | (df["cost_change"].round(6).abs() > 0)]
    moved = moved.sort_values("retail_change", key=lambda s: s.abs(), ascending=False)
    wb = Workbook()
    summary = wb.active
    summary.title = "Summary"

    prices = [("Old cost", "old_cost", 10, MONEY), ("New cost", "cost", 10, MONEY),
              ("Old retail", "old_retail", 10, MONEY), ("New retail", "retail", 10, MONEY),
              ("Retail change", "retail_change", 10, PCT), ("Markup", "markup", 9, "0.00x")]
    item = [("Item", "item_number", 10, None), ("Description", "item_description", 44, None)]
    ws = wb.create_sheet("Exceptions")
    write_table(ws, item + [("Severity", "severity", 10, None), ("Reasons", "reasons", 40, None)]
                + prices + [("Old pack", "old_pack", 8, "0"), ("New pack", "pack", 8, "0"),
                            ("Decision", None, 12, None), ("Notes", None, 30, None)], exc)
    choice = DataValidation(type="list", formula1='"Approve,Fix,Ask vendor"', allow_blank=True)
    ws.add_data_validation(choice)
    choice.add(f"M2:M{max(len(exc) + 1, 2)}")

    write_table(wb.create_sheet("Price changes"),
                item + prices + [("Severity", "severity", 10, None)], moved)
    both = pd.concat([added.assign(status="Added"), dropped.assign(status="Dropped")])
    write_table(wb.create_sheet("Added and dropped"), item + [
        ("Status", "status", 10, None), ("Pack", "pack", 8, "0"),
        ("Cost", "cost", 10, MONEY), ("Retail", "retail", 10, MONEY)], both)

    # Summary counts are live formulas over the other sheets.
    rows = [
        ("Price change exception report", None, "title"),
        (f"Old list: {names[0]}   New list: {names[1]}", None, None),
        (None, None, None),
        ("Overview", None, "head"),
        ("Rows in new list", len(df), None),
        ("Items with a cost or retail change", "=COUNTA('Price changes'!A2:A1048576)", None),
        ("Rows flagged for review", "=COUNTA(Exceptions!A2:A1048576)", None),
        ("Items added", '=COUNTIF(\'Added and dropped\'!C:C,"Added")', None),
        ("Items dropped", '=COUNTIF(\'Added and dropped\'!C:C,"Dropped")', None),
        (None, None, None),
        ("By severity", None, "head"),
        *[(s, f'=COUNTIF(Exceptions!C:C,"{s}")', None) for s in RANK],
        (None, None, None),
        ("By reason (a row can have more than one)", None, "head"),
        *[(r, f'=COUNTIF(Exceptions!D:D,"*{r}*")', None) for r in RULES],
        (None, None, None),
        ("Settings used", None, "head"),
        ("Retail change limit", change_limit, "0%"),
        ("High severity above", LARGE_CHANGE, "0%"),
        ("Typical markup in new list (median)", df.attrs["typical_markup"], "0.00x"),
        ("Markup tolerance", markup_tolerance, "0%"),
        (None, None, None),
        ("How to use: review the Exceptions sheet top to bottom, then fill in Decision and Notes.", None, None),
    ]
    for r, (label, value, style) in enumerate(rows, 1):
        a, b = summary.cell(r, 1, label), summary.cell(r, 2, value)
        a.font = b.font = Font(name="Arial", size=10)
        if style == "title":
            a.font = Font(name="Arial", size=14, bold=True)
        elif style == "head":
            for cell in (a, b):
                cell.font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
                cell.fill = HEAD
        elif style:
            b.number_format = style
        elif value is not None:
            b.number_format = "#,##0"
    summary.column_dimensions["A"].width = 44
    summary.column_dimensions["B"].width = 14
    summary.sheet_view.showGridLines = False
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return exc


def main():
    p = argparse.ArgumentParser(description="Flag suspicious changes between two price lists.")
    p.add_argument("old")
    p.add_argument("new")
    p.add_argument("--out", default="results/exception_report.xlsx")
    p.add_argument("--change-limit", type=float, default=CHANGE_LIMIT)
    p.add_argument("--markup-tolerance", type=float, default=MARKUP_TOLERANCE)
    a = p.parse_args()
    df, added, dropped = compare(load_prices(a.old), load_prices(a.new),
                                 a.change_limit, a.markup_tolerance)
    exc = write_report(df, added, dropped, a.out, a.change_limit, a.markup_tolerance,
                       (Path(a.old).name, Path(a.new).name))
    print(f"{len(df):,} rows checked, {len(exc)} flagged "
          f"({', '.join(f'{(exc.severity == s).sum()} {s}' for s in RANK)})")
    print(f"{len(added)} added, {len(dropped)} dropped")
    print(f"Report: {a.out}")


if __name__ == "__main__":
    main()
