import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))


@pytest.fixture
def profiles_root():
    """
        the repo's own profiles/, which double as fixtures.
    """
    return ROOT / "profiles"


@pytest.fixture
def ncs_tsv():
    return (ROOT / "tests" / "fixtures" / "ncs.tsv").read_text(encoding="utf-8")


@pytest.fixture
def write_profile(tmp_path):
    """
        write an ad-hoc source profile and return its path.
    """

    def _write(body, name="probe.toml", kind="sources"):
        directory = tmp_path / kind
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / name
        path.write_text(body, encoding="utf-8")
        return path

    return _write
