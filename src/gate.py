"""Model acceptance gate: decides whether a packaged model may go forward to DevOps integration.

    python -m src.gate                                   # strict: exit 0 ACCEPT, 1 BLOCKED
    python -m src.gate --record-only                     # always exit 0 (CI evidence), verdict in the JSON
    python -m src.gate --package <copy> --expect BLOCKED # controlled-failure demo: exit 0 only if blocked

Checks (all independent of the training run - the gate recomputes, it does not trust reports):
  G1 package integrity   model and package files match MANIFEST.json and the registry (else NOT unpickled)
  G2 identity/lineage    dataset, config, split and preprocessing code match the registry; code commit in history
  G3 minimum quality     AQ-1..AQ-4 thresholds from configs/train.yaml, recomputed on the test weeks
  G4 automated tests     every test in the JUnit XML passed (when --junit is given)
Human approval (metadata/approval_log.json) is reported but never granted by the gate.
"""
from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src.common import (CONFIG_PATH, REGISTRY_PATH, git, load_config, read_json, sha256_file,  # noqa: E402
                        sha256_text, utc_now, write_json)
from src.evaluate import metrics_at  # noqa: E402
from src.features import build_features  # noqa: E402
from src.predict import IntegrityError, PackagedModel  # noqa: E402


def check_identity(reg: dict, cfg: dict, manifest: dict) -> dict:
    out = {}
    data_path = ROOT / reg["dataset"]["path"]
    out["dataset_sha256"] = sha256_file(data_path) == reg["dataset"]["sha256"] == cfg["dataset"]["sha256"]
    out["config_sha256"] = sha256_file(CONFIG_PATH) == reg["experiment_run"]["config_sha256"]
    split = read_json(ROOT / "reports" / "split_manifest.json")
    split_sha = sha256_text("|".join(split["development"]["event_ids"]) + "#" + "|".join(split["test"]["event_ids"]))
    out["split_sha256"] = split_sha == reg["experiment_run"]["split_sha256"]
    out["preprocessing_reference_unchanged"] = all(
        sha256_file(ROOT / p) == d for p, d in manifest["preprocessing_reference"].items())
    commit = reg["code"].get("commit")
    try:
        git("merge-base", "--is-ancestor", commit, "HEAD")
        out["code_commit_in_history"] = True
    except Exception:
        out["code_commit_in_history"] = False
    out["training_code_committed_at_run"] = reg["code"].get("uncommitted_changes") is False
    return out


def check_quality(pm: PackagedModel, reg: dict, cfg: dict) -> dict:
    df = pd.read_csv(ROOT / reg["dataset"]["path"], dtype={"printed_expiry_date": str}, keep_default_na=False)
    test_ids = set(read_json(ROOT / "reports" / "split_manifest.json")["test"]["event_ids"])
    t = df[df["event_id"].isin(test_ids)].reset_index(drop=True)
    score = pm.model.predict_proba(build_features(t))[:, 1]
    y = t[cfg["target"]].astype(int).to_numpy()
    m = metrics_at(y, score, pm.threshold)
    hr = (t["category"].isin(cfg["high_risk_categories"])).to_numpy()
    hr_recall = metrics_at(y[hr], score[hr], pm.threshold)["recall_wasted"]
    acc = cfg["acceptance"]
    checks = {
        "AQ-1 average_precision_lift": (m["average_precision_lift"], ">=", acc["min_average_precision_lift"]),
        "AQ-2 recall_wasted": (m["recall_wasted"], ">=", acc["min_recall_wasted"]),
        "AQ-3 flag_rate": (m["flag_rate"], "<=", acc["max_flag_rate"]),
        "AQ-4 high_risk_recall_gap": (round(m["recall_wasted"] - hr_recall, 4), "<=", acc["max_high_risk_recall_gap"]),
    }
    res = {}
    for k, (v, op, lim) in checks.items():
        ok = v >= lim if op == ">=" else v <= lim
        res[k] = {"value": v, "rule": f"{op} {lim}", "pass": bool(ok)}
    res["recomputed_metrics_match_registry"] = {"value": m == reg["metrics"]["test"], "rule": "== registry",
                                                "pass": m == reg["metrics"]["test"]}
    return {"metrics": m, "checks": res}


def check_junit(path: str) -> dict:
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == "testsuite" else list(root)
    total = sum(int(s.get("tests", 0)) for s in suites)
    bad = sum(int(s.get("failures", 0)) + int(s.get("errors", 0)) for s in suites)
    return {"tests": total, "failures_or_errors": bad, "pass": total > 0 and bad == 0}


def evaluate(package_dir: Path, junit: str | None) -> dict:
    cfg = load_config()
    reg = read_json(REGISTRY_PATH)
    report = {"gate": "uffa-waste-risk acceptance gate", "checked_utc": utc_now(),
              "package": str(package_dir.relative_to(ROOT)) if package_dir.is_relative_to(ROOT) else str(package_dir),
              "model": f"{reg['model']['name']}=={reg['model']['version']}", "checks": {}, "reasons": []}
    try:
        pm = PackagedModel(package_dir)
        report["checks"]["G1 package integrity"] = {"pass": True, "model_sha256": pm.sha256}
    except (IntegrityError, FileNotFoundError, KeyError) as exc:
        report["checks"]["G1 package integrity"] = {"pass": False, "detail": str(exc)}
        report["reasons"].append(f"G1 package integrity failed: {exc}. Model was not loaded; G3 not evaluated.")
        pm = None
    ident = check_identity(reg, cfg, read_json(package_dir / "MANIFEST.json")) if (package_dir / "MANIFEST.json").exists() else {}
    report["checks"]["G2 identity and lineage"] = {"pass": bool(ident) and all(ident.values()), **ident}
    if not report["checks"]["G2 identity and lineage"]["pass"]:
        report["reasons"].append(f"G2 identity failed: {[k for k, v in ident.items() if not v]}")
    if pm is not None:
        q = check_quality(pm, reg, cfg)
        ok = all(c["pass"] for c in q["checks"].values())
        report["checks"]["G3 minimum quality"] = {"pass": ok, **q}
        for k, c in q["checks"].items():
            if not c["pass"]:
                report["reasons"].append(f"G3 {k} = {c['value']} violates {c['rule']}")
    if junit:
        j = check_junit(junit)
        report["checks"]["G4 automated tests"] = j
        if not j["pass"]:
            report["reasons"].append(f"G4 {j['failures_or_errors']} test failures/errors")
    approvals = ROOT / "metadata" / "approval_log.json"
    report["human_approval"] = read_json(approvals)[-1] if approvals.exists() else "none recorded (PENDING_OWNER_REVIEW)"
    passed = all(c.get("pass") for c in report["checks"].values()) and "G3 minimum quality" in report["checks"]
    report["verdict"] = "ACCEPT" if passed else "BLOCKED"
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--package", default=None)
    ap.add_argument("--junit", default=None)
    ap.add_argument("--out", default=str(ROOT / "reports" / "acceptance_gate.json"))
    ap.add_argument("--record-only", action="store_true")
    ap.add_argument("--expect", choices=["ACCEPT", "BLOCKED"], default=None)
    a = ap.parse_args(argv)
    reg = read_json(REGISTRY_PATH)
    pkg = Path(a.package).resolve() if a.package else ROOT / reg["package"]["directory"]
    report = evaluate(pkg, a.junit)
    write_json(a.out, report)
    print(f"VERDICT: {report['verdict']}  ({report['model']}, package {report['package']})")
    for r in report["reasons"]:
        print(f"  - {r}")
    if a.expect:
        ok = report["verdict"] == a.expect
        print(f"EXPECTED {a.expect}: {'CONTROLLED FAILURE DETECTED - acceptance blocked' if ok and a.expect == 'BLOCKED' else ('OK' if ok else 'NOT AS EXPECTED')}")
        return 0 if ok else 1
    if a.record_only:
        return 0
    return 0 if report["verdict"] == "ACCEPT" else 1


if __name__ == "__main__":
    sys.exit(main())
