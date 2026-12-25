"""Post-hoc check for Assignment 3: did the test weeks differ from the development weeks, and how?

Run from the repository root:  pip install scipy  then  python tools/posthoc_drift_check.py
(scipy is deliberately NOT in requirements.txt: the packaged model does not need it.)
Reads only data/controlled_dataset_v1.1.0.csv. Writes reports/posthoc_drift_dev_vs_test.json. Changes no model, threshold or verdict.
Method from MCI1014 Week 11 (PSI + noise floor by random re-splitting), run AFTER the test result was known.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import fisher_exact

DATA = Path(sys.argv[1] if len(sys.argv) > 1 else "data/controlled_dataset_v1.1.0.csv")
RULES_ONLY = ["seafood", "dry_goods", "eggs", "fruit", "leftovers"]  # configs/train.yaml
d = pd.read_csv(DATA)
week = d.purchase_week.str[-2:].astype(int)
is_dev = (week <= 38).to_numpy()  # W27-W38 development, W39-W43 test
rng = np.random.default_rng(20261218)


def psi(a, b, cats, eps=1e-6):
    r = a.value_counts(normalize=True).reindex(cats, fill_value=0).clip(lower=eps)
    c = b.value_counts(normalize=True).reindex(cats, fill_value=0).clip(lower=eps)
    return float(((c - r) * np.log(c / r)).sum())


def input_shift(col):
    s, cats = d[col], sorted(d[col].unique())
    value = psi(s[is_dev], s[~is_dev], cats)
    null = []
    for _ in range(2000):
        m = rng.permutation(is_dev)
        null.append(psi(s[m], s[~m], cats))
    return {"psi": round(value, 3), "noise_95th_percentile": round(float(np.quantile(null, .95)), 3),
            "share_of_random_splits_at_least_this_large": round(float(np.mean(np.array(null) >= value)), 3)}


def two_by_two(mask):
    g = d[mask]
    y, v = g.wasted_before_use.to_numpy(), is_dev[mask.to_numpy()]
    a, b = int(y[v].sum()), int(v.sum())
    c, e = int(y[~v].sum()), int((~v).sum())
    return {"dev": f"{a}/{b}", "test": f"{c}/{e}", "dev_rate": round(a / b, 3), "test_rate": round(c / e, 3),
            "fisher_p": round(float(fisher_exact([[a, b - a], [c, e - c]])[1]), 3)}


weeks = int(week.nunique())
served = ~d.category.isin(RULES_ONLY)
out = {
    "note": "post-hoc diagnostic; synthetic data; no threshold or verdict depends on it",
    "input_mix (covariate shift)": {c: input_shift(c) for c in ["category", "storage", "entry_source", "has_printed_date", "is_high_risk"]},
    "overall_waste_rate (label shift)": two_by_two(pd.Series(True, index=d.index)),
    "waste_rate_within_category (concept drift or noise)": {c: two_by_two(d.category.eq(c)) for c in sorted(d.category.unique())},
    "volume": {"weeks": weeks, "items_per_week": round(len(d) / weeks, 1), "wasted_per_week": round(d.wasted_before_use.sum() / weeks, 2),
               "wasted_per_week_served_categories": round(d[served].wasted_before_use.sum() / weeks, 2),
               "weeks_to_60_wasted": round(60 / (d.wasted_before_use.sum() / weeks), 1),
               "wasted_items_in_4_weeks": round(4 * d.wasted_before_use.sum() / weeks, 1)},
}
Path("reports/posthoc_drift_dev_vs_test.json").write_text(json.dumps(out, indent=2) + "\n")
print(json.dumps(out, indent=2))
