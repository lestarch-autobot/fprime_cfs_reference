"""test_es_restart.py:

Integration tests of the return of the F Prime cFS application through cFE Executive Services
after a FATAL.

FPrimeApp.fatalTrigger.TRIGGER_FATAL makes FPrimeCfs.CfsFatalHandler call
CFE_ES_ExitApp(CFE_ES_RunStatus_APP_ERROR); ES then deletes FPRIME_APP and its application
record. The tests show that CFE_ES_RESTART_APP_CC is rejected for the deleted application,
that CFE_ES_START_APP_CC brings it back working, with the parameter table recovered from the
Critical Data Store, and that repeated FATAL and start cycles do not change the number of OSAL
objects in use.

The ES commands are not in the F Prime dictionary: cfs_support.py sends them to CI_LAB as cFS
command packets. ES answers them with cFE events, which are read on the cFS console output.
The OSAL object counts are reported by FPrimeApp.osalProbe, so they are known only while the
application runs; while it is deleted the tests count the threads of the cFS process.

conftest.py orders these tests after all the others but the FATAL handler tests, which leave
the application deleted.
"""

import time

import pytest

from cfs_support import (
    APP,
    await_console,
    cfs_pids,
    es_restart_app,
    osal_objects,
    read_console,
    start_application,
    thread_count,
)

TRIGGER = "FPrimeApp.fatalTrigger"
COMMANDER = "FPrimeApp.echoCommander"
PRM_DB = "FPrimeApp.tblPrmDb"
# ECHO_COMMANDER_TICKS_PER_COMMAND in EchoCommander.fpp, and a value other than it
DEFAULT_TICKS = 10
TEST_TICKS = 7
# FATAL and start cycles after the first
CYCLES = 3
# The exit delay of CfsFatalHandler (1 s) and one ES application scan (1 s), with margin
EXIT_TIMEOUT_S = 10.0
# ES answers a command at its next command pipe read
ES_ANSWER_TIMEOUT_S = 5.0
# Time for the threads of deleted or started tasks to end or begin
THREADS_SETTLE_S = 5.0
TIMEOUT_S = 15

# State shared by the tests of this module, which run in file order
state = {}


def command_fatal(api, console):
    """Command a FATAL and wait until ES has deleted the application; return the console lines"""
    offset = console.stat().st_size
    api.send_command(f"{TRIGGER}.TRIGGER_FATAL")
    lines = await_console(console, offset, f"Exit Application {APP} Completed.", EXIT_TIMEOUT_S)
    assert lines is not None, f"ES did not complete the exit of {APP} within {EXIT_TIMEOUT_S} s"
    return lines


def set_and_save(api, ticks):
    """Set the parameter, save it to the parameter database and await the value in use"""
    api.send_and_assert_command(f"{COMMANDER}.TICKS_PER_COMMAND_PRM_SET", [ticks], max_delay=5)
    api.send_and_assert_command(f"{COMMANDER}.TICKS_PER_COMMAND_PRM_SAVE", max_delay=5)
    in_use = api.await_telemetry(f"{COMMANDER}.TicksPerCommand", ticks, timeout=TIMEOUT_S)
    assert in_use, f"TicksPerCommand did not become {ticks}"


def await_thread_count(pid, expected):
    """The number of threads of the process once it is `expected`, or else after THREADS_SETTLE_S;
    with no expectation, once it has not changed for a second. OSAL cancels a task without joining
    it, so a thread ends some time after ES reports the application deleted or started."""
    deadline = time.monotonic() + THREADS_SETTLE_S
    count = thread_count(pid)
    while time.monotonic() < deadline and count != expected:
        time.sleep(1.0 if expected is None else 0.2)
        previous, count = count, thread_count(pid)
        if expected is None and count == previous:
            break
    return count


@pytest.fixture
def cfs_pid():
    """The identifier of the one cFS process, the same throughout the module"""
    pids = cfs_pids()
    assert len(pids) == 1, f"Expected one cFS process, found {pids}"
    assert state.setdefault("pid", pids[0]) == pids[0], "The cFS process was restarted"
    return pids[0]


def test_restart_app_rejected_after_fatal(fprime_test_api, cfs_console_log, cfs_pid):
    """After a FATAL the application record is gone: ES rejects RESTART_APP for it"""
    state["objects"] = osal_objects(fprime_test_api)
    state["threads"] = thread_count(cfs_pid)
    # A saved parameter value, to be found again after the start
    set_and_save(fprime_test_api, TEST_TICKS)
    # One period of the 1 Hz rate group that drains the parameter database queue, with margin
    time.sleep(3)

    command_fatal(fprime_test_api, cfs_console_log)
    state["deleted"] = True
    # ES deleted tasks: those of the application. The count is compared again after each later FATAL and start
    state["threads_deleted"] = await_thread_count(cfs_pid, None)
    assert state["threads_deleted"] < state["threads"]

    offset = cfs_console_log.stat().st_size
    es_restart_app()
    # CFE_ES_ERR_NAME_NOT_FOUND: no application of this name
    rejected = f"Restart Application {APP}, GetAppIDByName failed. RC = 0xC4000002."
    lines = await_console(cfs_console_log, offset, rejected, ES_ANSWER_TIMEOUT_S)
    assert lines is not None, "ES did not reject RESTART_APP:\n" + "\n".join(read_console(cfs_console_log, offset))
    assert not any(f"Restart Application {APP} Initiated" in line for line in lines)
    # Nothing was started: the application stays silent
    fprime_test_api.clear_histories()
    time.sleep(5)
    assert not fprime_test_api.get_telemetry_test_history().retrieve(), "The application sends telemetry"
    assert await_thread_count(cfs_pid, state["threads_deleted"]) == state["threads_deleted"]


def test_start_app_restores_application(fprime_test_api, cfs_console_log, cfs_pid):
    """START_APP brings the application back: commands, events, telemetry and the saved parameter"""
    assert state.get("deleted"), "The application was not deleted by the preceding test"
    try:
        loaded = start_application(fprime_test_api, cfs_console_log)
        state["deleted"] = False
        # The table registered again under the same name and was recovered from the Critical
        # Data Store, not reloaded from the file or emptied
        assert loaded.get_args()[0].val == "RECOVERED", loaded.get_args()[0].val
        table_state = fprime_test_api.await_telemetry(f"{PRM_DB}.TableState", timeout=TIMEOUT_S)
        assert table_state, "No TableState telemetry"
        assert table_state.get_display_text() == "RECOVERED", table_state.get_display_text()
        # The value saved before the FATAL is in use, without a new set
        saved = fprime_test_api.await_telemetry(f"{COMMANDER}.TicksPerCommand", TEST_TICKS, timeout=TIMEOUT_S)
        assert saved, f"TicksPerCommand is not the saved {TEST_TICKS}"
        # Commands with arguments are dispatched, and events and telemetry flow
        cmd_disp = fprime_test_api.get_mnemonic("Svc.CommandDispatcher")
        fprime_test_api.clear_histories()
        fprime_test_api.send_and_assert_command(f"{cmd_disp}.CMD_NO_OP_STRING", ["restarted"], max_delay=5)
        received = fprime_test_api.await_event(f"{cmd_disp}.NoOpStringReceived", start=0, timeout=5)
        assert received and received.get_args()[0].val == "restarted"
        dispatched = fprime_test_api.await_telemetry(f"{cmd_disp}.CommandsDispatched", timeout=TIMEOUT_S)
        assert dispatched, "No CommandsDispatched telemetry"
        # The echo loop through the software bus works again
        matched = fprime_test_api.await_event(f"{COMMANDER}.EchoMatched", timeout=TIMEOUT_S * 2)
        assert matched, "No EchoMatched event"
    finally:
        if not state.get("deleted"):
            set_and_save(fprime_test_api, DEFAULT_TICKS)
    assert cfs_pids() == [cfs_pid], "The cFS process ended or was restarted"


def test_osal_objects_unchanged_by_restart(fprime_test_api, cfs_pid):
    """A FATAL and a start leave the number of OSAL objects of every type unchanged"""
    assert state.get("deleted") is False, "The application was not started by the preceding test"
    assert osal_objects(fprime_test_api) == state["objects"]
    assert await_thread_count(cfs_pid, state["threads"]) == state["threads"]


def test_repeated_fatal_and_start(fprime_test_api, cfs_console_log, cfs_pid):
    """Further FATAL and start cycles leave the application working and leak no OSAL object"""
    assert state.get("deleted") is False, "The application is not running"
    for cycle in range(CYCLES):
        command_fatal(fprime_test_api, cfs_console_log)
        state["deleted"] = True
        assert await_thread_count(cfs_pid, state["threads_deleted"]) == state["threads_deleted"], f"cycle {cycle}"
        loaded = start_application(fprime_test_api, cfs_console_log)
        state["deleted"] = False
        assert loaded.get_args()[0].val == "RECOVERED", f"cycle {cycle}: {loaded.get_args()[0].val}"
        assert osal_objects(fprime_test_api) == state["objects"], f"cycle {cycle}"
        assert await_thread_count(cfs_pid, state["threads"]) == state["threads"], f"cycle {cycle}"
    assert cfs_pids() == [cfs_pid], "The cFS process ended or was restarted"
