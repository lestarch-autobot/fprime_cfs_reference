# TblPrmDb system tests

System test plan and harness for `FPrimeCfs::TblPrmDb` in the reference deployment, built on
`fprime-testing-harness` v0.1.2 (`fth`; `LeStarch/fprime-testing-harness`, commit `855dd4f`).

| File | Content |
|---|---|
| `plan.json` | The plan: tests, windows, pass rules, requirement trace, decisions, not covered. Source of truth. |
| `plan.md` | Rendered from `plan.json` by `fth render-plan`. Do not edit. |
| `faults-menu.json` | Rendered from the plan by `fth planted-faults-menu`. Do not edit. |
| `planted_faults.py` | The planted faults, which a correct harness must detect. |
| `stimulus/test_plan.py` | One pytest function per plan test; the named checks are the pass rules. |
| `bench.json` | Command lines of the bench: ground system, recorder, sender, and the bench actions. |
| `bench.py` | Bench actions: starts and stops cFS, sends cFE ES and TBL commands, encodes and decodes table files. |
| `recorder.py`, `send.py` | Adapters between the GDS log and command names of this deployment and `fth`. |
| `checks/test_unchanged.py` | Known-answer test of the one check function of the stimulus. |
| `run.sh` | Development run against the native build. |

```bash
fth verify-plan test/system/TblPrmDb/plan.json --tests test/system/TblPrmDb/stimulus --bench test/system/TblPrmDb/bench.json
python3 -B -m pytest -p no:cacheprovider test/system/TblPrmDb/checks
test/system/TblPrmDb/run.sh /tmp/tblprmdb-run
```

A run restarts cFS about 20 times and takes about 20 minutes. `bench.py` proves each reset type from the
cFS console (`<run-dir>/record/raw/cfs-console.log`), not from telemetry: the cFE ES lines of a commanded
processor reset and of a power-on start, not the PSP line that repeats the `--reset` argument. The tests run
in plan order in one session.
