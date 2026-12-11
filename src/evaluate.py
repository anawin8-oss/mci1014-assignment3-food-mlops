"""Metrics, operating threshold, slices and bootstrap confidence intervals."""
from __future__ import annotations

import numpy as np
from sklearn.metrics import average_precision_score, roc_auc_score


def operating_threshold(y, score, min_recall: float) -> float:
    """Highest threshold whose recall of the wasted class is >= min_recall (fewest flags)."""
    y = np.asarray(y)
    score = np.asarray(score)
    for t in sorted(np.unique(score), reverse=True):
        flagged = score >= t
        if y.sum() and flagged[y == 1].mean() >= min_recall:
            return float(t)
    return float(score.min())


def metrics_at(y, score, threshold: float) -> dict:
    y = np.asarray(y).astype(int)
    score = np.asarray(score, dtype=float)
    flag = score >= threshold
    pos = int(y.sum())
    tp = int((flag & (y == 1)).sum())
    fp = int((flag & (y == 0)).sum())
    fn = int((~flag & (y == 1)).sum())
    tn = int((~flag & (y == 0)).sum())
    prevalence = pos / len(y) if len(y) else float("nan")
    ap = float(average_precision_score(y, score)) if 0 < pos < len(y) else float("nan")
    auc = float(roc_auc_score(y, score)) if 0 < pos < len(y) else float("nan")
    return {
        "n": int(len(y)), "positives": pos, "prevalence": round(prevalence, 4),
        "average_precision": round(ap, 4),
        "average_precision_lift": round(ap / prevalence, 3) if pos else float("nan"),
        "roc_auc": round(auc, 4),
        "threshold": round(float(threshold), 6),
        "recall_wasted": round(tp / pos, 4) if pos else float("nan"),
        "precision_wasted": round(tp / (tp + fp), 4) if (tp + fp) else float("nan"),
        "flag_rate": round(float(flag.mean()), 4),
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
    }


def bootstrap_ci(y, score_a, score_b=None, n: int = 2000, seed: int = 0) -> dict:
    """Percentile 90% CI of AP (or of AP_a - AP_b when score_b is given), resampling items."""
    rng = np.random.default_rng(seed)
    y = np.asarray(y)
    a = np.asarray(score_a)
    b = None if score_b is None else np.asarray(score_b)
    vals = []
    for _ in range(n):
        idx = rng.integers(0, len(y), len(y))
        yy = y[idx]
        if yy.sum() == 0 or yy.sum() == len(yy):
            continue
        v = average_precision_score(yy, a[idx])
        if b is not None:
            v -= average_precision_score(yy, b[idx])
        vals.append(v)
    lo, hi = np.percentile(vals, [5, 95])
    return {"ci90_low": round(float(lo), 4), "ci90_high": round(float(hi), 4), "resamples_used": len(vals)}
