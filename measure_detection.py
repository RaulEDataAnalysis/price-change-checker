"""Plant 50 known errors in a copy of the new price list and count how many are caught.

The error mix includes small, plausible mistakes that the rules are expected to miss.
Usage: python measure_detection.py
"""
import random

import pandas as pd

from check_prices import compare, load_prices

SEED = 2026
PLAN = {
    "Retail decimal slip (x10 or /10)": 6,
    "Two retail digits swapped": 8,
    "Cost up 5-12%, retail left alone": 7,
    "Retail below cost": 5,
    "Retail blank or zero": 5,
    "Cost blank or zero": 4,
    "Duplicate row, different price": 5,
    "Case price keyed as unit price": 4,
    "Cost and retail both 8-14% too high": 6,
}


def swap_digits(price, rng):
    """Swap two neighbouring digits, e.g. 13.49 -> 14.39. None if nothing changes."""
    text = f"{price:.2f}"
    spots = [i for i in range(len(text)) if text[i] != "."]
    options = []
    for a, b in zip(spots, spots[1:]):
        t = list(text)
        t[a], t[b] = t[b], t[a]
        value = float("".join(t))
        if value != price:
            options.append(value)
    return rng.choice(options) if options else None


def plant(old, new, seed=SEED):
    """Return (list with errors, {item_number: error type}). Uses items whose price did not move."""
    rng = random.Random(seed)
    both = new.merge(old, on="item_number", suffixes=("", "_old"))
    same = both[(both.cost == both.cost_old) & (both.retail == both.retail_old)
                & (both.pack == both.pack_old) & (both.pack >= 6)]
    pool = sorted(same.item_number)
    rng.shuffle(pool)
    bad, truth, extra = new.set_index("item_number").copy(), {}, []
    for kind, count in PLAN.items():
        done = 0
        while done < count:
            item = pool.pop()
            cost, retail, pack = bad.loc[item, ["cost", "retail", "pack"]]
            if kind.startswith("Retail decimal"):
                bad.at[item, "retail"] = round(retail * rng.choice([10, 0.1]), 2)
            elif kind.startswith("Two retail"):
                swapped = swap_digits(retail, rng)
                if swapped is None:
                    continue
                bad.at[item, "retail"] = swapped
            elif kind.startswith("Cost up"):
                bad.at[item, "cost"] = round(cost * rng.uniform(1.05, 1.12), 2)
            elif kind.startswith("Retail below"):
                bad.at[item, "retail"] = round(cost * rng.uniform(0.80, 0.98), 2)
            elif kind.startswith("Retail blank"):
                bad.at[item, "retail"] = rng.choice([None, 0])
            elif kind.startswith("Cost blank"):
                bad.at[item, "cost"] = rng.choice([None, 0])
            elif kind.startswith("Duplicate"):
                row = bad.loc[item].copy()
                row["retail"] = round(retail * 1.05, 2)
                extra.append({"item_number": item, **row})
            elif kind.startswith("Case"):
                bad.loc[item, ["cost", "retail"]] = [cost * pack, retail * pack]
            else:
                up = rng.uniform(1.08, 1.14)
                bad.loc[item, ["cost", "retail"]] = [round(cost * up, 2), round(retail * up, 2)]
            truth[item] = kind
            done += 1
    return pd.concat([bad.reset_index(), pd.DataFrame(extra)], ignore_index=True), truth


def score(old, new, seed=SEED):
    bad, truth = plant(old, new, seed)
    df, _, _ = compare(old, bad)
    flagged = set(df.loc[df.severity != "", "item_number"])
    table = (pd.DataFrame({"error": list(truth.values()), "caught": [i in flagged for i in truth]})
             .groupby("error", sort=False).caught.agg(planted="size", caught="sum").reset_index())
    return bad, truth, table, flagged - set(truth)


if __name__ == "__main__":
    old, new = load_prices("data/old_prices.csv"), load_prices("data/new_prices.csv")
    bad, truth, table, others = score(old, new)
    bad.to_csv("results/new_prices_with_planted_errors.csv", index=False)
    pd.Series(truth, name="error").rename_axis("item_number").to_csv("results/planted_errors.csv")
    table.to_csv("results/detection_results.csv", index=False)
    print(table.to_string(index=False))
    print(f"\nCaught {table.caught.sum()} of {table.planted.sum()} planted errors")
    print(f"Other items flagged: {len(others)} of {new.item_number.nunique() - len(truth):,}")

    rates, noise = [], []
    for seed in range(200):
        _, t, tab, oth = score(old, new, seed)
        rates.append(tab.caught.sum())
        noise.append(len(oth))
    s = pd.Series(rates)
    print(f"200 random repeats: average {s.mean():.1f} of 50 caught, range {s.min()} to {s.max()}; "
          f"other items flagged {min(noise)} to {max(noise)}")
