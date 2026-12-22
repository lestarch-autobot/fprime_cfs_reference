"""conftest.py:

Fixtures of the TblPrmDb system tests, on the stock F Prime GDS integration test API (the `fprime_test_api`
fixture of `fprime_gds.common.testing_fw.pytest_integration`, an `IntegrationTestAPI`) and plain pytest.

A test sends its stimulus inside ``with window(start, end):`` and declares there the pass rules of the window
(plan.md) with `require` and `check`. The window is delimited by two marker commands,
`cmdDisp.CMD_NO_OP_STRING("<id>")`. When it closes, every declared rule is judged over the events and the
telemetry samples the test API received between the two markers, and the test fails with the list of the rules
that do not hold.

cFE Table Services, the resets and the table files are outside the view of the test API: they are bench actions
(bench.py), which read the cFS console and the dump files. A bench action that is not confirmed fails the test.
"""
import re
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import planted_faults  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
MARKER_COMMAND = "CfsCore.cmdDisp.CMD_NO_OP_STRING"
MARKER_EVENT = "CfsCore.cmdDisp.NoOpStringReceived"
COMPLETED = "CfsCore.cmdDisp.OpCodeCompleted"
STD = "STD"
ABS = "ABS"
MARKERS = "both markers present"
# plan.md, standard complete block and absolute rules
STD_RULES = (MARKERS, "commands_sent == count(event cmdDisp.OpCodeCompleted)", "Prm samples >= 2")
ABS_RULES = (
    "event tblPrmDb.TableFull count == 0",
    "event tblPrmDb.ValueTooLarge count == 0",
    "event tblPrmDb.TableNotLoaded count == 0",
    "event cmdDisp.OpCodeError count == 0",
)
# Channels of the telemetry packet the plan reads
PRM_PACKET = (
    "tblPrmDb.TableState",
    "echoCommander.TicksPerCommand",
    "tblPrmDb.TableUpdatedCount",
    "tblPrmDb.TableFullCount",
    "tblPrmDb.ValueTooLargeCount",
    "tblPrmDb.TableNotLoadedCount",
    "tblPrmDb.TableServiceErrorCount",
)
# A marker command is answered within this time, also just after a reset
MARKER_TIMEOUT_S = 30
COMMAND_TIMEOUT_S = 30
# Longest bench action: a processor reset
ACTION_TIMEOUT_S = 180

CHANNEL_RULE = re.compile(r"^(last|first|delta)\(([\w.]+)\) == (\S+)$")
EVENT_RULE = re.compile(r"^event ([\w.]+) count == (\d+)$")


def pytest_addoption(parser):
    parser.addoption("--exe-dir", default=str(ROOT / "build-artifacts" / "exe" / "cpu1"),
                     help="Directory of core-cpu1")
    parser.addoption("--bench-logs", default=None,
                     help="Directory of the cFS console log and pid file of bench.py (the --logs of the bench "
                          "that started cFS)")
    parser.addoption("--plant", action="append", default=[], metavar="TEST=FAULT",
                     help="Plant a fault of planted_faults.py in the stimulus of a test, e.g. L3-1=set_wrong_value; "
                          "the test must then fail")


def pytest_configure(config):
    config.addinivalue_line("markers", "req(*ids): requirements a test covers (plan.md, traceability)")
    for name in config.getoption("--plant"):
        test_id, _, fault = name.partition("=")
        assert fault in planted_faults.FAULTS, f"--plant: no planted fault '{fault}'"
        assert test_id in planted_faults.FAULTS[fault]["fails"], f"--plant: '{fault}' does not apply to {test_id}"


class Names:
    """Resolves the names of plan.md, given without the module of the instance (`tblPrmDb.TableState`), to the
    full names of the dictionary (`FPrimeApp.tblPrmDb.TableState`)"""

    def __init__(self, api):
        self.known = {
            "command": list(api.pipeline.dictionaries.command_name),
            "event": list(api.pipeline.dictionaries.event_name),
            "channel": list(api.pipeline.dictionaries.channel_name),
        }

    def full(self, kind, name):
        matches = [known for known in self.known[kind] if known == name or known.endswith("." + name)]
        assert len(matches) == 1, f"'{name}' names {len(matches)} {kind}s of the dictionary"
        return matches[0]


class Window:
    """The events and telemetry samples received between two markers, and the rules declared on them"""

    def __init__(self, session, start, end):
        self.session = session
        self.start = start
        self.end = end
        self.rules = []
        self.sent = 0
        # Histories of the test API in order of arrival, not of flight software time: a reset inside the window
        # sets the time back
        self.event_history = session.api.get_event_subhistory(fsw_order=False)
        self.telemetry_history = session.api.get_telemetry_subhistory(fsw_order=False)
        self.events = []
        self.samples = []

    def release(self):
        self.session.api.remove_event_subhistory(self.event_history)
        self.session.api.remove_telemetry_subhistory(self.telemetry_history)

    # ---- record -------------------------------------------------------------------------------------------

    def channel(self, name):
        """Samples of a channel in the window, in order of arrival: objects with a `value`"""
        full = self.session.names.full("channel", name)
        return [SimpleNamespace(value=sample.get_val(), time=sample.get_time())
                for sample in self.samples if sample.get_template().get_full_name() == full]

    def event(self, name):
        """Events of one name in the window, in order of arrival"""
        full = self.session.names.full("event", name)
        return [event for event in self.events if event.get_template().get_full_name() == full]

    def marker_seen(self, marker):
        return any(str(event.get_args()[0].val) == str(marker) for event in self.event(MARKER_EVENT))

    # ---- rules --------------------------------------------------------------------------------------------

    def judge(self, rule, function=None):
        """(holds, detail) of one named rule"""
        if function is not None:
            return function(SimpleNamespace(window=self))
        if rule == MARKERS:
            seen = [marker for marker in (self.start, self.end) if self.marker_seen(marker)]
            return len(seen) == 2, f"markers seen {seen}"
        if rule == "commands_sent == count(event cmdDisp.OpCodeCompleted)":
            # Without the markers on either side: the two marker commands are confirmed by their own events
            marker_opcode = self.session.api.translate_command_name(MARKER_COMMAND)
            completed = [event for event in self.event(COMPLETED) if event.get_args()[0].val != marker_opcode]
            return len(completed) == self.sent, f"{self.sent} sent, {len(completed)} completed"
        if rule == "Prm samples >= 2":
            counts = {name: len(self.channel(name)) for name in PRM_PACKET}
            return min(counts.values()) >= 2, f"samples {counts}"
        match = CHANNEL_RULE.match(rule)
        if match is not None:
            kind, name, expected = match.groups()
            values = [row.value for row in self.channel(name)]
            if not values:
                return False, "no sample"
            actual = {"last": values[-1], "first": values[0]}.get(kind)
            if kind == "delta":
                actual = values[-1] - values[0]
            return str(actual) == expected, f"{kind} is {actual}; samples {values}"
        match = EVENT_RULE.match(rule)
        if match is not None:
            count = len(self.event(match.group(1)))
            return count == int(match.group(2)), f"count is {count}"
        raise ValueError(f"Not a rule of the plan: '{rule}'")

    def close(self):
        """Judge every declared rule, record each result in rules.log, and fail the test with the rules that do
        not hold. With a fault planted, the failure says whether a rule named for the fault detected it."""
        failures = []
        failed_names = []
        lines = []
        for kind, rule, function in self.rules:
            names = {STD: STD_RULES, ABS: ABS_RULES}.get(rule, (rule,))
            for name in names:
                holds, detail = self.judge(name, function)
                lines.append(f"{self.session.test_id} window {self.start}-{self.end} {kind} '{name}': "
                             f"{'holds' if holds else 'FAILS'} ({detail})")
                if not holds:
                    failures.append(f"{kind} '{name}': {detail}")
                    failed_names.append(name)
        verdict = ""
        if self.session.faults and failures:
            named = [rule for fault in self.session.faults
                     for rule in planted_faults.FAULTS[fault]["fails"][self.session.test_id]]
            detected = [name for name in failed_names if name in named]
            verdict = (f"Planted fault detected by its named rules {detected}\n" if detected else
                       f"PLANTED FAULT NOT DETECTED BY ITS NAMED RULES {named}\n")
            lines.append(f"{self.session.test_id} window {self.start}-{self.end} {verdict.strip()}")
        print("\n".join(lines))
        with open(self.session.rules_log, "a", encoding="utf-8") as log:
            log.write("\n".join(lines) + "\n")
        assert not failures, f"{verdict}Window {self.start}-{self.end}:\n" + "\n".join(failures)


class Session:
    """State shared by the fixtures of one test"""

    def __init__(self, api, config, test_id):
        self.api = api
        self.names = Names(api)
        self.config = config
        self.test_id = test_id
        self.current = None
        # Every rule result of the run, kept with the logs of the run
        self.rules_log = Path(config.getoption("--logs") or ".") / "rules.log"
        self.faults = [name.partition("=")[2] for name in config.getoption("--plant")
                       if name.partition("=")[0] == test_id]

    def marker(self, marker):
        """Send a marker and wait for the event that returns it"""
        self.api.send_command(MARKER_COMMAND, [str(marker)])
        found = self.api.await_event(MARKER_EVENT, args=[str(marker)], history=self.current.event_history, start=0,
                                     timeout=MARKER_TIMEOUT_S)
        assert found, f"Marker {marker} did not return within {MARKER_TIMEOUT_S} s"

    def open(self, start, end):
        assert self.current is None, "Windows do not nest"
        self.current = Window(self, start, end)
        self.marker(start)
        return self.current

    def close(self, failed):
        window = self.current
        try:
            if failed:
                return
            self.marker(window.end)
            window.events = window.event_history.retrieve()
            window.samples = window.telemetry_history.retrieve()
        finally:
            self.current = None
            window.release()
        window.close()

    def send(self, command, args):
        """Send one command of the stimulus, through the planted faults of the test, and await its completion"""
        commands = [(command, list(args))]
        for fault in self.faults:
            planted = []
            for name, arguments in commands:
                result = planted_faults.FAULTS[fault]["function"](self.test_id, name, arguments)
                planted += result if result and isinstance(result[0], tuple) else [(name, result)]
            commands = planted
        for name, arguments in commands:
            self.current.sent += 1
            self.api.send_and_assert_command(self.names.full("command", name), arguments, timeout=COMMAND_TIMEOUT_S)


@pytest.fixture
def session(fprime_test_api, request):
    test_id = request.node.name.replace("test_", "").replace("_", "-")
    return Session(fprime_test_api, request.config, test_id)


@pytest.fixture
def window(session):
    """``with window(start, end):`` — the window between the markers `start` and `end`"""

    class Context:
        def __init__(self, start, end):
            self.start = start
            self.end = end

        def __enter__(self):
            return session.open(self.start, self.end)

        def __exit__(self, exception_type, *_):
            session.close(failed=exception_type is not None)
            return False

    return Context


@pytest.fixture
def send(session):
    """send(command, args): one command of the stimulus, counted by the completeness rule of the window"""
    return session.send


@pytest.fixture
def require(session):
    """require(rule): a completeness rule of the open window (the record is whole), judged when it closes"""
    return lambda rule: session.current.rules.append(("require", rule, None))


@pytest.fixture
def check(session):
    """check(rule) or check(name, function): a pass rule of the open window, judged when it closes"""
    return lambda rule, function=None: session.current.rules.append(("check", rule, function))


@pytest.fixture
def bench(session, request):
    """Waits and bench actions"""
    exe_dir = request.config.getoption("--exe-dir")
    logs = request.config.getoption("--bench-logs")
    assert logs, "Pass --bench-logs: the log directory of the bench that started cFS (see run.sh)"

    def action(line):
        """Run `bench.py <line>`, e.g. "make_table 33"; the test fails when the bench does not confirm it"""
        command = [sys.executable, str(HERE / "bench.py"), "--exe-dir", exe_dir, "--logs", logs] + line.split()
        result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=ACTION_TIMEOUT_S,
                                check=False)
        print(f"bench action '{line}': status {result.returncode}\n{result.stdout}{result.stderr}")
        assert result.returncode == 0, f"Bench action '{line}' not confirmed:\n{result.stdout}{result.stderr}"

    def wait_samples(channel, count, timeout):
        """Wait for `count` further samples of a channel"""
        full = session.names.full("channel", channel)
        found = session.api.await_telemetry_count(count, full, history=session.current.telemetry_history,
                                                  timeout=timeout)
        assert len(found) >= count, f"{len(found)} of {count} samples of {channel} within {timeout} s"

    return SimpleNamespace(action=action, wait=time.sleep, wait_samples=wait_samples)
