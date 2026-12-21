"""test_tbl_prm_db.py:

Integration test for the parameter database stored in a cFE table (FPrimeCfs::TblPrmDb).

A parameter of EchoCommander is set and saved through the F Prime parameter commands; the
test shows that the parameter database discards no set and reports no Table Services error.
That the value is stored is shown by the system test plan (table dump, resets). The build default is restored at the end, so the
echo traffic of the other tests is unchanged. Resets and ground table loads are covered by
the system test plan in test/system/TblPrmDb.
"""

import time

COMMANDER = "FPrimeApp.echoCommander"
PRM_DB = "FPrimeApp.tblPrmDb"
# ECHO_COMMANDER_TICKS_PER_COMMAND in EchoCommander.fpp
DEFAULT_TICKS = 10
TEST_TICKS = 5
TIMEOUT_S = 15
# One period of the 1 Hz rate group that drains the parameter database queue, with margin
STORE_WAIT_S = 3
COUNTERS = ("TableServiceErrorCount", "TableNotLoadedCount", "TableFullCount", "ValueTooLargeCount")
WARNINGS = ("TableServiceError", "TableNotLoaded", "TableFull", "ValueTooLarge")


def set_and_save(api, ticks):
    """Set the parameter, save it to the parameter database and await the value in use"""
    api.send_and_assert_command(f"{COMMANDER}.TICKS_PER_COMMAND_PRM_SET", [ticks], max_delay=5)
    api.send_and_assert_command(f"{COMMANDER}.TICKS_PER_COMMAND_PRM_SAVE", max_delay=5)
    in_use = api.await_telemetry(f"{COMMANDER}.TicksPerCommand", ticks, timeout=TIMEOUT_S)
    assert in_use, f"TicksPerCommand did not become {ticks}"


def read_counters(api):
    """Latest value of each discarded-set and error counter; 0 for a channel never written"""
    api.clear_histories()
    # Every counter is in the Health packet with TableState, which is written at start-up
    state = api.await_telemetry(f"{PRM_DB}.TableState", timeout=TIMEOUT_S)
    assert state, "no TableState telemetry: the counters cannot be read"
    time.sleep(1)
    history = api.get_telemetry_test_history().retrieve()
    values = {}
    for name in COUNTERS:
        samples = [ch.get_val() for ch in history if ch.get_template().get_full_name() == f"{PRM_DB}.{name}"]
        values[name] = samples[-1] if samples else 0
    return values


def test_parameter_set_and_save(fprime_test_api):
    """A changed parameter value is used, and its save is accepted without a discarded set or a
    Table Services error.

    Covers: FPRIMEAPP-ECHOCOMMANDER-007
    """
    state = fprime_test_api.await_telemetry(f"{PRM_DB}.TableState", timeout=TIMEOUT_S)
    assert state.get_display_text() in ("RECOVERED", "FROM_FILE", "EMPTY", "FROM_GROUND"), state.get_display_text()
    before = read_counters(fprime_test_api)
    fprime_test_api.clear_histories()
    try:
        set_and_save(fprime_test_api, TEST_TICKS)
        time.sleep(STORE_WAIT_S)
        for event in WARNINGS:
            fprime_test_api.assert_event_count(0, f"{PRM_DB}.{event}")
        assert read_counters(fprime_test_api) == before
    finally:
        set_and_save(fprime_test_api, DEFAULT_TICKS)
