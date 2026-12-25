# Readiness recommendation: uffa-waste-risk 1.0.0 → DevOps integration

## Decision: **NO-GO** (for the model). The MLOps pipeline itself is ready to reuse.

**Recommended by:** S3 App maintainer (model owner). **Decision authority:** S3 with S1 co-signing (recorded in `metadata/approval_log.json`).
**Evidence state:** run `RUN-20261211T084212-8ec64bc`, model SHA-256 `0b2906c4…f63e`, gate result `reports/acceptance_gate.json`.

### Why NO-GO

| Evidence | Finding |
|---|---|
| Model comparison | The candidate (logistic regression) did **not** beat the baseline: development AP 0.195 vs 0.216. On test it was worse in 90% of bootstrap resamples. It is rejected |
| Minimum quality (G3) | The best available model (the category baseline) fails AQ-1 (AP lift 1.18 < 1.20) and AQ-3 (flags 97% of items > 60%). Its AP interval (0.16–0.41) includes chance (0.22) |
| Usable list size | Flagging about 22% of items catches 1 of 13 wasted items, which is below chance |
| Critical class | All 6 wasted high-risk items are missed at a usable list size; cooked rice is ranked 31st of 60 |
| Stability (post-hoc check) | Category waste rates swing between periods (bread 4/22 → 5/7, dairy 8/27 → 0/9). The item mix (category PSI 0.052) and the overall waste rate (19.4% → 21.7%, p = 0.71) did not change detectably, so the failure is not caused by different food in the test weeks. Category is not a stable predictor at this sample size. This check ran after the test result and changed no threshold or verdict (`reports/posthoc_drift_dev_vs_test.json`) |
| Data | 230 synthetic events from one household; 13 wasted items in the test weeks |
| What did pass | Package identity, clean loading in a new process, input-output contract, integrity controlled failure, reproducibility (`src.train --check`), lineage. The engineering works; the model does not earn a place |

**What the decision rests on.** AQ-1 is a near miss (lift 1.18 against 1.20; the AP interval corresponds to a lift of about 0.75 to 1.88), so on its own it could have gone either way. The NO-GO does **not** rest on that 0.02. It rests on AQ-3, which is not close (97% of items flagged against a 60% cap), and on the usable-list result (1 of 13 wasted items caught). In champion/challenger terms: the challenger (EXP-02) is rejected for no practical benefit, the baseline fails the acceptance gate, so nothing is promoted and the rules-only list stays the champion.

Integrating this model would add a component that looks informative but is not. It would push needless flags onto members and teach them to ignore the list. That is the A1 over-reliance harm, and it buys no waste reduction. The A1 design already has the right fallback: ARCH-05 rules plus the FIFO list (ADR-001, option A kept as fallback).

### Unresolved risks

1. The real household log may show the same lack of signal. The A2 data card already notes that waste is driven by behaviour ("forgot") as much as by shelf life.
2. Member-level error cannot be measured with this volume (one member has 5 test rows).
3. A pickle artifact ties serving to scikit-learn 1.9.1. A future move to a portable format (for example a JSON rate table for this baseline) should be considered.

### Conditions that must ALL be met before a new version can be put forward

| # | Condition | How it is checked |
|---|---|---|
| C1 | Retrain on the **real** household log once it holds **at least 60 wasted events** (about 22 weeks at the synthetic rate of 2.7 per week; the count decides, not the calendar), published as an approved A2 release | A2 manifest `approval.status = approved`; `src/train.py` identity check |
| C2 | Add prediction-time features from the A1 causes: "same item already in stock" (duplicate purchase) and re-scoring when an item is opened | New config version; leakage assertions still pass |
| C3 | Pass AQ-1 to AQ-4 **unchanged** on a temporal test block (thresholds may not be lowered to fit a model) | `python -m src.gate` returns ACCEPT |
| C4 | Every member has at least 15 test rows, and member precision differs by less than 0.15 | Slice report |
| C5 | **Shadow mode** (scores logged, not shown) until the log holds **at least 30 wasted items in the AI-allowed categories**, and never less than four weeks (about 16 weeks at the synthetic rate of 1.9 per week; four weeks alone gives only about 11). Stop rule: if the flag rate stays above 60% for two weeks in a row, S3 ends the trial and the list stays rules-only | ARCH-08 report reviewed by S3 (H4); owner S3 |
| C6 | S3 + S1 record the decision with `src/approve.py` | `metadata/approval_log.json` |

### What is approved now

The **pipeline** (config → training with identity checks → package → registry → gate → approval record) is ready to be wired into CI/CD as the promotion gate for future versions. `python -m src.gate` already exits 1 on BLOCKED, so a later DevOps stage can use it to stop promotion as it stands.
