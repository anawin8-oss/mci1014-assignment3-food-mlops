import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.common import REGISTRY_PATH, load_config, read_json  # noqa: E402


@pytest.fixture(scope="session")
def cfg():
    return load_config()


@pytest.fixture(scope="session")
def registry():
    return read_json(REGISTRY_PATH)


@pytest.fixture(scope="session")
def package_dir(registry):
    return ROOT / registry["package"]["directory"]


@pytest.fixture(scope="session")
def packaged(package_dir):
    from src.predict import PackagedModel
    return PackagedModel(package_dir)


@pytest.fixture()
def tampered_package(package_dir, tmp_path):
    """A copy of the package whose model file has one extra byte (simulated corruption/tampering)."""
    dst = tmp_path / "tampered_package"
    shutil.copytree(package_dir, dst)
    with open(dst / "model.joblib", "ab") as f:
        f.write(b"\x00")
    return dst
