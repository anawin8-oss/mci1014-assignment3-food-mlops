"""T5 Reproducibility, leakage control and lineage (supports C2.1, C2.2, C1.4)."""
import csv

import pandas as pd

from src.common import read_json
from src.features import FEATURES
from src.train import run
from tests.conftest import ROOT


def test_t5_retraining_reproduces_the_registered_results(cfg, registry):
    s = run(cfg, write=False, allow_dirty=True)
    assert s["split_sha256"] == registry["experiment_run"]["split_sha256"]
    assert s["selected"] == registry["model"]["experiment_id"]
    assert s["experiments"][s["selected"]]["test"] == registry["metrics"]["test"]
    assert s["selected_test_predictions_sha256"] == registry["metrics"]["test_predictions_sha256"]


def test_t5_no_excluded_or_outcome_field_is_a_feature(cfg):
    assert not set(cfg["excluded_fields"]) & set(FEATURES)
    assert cfg["target"] not in FEATURES


def test_t5_split_is_temporal_and_disjoint(cfg):
    split = read_json(ROOT / "reports" / "split_manifest.json")
    dev, test = set(split["development"]["event_ids"]), set(split["test"]["event_ids"])
    assert not dev & test
    df = pd.read_csv(ROOT / cfg["dataset"]["path"], keep_default_na=False)
    assert len(dev | test) == len(df)
    assert df[df.event_id.isin(dev)].purchase_date.max() < df[df.event_id.isin(test)].purchase_date.min()


def test_t5_experiment_log_links_to_registry(registry):
    rows = list(csv.DictReader(open(ROOT / "experiments" / "experiment_runs.csv", encoding="utf-8")))
    run_rows = [r for r in rows if r["run_id"] == registry["experiment_run"]["run_id"]]
    roles = {r["role"]: r for r in run_rows}
    assert {"baseline", "candidate"} <= set(roles)
    assert any(r["status"] == "rejected" and r["reason"] for r in run_rows)
    selected = [r for r in run_rows if r["status"] == "selected"]
    assert len(selected) == 1 and selected[0]["experiment_id"] == registry["model"]["experiment_id"]
    for r in run_rows:
        assert r["dataset_sha256"] == registry["dataset"]["sha256"]
        assert r["code_commit"] == registry["code"]["commit"]
        assert r["config_sha256"] == registry["experiment_run"]["config_sha256"]
