"""T3 Minimum model-quality test (brief Table 1, row 3).

The packaged model is re-scored on the frozen test weeks and every threshold in
configs/train.yaml `acceptance` is evaluated. The test then checks that the verdict is enforced:
a model that misses a threshold must be recorded as rejected and must be BLOCKED by the gate.
The measured values are attached to the JUnit XML (record_property) as machine-readable evidence.
"""
import subprocess
import sys

import pandas as pd

from src.common import read_json
from src.evaluate import metrics_at
from src.features import build_features
from src.train import acceptance
from tests.conftest import ROOT


def _test_weeks(registry):
    df = pd.read_csv(ROOT / registry["dataset"]["path"], dtype={"printed_expiry_date": str}, keep_default_na=False)
    ids = set(read_json(ROOT / "reports" / "split_manifest.json")["test"]["event_ids"])
    return df[df.event_id.isin(ids)].reset_index(drop=True)


def test_t3_recorded_quality_recomputes_from_the_package(packaged, registry):
    t = _test_weeks(registry)
    score = packaged.model.predict_proba(build_features(t))[:, 1]
    m = metrics_at(t.wasted_before_use.to_numpy(), score, packaged.threshold)
    assert m == registry["metrics"]["test"]


def test_t3_minimum_quality_threshold_verdict_is_enforced(packaged, registry, cfg, record_property):
    t = _test_weeks(registry)
    score = packaged.model.predict_proba(build_features(t))[:, 1]
    y = t.wasted_before_use.to_numpy()
    overall = metrics_at(y, score, packaged.threshold)
    hr = t.category.isin(cfg["high_risk_categories"]).to_numpy()
    slices = {"high_risk": metrics_at(y[hr], score[hr], packaged.threshold)}
    verdict = acceptance({"test_metrics": overall}, cfg, slices)
    for name, c in verdict["checks"].items():
        record_property(name, f"{c['value']} {c['rule']} -> {'PASS' if c['pass'] else 'FAIL'}")
    record_property("minimum_quality_verdict", verdict["result"])

    assert verdict == registry["quality_gate"], "registry must hold the verdict that the thresholds produce"
    gate = subprocess.run([sys.executable, "-m", "src.gate", "--out", str(ROOT / "reports" / "_t3_gate.json")],
                          cwd=ROOT, capture_output=True, text=True, timeout=180)
    (ROOT / "reports" / "_t3_gate.json").unlink(missing_ok=True)
    if verdict["result"] == "PASS":
        assert registry["lifecycle_state"] != "rejected_by_quality_gate"
    else:
        assert registry["lifecycle_state"] in ("rejected_by_quality_gate", "rejected_for_devops_integration")
        assert registry["approval"]["decision"] in (None, "NO-GO")
        assert gate.returncode == 1 and "VERDICT: BLOCKED" in gate.stdout, gate.stdout + gate.stderr


def test_t3_acceptance_rules_on_known_cases(cfg):
    good = {"average_precision_lift": 2.0, "recall_wasted": 0.8, "flag_rate": 0.4}
    assert acceptance({"test_metrics": good}, cfg, {"high_risk": {"recall_wasted": 0.75}})["result"] == "PASS"
    for key, bad_value in [("average_precision_lift", 1.1), ("recall_wasted", 0.5), ("flag_rate", 0.9)]:
        m = {**good, key: bad_value}
        assert acceptance({"test_metrics": m}, cfg, {"high_risk": {"recall_wasted": 0.75}})["result"] == "FAIL"
    assert acceptance({"test_metrics": good}, cfg, {"high_risk": {"recall_wasted": 0.5}})["result"] == "FAIL"
