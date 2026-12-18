"""conftest.py:

Shared configuration of the integration tests.

The FATAL handler tests stop the F Prime cFS application, so they are ordered after every
other test of the session. They read the cFS console output, whose path is given with
--cfs-console-log.
"""

from pathlib import Path

import pytest

DEFAULT_CONSOLE_LOG = (
    Path(__file__).resolve().parents[2] / "build-artifacts" / "exe" / "cpu1" / "gds-logs" / "fsw.stdout.log"
)
LAST_MODULE = "test_fatal_handler"


def pytest_addoption(parser):
    """Add the path of the cFS console output"""
    parser.addoption(
        "--cfs-console-log",
        action="store",
        default=str(DEFAULT_CONSOLE_LOG),
        help="File receiving the standard output of core-cpu1",
    )


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(items):
    """Run the tests that stop the F Prime application last, whatever the import mode or the
    order set by another plugin"""
    items.sort(key=lambda item: item.path.stem == LAST_MODULE)


@pytest.fixture
def cfs_console_log(request):
    """Path of the cFS console output; the test fails when it does not exist"""
    path = Path(request.config.getoption("--cfs-console-log"))
    assert path.is_file(), f"cFS console output not found at {path}; pass --cfs-console-log"
    return path
