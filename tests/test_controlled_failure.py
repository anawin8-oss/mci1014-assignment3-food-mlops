"""T4 Controlled failure test (brief Table 1, row 4).

CF-1 package integrity: one byte is appended to a COPY of model.joblib. The model must not be
     unpickled, and the acceptance gate must return BLOCKED with a G1 diagnostic.
CF-2 malformed input: covered here end-to-end through the CLI (exit 2, nothing scored).
CF-3 dataset identity: a one-character change to a copy of the dataset stops training.
"""
import json
import shutil
import subprocess
import sys

import joblib
import pytest

from src.predict import IntegrityError, PackagedModel
from tests.conftest import ROOT


def test_cf1_tampered_model_is_refused_before_unpickling(tampered_package, monkeypatch):
    loaded = []
    monkeypatch.setattr(joblib, "load", lambda *a, **k: loaded.append(a) or None)
    with pytest.raises(IntegrityError, match="refusing to unpickle"):
        PackagedModel(tampered_package)
    assert loaded == [], "joblib.load must not run on a file with the wrong checksum"


def test_cf1_gate_blocks_tampered_package(tampered_package, tmp_path):
    out = tmp_path / "gate_tampered.json"
    proc = subprocess.run([sys.executable, "-m", "src.gate", "--package", str(tampered_package),
                           "--out", str(out), "--expect", "BLOCKED"],
                          cwd=ROOT, capture_output=True, text=True, timeout=180)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "CONTROLLED FAILURE DETECTED" in proc.stdout
    report = json.loads(out.read_text())
    assert report["verdict"] == "BLOCKED"
    assert report["checks"]["G1 package integrity"]["pass"] is False
    assert "G3 minimum quality" not in report["checks"], "quality must not be computed from an untrusted model"


def test_cf2_malformed_input_is_blocked_end_to_end():
    proc = subprocess.run([sys.executable, "-m", "src.predict", "--request", "examples/invalid_request.json"],
                          cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert proc.returncode == 2
    assert "waste_risk" not in proc.stdout


def test_cf3_changed_dataset_stops_training(cfg, tmp_path):
    from src.train import load_dataset
    bad = tmp_path / "controlled_dataset_v1.1.0.csv"
    shutil.copy2(ROOT / cfg["dataset"]["path"], bad)
    bad.write_text(bad.read_text().replace("Kangkung", "Kangkong", 1))
    changed = {**cfg, "dataset": {**cfg["dataset"], "path": str(bad)}}
    with pytest.raises(SystemExit, match="DATASET IDENTITY FAILURE"):
        load_dataset(changed)
