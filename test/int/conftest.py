"""conftest.py:

Shared configuration of the integration tests.

The FATAL handler tests stop the F Prime cFS application, so they are ordered after every
other test of the session. The ES restart tests and the CfsSysLog tests stop and start it
again, so they come just before. All three read the cFS console output, whose path is given with --cfs-console-log.
"""

import sys
from pathlib import Path

import pytest

# cfs_support.py is imported by the test modules, whatever the import mode
sys.path.insert(0, str(Path(__file__).resolve().parent))

DEFAULT_CONSOLE_LOG = (
    Path(__file__).resolve().parents[2] / "build-artifacts" / "exe" / "cpu1" / "gds-logs" / "fsw.stdout.log"
)
# Modules run after all the others, in this order
LAST_MODULES = ("test_es_restart", "test_cfs_syslog", "test_fatal_handler")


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
    items.sort(key=lambda item: LAST_MODULES.index(item.path.stem) + 1 if item.path.stem in LAST_MODULES else 0)


@pytest.fixture(scope="session")
def cfs_console_log(request):
    """Path of the cFS console output; the test fails when it does not exist"""
    path = Path(request.config.getoption("--cfs-console-log"))
    assert path.is_file(), f"cFS console output not found at {path}; pass --cfs-console-log"
    return path
