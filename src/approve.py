"""Record the accountable owner's decision on the packaged model (human step - never automated).

    python -m src.approve --decision NO-GO --by "S3 App maintainer (Anawin)" --co-signed "S1 grocery planner" \
        --reason "..."

Appends to metadata/approval_log.json and updates the approval block in metadata/selected_model.json.
GO is refused while the acceptance gate verdict is BLOCKED (a person cannot approve a blocked model alone;
an override needs a new model version and a new gate run).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.common import REGISTRY_PATH, read_json, utc_now, write_json  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--decision", required=True, choices=["GO", "CONDITIONAL GO", "NO-GO"])
    ap.add_argument("--by", required=True)
    ap.add_argument("--co-signed", default=None)
    ap.add_argument("--reason", required=True)
    a = ap.parse_args(argv)
    gate_path = ROOT / "reports" / "acceptance_gate.json"
    if not gate_path.exists():
        print("REFUSED: run python -m src.gate first")
        return 1
    gate = read_json(gate_path)
    if a.decision != "NO-GO" and gate["verdict"] != "ACCEPT":
        print(f"REFUSED: gate verdict is {gate['verdict']}; only NO-GO can be recorded for this version")
        return 1
    reg = read_json(REGISTRY_PATH)
    entry = {"model": f"{reg['model']['name']}=={reg['model']['version']}", "model_sha256": reg["model"]["sha256"],
             "decision": a.decision, "decided_by": a.by, "co_signed_by": a.co_signed, "reason": a.reason,
             "gate_verdict": gate["verdict"], "gate_checked_utc": gate["checked_utc"], "decided_utc": utc_now()}
    log_path = ROOT / "metadata" / "approval_log.json"
    log = read_json(log_path) if log_path.exists() else []
    log.append(entry)
    write_json(log_path, log)
    reg["approval"].update({"status": "DECIDED", "decision": a.decision, "decided_by": a.by,
                            "decided_utc": entry["decided_utc"]})
    if a.decision == "NO-GO":
        reg["lifecycle_state"] = "rejected_for_devops_integration"
    write_json(REGISTRY_PATH, reg)
    print(f"Recorded: {a.decision} by {a.by}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
