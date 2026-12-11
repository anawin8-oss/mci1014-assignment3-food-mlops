"""Shared helpers: paths, hashing, config loading, git identity and JSON output."""
from __future__ import annotations

import hashlib
import json
import platform
import subprocess
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "configs" / "train.yaml"
REGISTRY_PATH = ROOT / "metadata" / "selected_model.json"


def sha256_file(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_config(path: str | Path = CONFIG_PATH) -> dict:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def write_json(path: str | Path, obj) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, sort_keys=False, default=str) + "\n", encoding="utf-8")


def read_json(path: str | Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def git(*args: str) -> str:
    out = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip())
    return out.stdout.strip()


def code_identity(paths: list[str]) -> dict:
    """Commit of the code that produced a run, and whether the given paths had uncommitted edits."""
    try:
        commit = git("rev-parse", "HEAD")
        dirty = bool(git("status", "--porcelain", "--", *paths))
    except Exception as exc:  # not a git checkout (e.g. a downloaded ZIP)
        return {"commit": None, "uncommitted_changes": None, "note": f"git unavailable: {exc}"}
    return {"commit": commit, "uncommitted_changes": dirty}


def environment() -> dict:
    pkgs = ["scikit-learn", "pandas", "numpy", "joblib", "PyYAML"]
    return {"python": platform.python_version(), "platform": platform.platform(),
            **{p: version(p) for p in pkgs}}
