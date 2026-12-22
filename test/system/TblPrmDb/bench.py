"""bench.py:

Bench for the TblPrmDb system tests: supervises the native cFS process (start, cFE ES restart, power-on
restart), sends raw cFE commands to ci_lab, and encodes/decodes TblPrmDb table files independently of the
flight code.

Used as a command line by the bench actions of the tests (conftest.py) and by run.sh:

    python3 bench.py --exe-dir <build-artifacts/exe/cpu1> --logs <dir> <action> [argument]

An action exits non-zero when the cFS console does not confirm it within its timeout.
"""

import argparse
import os
import signal
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path

from fprime_cfs.packets import to_lab_enable_output_packet

CFE_TBL_CMD_MID = 0x1804
CFE_ES_CMD_MID = 0x1806
CFE_TBL_LOAD_CC = 2
CFE_TBL_DUMP_CC = 3
CFE_TBL_VALIDATE_CC = 4
CFE_TBL_ACTIVATE_CC = 5
CFE_ES_RESTART_CC = 2
CFE_ES_RESET_PR_COUNT_CC = 19
CFE_PSP_RST_TYPE_PROCESSOR = 1
CFE_MISSION_MAX_PATH_LEN = 64
CFE_MISSION_TBL_MAX_FULL_NAME_LEN = 40
CFE_TBL_BUFFER_INACTIVE = 0
CFE_TBL_BUFFER_ACTIVE = 1
CI_LAB_ADDRESS = ("127.0.0.1", 1234)

TABLE_NAME = "FPRIME_APP.PrmTbl"
TABLE_FILE = "/cf/prm_tbl.tbl"
LOAD_FILE = "/cf/prm_load.tbl"
DUMP_FILE = "/cf/prm_dump.tbl"
PRM_ID = 0x10021000  # FPrimeApp.echoCommander.TICKS_PER_COMMAND, a U32 serialized big-endian
# Build configuration of the reference deployment (TblPrmDbConfig, FpConfig)
SLOT_CAPACITY = 25
SLOT_VALUE_SIZE = 506
ID_SIZE = 4
SLOT_VALUE_STORAGE = (SLOT_VALUE_SIZE + 3) // 4 * 4
SLOT_SIZE = 8 + SLOT_VALUE_STORAGE
TABLE_SIZE = 16 + SLOT_CAPACITY * SLOT_SIZE
CFE_FS_HEADER_SIZE = 64
CFE_TBL_HEADER_SIZE = 12 + CFE_MISSION_TBL_MAX_FULL_NAME_LEN
RESET_ARGUMENTS = {"PO": "PO", "PR": "PR"}
# Reset evidence from cFE ES. The PSP line "Starting the cFE with a ... reset" only echoes the --reset argument the
# bench passes, so it is not used.
ES_PROCESSOR_RESET_COMMANDED = "CFE_ES_ResetCFE: PROCESSOR RESET called from CFE_ES_ResetCFE (Commanded)"
ES_POWER_ON_START = "CFE_ES_SetupResetVariables: POWER ON RESET"
EVS_LOG_RESTORED = "CFE_EVS_EarlyInit: Event Log restored"


def encode_table(slots, num_used=None, capacity=SLOT_CAPACITY, value_size=SLOT_VALUE_SIZE, id_size=ID_SIZE):
    """Encode a table image from (id, value bytes) slots; the other arguments plant layout violations"""
    image = struct.pack("<IIII", capacity, value_size, id_size, len(slots) if num_used is None else num_used)
    for prm_id, value in slots:
        image += struct.pack("<II", prm_id, len(value)) + value.ljust(SLOT_VALUE_STORAGE, b"\0")
    return image.ljust(TABLE_SIZE, b"\0")


def encode_table_file(image, num_bytes=None):
    """Wrap a table image in the cFE file and table headers (big-endian, as elf2cfetbl writes them)"""
    description = b"TblPrmDb system test".ljust(32, b"\0")
    fs_header = struct.pack(">4sIIIIIII32s", b"cFE1", 8, CFE_FS_HEADER_SIZE, 0x42, 1, 0, 0, 0, description)
    name = TABLE_NAME.encode().ljust(CFE_MISSION_TBL_MAX_FULL_NAME_LEN, b"\0")
    tbl_header = struct.pack(">III", 0, 0, len(image) if num_bytes is None else num_bytes) + name
    return fs_header + tbl_header + image


def decode_table_file(data):
    """Decode a table file into (layout fields, [(id, value bytes)])"""
    assert data[:4] == b"cFE1", "not a cFE file"
    _, _, num_bytes = struct.unpack_from(">III", data, CFE_FS_HEADER_SIZE)
    name = data[CFE_FS_HEADER_SIZE + 12 : CFE_FS_HEADER_SIZE + CFE_TBL_HEADER_SIZE].split(b"\0")[0].decode()
    image = data[CFE_FS_HEADER_SIZE + CFE_TBL_HEADER_SIZE :]
    assert (name, num_bytes, len(image)) == (TABLE_NAME, TABLE_SIZE, TABLE_SIZE), "wrong table header"
    capacity, value_size, id_size, num_used = struct.unpack_from("<IIII", image, 0)
    slots = []
    for index in range(min(num_used, SLOT_CAPACITY)):
        prm_id, size = struct.unpack_from("<II", image, 16 + index * SLOT_SIZE)
        start = 16 + index * SLOT_SIZE + 8
        slots.append((prm_id, image[start : start + size]))
    return {"capacity": capacity, "value_size": value_size, "id_size": id_size, "num_used": num_used}, slots


def table_header_offset(data):
    """Offset field of the table header of a table file"""
    return struct.unpack_from(">I", data, CFE_FS_HEADER_SIZE + 4)[0]


def ground_corrected(data):
    """A dump file with the table header's reserved and offset fields zeroed, as the ground must do before the
    file can be loaded: cFE 7.0.1 leaves both fields uninitialized in a dump (SDD section 7)"""
    return data[:CFE_FS_HEADER_SIZE] + bytes(8) + data[CFE_FS_HEADER_SIZE + 8 :]


class Bench:
    """Supervisor of one native cFS process and its file system"""

    def __init__(self, exe_dir, log_dir):
        self.exe_dir = Path(exe_dir)
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.console_path = self.log_dir / "cfs-console.log"
        self.pid_path = self.log_dir / "cfs.pid"
        self.process = None
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    # ---- cFS process ----

    def start(self, reset):
        """Start cFS with a power-on ("PO") or processor ("PR") reset; returns the console offset of the start"""
        assert not self.running(), "cFS is already running"
        offset = self.console_size()
        with open(self.console_path, "ab") as console:
            console.write(f"==== bench start: --reset {reset} ====\n".encode())
            console.flush()
            self.process = subprocess.Popen(
                ["stdbuf", "-oL", "-eL", "./core-cpu1", "--reset", RESET_ARGUMENTS[reset]],
                cwd=self.exe_dir,
                stdout=console,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                start_new_session=True,
            )
        self.pid_path.write_text(str(self.process.pid))
        self.wait_console("CFE_ES_Main entering OPERATIONAL state", offset, 60)
        # A restarted TO_LAB has no telemetry destination: enable its output as the ground system does
        for _ in range(3):
            self.socket.sendto(to_lab_enable_output_packet("127.0.0.1"), CI_LAB_ADDRESS)
            time.sleep(0.5)
        return offset

    def stop(self):
        """Stop cFS as a loss of power: no cFE shutdown processing"""
        pid = self.pid()
        if pid is not None:
            os.killpg(pid, signal.SIGKILL)
            self.wait_exit(30)

    def power_on_reset(self):
        """Power cycle: returns the console offset of the new start"""
        self.stop()
        return self.start("PO")

    def processor_reset(self):
        """Command a cFE processor reset; the bench stands in for the boot loader and restarts the image"""
        assert self.running(), "cFS is not running"
        # cFE turns a processor reset into a power-on reset once CFE_PLATFORM_ES_MAX_PROCESSOR_RESETS (2) have
        # occurred: the ground clears the count first, so that every commanded reset of a run is a processor reset
        offset = self.console_size()
        self.cfe_command(CFE_ES_CMD_MID, CFE_ES_RESET_PR_COUNT_CC)
        self.wait_console("Set Processor Reset Count to Zero", offset, 10)
        command_offset = self.console_size()
        self.cfe_command(CFE_ES_CMD_MID, CFE_ES_RESTART_CC, struct.pack("<H", CFE_PSP_RST_TYPE_PROCESSOR))
        self.wait_exit(30)
        assert ES_PROCESSOR_RESET_COMMANDED in self.console_since(command_offset), "cFS exited without a commanded processor reset"
        return self.start("PR")

    def pid(self):
        """Process id of the running cFS, started by this or an earlier bench process; None when not running"""
        if self.process is not None and self.process.poll() is not None:
            self.process = None
        try:
            pid = int(self.pid_path.read_text())
            os.kill(pid, 0)
            if self.process is None and Path(f"/proc/{pid}/exe").resolve().name != "core-cpu1":
                return None
        except (FileNotFoundError, ValueError, ProcessLookupError, OSError):
            return None
        return pid if self.process is None or self.process.pid == pid else None

    def running(self):
        return self.pid() is not None

    def wait_exit(self, timeout):
        deadline = time.time() + timeout
        while self.running():
            assert time.time() < deadline, f"cFS still running after {timeout} s"
            time.sleep(0.1)
        self.pid_path.unlink(missing_ok=True)

    # ---- console ----

    def console_size(self):
        return self.console_path.stat().st_size if self.console_path.exists() else 0

    def console_since(self, offset):
        with open(self.console_path, "rb") as console:
            console.seek(offset)
            return console.read().decode(errors="replace")

    def wait_console(self, text, offset, timeout):
        """Wait for text in the console written after offset; returns the console text since offset"""
        deadline = time.time() + timeout
        while time.time() < deadline:
            console = self.console_since(offset)
            if text in console:
                return console
            time.sleep(0.2)
        raise AssertionError(f"'{text}' not in the cFS console within {timeout} s:\n{self.console_since(offset)[-2000:]}")

    # ---- cFE commands ----

    def cfe_command(self, msg_id, function_code, payload=b""):
        """Send one cFE command packet to ci_lab"""
        length = 8 + len(payload)
        packet = bytearray(struct.pack(">HHHBB", msg_id, 0xC000, length - 7, function_code, 0) + payload)
        checksum = 0xFF
        for byte in packet:
            checksum ^= byte
        packet[7] = checksum
        self.socket.sendto(bytes(packet), CI_LAB_ADDRESS)

    @staticmethod
    def _string(text, size):
        encoded = text.encode()
        assert len(encoded) < size, f"'{text}' does not fit {size} bytes"
        return encoded.ljust(size, b"\0")

    def tbl_load(self, cfs_path):
        offset = self.console_size()
        self.cfe_command(CFE_TBL_CMD_MID, CFE_TBL_LOAD_CC, self._string(cfs_path, CFE_MISSION_MAX_PATH_LEN))
        return offset

    def tbl_validate(self):
        offset = self.console_size()
        payload = struct.pack("<H", CFE_TBL_BUFFER_INACTIVE)
        payload += self._string(TABLE_NAME, CFE_MISSION_TBL_MAX_FULL_NAME_LEN)
        self.cfe_command(CFE_TBL_CMD_MID, CFE_TBL_VALIDATE_CC, payload)
        return offset

    def tbl_activate(self):
        offset = self.console_size()
        payload = self._string(TABLE_NAME, CFE_MISSION_TBL_MAX_FULL_NAME_LEN)
        self.cfe_command(CFE_TBL_CMD_MID, CFE_TBL_ACTIVATE_CC, payload)
        return offset

    def tbl_dump(self, cfs_path):
        """Dump the active table; the file is written on the next Table Services housekeeping cycle"""
        offset = self.console_size()
        self.remove_file(cfs_path)
        payload = struct.pack("<H", CFE_TBL_BUFFER_ACTIVE)
        payload += self._string(TABLE_NAME, CFE_MISSION_TBL_MAX_FULL_NAME_LEN)
        payload += self._string(cfs_path, CFE_MISSION_MAX_PATH_LEN)
        self.cfe_command(CFE_TBL_CMD_MID, CFE_TBL_DUMP_CC, payload)
        return offset

    # ---- cFS file system (/cf is the cf directory beside the executable) ----

    def host_path(self, cfs_path):
        assert cfs_path.startswith("/cf/"), cfs_path
        return self.exe_dir / cfs_path[1:]

    def remove_file(self, cfs_path):
        self.host_path(cfs_path).unlink(missing_ok=True)

    def write_file(self, cfs_path, data):
        self.host_path(cfs_path).write_bytes(data)

    def read_file(self, cfs_path):
        return self.host_path(cfs_path).read_bytes()


# ---- command line: the bench actions ----

CONFIRM_TIMEOUT_S = 10
# Table Services writes a dump file on its housekeeping cycle (4 s in the reference schedule)
DUMP_TIMEOUT_S = 15
# Status the validation callback returns per violated rule (SDD: -1 - rule), as Table Services reports it
RULE_STATUS = {"V0_LAYOUT": 0xFFFFFFFF, "V1_USED_COUNT": 0xFFFFFFFE, "V2_VALUE_SIZE": 0xFFFFFFFD, "V3_DUPLICATE_ID": 0xFFFFFFFC}


def ticks_value(ticks):
    return struct.pack(">I", ticks)


def invalid_image(rule):
    """A table image violating exactly one validation rule; the stored values are never served"""
    image = encode_table([(PRM_ID, ticks_value(46))])
    return {
        "V0_LAYOUT": encode_table([(PRM_ID, ticks_value(44))], capacity=SLOT_CAPACITY + 1),
        "V1_USED_COUNT": encode_table([(PRM_ID, ticks_value(45))], num_used=SLOT_CAPACITY + 1),
        "V2_VALUE_SIZE": image[:20] + struct.pack("<I", SLOT_VALUE_SIZE + 1) + image[24:],
        "V3_DUPLICATE_ID": encode_table([(PRM_ID, ticks_value(47)), (PRM_ID, ticks_value(48))]),
    }[rule]


def short_table_file(ticks):
    """A table file whose header and contents both end after the first slot"""
    return encode_table_file(encode_table([(PRM_ID, ticks_value(ticks))])[: 16 + SLOT_SIZE])


def dump(bench, cfs_path):
    """Dump the active table and decode the file Table Services wrote"""
    offset = bench.tbl_dump(cfs_path)
    bench.wait_console(f"file={cfs_path}:Successfully ", offset, DUMP_TIMEOUT_S)
    return decode_table_file(bench.read_file(cfs_path))


def expect_dump(bench, cfs_path, ticks):
    fields, slots = dump(bench, cfs_path)
    expected = {"capacity": SLOT_CAPACITY, "value_size": SLOT_VALUE_SIZE, "id_size": ID_SIZE, "num_used": 1}
    assert fields == expected, f"dumped layout fields {fields}"
    assert slots == [(PRM_ID, ticks_value(ticks))], f"dumped slots {slots}"


def action_power_on_reset(bench, _):
    offset = bench.power_on_reset()
    assert ES_POWER_ON_START in bench.console_since(offset), "cFE ES did not start with a power-on reset"


def action_processor_reset(bench, _):
    offset = bench.processor_reset()
    console = bench.console_since(offset)
    assert ES_POWER_ON_START not in console, "cFE ES started with a power-on reset"
    assert EVS_LOG_RESTORED in console, "cFE EVS did not restore its log, as it does after a processor reset"


def action_stop(bench, _):
    bench.stop()


def action_remove_table_file(bench, _):
    bench.remove_file(TABLE_FILE)


def action_write_short_table_file(bench, ticks):
    bench.write_file(TABLE_FILE, short_table_file(int(ticks)))


def action_make_table(bench, ticks):
    bench.write_file(LOAD_FILE, encode_table_file(encode_table([(PRM_ID, ticks_value(int(ticks)))])))


def action_make_table_invalid(bench, rule):
    bench.write_file(LOAD_FILE, encode_table_file(invalid_image(rule)))


def action_tbl_load(bench, _):
    offset = bench.tbl_load(LOAD_FILE)
    bench.wait_console("Successful load into working buffer", offset, CONFIRM_TIMEOUT_S)


def action_tbl_validate(bench, rule):
    """Validate the inactive buffer; with a rule, Table Services must report that rule's failure status"""
    offset = bench.tbl_validate()
    if rule is None:
        bench.wait_console(f"validation successful for inactive '{TABLE_NAME}'", offset, CONFIRM_TIMEOUT_S)
    else:
        text = f"validation failed for {TABLE_NAME} 'inactive', Status=0x{RULE_STATUS[rule]:08X}"
        bench.wait_console(text, offset, CONFIRM_TIMEOUT_S)


def action_tbl_activate(bench, _):
    offset = bench.tbl_activate()
    bench.wait_console(f"Successfully Updated '{TABLE_NAME}'", offset, CONFIRM_TIMEOUT_S)


def action_tbl_activate_refused(bench, _):
    offset = bench.tbl_activate()
    bench.wait_console("Cannot activate table, Inactive image not Validated", offset, CONFIRM_TIMEOUT_S)


def action_dump_to_table_file(bench, _):
    """Dump the active table to the table file, then apply the ground correction of the dump header; the table
    contents stay the bytes Table Services wrote"""
    dump(bench, TABLE_FILE)
    bench.write_file(TABLE_FILE, ground_corrected(bench.read_file(TABLE_FILE)))


def action_expect_dump(bench, ticks):
    """Dump the active table and require one used slot holding TICKS_PER_COMMAND = ticks"""
    expect_dump(bench, DUMP_FILE, int(ticks))


ACTIONS = {name[len("action_") :]: function for name, function in list(globals().items()) if name.startswith("action_")}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[2])
    parser.add_argument("--exe-dir", required=True, help="Directory of core-cpu1")
    parser.add_argument("--logs", required=True, help="Directory of cfs-console.log and cfs.pid")
    parser.add_argument("action", choices=sorted(ACTIONS))
    parser.add_argument("argument", nargs="?")
    arguments = parser.parse_args()
    try:
        ACTIONS[arguments.action](Bench(arguments.exe_dir, arguments.logs), arguments.argument)
    except AssertionError as error:
        print(f"bench action {arguments.action} failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
