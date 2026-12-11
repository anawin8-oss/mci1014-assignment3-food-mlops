# 3. Responsible MLOps: governance and ethics (brief §3.6)

## 3.1 Governance and ethics table

| Duty | Decision for uffa-waste-risk | Enforced by | Evidence |
|---|---|---|---|
| **Permitted use** | Use-first ordering for one household, 5 AI-allowed categories only. No member scoring, no marketing, no other households (A2 data scope §2) | Contract `rules_only` mode; `member_id` is excluded from features; the contract rejects extra fields | `tests/test_contract.py` (rules-only never scored; `member_name` rejected) |
| **Privacy and minimisation** | The request carries no name, card digits, store or member ID. The response holds no personal data | Contract: `additional_fields` rejected | T2 `personal_field_member_name` case |
| **Security / integrity** | The model is a pickle, and unpickling runs code. It is loaded only after its SHA-256 matches both the manifest and the registry | `src/predict.py → PackagedModel`; gate G1 | CF-1 tests; `reports/controlled_failure_tampered_gate.json` |
| **Data identity** | Train only on the approved A2 release; a changed file stops training | `src/train.py → load_dataset` (checksum, manifest, approval status) | CF-3 test |
| **Reproducibility** | Every run is linked to a committed code version, config, split and seed. Re-running gives identical predictions | Dirty-tree refusal; `--check`; T5 | `experiments/experiment_runs.csv`, registry |
| **Ownership** | Model owner: **S3 App maintainer (Anawin)**. Data owner: **S1 Household grocery planner** | Registry `owner` block, model card | `metadata/selected_model.json` |
| **Approval authority** | S3 decides with S1 co-signing. A person records the decision; the gate never approves | `src/approve.py` refuses GO/CONDITIONAL GO when the gate verdict is BLOCKED | `metadata/approval_log.json` |
| **Safety** | The model never outputs a date or the word "safe". High-risk items always carry `check_before_use` | Contract invariants; `check_response` | T2 tests |
| **Transparency** | The model card states the real status (rejected) and the failed checks. The AI use is declared | Model card, AI-use declaration | `docs/model_card.md`, `docs/ai_use_declaration.md` |

## 3.2 Material critical-class and fairness concern (project evidence)

**Critical class: wasted high-risk food.** On the test weeks, 6 high-risk items were wasted: 4 cooked rice and 2 leftover curry. The baseline gives cooked rice a risk of 0.157, which ranks it 31st of 60. Development weeks had a low cooked-rice waste rate (0.15), but the test weeks' rate was 0.33. At a usable list size (top ~22%), **all 6 wasted high-risk items are missed** (`reports/error_analysis.csv`). At the pre-set operating threshold they are caught only because 100% of high-risk items are flagged (`reports/slice_analysis.json`), which carries no information.
*Mitigation already in the design:* ARCH-05 labels every high-risk item "Check before use" with a conservative rule date, whatever the model says. So the harm of this miss is waste, not unsafe eating. It does show that the model adds nothing for the critical class.

**Representation across members (fairness).** The model never sees `member_id`, but needless flags still fall unevenly. Items logged by member `Mdc6f5a52` have a precision of 0.06 (17 flags for 1 wasted item). For member `M1a202cae` it is 0.32. The least-represented member (`M2c15e85b`, 9.1% of all events) has only 5 test rows, so their error **cannot be measured** at all. Members who throw away little would learn to ignore a list that keeps flagging their items, so the tool would serve them worse.

## 3.3 Foreseeable harm, misuse and the human-oversight rule

| Harm or misuse | How it could happen | Control |
|---|---|---|
| Waste the tool was meant to stop | Weak ranking buries items that will spoil (bread ranked 20th, cooked rice 31st) | Gate blocks the model (AQ-1, AQ-3); A1 non-AI fallback stays in use |
| Alert fatigue and over-reliance (A1 harm) | 97% of items flagged; members stop reading the list, *including* rule-based high-risk warnings | AQ-3 flag-rate cap; flags only for AI-allowed categories |
| Reading a low risk as "it keeps longer" | A member sees "normal risk" on cooked rice and eats it late | No dates and no "safe" wording in the response; the notice text; ARCH-05 rule date shown alongside |
| Misuse: comparing members ("who wastes most") | Joining scores back to member IDs | `member_id` is never a feature or an output; the fairness report goes to S3 only (A2 §3 access rule) |
| Tampered or swapped model file | Pickle replaced on the device | Checksum before load (G1, CF-1) |

**Human-oversight rule (binding):** the score may only change the *order* of the use-first list. It can never change a date, the "Check before use" label, a shopping quantity or an inventory status. A person (H2) makes every use or discard decision. If any category's "spoiled earlier than estimated" rate is above 10% in the weekly ARCH-08 report, that category is switched to rules-only within 24 hours (A1 AC-08), and S3 records it.

## 3.4 Response when a critical rule is violated

| Trigger | Immediate response | Owner | Time limit |
|---|---|---|---|
| Gate verdict BLOCKED (any of G1–G4) | Version is not integrated; the previous approved state (rules-only, no model) stays live | Automatic; S3 informed | Immediately |
| Checksum mismatch on a device (G1) | Do not load; fall back to rules-only; investigate the source of the file; rebuild from the registry | S3 | Same day |
| Spoiled-early rate > 10% for a category | Category switched to rules-only; S1 told | Automatic + S3 | 24 hours (A1 AC-08) |
| A response contains a date or "safe", or scores a rules-only category | Treated as a contract breach: disable the model and reopen the contract tests | S3 | Same day |
| Member data reaches the model or the logs | Contain and delete, rotate the pseudonym salt, tell the affected members (A2 data card §5) | S3 → S1 → members | 24 h / 72 h |
| Someone wants to override a BLOCKED verdict | Not allowed for this version. Needs a new version, a new run, a new gate result and an S3 + S1 decision | S3 + S1 | Next cycle |
