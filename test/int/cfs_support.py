"""cfs_support.py:

Helpers shared by the integration tests that look at the cFS system from outside the F Prime
application: the cFS console output, the cFS process, and cFE Executive Services commands.

The stock F Prime integration test API sees only what the F Prime dictionary describes. cFE
ES commands are not in it, so they are sent as cFS command packets to CI_LAB, built with the
fprime_cfs package that also provides the GDS plugins.
"""

import os
import socket
import struct
import time

from fprime_cfs.packets import build_command_packet

CFS_PROCESS = "core-cpu1"
APP = "FPRIME_APP"
PROBE = "FPrimeApp.osalProbe"
PRM_DB = "FPrimeApp.tblPrmDb"

CI_LAB_ADDRESS = ("127.0.0.1", 1234)
# CFE_ES_CMD_MID 0x1806: command, secondary header, APID 0x006
ES_CMD_APID = 0x006
# cfe_es_fcncode_values.h
ES_START_APP_CC = 4
ES_RESTART_APP_CC = 6
# CFE_MISSION_MAX_API_LEN and CFE_MISSION_MAX_PATH_LEN
API_LEN = 20
PATH_LEN = 64
# The FPRIME_APP entry of cpu1_cfe_es_startup.scr
APP_ENTRY_POINT = "FPRIME_APP_Main"
APP_FILE = "/cf/fprime_app.so"
APP_STACK_SIZE = 65536
APP_PRIORITY = 25
# CFE_ES_ExceptionAction_RESTART_APP, the action the startup script sets with 0x0
APP_EXCEPTION_ACTION = 0
# ES answers a command at its next command pipe read
ES_ANSWER_TIMEOUT_S = 5.0
# Load of the application file and start-up of the topology, with margin
START_TIMEOUT_S = 20.0
TIMEOUT_S = 15


def cfs_pids():
    """Process identifiers of the running cFS processes"""
    pids = []
    for entry in os.listdir("/proc"):
        if entry.isdigit():
            try:
                with open(f"/proc/{entry}/comm", encoding="ascii") as comm:
                    if comm.read().strip() == CFS_PROCESS:
                        pids.append(int(entry))
            except OSError:
                # The process ended while /proc was listed
                continue
    return pids


def thread_count(pid):
    """Number of threads of a process"""
    return len(os.listdir(f"/proc/{pid}/task"))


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


def _fixed(text, size):
    """A string in a fixed-size, NUL-padded field"""
    data = text.encode("ascii")
    assert len(data) < size, f"'{text}' does not fit a field of {size} bytes"
    return data.ljust(size, b"\x00")


def _send_es_command(function_code, payload):
    """Send one cFE ES command to CI_LAB"""
    packet = build_command_packet(ES_CMD_APID, function_code, payload)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.sendto(packet, CI_LAB_ADDRESS)


def es_start_app():
    """Send CFE_ES_START_APP_CC for the F Prime application, as its startup script entry

    The payload is CFE_ES_StartAppCmd_Payload_t in the native layout of the 64-bit little-endian
    host: Application, AppEntryPoint, AppFileName, StackSize (CFE_ES_MemOffset_t, 8 bytes),
    ExceptionAction, a pad byte, Priority (2 bytes) and four pad bytes.
    """
    payload = (
        _fixed(APP, API_LEN)
        + _fixed(APP_ENTRY_POINT, API_LEN)
        + _fixed(APP_FILE, PATH_LEN)
        + struct.pack("<QBBH4x", APP_STACK_SIZE, APP_EXCEPTION_ACTION, 0, APP_PRIORITY)
    )
    _send_es_command(ES_START_APP_CC, payload)


def es_restart_app():
    """Send CFE_ES_RESTART_APP_CC for the F Prime application (CFE_ES_AppNameCmd_Payload_t)"""
    _send_es_command(ES_RESTART_APP_CC, _fixed(APP, API_LEN))


def osal_objects(api, timeout=10):
    """OSAL objects in use in the cFS process, by object type, as OsalProbe reports them"""
    api.clear_histories()
    api.send_and_assert_command(f"{PROBE}.REPORT_OSAL_OBJECTS", max_delay=timeout)
    event = api.await_event(f"{PROBE}.OsalObjects", start=0, timeout=timeout)
    assert event, "No OsalObjects event"
    return dict(event.get_args()[0].val)


def start_application(api, console):
    """Send START_APP and wait until the started application answers a command"""
    offset = console.stat().st_size
    api.clear_histories()
    es_start_app()
    lines = await_console(console, offset, f"Started {APP} from {APP_FILE}", ES_ANSWER_TIMEOUT_S)
    assert lines is not None, f"ES did not report the start of {APP}:\n" + "\n".join(read_console(console, offset))
    # The topology is up when the parameter database has announced its table
    loaded = api.await_event(f"{PRM_DB}.TableLoaded", start=0, timeout=START_TIMEOUT_S)
    assert loaded, f"No TableLoaded event within {START_TIMEOUT_S} s of the start"
    cmd_disp = api.get_mnemonic("Svc.CommandDispatcher")
    api.send_and_assert_command(f"{cmd_disp}.CMD_NO_OP", max_delay=TIMEOUT_S)
    return loaded
