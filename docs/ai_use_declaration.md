# Generative AI use declaration (MCI1014 Assignment 3)

**Author and accountable owner:** Anawin Chorungreang A/L E Phwan (KCA26006). I make the approval decision, I submit the work, and I am responsible for it.
**AI tool:** Claude (Anthropic), used through the Claude app with access to my course folder: model `claude-opus-5-5` (P1, P3) and `claude-opus-5-6` (P2, in my Week 11 study chat).
**Rule followed:** brief instruction 6 and §3.6.4. Every prompt is listed below. Every adopted output is justified, with what was checked and what was changed or rejected. Without this declaration the submission would receive 0.

## 1. Prompt log

| # | Date | Prompt | Purpose | AI output |
|---|---|---|---|---|
| P1 | 2026-12-11 | "Go through Assignment 3 and start doing them. If there are materials from class or lab needed, let me know." […] *The rest of the same message was about how this declaration should be written. No output came from it, and it did not change this log.* | Have the AI read the brief and build the assignment | The AI read the brief, my A1 and A2 repositories and the Weeks 8–10 lab material, then produced this whole repository: config, code, tests, notebook, the experiment runs and their results, the package, the registry and all docs in `docs/` |

| P2 | 2026-12-25 | "Just downloaded week 11 materials, start going through them and making note for me, student to understand them, make sure to explain any jargons or hard to understand terms in plain language on the side. Do the lab exercise as well. Any material/knowledge could be useful for assignment 3, make sure transfer the knowledge to the \"Assignment 3\" chat." | Week 11 study notes and labs, and what applies to Assignment 3 | A handoff note: a post-hoc development-vs-test shift check (script and results), a latency mismatch found in the model card, suggested wording for conditions C1 and C5 and for the NO-GO argument |
| P3 | 2026-12-25 | "So I just went through week 11 materials and have made a MD file in the Assignment 3 folder, Check it whether it would be useful for this assignment. Now give me step-by-step on what's the next steps you mentioned there" | Check the handoff and plan the remaining steps | The AI re-ran the shift script and confirmed its numbers, added it as `tools/posthoc_drift_check.py`, corrected the model card latency, rewrote C1 and C5, added the post-hoc check and the "what the decision rests on" paragraph to the readiness recommendation, and gave me a step list |

*Prompts used for the report and later changes are added as P4 onwards.*

## 2. Outputs: adoption, verification and changes

| # | Output | Decision | How it was verified | Known limits |
|---|---|---|---|---|
| O1 | Experiment plan and `configs/train.yaml` (task, temporal split, metrics, thresholds AQ-1..AQ-4) | Adopted | The thresholds were committed (commit `7e30cff`) **before** the test weeks were scored; `git log` shows this order. The task and label match my A1 US-01/AC-01 and the A2 label definition | The thresholds are judgement calls, explained in `docs/experiment_plan.md` §1.2 |
| O2 | Code in `src/` (features, models, contract, train, predict, gate, approve) | Adopted | 31 automated tests; `src.train --check` reproduces the registered predictions exactly | Written by the AI. I still need to read it line by line (§3) |
| O3 | Experiment results: baseline selected, candidate rejected, gate BLOCKED | Adopted **as measured** | The numbers come only from the scripts (`reports/`, `experiments/experiment_runs.csv`). No result was edited by hand, and thresholds were not changed after the result was seen | Synthetic data; 13 wasted items in the test weeks |
| O4 | Package, registry, model card | Adopted | Checksums agree across file, manifest, registry and model card (test T1) | Approval is left PENDING for my own decision |
| O5 | Governance and ethics analysis, readiness recommendation (NO-GO) | Adopted after review | Every figure is traced to a report file | The conditions C1–C6 are my commitments for a future version |
| O6 | This declaration | Adopted | Checked against the session | — |
| O7 | Post-hoc shift check (`tools/posthoc_drift_check.py`, `reports/posthoc_drift_dev_vs_test.json`), new C1/C5 wording, NO-GO argument, latency fix | Adopted | The script was re-run on the repository and gave the same numbers; latency now matches `reports/latency_and_size.json` | Run **after** the test result was known; labelled post-hoc; no threshold or verdict changed. Category p-values are not corrected for ten comparisons |

**Revised by the AI before adoption (visible in git history):**
- The first error analysis listed only errors at the operating threshold. That hid the real failure, because the baseline flags 97% of items there. The analysis was extended to a usable list size (commit "Error analysis: …").
- The leakage probe's first rejection text said its score was "implausibly high". The measured AP (0.258) was not that high, so the reason was rewritten to state what the run actually showed.
- All three full runs are kept in `experiments/experiment_runs.csv`. Each later run followed a code change that did not touch the model: `RUN-…-97ad6bc` added the extra error-analysis reports, and `RUN-…-8ec64bc` (the registered run) fixed a missing-folder bug and added the docs. All three gave identical metrics and the same model checksum (`0b2906c4…`).

- The model card first gave single-item latency as 0.13 ms and 2.3 ms. Those came from an earlier run, not the registered one; corrected to 0.42 ms and 5.1 ms on 25 Dec.

**Not adopted:** *(add any AI suggestion you decide against)*

## 3. What I verified myself (tick before submitting)

- [x ] Cloned the repository on my own PC, followed the README clean-run guide, and `python tools/run_quality_gate.py` printed "ALL AS EXPECTED".
- [ x] Ran the notebook in Colab with *Restart session and run all*.
- [ ] Read `src/train.py`, `src/predict.py` and `src/gate.py`, and can explain the split, the threshold rule and the integrity check.
- [ ] Checked the A1 IDs used (US-01, AC-01, AC-04, AC-08, R-01, QS-03, QS-04, QS-05, ARCH-05/06/08, ADR-001) against my A1 report.
- [x ] Agree with the NO-GO recommendation and recorded my own decision with `python -m src.approve`.
- [ ] Every prompt used for the report is added to §1.
