"""test_fatal_handler.py:

Integration tests of FPrimeCfs.CfsFatalHandler in the reference deployment.

FPrimeApp.fatalTrigger.TRIGGER_FATAL raises a FATAL event on the command dispatcher task, a
child task of the FPRIME_APP cFS application. The tests check, on the cFS console output and
the process table, that ES deletes FPRIME_APP and that the cFS process and the RAW_COMMANDER
application keep running.

These tests stop the F Prime application: conftest.py orders them last, and the cFS system
must be restarted before another test session.
"""

import re
import subprocess
import time

import pytest

TRIGGER = "FPrimeApp.fatalTrigger"
CFS_PROCESS = "core-cpu1"
APP = "FPRIME_APP"
OTHER_APP = "RAW_COMMANDER"

# CFS_FATAL_HANDLER_EXIT_DELAY_MS of CfsFatalHandler.fpp, in seconds
EXIT_DELAY_S = 1.0
# Tolerance of a delay measured from console timestamps: they are cFE time, kept by a clock
# other than the one that times OS_TaskDelay (a 1.000 s delay was measured as 0.99995 s)
DELAY_TOLERANCE_S = 0.05
# CFE_PLATFORM_ES_APP_SCAN_RATE (1000 ms) times CFE_PLATFORM_ES_APP_KILL_TIMEOUT (5 scans),
# plus the exit delay and a 4 s margin
EXIT_TIMEOUT_S = 10.0
# RAW_COMMANDER sends one echo command every 10 s; two periods plus a 5 s margin
OTHER_APP_TIMEOUT_S = 25.0
# Time allowed for a command response that must not come
SILENCE_S = 5.0

TIMESTAMP = re.compile(r"(\d{4})-(\d{3})-(\d{2}):(\d{2}):(\d{2})\.(\d{5})")

# State shared by the tests of this module: the FATAL is commanded once
state = {}


def cfs_pids():
    """Process identifiers of the running cFS processes"""
    result = subprocess.run(["pgrep", "-x", CFS_PROCESS], capture_output=True, text=True, check=False)
    return [int(pid) for pid in result.stdout.split()]


def process_state(pid):
    """State letter of a process from /proc, e.g. R, S or Z"""
    with open(f"/proc/{pid}/stat", encoding="ascii") as stat:
        return stat.read().rsplit(")", 1)[1].split()[0]


def console_time(line):
    """Spacecraft time of a console line, in seconds"""
    match = TIMESTAMP.search(line)
    assert match, f"No timestamp in console line: {line}"
    _, day, hour, minute, second, subsecond = (int(group) for group in match.groups())
    return ((day * 24 + hour) * 60 + minute) * 60 + second + subsecond / 100000.0


def read_console(path, offset):
    """Console lines written after a byte offset"""
    with open(path, "rb") as console:
        console.seek(offset)
        return console.read().decode("utf-8", errors="replace").splitlines()


def await_console(path, offset, text, timeout):
    """Wait for a console line containing a text; return the lines read, or None on timeout"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        lines = read_console(path, offset)
        if any(text in line for line in lines):
            return lines
        time.sleep(0.25)
    return None


def index_of(lines, text):
    """Index of the only line containing a text"""
    found = [index for index, line in enumerate(lines) if text in line]
    assert len(found) == 1, f"Expected one console line with '{text}', found {len(found)}"
    return found[0]


@pytest.fixture
def fatal(fprime_test_api, cfs_console_log):
    """Command one FATAL and return the console output up to the end of the application exit"""
    if "error" in state:
        pytest.fail(state["error"])
    if "lines" in state:
        return state
    state["error"] = "The FATAL was commanded by an earlier test whose checks of the exit failed"

    pids = cfs_pids()
    assert len(pids) == 1, f"Expected one {CFS_PROCESS} process, found {pids}"
    state["pid"] = pids[0]

    # The application runs before the FATAL
    cmd_disp = fprime_test_api.get_mnemonic("Svc.CommandDispatcher")
    fprime_test_api.send_and_assert_command(f"{cmd_disp}.CMD_NO_OP", max_delay=5)

    state["event_id"] = fprime_test_api.translate_event_name(f"{TRIGGER}.FatalTriggered")
    state["offset"] = cfs_console_log.stat().st_size
    fprime_test_api.clear_histories()
    fprime_test_api.send_command(f"{TRIGGER}.TRIGGER_FATAL")
    # The FATAL event reaches the ground during the exit delay
    fprime_test_api.assert_event(f"{TRIGGER}.FatalTriggered", timeout=EXIT_TIMEOUT_S)

    completed = f"Exit Application {APP} Completed."
    lines = await_console(cfs_console_log, state["offset"], completed, EXIT_TIMEOUT_S)
    assert lines is not None, f"No '{completed}' on the cFS console within {EXIT_TIMEOUT_S} s"
    state["end_offset"] = cfs_console_log.stat().st_size
    state["lines"] = lines
    del state["error"]
    return state


def test_fatal_stops_application(fprime_test_api, fatal, cfs_console_log):
    """A commanded FATAL on a child task makes ES delete the hosting application"""
    lines = fatal["lines"]
    trace = index_of(lines, f"CfsFatalHandler: FATAL 0x{fatal['event_id']:x} handled; requesting ES exit")
    exit_request = index_of(lines, f"Application {APP} called CFE_ES_ExitApp")
    completed = index_of(lines, f"Exit Application {APP} Completed.")

    # FATAL routing: the trace carries the ID of the commanded event, before the exit request
    assert trace < exit_request < completed
    # The handler waited the exit delay before requesting the exit
    waited = console_time(lines[exit_request]) - console_time(lines[trace])
    assert EXIT_DELAY_S - DELAY_TOLERANCE_S <= waited < EXIT_DELAY_S + 1.0, f"Exit requested {waited:.3f} s after the trace"
    # ES stopped the application: the exit request did not return
    assert not any("CFE_ES_ExitApp returned" in line for line in lines)

    # The application is gone: no response to a command, no console output
    cmd_disp = fprime_test_api.get_mnemonic("Svc.CommandDispatcher")
    fprime_test_api.clear_histories()
    fprime_test_api.send_command(f"{cmd_disp}.CMD_NO_OP")
    time.sleep(SILENCE_S)
    assert not fprime_test_api.get_event_test_history().retrieve(), "The application still sends events"
    after = read_console(cfs_console_log, fatal["end_offset"])
    assert not [line for line in after if f"/{APP} " in line], "The application still writes to the console"


def test_cfs_survives_fatal(fatal, cfs_console_log):
    """After the FATAL the cFS process and the RAW_COMMANDER application still run"""
    sent = f"/{OTHER_APP} 2: {OTHER_APP}: sent echo command"
    lines = await_console(cfs_console_log, fatal["end_offset"], sent, OTHER_APP_TIMEOUT_S)
    assert lines is not None, f"{OTHER_APP} sent no echo command within {OTHER_APP_TIMEOUT_S} s of the exit"

    assert cfs_pids() == [fatal["pid"]], "The cFS process ended or was restarted"
    assert process_state(fatal["pid"]) != "Z", "The cFS process is a zombie"
    # No processor reset or restart of the application followed the exit
    all_lines = read_console(cfs_console_log, fatal["offset"])
    for text in ("CFE_PSP_Restart", "CFE_ES_Main", f"Restart Application {APP}"):
        assert not any(text in line for line in all_lines), f"Unexpected '{text}' after the FATAL"
