"""Train, evaluate, select and package the uffa-waste-risk model from configs/train.yaml.

    python -m src.train            # full run: experiments -> selection -> package -> registry
    python -m src.train --check    # re-run in memory and prove the recorded results reproduce

A full run refuses to start when src/ or configs/ have uncommitted edits, so every run is
linked to an exact code commit (pass --allow-dirty only for local experiments; it is recorded).
"""
from __future__ import annotations

import argparse
import csv
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import joblib  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src.common import (CONFIG_PATH, REGISTRY_PATH, code_identity, environment, load_config,  # noqa: E402
                        read_json, sha256_file, sha256_text, utc_now, write_json)
from src.contract import CONTRACT  # noqa: E402
from src.evaluate import bootstrap_ci, metrics_at, operating_threshold  # noqa: E402
from src.features import FEATURES, build_features  # noqa: E402
from src.models import build_model, explain  # noqa: E402

REPORTS = ROOT / "reports"
RUNS_CSV = ROOT / "experiments" / "experiment_runs.csv"
CODE_PATHS = ["src", "configs"]
LEAKAGE_SUSPECT_AP = 0.95


def week_num(week: str) -> int:
    return int(week.split("-W")[1])


def in_range(weeks: pd.Series, rng) -> pd.Series:
    lo, hi = week_num(rng[0]), week_num(rng[1])
    w = weeks.map(week_num)
    return (w >= lo) & (w <= hi)


def load_dataset(cfg: dict) -> pd.DataFrame:
    ds = cfg["dataset"]
    path = ROOT / ds["path"]
    actual = sha256_file(path)
    if actual != ds["sha256"]:
        raise SystemExit(f"DATASET IDENTITY FAILURE: {path.name} sha256 {actual} != config {ds['sha256']}")
    manifest = read_json(ROOT / ds["manifest"])
    if manifest["output"]["sha256"] != actual or manifest["release_id"] != ds["release_id"]:
        raise SystemExit("DATASET IDENTITY FAILURE: file does not match the A2 release manifest")
    if manifest["approval"]["status"] != "approved":
        raise SystemExit("DATASET NOT APPROVED in its A2 manifest")
    df = pd.read_csv(path, dtype={"printed_expiry_date": str}, keep_default_na=False)
    if len(df) != manifest["output"]["rows"]:
        raise SystemExit("row count differs from the A2 manifest")
    return df


def feature_frame(df: pd.DataFrame, extra: list[str]) -> pd.DataFrame:
    X = build_features(df)
    assert (X["has_printed_date"].to_numpy() == df["has_printed_date"].astype(int).to_numpy()).all(), \
        "feature derivation disagrees with the A2 has_printed_date field"
    for col in extra:
        X[col] = df[col].astype(float)
    return X


def make_split(df: pd.DataFrame, cfg: dict) -> dict:
    sp = cfg["split"]
    dev = in_range(df["purchase_week"], sp["development_weeks"])
    test = in_range(df["purchase_week"], sp["test_weeks"])
    assert not (dev & test).any() and (dev | test).all(), "split must partition the dataset"
    assert df.loc[dev, "purchase_date"].max() < df.loc[test, "purchase_date"].min(), \
        "temporal leakage: a development purchase is later than a test purchase"
    folds = []
    for block in sp["cv"]["validation_blocks"]:
        va = in_range(df["purchase_week"], block) & dev
        tr = dev & (df["purchase_week"].map(week_num) < week_num(block[0]))
        folds.append({"validate_weeks": block, "train_idx": np.flatnonzero(tr), "valid_idx": np.flatnonzero(va)})
    ids = {"development": sorted(df.loc[dev, "event_id"]), "test": sorted(df.loc[test, "event_id"])}
    return {"dev": np.flatnonzero(dev), "test": np.flatnonzero(test), "folds": folds, "ids": ids,
            "sha256": sha256_text("|".join(ids["development"]) + "#" + "|".join(ids["test"]))}


def slice_table(frame: pd.DataFrame, score: np.ndarray, threshold: float, y: np.ndarray, rules_only) -> dict:
    groups = {
        "high_risk": frame["is_high_risk"].astype(int) == 1,
        "low_risk": frame["is_high_risk"].astype(int) == 0,
        "served_scope (AI-allowed categories)": ~frame["category"].isin(rules_only),
        "rules_only categories": frame["category"].isin(rules_only),
        "undated (no printed date)": frame["has_printed_date"].astype(int) == 0,
        "dated": frame["has_printed_date"].astype(int) == 1,
    }
    for m in sorted(frame["member_id"].unique()):
        groups[f"member {m}"] = frame["member_id"] == m
    out = {}
    for name, mask in groups.items():
        mask = mask.to_numpy()
        if mask.sum():
            out[name] = metrics_at(y[mask], score[mask], threshold)
    return out


def run_experiment(spec, df, X_all, y, split, cfg):
    seed = cfg["seed"]
    oof = np.full(len(df), np.nan)
    for f in split["folds"]:
        m = build_model(spec, seed).fit(X_all.iloc[f["train_idx"]], y[f["train_idx"]])
        oof[f["valid_idx"]] = m.predict_proba(X_all.iloc[f["valid_idx"]])[:, 1]
    val_idx = np.concatenate([f["valid_idx"] for f in split["folds"]])
    thr = operating_threshold(y[val_idx], oof[val_idx], 0.70)
    dev_metrics = metrics_at(y[val_idx], oof[val_idx], thr)

    model = build_model(spec, seed).fit(X_all.iloc[split["dev"]], y[split["dev"]])
    test_score = model.predict_proba(X_all.iloc[split["test"]])[:, 1]
    test_metrics = metrics_at(y[split["test"]], test_score, thr)
    one = X_all.iloc[split["test"][:1]]
    times = []
    for _ in range(200):
        t0 = time.perf_counter()
        model.predict_proba(one)
        times.append(time.perf_counter() - t0)
    sweep = []
    for target in (0.3, 0.4, 0.5, 0.6, 0.7, 0.8):
        t = operating_threshold(y[val_idx], oof[val_idx], target)
        m = metrics_at(y[val_idx], oof[val_idx], t)
        sweep.append({"target_recall": target, "threshold": m["threshold"], "recall_wasted": m["recall_wasted"],
                      "flag_rate": m["flag_rate"], "precision_wasted": m["precision_wasted"]})
    return {"spec": spec, "model": model, "oof_dev_metrics": dev_metrics, "threshold": thr, "dev_sweep": sweep,
            "test_metrics": test_metrics, "test_score": test_score,
            "latency_ms_median": round(float(np.median(times)) * 1000, 3)}


def select(results: dict, cfg: dict) -> dict:
    base = next(r for r in results.values() if r["spec"]["role"] == "baseline")
    cand = next(r for r in results.values() if r["spec"]["role"] == "candidate")
    margin = cfg["acceptance"]["candidate_must_beat_baseline_dev_ap_by"]
    decisions = {}
    for eid, r in results.items():
        role = r["spec"]["role"]
        ap = r["oof_dev_metrics"]["average_precision"]
        if role == "leakage_probe":
            extra = ", ".join(r["spec"].get("extra_features", []))
            decisions[eid] = ("rejected", f"rejected by design: uses post-outcome field(s) [{extra}] that do not exist "
                                          f"when an item is confirmed; its development AP {ap} shows how leakage "
                                          "inflates results")
        elif ap >= LEAKAGE_SUSPECT_AP:
            decisions[eid] = ("rejected", f"development AP {ap} >= {LEAKAGE_SUSPECT_AP}: leakage suspected")
        elif role == "alternative_candidate":
            decisions[eid] = ("rejected", f"exploratory alternative; development AP {ap} vs baseline "
                                          f"{base['oof_dev_metrics']['average_precision']}; less interpretable")
    gain = round(cand["oof_dev_metrics"]["average_precision"] - base["oof_dev_metrics"]["average_precision"], 4)
    cid = next(k for k, r in results.items() if r is cand)
    bid = next(k for k, r in results.items() if r is base)
    if gain >= margin:
        decisions[cid] = ("selected", f"development AP gain {gain} >= required {margin}")
        decisions[bid] = ("rejected", f"candidate beat it on development AP by {gain}")
        chosen = cid
    else:
        decisions[cid] = ("rejected", f"development AP gain over baseline is {gain}, below the required {margin}; "
                                      "no evidence it ranks wasted items better, and it is harder to explain")
        decisions[bid] = ("selected", "kept as the reference model because the candidate did not beat it; "
                                      "selection is not acceptance - see the quality gate")
        chosen = bid
    return {"selected": chosen, "decisions": decisions, "candidate_dev_ap_gain": gain}


def acceptance(sel: dict, cfg: dict, slices: dict) -> dict:
    acc = cfg["acceptance"]
    tm = sel["test_metrics"]
    hr = slices["high_risk"]["recall_wasted"]
    checks = {
        "AQ-1 average_precision_lift": {"value": tm["average_precision_lift"], "rule": f">= {acc['min_average_precision_lift']}",
                                       "pass": tm["average_precision_lift"] >= acc["min_average_precision_lift"]},
        "AQ-2 recall_wasted": {"value": tm["recall_wasted"], "rule": f">= {acc['min_recall_wasted']}",
                              "pass": tm["recall_wasted"] >= acc["min_recall_wasted"]},
        "AQ-3 flag_rate": {"value": tm["flag_rate"], "rule": f"<= {acc['max_flag_rate']}",
                          "pass": tm["flag_rate"] <= acc["max_flag_rate"]},
        "AQ-4 high_risk_recall_gap": {"value": round(tm["recall_wasted"] - hr, 4),
                                     "rule": f"<= {acc['max_high_risk_recall_gap']}",
                                     "pass": (tm["recall_wasted"] - hr) <= acc["max_high_risk_recall_gap"]},
    }
    return {"checks": checks, "result": "PASS" if all(c["pass"] for c in checks.values()) else "FAIL"}


def capacity_threshold(sweep: list[dict], max_flag_rate: float = 0.40) -> float:
    """Threshold for a usable use-first list: best development recall while flagging <= 40% of items."""
    ok = [s for s in sweep if s["flag_rate"] <= max_flag_rate]
    return max(ok, key=lambda s: s["recall_wasted"])["threshold"] if ok else max(s["threshold"] for s in sweep)


def error_cases(df_test: pd.DataFrame, score: np.ndarray, threshold: float, cap_thr: float, rules_only) -> pd.DataFrame:
    """Every test error at the operating threshold and at a usable list size, ranked by risk."""
    t = df_test.copy()
    t["waste_risk"] = np.round(score, 4)
    t["risk_rank"] = pd.Series(-score).rank(method="min").astype(int).to_numpy()
    t["flagged_at_operating_threshold"] = score >= threshold
    t["flagged_at_usable_list_size"] = score >= cap_thr
    t["served_by_model"] = ~t["category"].isin(rules_only)

    def kind(flag):
        return np.where((t.wasted_before_use == 1) & ~flag, "missed waste (FN)",
                        np.where((t.wasted_before_use == 0) & flag, "needless flag (FP)", "correct"))
    t["error_at_operating_threshold"] = kind(t["flagged_at_operating_threshold"])
    t["error_at_usable_list_size"] = kind(t["flagged_at_usable_list_size"])
    cols = ["event_id", "item_name", "category", "is_high_risk", "storage", "purchase_date", "printed_expiry_date",
            "quantity", "price_rm", "entry_source", "served_by_model", "waste_risk", "risk_rank",
            "wasted_before_use", "discard_reason", "days_to_outcome", "error_at_operating_threshold",
            "error_at_usable_list_size"]
    t = t[(t.error_at_operating_threshold != "correct") | (t.error_at_usable_list_size != "correct")][cols]
    t["_o"] = np.where(t.wasted_before_use == 1, 0, 1)
    return t.sort_values(["_o", "is_high_risk", "risk_rank"], ascending=[True, False, False]).drop(columns="_o")


def run(cfg: dict, write: bool, allow_dirty: bool) -> dict:
    started = utc_now()
    ident = code_identity(CODE_PATHS)
    if write and ident.get("uncommitted_changes") and not allow_dirty:
        raise SystemExit("REFUSED: src/ or configs/ have uncommitted changes. Commit first so the run is "
                         "linked to an exact code commit (or pass --allow-dirty for a scratch run).")
    df = load_dataset(cfg)
    y = df[cfg["target"]].astype(int).to_numpy()
    split = make_split(df, cfg)
    leak_cols = set(cfg["excluded_fields"])
    assert not leak_cols & set(FEATURES), f"excluded field used as a feature: {leak_cols & set(FEATURES)}"

    results = {}
    for spec in cfg["experiments"]:
        X_all = feature_frame(df, spec.get("extra_features", []))
        results[spec["id"]] = run_experiment(spec, df, X_all, y, split, cfg)

    decision = select(results, cfg)
    sel = results[decision["selected"]]
    rules_only = cfg["rules_only_categories"]
    df_test = df.iloc[split["test"]].reset_index(drop=True)
    y_test = y[split["test"]]
    slices = {eid: slice_table(df_test, r["test_score"], r["threshold"], y_test, rules_only)
              for eid, r in results.items() if r["spec"]["role"] in ("baseline", "candidate")}
    gate = acceptance(sel, cfg, slices[decision["selected"]])
    base_id = next(k for k, r in results.items() if r["spec"]["role"] == "baseline")
    cand_id = next(k for k, r in results.items() if r["spec"]["role"] == "candidate")
    ci = {
        "selected_test_ap": bootstrap_ci(y_test, sel["test_score"], n=cfg["metrics"]["bootstrap_resamples"],
                                         seed=cfg["seed"]),
        "candidate_minus_baseline_test_ap": bootstrap_ci(y_test, results[cand_id]["test_score"],
                                                         results[base_id]["test_score"],
                                                         n=cfg["metrics"]["bootstrap_resamples"], seed=cfg["seed"]),
    }
    pred_sha = sha256_text(",".join(f"{s:.6f}" for s in sel["test_score"]))
    summary = {
        "split_sha256": split["sha256"],
        "experiments": {eid: {"role": r["spec"]["role"], "model": r["spec"]["model"],
                              "dev_oof": r["oof_dev_metrics"], "test": r["test_metrics"],
                              "latency_ms_median": r["latency_ms_median"],
                              "status": decision["decisions"][eid][0], "reason": decision["decisions"][eid][1]}
                        for eid, r in results.items()},
        "selected": decision["selected"], "candidate_dev_ap_gain": decision["candidate_dev_ap_gain"],
        "acceptance": gate, "bootstrap": ci, "selected_test_predictions_sha256": pred_sha,
    }
    if not write:
        return summary

    finished = utc_now()
    run_id = f"RUN-{finished.replace('-', '').replace(':', '').replace('+0000', 'Z')[:15]}-{(ident['commit'] or 'nogit')[:7]}"
    pkg = cfg["package"]
    pdir = ROOT / pkg["directory"]
    if pdir.exists():
        shutil.rmtree(pdir)
    pdir.mkdir(parents=True)
    joblib.dump(sel["model"], pdir / "model.joblib")
    write_json(pdir / "inference_contract.json", CONTRACT)
    shutil.copy2(ROOT / "requirements.txt", pdir / "requirements.txt")
    env = environment()
    write_json(pdir / "environment.json", env)
    files = {p.name: sha256_file(p) for p in sorted(pdir.iterdir())}
    model_sha = files["model.joblib"]
    manifest = {
        "model_name": pkg["model_name"], "model_version": pkg["model_version"],
        "model_file": "model.joblib", "model_sha256": model_sha, "serialization": "joblib (pickle) - verify before load",
        "selected_experiment": decision["selected"], "model_kind": sel["spec"]["model"],
        "operating_threshold": sel["threshold"], "rules_only_categories": rules_only,
        "preprocessing_reference": {p: sha256_file(ROOT / p) for p in ["src/features.py", "src/models.py", "src/contract.py"]},
        "files": files, "built_utc": finished, "run_id": run_id,
    }
    write_json(pdir / "MANIFEST.json", manifest)
    size_kb = round((pdir / "model.joblib").stat().st_size / 1024, 2)

    cfg_sha = sha256_file(CONFIG_PATH)
    registry = {
        "model": {"name": pkg["model_name"], "version": pkg["model_version"], "sha256": model_sha,
                  "kind": sel["spec"]["model"], "experiment_id": decision["selected"], "size_kb": size_kb},
        "package": {"directory": pkg["directory"], "manifest_sha256": sha256_file(pdir / "MANIFEST.json"),
                    "inference_contract": f"{pkg['directory']}/inference_contract.json",
                    "contract_version": CONTRACT["contract_version"], "dependencies": "requirements.txt",
                    "requirements_sha256": sha256_file(ROOT / "requirements.txt")},
        "experiment_run": {"run_id": run_id, "started_utc": started, "finished_utc": finished,
                           "runs_csv": "experiments/experiment_runs.csv", "config": "configs/train.yaml",
                           "config_sha256": cfg_sha, "seed": cfg["seed"], "split_sha256": split["sha256"],
                           "reports": "reports/"},
        "dataset": {"release_id": cfg["dataset"]["release_id"], "path": cfg["dataset"]["path"],
                    "sha256": cfg["dataset"]["sha256"], "source_repository": cfg["dataset"]["source_repository"],
                    "source_commit": cfg["dataset"]["source_commit"], "synthetic": True},
        "code": {**ident, "paths_checked": CODE_PATHS,
                 "note": "commit of the training code; the artifacts are committed in a later commit"},
        "environment": env,
        "metrics": {"primary": "average_precision", "test": sel["test_metrics"], "dev_oof": sel["oof_dev_metrics"],
                    "test_predictions_sha256": pred_sha},
        "quality_gate": gate,
        "lifecycle_state": "candidate_for_devops_integration" if gate["result"] == "PASS" else "rejected_by_quality_gate",
        "approval": {"status": "PENDING_OWNER_REVIEW", "approval_authority": "S3 App maintainer with S1 Household grocery planner",
                     "decided_by": None, "decided_utc": None, "decision": None,
                     "record": "metadata/approval_log.json (written by python -m src.approve)"},
        "owner": {"model_owner": "S3 App maintainer - Anawin Chorungreang (KCA26006)",
                  "data_owner": "S1 Household grocery planner"},
        "model_card": "docs/model_card.md",
    }
    write_json(REGISTRY_PATH, registry)
    write_json(ROOT / "metadata" / "model_registry.json", {
        "model_name": pkg["model_name"],
        "entries": [{"experiment_id": eid, "role": s["role"], "model": s["model"], "status": s["status"],
                     "reason": s["reason"], "run_id": run_id,
                     "packaged_version": pkg["model_version"] if eid == decision["selected"] else None}
                    for eid, s in summary["experiments"].items()],
        "current_candidate": {"version": pkg["model_version"], "sha256": model_sha,
                              "lifecycle_state": registry["lifecycle_state"], "approval": "PENDING_OWNER_REVIEW"},
    })

    REPORTS.mkdir(exist_ok=True)
    write_json(REPORTS / "split_manifest.json", {
        "method": cfg["split"]["method"], "sha256": split["sha256"],
        "development": {"weeks": cfg["split"]["development_weeks"], "rows": len(split["dev"]),
                        "positives": int(y[split["dev"]].sum()), "event_ids": split["ids"]["development"]},
        "test": {"weeks": cfg["split"]["test_weeks"], "rows": len(split["test"]),
                 "positives": int(y[split["test"]].sum()), "event_ids": split["ids"]["test"]},
        "cv_folds": [{"validate_weeks": f["validate_weeks"], "train_rows": len(f["train_idx"]),
                      "valid_rows": len(f["valid_idx"]), "valid_positives": int(y[f["valid_idx"]].sum())}
                     for f in split["folds"]],
        "leakage_controls": ["development purchases all precede test purchases (asserted)",
                             "forward-chaining CV: each fold trains only on earlier weeks",
                             "outcome fields excluded (configs/train.yaml excluded_fields, asserted)",
                             "threshold chosen on development out-of-fold scores only",
                             "test weeks scored once with the frozen threshold"],
    })
    write_json(REPORTS / "experiment_results.json", {"run_id": run_id, **summary})
    write_json(REPORTS / "slice_analysis.json", {"run_id": run_id, "slices": slices})
    write_json(REPORTS / "threshold_sweep_dev.json", {
        "note": "development out-of-fold scores; recall of wasted items vs share of all items flagged",
        **{eid: r["dev_sweep"] for eid, r in results.items()}})
    write_json(REPORTS / "model_explanations.json",
               {eid: explain(r["model"]) for eid, r in results.items()})
    write_json(REPORTS / "latency_and_size.json", {
        eid: {"latency_ms_median_single_item": r["latency_ms_median"],
              "model_size_kb": round(len(joblib_bytes(r["model"])) / 1024, 2)} for eid, r in results.items()})
    cap = capacity_threshold(sel["dev_sweep"])
    error_cases(df_test, sel["test_score"], sel["threshold"], cap, rules_only).to_csv(
        REPORTS / "error_analysis.csv", index=False, lineterminator="\n")
    write_json(REPORTS / "usable_list_size_check.json", {
        "note": "the selected model at a usable list size (threshold from development, flag rate <= 0.40); "
                "diagnostic only - the pre-set operating rule (recall >= 0.70) is what the gate uses",
        "threshold": cap,
        **{eid: metrics_at(y_test, r["test_score"], capacity_threshold(r["dev_sweep"]))
           for eid, r in results.items() if r["spec"]["role"] in ("baseline", "candidate")}})

    RUNS_CSV.parent.mkdir(parents=True, exist_ok=True)
    new_file = not RUNS_CSV.exists()
    with open(RUNS_CSV, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        if new_file:
            w.writerow(["run_id", "experiment_id", "role", "model", "status", "reason", "dev_oof_average_precision",
                        "dev_oof_recall_wasted", "operating_threshold", "test_average_precision", "test_recall_wasted",
                        "test_flag_rate", "seed", "config_sha256", "dataset_release", "dataset_sha256",
                        "split_sha256", "code_commit", "uncommitted_changes", "started_utc", "finished_utc",
                        "artifact_location"])
        for eid, r in results.items():
            st, why = decision["decisions"][eid]
            w.writerow([run_id, eid, r["spec"]["role"], r["spec"]["model"], st, why,
                        r["oof_dev_metrics"]["average_precision"], r["oof_dev_metrics"]["recall_wasted"],
                        round(r["threshold"], 6), r["test_metrics"]["average_precision"],
                        r["test_metrics"]["recall_wasted"], r["test_metrics"]["flag_rate"], cfg["seed"], cfg_sha,
                        cfg["dataset"]["release_id"], cfg["dataset"]["sha256"], split["sha256"], ident["commit"],
                        ident["uncommitted_changes"], started, finished,
                        pkg["directory"] if eid == decision["selected"] else "not packaged (reports/experiment_results.json)"])
    return {"run_id": run_id, **summary}


def joblib_bytes(model) -> bytes:
    import io
    buf = io.BytesIO()
    joblib.dump(model, buf)
    return buf.getvalue()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="re-run and compare with the registry; writes nothing")
    ap.add_argument("--allow-dirty", action="store_true")
    a = ap.parse_args(argv)
    cfg = load_config()
    if a.check:
        reg = read_json(REGISTRY_PATH)
        s = run(cfg, write=False, allow_dirty=True)
        same = {
            "config_sha256": sha256_file(CONFIG_PATH) == reg["experiment_run"]["config_sha256"],
            "split_sha256": s["split_sha256"] == reg["experiment_run"]["split_sha256"],
            "selected_experiment": s["selected"] == reg["model"]["experiment_id"],
            "test_metrics": s["experiments"][s["selected"]]["test"] == reg["metrics"]["test"],
            "test_predictions_sha256": s["selected_test_predictions_sha256"] == reg["metrics"]["test_predictions_sha256"],
            "quality_gate": s["acceptance"]["result"] == reg["quality_gate"]["result"],
        }
        for k, v in same.items():
            print(f"  {k:<26} {'MATCH' if v else 'DIFFERENT'}")
        ok = all(same.values())
        print("REPRODUCIBILITY CHECK PASSED" if ok else "REPRODUCIBILITY CHECK FAILED")
        return 0 if ok else 1
    s = run(cfg, write=True, allow_dirty=a.allow_dirty)
    print(f"run_id: {s['run_id']}")
    for eid, e in s["experiments"].items():
        print(f"  {eid} {e['role']:<22} dev AP {e['dev_oof']['average_precision']:.3f}  "
              f"test AP {e['test']['average_precision']:.3f}  recall {e['test']['recall_wasted']:.2f}  "
              f"flags {e['test']['flag_rate']:.2f}  -> {e['status'].upper()}")
    print(f"selected: {s['selected']}   quality gate: {s['acceptance']['result']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
