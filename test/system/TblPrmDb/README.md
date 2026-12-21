# TblPrmDb system tests

System test plan and tests for `FPrimeCfs::TblPrmDb` in the reference deployment. The tests are plain pytest
on the stock F Prime GDS integration test API (`fprime_gds.common.testing_fw`, the `fprime_test_api` fixture).

| File | Content |
|---|---|
| `plan.md` | The plan: tests, windows, pass rules, requirement trace, decisions, not covered. |
| `test_plan.py` | One pytest function per plan test; the named rules are the pass rules of the plan. |
| `conftest.py` | Fixtures: marker-delimited windows over the test API's histories, the rule evaluation, bench actions. |
| `planted_faults.py` | The planted faults, which the pass rules must detect (`--plant <test>=<fault>`). |
| `bench.py` | Bench actions: starts and stops cFS, sends cFE ES and TBL commands, encodes and decodes table files. |
| `test_unchanged.py` | Known-answer test of the one check function of `test_plan.py`. |
| `run.sh` | Starts cFS and the GDS, runs the tests, stops both. |

```bash
python3 -m pytest -p no:cacheprovider test/system/TblPrmDb/test_unchanged.py
test/system/TblPrmDb/run.sh /tmp/tblprmdb-run
test/system/TblPrmDb/run.sh /tmp/tblprmdb-fault --plant L3-1=set_wrong_value -k L3_1   # must fail
```

A run restarts cFS about 20 times and takes about 40 minutes. The tests run in plan order in one session.

The test API sees what the F Prime dictionary describes: events and telemetry channels. What it does not see
is read by `bench.py`, and a bench action that is not confirmed fails the test:

- cFE Table Services results (load, validation status, activation, dump) and the reset type, on the cFS console
  (`<run-dir>/record/raw/cfs-console.log`): the cFE ES lines of a commanded processor reset and of a power-on
  start, not the PSP line that repeats the `--reset` argument.
- The table contents, in a Table Services dump file decoded by `bench.py`.

Every rule result of a run, holding or failing, is appended to `<run-dir>/runner/rules.log`. With a fault
planted, the failure of the test and that file say whether a rule named for the fault in `planted_faults.py`
detected it.
