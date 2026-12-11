"""T2 Input-output contract test (brief Table 1, row 2)."""
import json
import subprocess
import sys

import pytest

from src.contract import ContractError, check_response
from tests.conftest import ROOT

VALID = {"event_ref": "T2-1", "category": "vegetables", "storage": "fridge", "entry_source": "manual",
         "purchase_date": "2026-12-19", "printed_expiry_date": None, "quantity": 1, "price_rm": 2.5}


def test_t2_valid_served_item_returns_contract_compliant_score(packaged):
    out = packaged.predict(VALID)
    assert check_response(out) == []
    assert out["mode"] == "model" and 0.0 <= out["waste_risk"] <= 1.0
    assert out["use_first_flag"] == (out["waste_risk"] >= out["operating_threshold"])


def test_t2_high_risk_item_always_carries_check_before_use(packaged):
    out = packaged.predict({**VALID, "category": "raw_meat"})
    assert check_response(out) == [] and out["is_high_risk"] and out["check_before_use"]


def test_t2_rules_only_category_is_never_scored(packaged):
    calls = packaged.calls
    out = packaged.predict({**VALID, "category": "seafood"})
    assert check_response(out) == []
    assert out["mode"] == "rules_only" and out["waste_risk"] is None and out["use_first_flag"] is None
    assert packaged.calls == calls


def test_t2_same_request_same_answer(packaged):
    assert packaged.predict(VALID) == packaged.predict(VALID)


INVALID = {
    "unknown_category": {**VALID, "category": "snack"},
    "missing_purchase_date": {k: v for k, v in VALID.items() if k != "purchase_date"},
    "non_iso_date": {**VALID, "purchase_date": "12/09/2026"},
    "impossible_date": {**VALID, "purchase_date": "2026-02-30"},
    "expiry_before_purchase": {**VALID, "printed_expiry_date": "2026-12-01"},
    "zero_quantity": {**VALID, "quantity": 0},
    "boolean_quantity": {**VALID, "quantity": True},
    "negative_price": {**VALID, "price_rm": -4.5},
    "nan_price": {**VALID, "price_rm": float("nan")},
    "personal_field_member_name": {**VALID, "member_name": "Aina Rahman"},
    "blank_storage": {**VALID, "storage": "  "},
    "not_an_object": ["vegetables"],
}


@pytest.mark.parametrize("case", sorted(INVALID))
def test_t2_invalid_input_fails_safely_before_scoring(packaged, case):
    calls = packaged.calls
    with pytest.raises(ContractError) as exc:
        packaged.predict(INVALID[case])
    assert exc.value.violations
    assert packaged.calls == calls, "model must not be called for an invalid request"


def test_t2_invalid_request_cli_exit_code_and_message():
    proc = subprocess.run([sys.executable, "-m", "src.predict", "--request", "examples/invalid_request.json"],
                          cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert proc.returncode == 2
    body = json.loads(proc.stdout)
    assert body["error"] == "ContractError" and len(body["violations"]) >= 5
