"""send.py:

Command sender of the TblPrmDb system test bench: resolves a command name given without its leading
module qualifiers (`cmdDisp.CMD_NO_OP_STRING`) against the dictionary and sends it with `fprime-cli command-send`.

The reference deployment's instances live in several modules (`CfsCore.cmdDisp`, `FPrimeApp.echoCommander`),
while fprime-testing-harness v0.1.2 names commands `<instance>.<command>` under one deployment prefix.

The marker command `cmdDisp.CMD_NO_OP_STRING` takes a string, so the GDS logs its argument as `['10']`; the
harness matches a marker command by an integer argument, so the sender rewrites that one argument list to `[10]`
in the command log it has just produced, keeping the GDS's own file beside it as `command.log.orig`. No other
command and no other field is rewritten.

    python3 send.py --dictionary <dictionary.json> --logs <dir> <command> [--arguments ...]
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

MARKER = "cmdDisp.CMD_NO_OP_STRING"
MARKER_ARGUMENT = re.compile(r"\['(\d+)'\]$")


def log_sizes(logs):
    return {log: log.stat().st_size for log in Path(logs).glob("fprime-cli-*/command.log")}


def number_marker_argument(logs, before):
    """Rewrite the marker's quoted argument as an integer in the rows this send appended to a command log; the rows
    as the GDS wrote them are appended to `command.log.orig` beside it"""
    for log, size in log_sizes(logs).items():
        start = before.get(log, 0)
        if size <= start:
            continue
        data = log.read_bytes()
        with open(log.with_name("command.log.orig"), "ab") as original:
            original.write(data[start:])
        rows = [MARKER_ARGUMENT.sub(r"[\1]", row) for row in data[start:].decode("utf-8").splitlines()]
        log.write_bytes(data[:start] + "".join(row + "\n" for row in rows).encode("utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[2])
    parser.add_argument("--dictionary", required=True)
    parser.add_argument("--logs", required=True)
    parser.add_argument("command")
    parser.add_argument("--arguments", nargs="*", default=[])
    arguments = parser.parse_args()
    with open(arguments.dictionary, encoding="utf-8") as dictionary:
        names = [command["name"] for command in json.load(dictionary)["commands"]]
    matches = [name for name in names if name == arguments.command or name.endswith("." + arguments.command)]
    if len(matches) != 1:
        print(f"send: '{arguments.command}' names {len(matches)} commands of the dictionary", file=sys.stderr)
        return 2
    line = ["fprime-cli", "command-send", "--dictionary", arguments.dictionary, "--logs", arguments.logs, matches[0]]
    before = log_sizes(arguments.logs)
    status = subprocess.run(line + ["--arguments"] + arguments.arguments, check=False).returncode
    if matches[0].endswith("." + MARKER):
        number_marker_argument(arguments.logs, before)
    return status


if __name__ == "__main__":
    sys.exit(main())
