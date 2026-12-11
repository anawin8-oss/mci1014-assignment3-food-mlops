# 1. MLOps objective and experiment plan (brief §3.1)

**Application:** Use-First Food Assistant (Assignment 1). **Engine:** ARCH-06 "Shelf-life and Quantity Model", waste-risk part.
**Approved dataset:** `UFFA-FE-v1.1.0` from Assignment 2 (230 labelled events, SHA-256 `6c56a226…6ad1`, approved 2026-11-10 under CR-001, repo commit `31dbce8`). The file is copied unchanged into `data/`. `src/train.py` refuses to run if its checksum differs from `configs/train.yaml` or from the A2 manifest.

## 1.1 The exact AI-supported decision

A1 **US-01 / AC-01**: every evening the planner and members see a *use-first list*. The model's job is narrow. When an item is confirmed into the inventory (A1 H1), it estimates the probability that the item will be **wasted before use** (`wasted_before_use`, the A2 label: spoiled, expired or forgot). Items with a high risk are moved up the list.

What the model does **not** decide (A1 ADR-001, "rules guard the AI"):
- Dates and the "Check before use" label stay with **ARCH-05 Safety Rule Engine**. The model never outputs a date and never says "safe".
- Categories with fewer than 20 events (seafood, dry goods, eggs, fruit, leftovers) stay **rules-only** (A2 data card §4). The model returns `mode = rules_only` with no score.
- Nothing is bought, eaten or thrown away automatically.

## 1.2 Prediction task, success and failure criteria, constraints

| Item | Definition |
|---|---|
| Task | Binary classification at confirmation time: P(`wasted_before_use` = 1) |
| Inputs | Only fields known at confirmation: category, storage, entry source, purchase date, printed expiry date (optional), quantity, price. `is_high_risk` is derived from the A2 list, never taken from the caller |
| Excluded | Every outcome field (outcome, discard reason, outcome date, days to outcome, days open to outcome) and `opened_date` (leakage). `member_id` is excluded to avoid per-person profiling (A2 CR-002); it is used only for the fairness slice. `item_name` and `unit` are excluded as duplicates of category. Full list with reasons: `configs/train.yaml → excluded_fields` |
| Success (all must hold on the test weeks) | AQ-1 AP lift ≥ 1.20 (AP ÷ prevalence) · AQ-2 recall of wasted items ≥ 0.70 · AQ-3 flag rate ≤ 0.60 · AQ-4 high-risk recall no more than 0.20 below overall |
| Failure | Any AQ check fails → the acceptance gate returns **BLOCKED** and the model cannot be approved for integration (`src/approve.py` refuses GO) |
| Candidate adoption | The candidate replaces the baseline only if its development AP beats the baseline by ≥ 0.02 |
| Operating constraints | Runs on a phone-class device or a small household server: single-item latency well under 100 ms, model file under 5 MB, no network, no GPU. It must be explainable to the planner in one sentence, and it must not need personal identifiers |

**Why these thresholds.** The label is 80:20, so accuracy is meaningless: always saying "used" scores 80%. AP lift says whether the ranking beats chance. Recall ≥ 0.70 matches the A1 value target (catch most items that would be wasted). Flag rate ≤ 0.60 keeps the list usable: if most items are flagged, the list stops telling anyone anything, and A1 names over-reliance and alert fatigue as harms. AQ-4 protects the critical class, because wasted high-risk food is also a food-safety problem. **All four were written into `configs/train.yaml` and committed (commit `7e30cff`) before the test weeks were scored.**

## 1.3 Baseline and candidate

| | Baseline (EXP-01) | Candidate (EXP-02) |
|---|---|---|
| Model | Household's own waste rate per category, smoothed toward the overall rate (k = 2) | Logistic regression on one-hot category/storage/entry source plus 5 scaled numeric features, `class_weight = balanced`, C = 0.5 |
| Why | What a careful planner could do with a spreadsheet. Any ML model must beat it | The simplest learnable model that can use printed-date distance, storage and quantity together. Coefficients can be explained |

Two further runs are kept as rejected evidence. **EXP-03** is a random forest, an exploratory alternative. **EXP-04** is a *leakage probe*: the candidate plus `days_to_outcome`, rejected by design to show what leakage does to the numbers.

## 1.4 Split and leakage control

- **Temporal split by purchase week** (`configs/train.yaml → split`). Development is 2026-W27 to W38 (170 rows, 33 wasted). Test is 2026-W39 to W43 (60 rows, 13 wasted), scored **once**. A random split would let the model learn from items bought after the ones it is tested on. That is not how the app is used: it always predicts forward.
- **Forward-chaining CV inside development.** Three folds validate on W33–34, W35–36 and W37–38, each training only on earlier weeks. Out-of-fold scores are used for model selection and for choosing the operating threshold.
- Asserted in code (`src/train.py → make_split`): the split partitions the data; every development purchase is earlier than every test purchase; no excluded field is a feature. The split is fingerprinted (`split_sha256`) and its event IDs are listed in `reports/split_manifest.json`.

## 1.5 Seed and determinism

Seed **20261218** is used by the random forest (EXP-03) and the 2000 bootstrap resamples. The baseline is deterministic (counting). The logistic regression uses the `lbfgs` solver, which is deterministic for fixed data. `python -m src.train --check` re-runs everything and confirms identical metrics and identical test predictions (`test_predictions_sha256`).

## 1.6 Metrics

- **Primary: average precision (PR-AUC) for the wasted class.** It does not depend on a threshold and it reflects the imbalance.
- **Problem-critical: recall of wasted items and flag rate** at the operating threshold. The threshold is the highest score that gives development out-of-fold recall ≥ 0.70.
- **Slices:** high-risk vs low-risk (critical class), served scope vs rules-only, dated vs undated, and each pseudonymised member (fairness).
- **Uncertainty:** 90% bootstrap intervals for the selected model's test AP and for the candidate-minus-baseline difference.
