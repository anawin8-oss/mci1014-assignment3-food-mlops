"""Run the complete automated quality gate and write machine-readable evidence to reports/.

    python tools/run_quality_gate.py

Works the same on Windows, macOS, Linux, Colab and GitHub Actions. Each step has an EXPECTED
exit code; the script fails (exit 1) only if a step does not behave as expected. The acceptance
verdict for the packaged model is recorded, not hidden: see reports/acceptance_gate.json.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
PY = sys.executable


def step(name, cmd, expect, out_file=None):
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    if out_file:
        (REPORTS / out_file).write_text(proc.stdout + (("\n[stderr]\n" + proc.stderr) if proc.stderr.strip() else ""),
                                        encoding="utf-8")
    ok = proc.returncode == expect
    print(f"[{'OK' if ok else 'UNEXPECTED'}] {name}: exit {proc.returncode} (expected {expect})")
    return {"step": name, "command": " ".join(Path(c).name if i == 0 else c for i, c in enumerate(cmd)),
            "exit_code": proc.returncode, "expected_exit_code": expect, "as_expected": ok, "output": out_file}


def main() -> int:
    REPORTS.mkdir(exist_ok=True)
    results = [
        step("Reproducibility: retrain and compare with registry", [PY, "-m", "src.train", "--check"], 0,
             "reproducibility_check.txt"),
        step("Automated tests (T1-T5, CF-1..CF-3)", [PY, "-m", "pytest", "-v", "-p", "no:cacheprovider",
                                                      "--junitxml=reports/pytest-junit.xml"], 0, "pytest_output.txt"),
        step("Clean inference: valid request", [PY, "-m", "src.predict", "--request", "examples/valid_request.json"],
             0, "inference_valid.json"),
        step("Clean inference: batch incl. rules-only item",
             [PY, "-m", "src.predict", "--request", "examples/batch_requests.json"], 0, "inference_batch.json"),
        step("Controlled failure: malformed request is rejected",
             [PY, "-m", "src.predict", "--request", "examples/invalid_request.json"], 2,
             "controlled_failure_invalid_request.json"),
    ]
    with tempfile.TemporaryDirectory() as tmp:
        reg = json.loads((ROOT / "metadata" / "selected_model.json").read_text())
        bad = Path(tmp) / "tampered_package"
        shutil.copytree(ROOT / reg["package"]["directory"], bad)
        with open(bad / "model.joblib", "ab") as f:
            f.write(b"\x00")
        results.append(step("Controlled failure: tampered model blocks acceptance",
                            [PY, "-m", "src.gate", "--package", str(bad), "--expect", "BLOCKED",
                             "--out", "reports/controlled_failure_tampered_gate.json"], 0,
                            "controlled_failure_tampered_gate.txt"))
    results.append(step("Acceptance gate on the packaged model (verdict recorded)",
                        [PY, "-m", "src.gate", "--junit", "reports/pytest-junit.xml", "--record-only"], 0,
                        "acceptance_gate.txt"))
    verdict = json.loads((REPORTS / "acceptance_gate.json").read_text())["verdict"]
    summary = {"finished_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
               "all_steps_as_expected": all(r["as_expected"] for r in results),
               "model_acceptance_verdict": verdict, "steps": results}
    (REPORTS / "quality_gate_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"\nMODEL ACCEPTANCE VERDICT: {verdict}   (details: reports/acceptance_gate.json)")
    print("QUALITY GATE STEPS: " + ("ALL AS EXPECTED" if summary["all_steps_as_expected"] else "SOME UNEXPECTED"))
    return 0 if summary["all_steps_as_expected"] else 1


if __name__ == "__main__":
    sys.exit(main())
