#!/bin/bash
# Run of the TblPrmDb system tests against the native cFS build.
#
#   test/system/TblPrmDb/run.sh <run-dir> [pytest arguments]
#
# Run from the repository root, in the project virtual environment, after `make install`. The tests are plain
# pytest on the F Prime GDS integration test API (fprime-gds). The GDS logs and the cFS console are written to
# <run-dir>/record/raw, the junit to <run-dir>/runner. Plant a fault with `--plant <test>=<fault>`
# (planted_faults.py): that test must then fail.
set -u
RUN=${1:?usage: run.sh <run-dir> [pytest arguments]}
shift
P=test/system/TblPrmDb
RAW=$RUN/record/raw
DICT=build-artifacts/exe/Linux/fprime_app/dict/FPrimeDeploymentTopologyDictionary.json
BENCH="python3 $P/bench.py --exe-dir build-artifacts/exe/cpu1 --logs $RAW"
mkdir -p "$RAW" "$RUN/runner"
GDS=
cleanup() {
    [ -n "$GDS" ] && kill -INT -- -$GDS 2> /dev/null && timeout 5 tail --pid=$GDS -f /dev/null
    [ -n "$GDS" ] && kill -KILL -- -$GDS 2> /dev/null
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
python3 -m pytest $P/test_plan.py -p no:cacheprovider -q --junitxml="$RUN/runner/junit.xml" \
    --dictionary $DICT --logs "$RUN/runner" --exe-dir build-artifacts/exe/cpu1 --bench-logs "$RAW" "$@"
exit $?
