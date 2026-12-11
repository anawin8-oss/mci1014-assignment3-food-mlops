"""Model builders for the experiments in configs/train.yaml."""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, ClassifierMixin
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from src.features import CATEGORICAL, NUMERIC


class CategoryRateBaseline(BaseEstimator, ClassifierMixin):
    """Baseline: the household's own historical waste rate per category.

    This is what a careful planner could compute by hand from the A2 log. Rates are smoothed
    towards the overall rate: (wasted + k * overall) / (rows + k). Deterministic, no seed needed.
    """

    def __init__(self, smoothing_strength: float = 2.0):
        self.smoothing_strength = smoothing_strength

    def fit(self, X: pd.DataFrame, y):
        y = np.asarray(y)
        self.classes_ = np.array([0, 1])
        self.overall_rate_ = float(y.mean())
        k = self.smoothing_strength
        g = pd.DataFrame({"c": X["category"].to_numpy(), "y": y}).groupby("c")["y"].agg(["sum", "size"])
        self.rates_ = {c: float((r["sum"] + k * self.overall_rate_) / (r["size"] + k)) for c, r in g.iterrows()}
        return self

    def predict_proba(self, X: pd.DataFrame):
        p = X["category"].map(self.rates_).fillna(self.overall_rate_).to_numpy(dtype=float)
        return np.column_stack([1 - p, p])

    def predict(self, X):
        return (self.predict_proba(X)[:, 1] >= 0.5).astype(int)


def _preprocessor(scale: bool, extra_numeric: list[str]) -> ColumnTransformer:
    num = NUMERIC + extra_numeric
    return ColumnTransformer([
        ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=False), CATEGORICAL),
        ("numeric", StandardScaler() if scale else "passthrough", num),
    ])


def build_model(spec: dict, seed: int):
    params = dict(spec.get("params", {}))
    extra = spec.get("extra_features", [])
    kind = spec["model"]
    if kind == "category_rate":
        return CategoryRateBaseline(**params)
    if kind == "logistic_regression":
        return Pipeline([("pre", _preprocessor(True, extra)), ("model", LogisticRegression(**params))])
    if kind == "random_forest":
        return Pipeline([("pre", _preprocessor(False, extra)),
                         ("model", RandomForestClassifier(random_state=seed, n_jobs=1, **params))])
    raise ValueError(f"unknown model kind {kind}")


def explain(model) -> dict:
    """Human-readable view of what a fitted model relies on (for the model card)."""
    if isinstance(model, CategoryRateBaseline):
        return {"type": "category_rate", "overall_rate": round(model.overall_rate_, 4),
                "rates": {k: round(v, 4) for k, v in sorted(model.rates_.items())}}
    est = model.named_steps["model"]
    names = list(model.named_steps["pre"].get_feature_names_out())
    if hasattr(est, "coef_"):
        vals = est.coef_[0]
        kind = "logistic_coefficients_standardised"
    else:
        vals = est.feature_importances_
        kind = "random_forest_impurity_importance"
    pairs = sorted(zip(names, vals), key=lambda t: -abs(t[1]))
    return {"type": kind, "values": {n: round(float(v), 4) for n, v in pairs}}
