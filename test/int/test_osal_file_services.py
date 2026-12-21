"""test_osal_file_services.py:

Integration tests of the Os::File, Os::Directory and Os::FileSystem implementations on the cFS
OSAL (libs/fprime_cfs/FPrimeCfs/Os/Cfs), run on the POSIX OSAL of the running system, on its
/cf and /ram volumes.

The scenario file of fprime_cfs lists single Os calls, each with the status and the values it
must return. The unit tests of fprime_cfs run the same file on their in-memory fake of OSAL,
so the fake and the real OSAL are held to one set of expected results. Here each call is one
command of FPrimeApp.osalProbe, a test support component, whose event reports what the call
returned.

The stock Svc.FileManager of the deployment is tested on the same volumes as well.
"""

from pathlib import Path

import pytest

from cfs_support import PROBE, osal_objects

SCENARIO = (
    Path(__file__).resolve().parents[2]
    / "libs"
    / "fprime_cfs"
    / "FPrimeCfs"
    / "Os"
    / "Cfs"
    / "test"
    / "osal-file-scenario.txt"
)
FILE_MANAGER = "FPrimeApp.fileManager"
TIMEOUT_S = 5
# Entries read by one dirlist step at most
MAX_ENTRIES = 16
# Everything the scenario and the file manager test may leave behind when they fail part-way
LEFTOVER_FILES = (
    "f", "g", "t", "m", "m2", "b", "c", "x", "new", "open", "o1", "o2",
    "sub/a", "sub/b", "sub2/a", "e/a", "e2/a", "fm/a", "fm/b",
)  # fmt: skip
LEFTOVER_DIRECTORIES = ("sub/d", "sub", "sub2", "e", "e2", "empty", "fm", "")


def text(value):
    """A value of an event argument as a scenario word; '-' stands for the empty string"""
    return str(value) if str(value) != "" else "-"


def probe(api, command, args, event):
    """Run one probe command and return the argument values of its event as words"""
    api.clear_histories()
    api.send_and_assert_command(f"{PROBE}.{command}", args, max_delay=TIMEOUT_S)
    result = api.await_event(f"{PROBE}.{event}", start=0, timeout=TIMEOUT_S)
    assert result, f"No {event} event after {command} {args}"
    return [text(arg.val) for arg in result.get_args()]


def execute(api, words):
    """Run one scenario step, given as its words, and return the words of its result"""
    name, args = words[0], words[1:]
    if name == "fs":
        operation, path, path2 = args[0], args[1], args[2] if len(args) > 2 else ""
        return probe(api, "FS_OP", [operation, path, path2], "FsResult")[1:]
    if name == "open":
        return probe(api, "FILE_OPEN", [args[0], args[1], args[2:] == ["overwrite"]], "FileOpened")[2:]
    if name == "close":
        return probe(api, "FILE_CLOSE", [], "FileClosed")
    if name == "write":
        return probe(api, "FILE_WRITE", [args[0]], "FileWritten")
    if name == "read":
        return probe(api, "FILE_READ", [int(args[0])], "FileRead")
    if name == "seek":
        return probe(api, "FILE_SEEK", [int(args[0]), args[1] == "abs"], "FileSeek")
    if name == "size":
        return probe(api, "FILE_SIZE", [], "FileSize")
    if name == "diropen":
        return probe(api, "DIR_OPEN", [args[0], args[1]], "DirOpened")[2:]
    if name == "dirread":
        return probe(api, "DIR_READ", [], "DirEntry")
    if name == "dirlist":
        # Every remaining entry, sorted: OSAL does not define the order of a directory
        names = []
        for _ in range(MAX_ENTRIES):
            status, entry = probe(api, "DIR_READ", [], "DirEntry")
            if status != "OP_OK":
                return sorted(names) + [status]
            names.append(entry)
        return sorted(names) + ["MORE"]
    if name == "dirrewind":
        return probe(api, "DIR_REWIND", [], "DirRewound")
    if name == "dirclose":
        return probe(api, "DIR_CLOSE", [], "DirClosed")
    if name == "end":
        return []
    raise ValueError(f"Unknown scenario step '{name}'")


def read_scenario(path=SCENARIO):
    """Steps of the scenario file: (line number, step words, expected result words)

    A line is `step words -> result words`; `#` starts a comment. A `*` result word matches
    any word: the free space of a volume is not predictable.
    """
    steps = []
    for number, line in enumerate(path.read_text(encoding="ascii").splitlines(), start=1):
        line = line.split("#", 1)[0].strip()
        if line:
            step, _, expected = line.partition("->")
            steps.append((number, step.split(), expected.split()))
    return steps


def matches(actual, expected):
    """Whether result words are the expected ones"""
    return len(actual) == len(expected) and all(e in ("*", a) for a, e in zip(actual, expected))


def clean(api):
    """Close the file and the directory of the probe and remove what a failed run left"""
    execute(api, ["close"])
    execute(api, ["dirclose"])
    for volume in ("/cf", "/ram"):
        for name in LEFTOVER_FILES:
            execute(api, ["fs", "REMOVE_FILE", f"{volume}/probe/{name}"])
        for name in LEFTOVER_DIRECTORIES:
            execute(api, ["fs", "REMOVE_DIRECTORY", f"{volume}/probe/{name}".rstrip("/")])
        # A leftover outside the lists above would change the results of the next test
        left = execute(api, ["fs", "GET_PATH_TYPE", f"{volume}/probe"])
        assert left[0] == "DOESNT_EXIST", f"{volume}/probe could not be removed: {left}"


@pytest.fixture
def clean_volumes(fprime_test_api):
    """Start from volumes without the probe directories, and leave them so"""
    clean(fprime_test_api)
    yield
    clean(fprime_test_api)


def test_scenario_on_real_osal(fprime_test_api, clean_volumes):
    """Every Os call of the scenario returns on the POSIX OSAL what the scenario expects, and
    the scenario leaves no OSAL stream or directory object open"""
    before = osal_objects(fprime_test_api)
    steps = read_scenario()
    assert steps, f"No step in {SCENARIO}"
    differences = []
    for number, step, expected in steps:
        actual = execute(fprime_test_api, step)
        verdict = "ok" if matches(actual, expected) else f"EXPECTED {' '.join(expected)}"
        print(f"{number:4}: {' '.join(step)} -> {' '.join(actual)}  [{verdict}]")
        if verdict != "ok":
            differences.append(f"line {number}: {' '.join(step)} -> {' '.join(actual)}, expected {' '.join(expected)}")
    assert not differences, f"{len(differences)} of {len(steps)} steps differ:\n" + "\n".join(differences)
    assert osal_objects(fprime_test_api) == before


def file_manager(api, command, args, event):
    """Run one Svc.FileManager command and await its completion event"""
    api.clear_histories()
    api.send_and_assert_command(f"{FILE_MANAGER}.{command}", args, max_delay=TIMEOUT_S)
    result = api.await_event(f"{FILE_MANAGER}.{event}", start=0, timeout=TIMEOUT_S)
    assert result, f"No {event} event after {command} {args}"
    return result


def test_file_manager_on_real_osal(fprime_test_api, clean_volumes):
    """The stock Svc.FileManager creates, lists, appends, measures, moves across the volumes
    and removes on the POSIX OSAL"""
    api = fprime_test_api
    for volume in ("/cf", "/ram"):
        file_manager(api, "CreateDirectory", [f"{volume}/probe"], "CreateDirectorySucceeded")
    file_manager(api, "CreateDirectory", ["/cf/probe/fm"], "CreateDirectorySucceeded")
    # Content comes from the probe: the file manager writes no file of its own
    assert execute(api, ["open", "/cf/probe/fm/a", "OPEN_CREATE"]) == ["OP_OK"]
    assert execute(api, ["write", "0123456789"]) == ["OP_OK", "10"]
    execute(api, ["close"])
    size = file_manager(api, "FileSize", ["/cf/probe/fm/a"], "FileSizeSucceeded")
    assert size.get_args()[1].val == 10
    file_manager(api, "AppendFile", ["/cf/probe/fm/a", "/cf/probe/fm/b"], "AppendFileSucceeded")
    file_manager(api, "AppendFile", ["/cf/probe/fm/a", "/cf/probe/fm/b"], "AppendFileSucceeded")
    size = file_manager(api, "FileSize", ["/cf/probe/fm/b"], "FileSizeSucceeded")
    assert size.get_args()[1].val == 20

    api.clear_histories()
    api.send_and_assert_command(f"{FILE_MANAGER}.ListDirectory", ["/cf/probe/fm"], max_delay=TIMEOUT_S)
    assert api.await_event(f"{FILE_MANAGER}.ListDirectorySucceeded", start=0, timeout=TIMEOUT_S * 2)
    listed = api.get_event_test_history().retrieve()
    entries = {
        (event.get_args()[1].val, event.get_args()[2].val)
        for event in listed
        if event.get_template().get_full_name() == f"{FILE_MANAGER}.DirectoryListing"
    }
    assert entries == {("a", 10), ("b", 20)}

    # Across the volumes OS_rename fails and Os::FileSystem::moveFile copies and removes
    file_manager(api, "MoveFile", ["/cf/probe/fm/b", "/ram/probe/b"], "MoveFileSucceeded")
    assert execute(api, ["fs", "GET_PATH_TYPE", "/cf/probe/fm/b"])[0] == "DOESNT_EXIST"
    size = file_manager(api, "FileSize", ["/ram/probe/b"], "FileSizeSucceeded")
    assert size.get_args()[1].val == 20
    # A failure is reported with the status of the Os call
    api.clear_histories()
    api.send_command(f"{FILE_MANAGER}.RemoveDirectory", ["/cf/probe/fm"])
    failed = api.await_event(f"{FILE_MANAGER}.DirectoryRemoveError", start=0, timeout=TIMEOUT_S)
    assert failed, "No DirectoryRemoveError for a directory that is not empty"
    assert failed.get_args()[0].val == "/cf/probe/fm"
    assert execute(api, ["fs", "GET_PATH_TYPE", "/cf/probe/fm"]) == ["OP_OK", "1"]
    file_manager(api, "RemoveFile", ["/ram/probe/b", False], "RemoveFileSucceeded")
    file_manager(api, "RemoveFile", ["/cf/probe/fm/a", False], "RemoveFileSucceeded")
    file_manager(api, "RemoveDirectory", ["/cf/probe/fm"], "RemoveDirectorySucceeded")
    for volume in ("/cf", "/ram"):
        file_manager(api, "RemoveDirectory", [f"{volume}/probe"], "RemoveDirectorySucceeded")
