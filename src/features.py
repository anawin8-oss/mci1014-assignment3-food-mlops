"""Preprocessing reference: the ONE function that turns item fields into model features.

Training (src/train.py) and serving (src/predict.py) both call `build_features`, so the
features cannot drift apart. Its SHA-256 is recorded in the package manifest and registry.
Only fields known when an item is confirmed into the inventory are used (no outcome fields).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

HIGH_RISK_CATEGORIES = ("raw_meat", "seafood", "cooked_rice", "dairy", "leftovers")
CATEGORICAL = ["category", "storage", "entry_source"]
NUMERIC = ["is_high_risk", "has_printed_date", "log_days_to_printed_expiry", "quantity", "price_rm"]
FEATURES = CATEGORICAL + NUMERIC


def build_features(items: pd.DataFrame) -> pd.DataFrame:
    """Return a frame with exactly FEATURES, derived from request-style item fields."""
    purchase = pd.to_datetime(items["purchase_date"], format="%Y-%m-%d")
    expiry_raw = items["printed_expiry_date"].replace("", np.nan)
    expiry = pd.to_datetime(expiry_raw, format="%Y-%m-%d")
    days = (expiry - purchase).dt.days

    out = pd.DataFrame(index=items.index)
    out["category"] = items["category"].astype(str)
    out["storage"] = items["storage"].astype(str)
    out["entry_source"] = items["entry_source"].astype(str)
    out["is_high_risk"] = items["category"].isin(HIGH_RISK_CATEGORIES).astype(int)
    out["has_printed_date"] = days.notna().astype(int)
    out["log_days_to_printed_expiry"] = np.log1p(days.clip(lower=0, upper=365)).fillna(0.0)
    out["quantity"] = items["quantity"].astype(float)
    out["price_rm"] = items["price_rm"].astype(float)
    return out[FEATURES]
