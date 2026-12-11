"""T1 Clean model-loading test (brief Table 1, row 1)."""
import json
import subprocess
import sys

from src.common import sha256_file
from src.contract import check_response
from tests.conftest import ROOT


def test_t1_model_loads_and_predicts_in_a_new_process(registry):
    """The packaged model is loaded by a separate Python process that shares no state with pytest."""
    proc = subprocess.run([sys.executable, "-m", "src.predict", "--request", "examples/valid_request.json"],
                          cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert check_response(out) == []
    assert out["model_sha256"] == registry["model"]["sha256"]
    assert out["model_version"] == registry["model"]["version"]


def test_t1_package_identity_agrees_everywhere(registry, package_dir):
    manifest = json.loads((package_dir / "MANIFEST.json").read_text())
    actual = sha256_file(package_dir / "model.joblib")
    assert actual == manifest["model_sha256"] == registry["model"]["sha256"]
    assert manifest["model_version"] == registry["model"]["version"]
    assert sha256_file(package_dir / "MANIFEST.json") == registry["package"]["manifest_sha256"]
    assert sha256_file(ROOT / "requirements.txt") == registry["package"]["requirements_sha256"]
    for rel, digest in manifest["files"].items():
        assert sha256_file(package_dir / rel) == digest, rel
    card = (ROOT / "docs" / "model_card.md").read_text(encoding="utf-8")
    assert registry["model"]["version"] in card and registry["model"]["sha256"] in card


def test_t1_batch_requests_in_new_process():
    proc = subprocess.run([sys.executable, "-m", "src.predict", "--request", "examples/batch_requests.json"],
                          cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    outs = json.loads(proc.stdout)
    assert [o["mode"] for o in outs] == ["model", "model", "rules_only"]
    assert all(check_response(o) == [] for o in outs)
