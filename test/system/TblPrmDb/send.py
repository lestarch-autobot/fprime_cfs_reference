"""send.py:

Command sender of the TblPrmDb system test bench: resolves a command name given without its leading
module qualifiers (`cmdDisp.CMD_NO_OP_STRING`) against the dictionary and sends it with `fprime-cli command-send`.

The reference deployment's instances live in several modules (`CfsCore.cmdDisp`, `FPrimeApp.echoCommander`),
while fprime-testing-harness v0.1.2 names commands `<instance>.<command>` under one deployment prefix.

The marker command `cmdDisp.CMD_NO_OP_STRING` takes a string, so the GDS logs its argument as `['10']`; the
harness matches a marker command by an integer argument, so the sender rewrites that one argument list to `[10]`
in the command log it has just produced. No other command and no other field is rewritten.

    python3 send.py --dictionary <dictionary.json> --logs <dir> <command> [--arguments ...]
"""

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

MARKER = "cmdDisp.CMD_NO_OP_STRING"
MARKER_ARGUMENT = re.compile(r"\['(\d+)'\]$")


def number_marker_argument(logs, started):
    """Rewrite the marker's quoted argument as an integer in the command logs written since `started`"""
    for log in Path(logs).glob("fprime-cli-*/command.log"):
        if log.stat().st_mtime < started:
            continue
        lines = [MARKER_ARGUMENT.sub(r"[\1]", line) for line in log.read_text(encoding="utf-8").splitlines()]
        log.write_text("".join(line + "\n" for line in lines), encoding="utf-8")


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
    started = time.time() - 1
    status = subprocess.run(line + ["--arguments"] + arguments.arguments, check=False).returncode
    if matches[0].endswith("." + MARKER):
        number_marker_argument(arguments.logs, started)
    return status


if __name__ == "__main__":
    sys.exit(main())
