#!/bin/bash
# Development run of the TblPrmDb system test plan against the native cFS build.
#
#   test/system/TblPrmDb/run.sh <run-dir> [pytest arguments]
#
# Run from the repository root, in the project virtual environment, after `make install`. Needs
# fprime-testing-harness v0.1.2 (`fth`) installed. The raw logs and the cFS console are written to
# <run-dir>/record/raw, the junit to <run-dir>/runner. This is not a run for record: it has no manifest
# and no sealed draw. Plant a fault with `--fth-plant=<test>=<fault>`.
set -u
RUN=${1:?usage: run.sh <run-dir> [pytest arguments]}
shift
P=test/system/TblPrmDb
RAW=$RUN/record/raw
DICT=build-artifacts/exe/Linux/fprime_app/dict/FPrimeDeploymentTopologyDictionary.json
BENCH="python3 $P/bench.py --exe-dir build-artifacts/exe/cpu1 --logs $RAW"
mkdir -p "$RAW" "$RUN/runner"
GDS=
RECORDER=
cleanup() {
    # The recorder gets time to copy the last rows before it and the GDS are killed
    if [ -n "$RECORDER" ]; then
        kill -INT -- -$RECORDER 2> /dev/null && timeout 15 tail --pid=$RECORDER -f /dev/null
        kill -KILL -- -$RECORDER 2> /dev/null
        wait $RECORDER || echo "run.sh: recorder status $? (see $RAW/recorder.out and recorder-summary.txt)" >&2
    fi
    [ -n "$GDS" ] && kill -INT -- -$GDS 2> /dev/null && timeout 5 tail --pid=$GDS -f /dev/null
    for group in $RECORDER $GDS; do kill -KILL -- -$group 2> /dev/null; done
    $BENCH stop
    # Leave no table file behind: a later power-on start, of test/int for one, would load it
    $BENCH remove_table_file
}
trap cleanup EXIT
trap 'exit 130' INT TERM
$BENCH stop
# The bench supervises its own cFS only: one left by another suite (test/int) would share the ports
if pgrep -x core-cpu1 > /dev/null; then
    echo "run.sh: another core-cpu1 is running; stop it first" >&2
    exit 1
fi
$BENCH remove_table_file
$BENCH power_on_reset || exit 1
setsid fprime-gds -n --dictionary $DICT --communication-selection cfs-lab --framing-selection cfs --gui none \
    --logs "$RAW" > "$RAW/gds.out" 2>&1 &
GDS=$!
sleep 10
setsid python3 $P/recorder.py --dictionary $DICT --logs "$RAW" > "$RAW/recorder.out" 2>&1 &
RECORDER=$!
sleep 3
# fth refuses a stimulus directory that holds __pycache__
PYTHONDONTWRITEBYTECODE=1 python3 -P -m pytest $P/stimulus -p fth.pytest_plugin -p no:cacheprovider -q \
    --junitxml="$RUN/runner/junit.xml" -o junit_family=xunit1 \
    --fth-plan=$P/plan.json --fth-run-dir="$RUN" --fth-bench=$P/bench.json "$@"
exit $?
