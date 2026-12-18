"""Stimulus and named checks of the TblPrmDb system test plan (../plan.json): one pytest per plan test, in plan order.

Run with the fth pytest plugin (fprime-testing-harness v0.1.2); see ../README.md. Each test sends its stimulus
inside ``with window(start, end):`` and declares there the named checks judged over the recorded events and
channels when the window closes. The check names are the identity the planted-fault menu refers to.

The parameter under test is EchoCommander's TICKS_PER_COMMAND. Its component reports the value it obtained from
the parameter database at start-up on the TicksPerCommand channel: evidence outside TblPrmDb. cFE Table Services
and resets are bench actions (../bench.py); an action fails, and the test is then UNVERIFIED, when the cFS console
does not confirm it.
"""
import pytest

DB = "tblPrmDb"
TICKS = "echoCommander.TicksPerCommand"
STATE = f"{DB}.TableState"
PRM_SET = "echoCommander.TICKS_PER_COMMAND_PRM_SET"
PRM_SAVE = "echoCommander.TICKS_PER_COMMAND_PRM_SAVE"
VERSION = "version.VERSION"

STD = "STD"  # plan.json std_complete: markers, every command completed, 2 or more samples
ABS = "ABS"  # plan.json abs.ABS: no set discarded by TblPrmDb, no command error
DEFAULT_TICKS = 10  # ECHO_COMMANDER_TICKS_PER_COMMAND
# SDD section 7: a saved set is stored within one rate-group period (1 s in the reference); allow two
STORE_WAIT_S = 2
# The 1 Hz tick performs a pending activation and the telemetry packet follows it
TICK_WAIT_S = 3
# The GDS logs each 1 Hz sample twice: 6 rows are 3 samples
BRACKET_ROWS = 6
# The telemetry packet is sent when a channel changes and otherwise every 10 s: 3 samples can take 30 s
BRACKET_TIMEOUT_S = 60
RULES = ("V0_LAYOUT", "V1_USED_COUNT", "V2_VALUE_SIZE", "V3_DUPLICATE_ID")


def unchanged(channel):
    """Check function: every sample of the channel in the window has the same value"""

    def fn(h):
        values = sorted({row.value for row in h.window.channel(channel)})
        return len(values) == 1, f"values {values}"

    return fn


UNCHANGED = f"{TICKS} unchanged"


def bracket(bench):
    bench.wait_samples(STATE, BRACKET_ROWS, BRACKET_TIMEOUT_S)


def save(send, ticks):
    send(PRM_SET, [ticks])
    send(PRM_SAVE, [])


def reset_window(window, bench, check, require, start, action, state):
    """R window: the bench resets cFS; the table state the restarted component reports is judged"""
    with window(start, start + 1):
        require("both markers present")
        bench.wait(1.5)
        bench.action(action)
        bench.wait(TICK_WAIT_S)
        bracket(bench)
        check(f"last({STATE}) == {state}")


def served_window(window, bench, check, require, start, ticks, state):
    """W2 window: the value the component obtained from the parameter database after the reset"""
    with window(start, start + 1):
        require(STD)
        bracket(bench)
        check(ABS)
        check(f"last({TICKS}) == {ticks}")
        check(f"last({STATE}) == {state}")


def test_L0_1(window, bench, check, require):
    with window(10, 11):
        require(STD)
        bracket(bench)
        check(f"last({DB}.TableNotLoadedCount) == 0")


def test_L0_2(window, send, bench, check, require):
    with window(12, 13):
        require(STD)
        send(VERSION, ["ALL"])
        bracket(bench)
        check("event version.FrameworkVersion count == 1")
        check("event version.ProjectVersion count == 1")


@pytest.mark.req("REQ-TblPrmDb-013")
def test_L3_1(window, send, bench, check, require):
    with window(28, 29):
        require("both markers present")
        bench.wait(1.5)
        bench.action("remove_table_file")
        bench.action("power_on_reset")
        bench.wait(TICK_WAIT_S)
        bracket(bench)
        check(f"last({STATE}) == EMPTY")
        check(f"last({TICKS}) == {DEFAULT_TICKS}")
    with window(29, 30):
        require(STD)
        bracket(bench)
        save(send, 15)
        bench.wait(STORE_WAIT_S)
        bracket(bench)
        check(ABS)
        check(f"last({TICKS}) == 15")
        check(f"last({STATE}) == EMPTY")
    reset_window(window, bench, check, require, 30, "processor_reset", "RECOVERED")
    served_window(window, bench, check, require, 31, 15, "RECOVERED")


@pytest.mark.req("REQ-TblPrmDb-013")
def test_L3_2(window, send, bench, check, require):
    with window(34, 35):
        require(STD)
        bracket(bench)
        save(send, 16)
        save(send, 17)
        bench.wait(STORE_WAIT_S)
        bracket(bench)
        check(ABS)
        check(f"last({TICKS}) == 17")
    reset_window(window, bench, check, require, 35, "processor_reset", "RECOVERED")
    served_window(window, bench, check, require, 36, 17, "RECOVERED")


@pytest.mark.req("REQ-TblPrmDb-012")
def test_L3_3(window, send, bench, check, require):
    with window(40, 41):
        require(STD)
        bracket(bench)
        save(send, 20)  # overwrite_after_save (if drawn) stores a second value here
        bench.wait(STORE_WAIT_S)
        bench.action("dump_to_table_file")
        bracket(bench)
        check(ABS)
        check(f"last({TICKS}) == 20")
    reset_window(window, bench, check, require, 41, "power_on_reset", "FROM_FILE")
    served_window(window, bench, check, require, 42, 20, "FROM_FILE")


@pytest.mark.req("REQ-TblPrmDb-010", "REQ-TblPrmDb-011")
def test_L2_1(window, send, bench, check, require):
    with window(50, 51):
        require(STD)
        bracket(bench)
        bench.action("make_table_33")
        bench.action("tbl_load")
        bench.action("tbl_validate")
        bench.action("tbl_activate")
        bench.wait(TICK_WAIT_S)
        bench.action("expect_dump_33")
        bracket(bench)
        check(ABS)
        check(f"event {DB}.TableUpdated count == 1")
        check(f"delta({DB}.TableUpdatedCount) == 1")
        check(f"last({STATE}) == FROM_GROUND")
        # Components read parameters at start-up only: the value in use is unchanged until the restart
        check(UNCHANGED, unchanged(TICKS))
    with window(51, 52):
        require(STD)
        bracket(bench)
        # A set after the activation is stored in the activated table, not in the buffer it replaced
        save(send, 34)
        bench.wait(STORE_WAIT_S)
        bench.action("expect_dump_34")
        bracket(bench)
        check(ABS)
        check(f"last({STATE}) == FROM_GROUND")
    reset_window(window, bench, check, require, 52, "processor_reset", "RECOVERED")
    served_window(window, bench, check, require, 53, 34, "RECOVERED")


def invalid_image(window, send, bench, check, require, start, rule, saved):
    """L5-x: an image violating one rule fails validation with that rule's status and is not activated.
    Each test saves its own value first, so no L5 test judges a value another L5 test stored."""
    with window(start, start + 1):
        require(STD)
        bracket(bench)
        save(send, saved)  # overwrite_after_save (if drawn) stores a second value here
        bench.wait(STORE_WAIT_S)
        bench.action(f"make_table_invalid_{rule}")
        bench.action("tbl_load")
        bench.action(f"tbl_validate_fails_{rule}")
        bench.action("tbl_activate_refused")
        bench.wait(TICK_WAIT_S)
        bracket(bench)
        check(ABS)
        check(f"event {DB}.TableUpdated count == 0")
        check(f"delta({DB}.TableUpdatedCount) == 0")
        check(f"last({STATE}) == RECOVERED")
    reset_window(window, bench, check, require, start + 1, "processor_reset", "RECOVERED")
    served_window(window, bench, check, require, start + 2, saved, "RECOVERED")


@pytest.mark.req("REQ-TblPrmDb-008")
def test_L5_1(window, send, bench, check, require):
    invalid_image(window, send, bench, check, require, 60, "V1_USED_COUNT", 61)


@pytest.mark.req("REQ-TblPrmDb-008")
def test_L5_2(window, send, bench, check, require):
    invalid_image(window, send, bench, check, require, 64, "V3_DUPLICATE_ID", 62)


@pytest.mark.req("REQ-TblPrmDb-008")
def test_L5_3(window, send, bench, check, require):
    invalid_image(window, send, bench, check, require, 100, "V0_LAYOUT", 63)


@pytest.mark.req("REQ-TblPrmDb-008")
def test_L5_4(window, send, bench, check, require):
    invalid_image(window, send, bench, check, require, 104, "V2_VALUE_SIZE", 64)


def empty_start(window, send, bench, check, require, start, file_action):
    """L6-x W1, R: with the table file removed or cut short, a power-on reset starts with the empty table"""
    with window(start, start + 1):
        require(STD)
        bench.action(file_action)
        bracket(bench)
        check(f"last({DB}.TableNotLoadedCount) == 0")
    reset_window(window, bench, check, require, start + 1, "power_on_reset", "EMPTY")


@pytest.mark.req("REQ-TblPrmDb-025")
def test_L6_1(window, send, bench, check, require):
    empty_start(window, send, bench, check, require, 70, "remove_table_file")
    with window(72, 73):
        require(STD)
        bracket(bench)
        # Judged on the first sample: the window sets another value afterwards
        check(f"first({TICKS}) == {DEFAULT_TICKS}")
        check(f"first({DB}.TableServiceErrorCount) == 1")
        # An empty table stores a set; no table would discard it (TableNotLoaded)
        save(send, 23)
        bench.wait(STORE_WAIT_S)
        bench.action("expect_dump_23")
        bracket(bench)
        check(ABS)
        check(f"last({DB}.TableNotLoadedCount) == 0")
        check(f"last({DB}.TableServiceErrorCount) == 1")


@pytest.mark.req("REQ-TblPrmDb-025")
def test_L6_2(window, send, bench, check, require):
    empty_start(window, send, bench, check, require, 74, "write_short_table_file_55")
    with window(76, 77):
        require(STD)
        bracket(bench)
        check(ABS)
        check(f"last({TICKS}) == {DEFAULT_TICKS}")
        check(f"last({DB}.TableServiceErrorCount) == 1")
        bench.action("remove_table_file")


@pytest.mark.req("REQ-TblPrmDb-013")
def test_L4_1(window, send, bench, check, require):
    with window(80, 81):
        require(STD)
        bracket(bench)
        for ticks in range(20, 70):
            save(send, ticks)
        bench.wait(STORE_WAIT_S)
        bracket(bench)
        check(ABS)
        check(f"delta({DB}.TableServiceErrorCount) == 0")
        check(f"last({DB}.TableFullCount) == 0")
    reset_window(window, bench, check, require, 81, "processor_reset", "RECOVERED")
    served_window(window, bench, check, require, 82, 69, "RECOVERED")


@pytest.mark.req("REQ-TblPrmDb-010", "REQ-TblPrmDb-011", "REQ-TblPrmDb-012")
def test_L7_1(window, send, bench, check, require):
    with window(90, 91):
        require(STD)
        bracket(bench)
        bench.action("make_table_42")
        bench.action("tbl_load")
        bench.action("tbl_validate")
        bench.action("tbl_activate")
        bench.wait(TICK_WAIT_S)
        bench.action("dump_to_table_file")
        bracket(bench)
        check(ABS)
        check(f"event {DB}.TableUpdated count == 1")
        check(f"last({STATE}) == FROM_GROUND")
    reset_window(window, bench, check, require, 91, "power_on_reset", "FROM_FILE")
    with window(92, 93):
        require(STD)
        bracket(bench)
        # Judged on the first sample: the window sets another value afterwards
        check(f"first({TICKS}) == 42")
        check(f"last({TICKS}) == 43")
        # Final state: a value the component stored itself is decoded from a dump by the bench
        save(send, 43)
        bench.wait(STORE_WAIT_S)
        bench.action("expect_dump_43")
        # Leave no table file behind for other users of the build
        bench.action("remove_table_file")
        bracket(bench)
        check(ABS)
        check(f"last({STATE}) == FROM_FILE")
