# Price Change Checker

**Caught 47 of 50 planted pricing errors in a list of 3,107 real items, while sending 30 other items to review.**

This tool compares an old price list to a new one and flags the changes that look wrong before they go live. It writes an Excel report with the worst problems first. A local AI model can then write a short note about the flagged items.

![Top of the exception report](images/exception_report.png)

*Top of the report for the test list. The errors were planted on purpose, except Skrewball, which is a real price change.*

## What it found in real data

I compared March 2026 and April 2026 prices from public Iowa liquor sales data.

| Measure | Count |
|---|---|
| Items in the new list | 3,107 |
| Items with a cost or retail change | 46 |
| Items flagged for review | 30 |

The top flag was Skrewball Peanut Butter Whiskey Mini. Its retail price went from $21.00 to $4.95, a 76% drop, with the same pack size on both lists. The data does not say why, so it is a question for the supplier and not a proven error.

Two Hornitos minis were flagged for a different reason. The pack went from 12 to 10 while the price rose 20%.

## Rules

| Rule | Severity |
|---|---|
| Cost or retail is missing or zero | High |
| Retail is at or below cost | High |
| Same item number appears more than once | High |
| Retail moved more than 10% | Medium, or High above 50% |
| Cost went up and retail did not | Medium |
| Markup is more than 2% away from the list's median | Medium |
| Pack or bottle size changed | Low |

Added and dropped items go on their own sheet and are not counted as flags.

## How I tested it

I planted 50 known errors in a copy of the April list, then ran the checker on it.

| Error type | Planted | Caught |
|---|---|---|
| Retail decimal slip | 6 | 6 |
| Two retail digits swapped | 8 | 6 |
| Cost up 5-12%, retail left alone | 7 | 7 |
| Retail below cost | 5 | 5 |
| Retail blank or zero | 5 | 5 |
| Cost blank or zero | 4 | 4 |
| Duplicate row, different price | 5 | 5 |
| Case price keyed as unit price | 4 | 4 |
| Cost and retail both 8-14% too high | 6 | 5 |
| **Total** | **50** | **47** |

**What it misses:** if cost and retail are both wrong by the same amount and it is under 10%, the result looks like a normal price increase. Catching that takes the supplier's cost file. The two missed digit swaps changed the price by less than 2%.

**Repeat test:** over 200 random sets of 50 errors, it caught 46.4 on average, with a range of 42 to 50.

**Choosing the limit:** a lower limit catches more errors and creates more review work.

| Retail change limit | Planted errors caught | Other items to review |
|---|---|---|
| 5% | 48 of 50 | 40 |
| 10% (default) | 47 of 50 | 30 |
| 15% | 42 of 50 | 28 |
| 20% | 42 of 50 | 17 |

I started at 15% and moved to 10% after this test. The gain depends on the size of the errors I planted, so another list needs its own test.

## AI summary

`summarize.py` sends the flagged items to a model running on your own computer through [Ollama](https://ollama.com). It costs nothing to run and no data leaves the machine.

- **The rules decide.** The model cannot add, remove or change a flag. It only writes the note.
- **The numbers are checked.** Every number in the note must appear in the facts the model was given. If the check fails twice, a fixed template writes the note instead.
- **It works without AI.** If no model is running, you get the template note. See `results/summary_template_example.md`.

The check confirms that a number exists in the facts. It does not confirm that the number is next to the right item, so read the note against the report.

## Run it

```
pip install -r requirements.txt
python check_prices.py data/old_prices.csv data/new_prices.csv
python summarize.py data/old_prices.csv data/new_prices.csv --model qwen3.5:9b
python measure_detection.py
python -m pytest
```

To use your own lists, supply two CSV files with these columns: `item_number`, `item_description`, `pack`, `bottle_volume_ml`, `cost`, `retail`. Change the limits with `--change-limit 0.15` and `--markup-tolerance 0.05`.

## Files

| File | Purpose |
|---|---|
| `check_prices.py` | The rules and the Excel report |
| `measure_detection.py` | Plants the errors and counts what is caught |
| `summarize.py` | The AI note, the number check and the template |
| `tests/` | 29 tests covering each rule, messy input and the number check |
| `sql/price_lists.sql` | BigQuery query behind the two price lists |
| `results/exception_report.xlsx` | Report on the real lists |
| `results/exception_report_planted.xlsx` | Report on the list with planted errors |

## Limits of the data

- Source: `bigquery-public-data.iowa_liquor_sales.sales`, which runs through April 30, 2026.
- The lists are built from sales, so "added" and "dropped" mean sold in one month and not the other. They do not prove an item was launched or discontinued.
- Retail here is the price stores pay the state, not the shelf price.
- Iowa uses a markup very close to 1.50x on every item in the April list. That makes the markup rule unusually strong here. A retailer with different markups by category would need a wider tolerance or a median per category.
