"""Known-answer test of `unchanged`, the one check function of the TblPrmDb system test plan.

    python3 -m pytest test/system/TblPrmDb/checks
"""
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "stimulus"))

from test_plan import unchanged  # noqa: E402


def judged(values):
    rows = [SimpleNamespace(value=value) for value in values]
    history = SimpleNamespace(window=SimpleNamespace(channel=lambda name: rows if name == "c" else []))
    return unchanged("c")(history)[0]


def test_constant_samples_pass():
    assert judged([10, 10, 10])


def test_changing_samples_fail():
    assert not judged([10, 10, 15])


def test_no_samples_fail():
    assert not judged([])


def test_other_channel_is_not_judged():
    rows = [SimpleNamespace(value=10)]
    history = SimpleNamespace(window=SimpleNamespace(channel=lambda name: rows if name == "other" else []))
    assert not unchanged("c")(history)[0]
