"""test_tbl_prm_db.py:

Integration tests for the parameter database stored in a cFE table (FPrimeCfs::TblPrmDb).

A parameter of EchoCommander is set and saved through the F Prime parameter commands; the
parameter database stores it in its table. The value set is the build default, so the echo
traffic of the other tests is unchanged. Resets and ground table loads are covered by the
system test plan in test/system/TblPrmDb.
"""

COMMANDER = "FPrimeApp.echoCommander"
PRM_DB = "FPrimeApp.tblPrmDb"
# ECHO_COMMANDER_TICKS_PER_COMMAND in EchoCommander.fpp
DEFAULT_TICKS = 10
TIMEOUT_S = 15


def test_parameter_set_and_save(fprime_test_api):
    """A parameter is set, saved to the table, and reported in telemetry"""
    fprime_test_api.send_and_assert_command(f"{COMMANDER}.TICKS_PER_COMMAND_PRM_SET", [DEFAULT_TICKS], max_delay=5)
    fprime_test_api.send_and_assert_command(f"{COMMANDER}.TICKS_PER_COMMAND_PRM_SAVE", max_delay=5)
    fprime_test_api.await_telemetry(f"{COMMANDER}.TicksPerCommand", DEFAULT_TICKS, timeout=TIMEOUT_S)


def test_table_accepts_sets(fprime_test_api):
    """The table is loaded, and no set was discarded for a missing or full table"""
    fprime_test_api.clear_histories()
    state = fprime_test_api.await_telemetry(f"{PRM_DB}.TableState", timeout=TIMEOUT_S)
    assert state.get_display_text() in ("RECOVERED", "FROM_FILE", "EMPTY", "FROM_GROUND"), state.get_display_text()
    not_loaded = fprime_test_api.await_telemetry(f"{PRM_DB}.TableNotLoadedCount", timeout=TIMEOUT_S)
    assert not_loaded.get_val() == 0
    full = fprime_test_api.await_telemetry(f"{PRM_DB}.TableFullCount", timeout=TIMEOUT_S)
    assert full.get_val() == 0
    for event in ("TableNotLoaded", "TableFull", "ValueTooLarge"):
        fprime_test_api.assert_event_count(0, f"{PRM_DB}.{event}")
