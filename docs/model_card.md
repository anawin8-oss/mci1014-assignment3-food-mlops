# Model card: uffa-waste-risk 1.0.0

| | |
|---|---|
| **Model** | `uffa-waste-risk` version **1.0.0**, experiment EXP-01 (category waste-rate baseline) |
| **Artifact** | `models/uffa-waste-risk/1.0.0/model.joblib`, SHA-256 `0b2906c4941501095af426c943531b710aa0ce578ecaf3d201b534586086f63e` (0.55 KB) |
| **Package** | `MANIFEST.json` (file checksums, preprocessing reference), `inference_contract.json` (contract 1.0.0), `requirements.txt`, `environment.json` |
| **Registry** | `metadata/selected_model.json`: run `RUN-20261211T084212-8ec64bc`, code commit `8ec64bc`, dataset `UFFA-FE-v1.1.0` (`6c56a226…6ad1`), config `6a9433ee…037d`, split `51c8ee07…9de4`, seed 20261218 |
| **Owner** | S3 App maintainer: Anawin Chorungreang (KCA26006). Data owner: S1 Household grocery planner |
| **Approval authority** | S3 together with S1 (A2 contract `change_approval_rule`). Recorded with `python -m src.approve` in `metadata/approval_log.json` |
| **Status** | **Rejected by the acceptance gate** (G3 minimum quality: AQ-1 and AQ-3 fail). Lifecycle `rejected_by_quality_gate`. Recommended owner decision: **NO-GO** for DevOps integration (`docs/readiness_recommendation.md`) |

## Intended use

Rank newly confirmed food items on the household's use-first list (A1 US-01, AC-01) by their estimated chance of being wasted before use. It is used only for the 5 AI-allowed categories (vegetables, cooked rice, dairy, bread, raw meat), for **this one household**, and only as an ordering hint shown next to the ARCH-05 rule date.

## Out-of-scope use

- Deciding whether food is fit to eat, or replacing a printed date. ARCH-05 owns dates and the "Check before use" label.
- Seafood, dry goods, eggs, fruit and leftovers. These are rules-only: the contract returns `mode = rules_only` with no score.
- Any other household, shop or market analysis. Scoring or comparing household members. Marketing. Automatic buying or discarding.

## Performance (test weeks 2026-W39 to W43: 60 items, 13 wasted, prevalence 0.217)

| Metric | Baseline EXP-01 (packaged) | Candidate EXP-02 (rejected) | Gate rule |
|---|---|---|---|
| Average precision (primary) | 0.256 (90% CI 0.163–0.407) | 0.212 | |
| AP lift (AQ-1) | **1.18** ✗ | 0.98 | ≥ 1.20 |
| ROC-AUC | 0.547 | 0.494 | |
| Recall of wasted items (AQ-2) | 1.00 ✓ | 1.00 | ≥ 0.70 |
| Flag rate (AQ-3) | **0.97** ✗ | 0.88 | ≤ 0.60 |
| High-risk recall gap (AQ-4) | 0.00 ✓ | 0.00 | ≤ 0.20 |
| Development out-of-fold AP | 0.216 (prevalence 0.198) | 0.195 | candidate must beat baseline by 0.02 |
| Latency, one item (median) | 0.42 ms | 5.1 ms | (`reports/latency_and_size.json`) |

The candidate's test AP was lower than the baseline's in 90% of bootstrap resamples (difference CI −0.086 to −0.005). To reach 70% recall, the baseline has to flag 97% of items, so the list stops ranking anything. At a usable list size (about 22% flagged) it catches **1 of 13** wasted items (`reports/usable_list_size_check.json`).

## Limitations

1. **No reliable signal in this data.** Category waste rates are not stable: development → test, bread went 4/22 → 5/7, dairy 8/27 → 0/9, cooked rice 4/26 → 4/12. A post-hoc check (`tools/posthoc_drift_check.py`, run after the test result and changing nothing) found no detectable change in the item mix (category PSI 0.052, inside the range random re-splits produce) or in the overall waste rate (19.4% → 21.7%, Fisher p = 0.71). So the test weeks did not hold different food; category is simply not a stable predictor at this sample size. With ten categories compared, the bread p-value of 0.016 is not proof of drift.
2. **Synthetic data.** In the A2 generator, waste depends mostly on a random draw of consumption speed. So performance here says little about the real household, in either direction.
3. **Small test set.** With 13 wasted items, one item moves recall by 0.077. Member slices have 5 to 20 rows.
4. **Missing prediction-time signals.** The model has no "same item already in stock" feature (the A1 duplicate-bread cause) and does not re-score after opening.
5. **Pickle artifact.** It must be loaded with scikit-learn 1.9.1. The checksum is verified before unpickling.

## Human oversight

- H1: the planner confirms every item before it can be scored (A1).
- The score is only an ordering hint. A member decides use, discard or "still good" (H2). High-risk items always carry `check_before_use = true` from the rules.
- H4: the maintainer reviews the weekly ARCH-08 report. Any category with a "spoiled earlier than estimated" rate above 10% goes rules-only (A1 AC-08).
- `src/approve.py` will not record GO or CONDITIONAL GO while the gate says BLOCKED. Overriding the gate means building a new version and running the gate again.

## Ethical considerations

See `docs/governance_ethics.md`. In short: a weak ranking that is shown with confidence harms in two ways. It buries high-risk cooked rice that is later wasted (ranked 31st of 60), and it floods the list with milk that was in fact used (alert fatigue, A1 over-reliance harm). The fairness slice shows needless flags fall unevenly across members (precision 0.06 for one member, 0.32 for another).
