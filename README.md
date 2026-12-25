# MCI1014 Assignment 3: Minimum viable MLOps engine for the Use-First Food Assistant

**Student:** Anawin Chorungreang A/L E Phwan (KCA26006). **Session:** 2026/2027 I. **Course:** MCI1014 AI in Software Engineering.
**Builds on:** A1 proposal (https://github.com/anawin8-oss/mci1014-assignment1-food-waste) and the A2 controlled dataset `UFFA-FE-v1.1.0` (https://github.com/anawin8-oss/mci1014-assignment2-food-dataops, commit `31dbce8`).

The repository trains, compares, packages and gates the **waste-risk** part of ARCH-06. When an item is confirmed into the household inventory, the model estimates how likely it is to be wasted before use, so the use-first list can show it earlier (A1 US-01, AC-01). Dates and food-safety labels stay with the ARCH-05 rule engine.

> **Result in one line:** the candidate (logistic regression) did not beat the category waste-rate baseline. The baseline then **failed** the minimum quality gate, whose thresholds were fixed before testing. Recommendation: **NO-GO** for DevOps integration of this model version. The MLOps pipeline itself (identity, package, contract, tests, gate, approval record) works and is ready for the next version. See `docs/readiness_recommendation.md`.
>
> The data is **synthetic** (A2). No real personal data is included.

## Repository map (brief Table 3 → this repository)

| Brief item | Here |
|---|---|
| README.md | this file |
| configs/train.yaml | `configs/train.yaml`: dataset, split, seed, features, excluded fields, experiments, metrics, acceptance thresholds, package name and version |
| notebooks/mlops_engine.ipynb and/or src/train.py | `notebooks/mlops_engine.ipynb` (clean-run notebook) + `src/train.py` (training, evaluation, selection, packaging, registry) |
| src/predict.py | `src/predict.py`: checksum-verified loading and contract-checked inference (CLI and `PackagedModel` class) |
| tests/ | `tests/`: 31 tests, T1 loading, T2 contract, T3 minimum quality, T4 controlled failures CF-1..CF-3, T5 reproducibility and lineage |
| experiments/experiment_runs.csv | `experiments/experiment_runs.csv`: every run and experiment, with status, reason, metrics, seed, config/dataset/split hashes, code commit, timestamps, artifact location |
| metadata/selected_model.json | `metadata/selected_model.json` (registry record) + `metadata/model_registry.json` (all experiments) |
| models/model-version/ | `models/uffa-waste-risk/1.0.0/`: `model.joblib`, `MANIFEST.json`, `inference_contract.json`, `requirements.txt`, `environment.json` |
| docs/model_card.md | `docs/model_card.md` |
| docs/traceability.csv | `docs/traceability.csv` (MT-01..MT-13: objective → risk → control → test → evidence) |
| docs/ai_use_declaration.md | `docs/ai_use_declaration.md` |
| requirements.txt | `requirements.txt` (exact pins) |
| (extra) experiment plan | `docs/experiment_plan.md`: brief §3.1 |
| (extra) governance and ethics | `docs/governance_ethics.md`: brief §3.6.1–3.6.3 |
| (extra) readiness recommendation | `docs/readiness_recommendation.md`: one page, brief §3.6.5 |
| (extra) acceptance gate and approval | `src/gate.py` (G1 integrity, G2 lineage, G3 quality, G4 tests), `src/approve.py` (human decision record) |
| (extra) one-command evidence run | `tools/run_quality_gate.py` → `reports/` |
| (extra) post-hoc shift check (Week 11 method) | `tools/posthoc_drift_check.py` → `reports/posthoc_drift_dev_vs_test.json` (needs `pip install scipy`; run after the test result, changes nothing) |
| (extra) copy of the approved dataset | `data/controlled_dataset_v1.1.0.csv` + its A2 manifest and fairness report |
| (extra) CI | `.github/workflows/mlops-gate.yml` (optional in the brief; runs the same script) |

## Clean-run guide (Windows, macOS, Linux; Python 3.12 or 3.13)

```bash
git clone https://github.com/anawin8-oss/mci1014-assignment3-food-mlops.git
cd mci1014-assignment3-food-mlops
python -m venv .venv
# Windows: .venv\Scripts\activate        macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

# 1. Retrain and re-evaluate all experiments in memory; compare with the registry (writes nothing)
python -m src.train --check

# 2. Run the complete automated quality gate (tests + clean inference + controlled failures + verdict)
python tools/run_quality_gate.py

# 3. Clean inference in a new process
python -m src.predict --request examples/valid_request.json        # exit 0, contract-compliant score
python -m src.predict --request examples/batch_requests.json       # includes a rules-only item (no score)
python -m src.predict --request examples/invalid_request.json      # exit 2, ContractError, nothing scored

# 4. Acceptance gate on the packaged model (strict: exit 1 when BLOCKED)
python -m src.gate
```

**Expected:** step 1 prints `REPRODUCIBILITY CHECK PASSED`. Step 2 prints `QUALITY GATE STEPS: ALL AS EXPECTED` and `MODEL ACCEPTANCE VERDICT: BLOCKED`, with AQ-1 and AQ-3 as the reasons. Step 4 exits 1.

**Colab:** open `notebooks/mlops_engine.ipynb` and choose *Runtime → Restart session and run all*. It clones this repository, installs the pins and runs the same commands. Set `COMMIT` in the first cell to check out the submitted commit.

**Retraining (maintainer only):** commit any change to `src/` or `configs/` first, then run `python -m src.train`. Training refuses to run on uncommitted code, so each run is tied to a commit. It appends to `experiments/experiment_runs.csv`, rebuilds the package and registry, and must be followed by `python tools/run_quality_gate.py` and a commit.

**Recording the owner decision (human step):** `python -m src.approve --decision NO-GO --by "S3 App maintainer (Anawin)" --co-signed "S1 Household grocery planner" --reason "..."`. GO or CONDITIONAL GO is refused while the gate says BLOCKED.

> Windows note: `.gitattributes` forces LF line endings, so checksums match on every OS. Do not open and re-save the CSV in Excel.

## Pipeline

```
data/controlled_dataset_v1.1.0.csv ──(SHA-256 = config = A2 manifest, approved?)──► src/train.py
   temporal split W27–W38 / W39–W43 ─► forward-chaining CV (3 folds) ─► EXP-01..04
   ─► selection (candidate must beat baseline dev AP by 0.02) ─► operating threshold (dev recall ≥ 0.70)
   ─► test weeks scored once ─► package models/uffa-waste-risk/1.0.0 + registry + reports + runs CSV
src/gate.py: G1 integrity → G2 lineage → G3 AQ-1..AQ-4 (recomputed) → G4 JUnit ─► ACCEPT / BLOCKED
src/approve.py: S3 + S1 decision (GO refused when BLOCKED) ─► metadata/approval_log.json
```

## Where the rubric criteria are evidenced

| Criterion | Evidence |
|---|---|
| C1.1 Objective and experiment strategy | `docs/experiment_plan.md`, `configs/train.yaml`, `reports/split_manifest.json` |
| C1.2 Evaluation and critical analysis | `reports/experiment_results.json`, `slice_analysis.json`, `threshold_sweep_dev.json`, `usable_list_size_check.json`, `error_analysis.csv`, `model_explanations.json` |
| C1.3 Selection and trade-offs | `experiments/experiment_runs.csv` (status and reason), `reports/latency_and_size.json`, report §5 |
| C1.4 Lifecycle and integration design | `models/uffa-waste-risk/1.0.0/`, `metadata/selected_model.json`, `docs/model_card.md`, `src/gate.py`, `src/approve.py` |
| C1.5 Readiness recommendation | `docs/readiness_recommendation.md`, `reports/acceptance_gate.json` |
| C2.1 Reproducible workflow | `src/train.py` (`--check`), notebook, `reports/reproducibility_check.txt` |
| C2.2 Package and clean inference | T1 tests, `reports/inference_*.json` |
| C2.3 Quality gate and controlled failure | `tests/`, `reports/pytest-junit.xml`, `reports/controlled_failure_*`, `reports/quality_gate_summary.json` |
| C4.1 Governance | `docs/governance_ethics.md` §3.1, §3.4 |
| C4.2 Harm, fairness, oversight | `docs/governance_ethics.md` §3.2–3.3, member and high-risk slices |
| C4.3 Transparency and AI use | `docs/ai_use_declaration.md`, approval log, failed runs kept in the runs CSV |
