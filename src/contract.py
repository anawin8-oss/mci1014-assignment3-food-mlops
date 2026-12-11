"""Input-output inference contract for uffa-waste-risk.

`CONTRACT` is written into the model package as inference_contract.json; at serving time the
validator reads the packaged copy, so the contract that is shipped is the contract enforced.
Invalid requests raise ContractError BEFORE the model is called (fail safely, nothing scored).
"""
from __future__ import annotations

import math
import re
from datetime import date

CATEGORIES = ["dairy", "bread", "cooked_rice", "leftovers", "raw_meat", "seafood",
              "vegetables", "fruit", "eggs", "dry_goods"]

CONTRACT = {
    "contract_id": "uffa-waste-risk-inference",
    "contract_version": "1.0.0",
    "request": {
        "required": ["category", "storage", "entry_source", "purchase_date", "quantity", "price_rm"],
        "optional": ["event_ref", "printed_expiry_date"],
        "additional_fields": "rejected (prevents personal fields such as member names or card digits reaching the model)",
        "fields": {
            "event_ref": {"type": "string", "max_length": 40, "note": "traceability only, not a feature"},
            "category": {"type": "string", "enum": CATEGORIES},
            "storage": {"type": "string", "enum": ["fridge", "freezer", "pantry"]},
            "entry_source": {"type": "string", "enum": ["receipt_ocr", "manual"],
                             "note": "receipt_ocr items must already be planner-confirmed (A1 H1)"},
            "purchase_date": {"type": "string", "format": "YYYY-MM-DD", "min": "2026-01-01"},
            "printed_expiry_date": {"type": ["string", "null"], "format": "YYYY-MM-DD",
                                    "rule": ">= purchase_date"},
            "quantity": {"type": "number", "exclusive_min": 0, "max": 50},
            "price_rm": {"type": "number", "min": 0, "max": 200},
        },
    },
    "response": {
        "fields": {
            "event_ref": "string or null (echo)",
            "mode": "'model' or 'rules_only'",
            "waste_risk": "number in [0, 1], or null when mode = rules_only",
            "use_first_flag": "boolean, or null when mode = rules_only",
            "risk_band": "'high' | 'normal' | 'not_scored'",
            "is_high_risk": "boolean (from the A2 high-risk list, not from the caller)",
            "check_before_use": "boolean, true for every high-risk item (decided by ARCH-05 rules, echoed here)",
            "operating_threshold": "number",
            "model_name": "string", "model_version": "string", "model_sha256": "string (64 hex)",
            "notice": "string",
        },
        "invariants": [
            "the word 'safe' never appears in any response text (A1 AC-04)",
            "waste_risk is never returned for a rules-only category",
            "the response never contains a date: dates are owned by ARCH-05",
        ],
    },
    "errors": {
        "ContractError": "request rejected before scoring; CLI exit code 2 and JSON {'error', 'violations'}",
        "IntegrityError": "model file checksum differs from manifest/registry; model is NOT unpickled; CLI exit code 3",
    },
}

NOTICE = ("Waste-risk ranking for the use-first list only. It is not a food-safety judgement: "
          "printed dates and the ARCH-05 rules decide the date and the 'Check before use' label.")

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class ContractError(ValueError):
    def __init__(self, violations: list[str]):
        super().__init__("; ".join(violations))
        self.violations = violations


def _parse_date(name, value, violations):
    if not isinstance(value, str) or not _DATE.match(value):
        violations.append(f"{name}: must be a YYYY-MM-DD string")
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        violations.append(f"{name}: not a real calendar date")
        return None


def _number(name, value, violations):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        violations.append(f"{name}: must be a finite number")
        return None
    return float(value)


def validate_request(req, contract: dict = CONTRACT) -> dict:
    """Return a cleaned copy of the request or raise ContractError listing every violation."""
    if not isinstance(req, dict):
        raise ContractError(["request must be a JSON object"])
    spec = contract["request"]
    allowed = set(spec["required"]) | set(spec["optional"])
    v: list[str] = []
    for f in spec["required"]:
        if f not in req or req[f] is None or (isinstance(req[f], str) and not req[f].strip()):
            v.append(f"{f}: required")
    for f in sorted(set(req) - allowed):
        v.append(f"{f}: field not allowed by the contract")
    fields = spec["fields"]
    for f in ("category", "storage", "entry_source"):
        if f in req and req[f] is not None and req[f] not in fields[f]["enum"]:
            v.append(f"{f}: '{req[f]}' not in {fields[f]['enum']}")
    pdate = _parse_date("purchase_date", req["purchase_date"], v) if req.get("purchase_date") else None
    if pdate and pdate < date.fromisoformat(fields["purchase_date"]["min"]):
        v.append("purchase_date: before 2026-01-01")
    edate = None
    if req.get("printed_expiry_date") not in (None, ""):
        edate = _parse_date("printed_expiry_date", req["printed_expiry_date"], v)
        if pdate and edate and edate < pdate:
            v.append("printed_expiry_date: earlier than purchase_date")
    if "quantity" in req and req["quantity"] is not None:
        q = _number("quantity", req["quantity"], v)
        if q is not None and not (0 < q <= fields["quantity"]["max"]):
            v.append("quantity: must be > 0 and <= 50")
    if "price_rm" in req and req["price_rm"] is not None:
        p = _number("price_rm", req["price_rm"], v)
        if p is not None and not (0 <= p <= fields["price_rm"]["max"]):
            v.append("price_rm: must be between 0 and 200")
    ref = req.get("event_ref")
    if ref is not None and (not isinstance(ref, str) or len(ref) > 40):
        v.append("event_ref: must be a string of at most 40 characters")
    if v:
        raise ContractError(v)
    clean = {k: req.get(k) for k in spec["required"] + spec["optional"]}
    clean["printed_expiry_date"] = req.get("printed_expiry_date") or ""
    return clean


def check_response(resp: dict, contract: dict = CONTRACT) -> list[str]:
    """Return a list of response-contract violations (empty list = compliant)."""
    problems = []
    expected = set(contract["response"]["fields"])
    if set(resp) != expected:
        problems.append(f"keys differ: missing {sorted(expected - set(resp))}, extra {sorted(set(resp) - expected)}")
    if resp.get("mode") not in ("model", "rules_only"):
        problems.append("mode invalid")
    if resp.get("mode") == "model":
        r = resp.get("waste_risk")
        if not isinstance(r, float) or not 0.0 <= r <= 1.0:
            problems.append("waste_risk must be a float in [0,1]")
        if not isinstance(resp.get("use_first_flag"), bool):
            problems.append("use_first_flag must be boolean")
        if resp.get("risk_band") not in ("high", "normal"):
            problems.append("risk_band invalid for mode=model")
    if resp.get("mode") == "rules_only":
        if resp.get("waste_risk") is not None or resp.get("use_first_flag") is not None:
            problems.append("rules_only response must not carry a score or flag")
        if resp.get("risk_band") != "not_scored":
            problems.append("risk_band must be not_scored for rules_only")
    if not isinstance(resp.get("is_high_risk"), bool) or not isinstance(resp.get("check_before_use"), bool):
        problems.append("is_high_risk / check_before_use must be boolean")
    if resp.get("is_high_risk") and not resp.get("check_before_use"):
        problems.append("high-risk item must carry check_before_use = true")
    sha = resp.get("model_sha256", "")
    if not (isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{64}", sha)):
        problems.append("model_sha256 must be 64 hex characters")
    text = " ".join(str(x) for x in resp.values()).lower()
    if re.search(r"\bsafe\b", text):
        problems.append("response text contains the word 'safe' (A1 AC-04)")
    return problems
