"""recorder.py:

Recorder of the TblPrmDb system test bench: runs `fprime-cli events` and rewrites its event and channel log
lines into the form fprime-testing-harness v0.1.2 exports.

The cFS reference deployment stamps its time with time base 2, which the GDS logs as an ISO date
(`1970-01-12T14:03:35.576932,(2(0)-1001015:576932),...`); the harness reads only the processor-time form
(`TB_PROC_TIME: 1001015.576932s, context=0,(2(0)-1001015:576932),...`). The seconds and microseconds are copied
from the time tag of the line; nothing else of a line changes. The GDS's own logs stay in <logs>/gds-recorder.

    python3 recorder.py --dictionary <dictionary.json> --logs <dir>
"""

import argparse
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

LINE = re.compile(r"^[^,]*,(\((\d+)\((\d+)\)-(\d+):(\d+)\),.*)$")
LOGS = ("event.log", "channel.log")
POLL_S = 0.1


def rewritten(line):
    """The line with its leading time field in the processor-time form; None when it is not a log row"""
    match = LINE.match(line)
    if match is None:
        return None
    return f"TB_PROC_TIME: {int(match.group(4))}.{int(match.group(5)):06d}s, context={match.group(3)},{match.group(1)}"


def copy_new_lines(source_dir, offsets, outputs):
    """Rewrite the complete lines appended to the GDS logs since the last call"""
    for name in LOGS:
        sources = sorted(source_dir.glob(f"*/{name}"))
        if not sources:
            continue
        with open(sources[0], "rb") as source:
            source.seek(offsets[name])
            data = source.read()
        complete = data.rfind(b"\n") + 1
        offsets[name] += complete
        for line in data[:complete].decode(errors="replace").splitlines():
            row = rewritten(line)
            if row is not None:
                outputs[name].write(row + "\n")
        outputs[name].flush()


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[2])
    parser.add_argument("--dictionary", required=True)
    parser.add_argument("--logs", required=True)
    arguments = parser.parse_args()
    logs = Path(arguments.logs)
    source_dir = logs / "gds-recorder"
    output_dir = logs / time.strftime("fprime-cli-%Y_%m_%d-%H_%M_%S")
    source_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True)
    outputs = {name: open(output_dir / name, "w", encoding="utf-8") for name in LOGS}
    offsets = {name: 0 for name in LOGS}
    cli = subprocess.Popen(
        ["fprime-cli", "events", "--dictionary", arguments.dictionary, "--logs", str(source_dir)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.STDOUT,
    )
    stopping = []
    for number in (signal.SIGINT, signal.SIGTERM):
        signal.signal(number, lambda *_: stopping.append(True))
    while not stopping and cli.poll() is None:
        copy_new_lines(source_dir, offsets, outputs)
        time.sleep(POLL_S)
    if cli.poll() is None:
        cli.send_signal(signal.SIGINT)
        try:
            cli.wait(20)
        except subprocess.TimeoutExpired:
            cli.kill()
    copy_new_lines(source_dir, offsets, outputs)
    return 0


if __name__ == "__main__":
    sys.exit(main())
