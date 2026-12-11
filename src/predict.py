"""Clean loading and inference entry point for the packaged uffa-waste-risk model.

    python -m src.predict --request examples/valid_request.json
    python -m src.predict --request examples/invalid_request.json      # exit 2, nothing scored
    python -m src.predict --package <tampered copy> --request ...       # exit 3, model not loaded

The model file is a pickle (joblib). Unpickling runs code, so its SHA-256 is checked against the
package manifest AND the registry record BEFORE it is loaded (A1 QS-05, package integrity).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:          # the pickled baseline class lives in src.models
    sys.path.insert(0, str(ROOT))

import joblib  # noqa: E402
import pandas as pd  # noqa: E402

from src.common import REGISTRY_PATH, read_json, sha256_file  # noqa: E402
from src.contract import NOTICE, ContractError, validate_request  # noqa: E402
from src.features import HIGH_RISK_CATEGORIES, build_features  # noqa: E402


class IntegrityError(RuntimeError):
    pass


class PackagedModel:
    def __init__(self, package_dir: str | Path, registry_path: str | Path = REGISTRY_PATH):
        self.dir = Path(package_dir)
        self.manifest = read_json(self.dir / "MANIFEST.json")
        registry = read_json(registry_path)
        model_file = self.dir / self.manifest["model_file"]
        actual = sha256_file(model_file)
        expected = {"manifest": self.manifest["model_sha256"], "registry": registry["model"]["sha256"]}
        bad = {k: v for k, v in expected.items() if v != actual}
        if bad:
            raise IntegrityError(f"model checksum {actual} does not match {bad}; refusing to unpickle")
        for rel, digest in self.manifest["files"].items():
            if sha256_file(self.dir / rel) != digest:
                raise IntegrityError(f"package file {rel} changed since packaging")
        self.contract = read_json(self.dir / "inference_contract.json")
        self.model = joblib.load(model_file)
        self.sha256 = actual
        self.name = self.manifest["model_name"]
        self.version = self.manifest["model_version"]
        self.threshold = float(self.manifest["operating_threshold"])
        self.rules_only = set(self.manifest["rules_only_categories"])
        self.calls = 0                     # number of times the model was actually invoked

    def predict(self, request: dict) -> dict:
        clean = validate_request(request, self.contract)          # raises before any scoring
        high_risk = clean["category"] in HIGH_RISK_CATEGORIES
        base = {"event_ref": clean.get("event_ref"), "is_high_risk": high_risk,
                "check_before_use": high_risk, "operating_threshold": self.threshold,
                "model_name": self.name, "model_version": self.version,
                "model_sha256": self.sha256, "notice": NOTICE}
        if clean["category"] in self.rules_only:
            return {**base, "mode": "rules_only", "waste_risk": None, "use_first_flag": None,
                    "risk_band": "not_scored"}
        X = build_features(pd.DataFrame([clean]))
        self.calls += 1
        risk = float(self.model.predict_proba(X)[0, 1])
        flag = risk >= self.threshold
        return {**base, "mode": "model", "waste_risk": round(risk, 6), "use_first_flag": bool(flag),
                "risk_band": "high" if flag else "normal"}


def default_package_dir() -> Path:
    reg = read_json(REGISTRY_PATH)
    return ROOT / reg["package"]["directory"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--request", required=True, help="JSON file with one request object or a list")
    ap.add_argument("--package", default=None, help="package directory (default: registry entry)")
    a = ap.parse_args(argv)
    try:
        pm = PackagedModel(a.package or default_package_dir())
    except IntegrityError as exc:
        print(json.dumps({"error": "IntegrityError", "detail": str(exc)}, indent=2))
        return 3
    payload = json.loads(Path(a.request).read_text(encoding="utf-8"))
    items = payload if isinstance(payload, list) else [payload]
    results, code = [], 0
    for item in items:
        try:
            results.append(pm.predict(item))
        except ContractError as exc:
            results.append({"error": "ContractError", "violations": exc.violations})
            code = 2
    print(json.dumps(results if isinstance(payload, list) else results[0], indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
