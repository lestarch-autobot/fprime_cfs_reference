# TblPrmDb system test plan

## 0 Scope
- UUT: `FPrimeCfs.TblPrmDb`, SHA recorded in the manifest at stage 2.
- Deployment: the `fprime_cfs_reference` **system deployment** (`fprime_app` in cFS cpu1, native simulation) with `tblPrmDb` instantiated, `loadParameters()` called, and one parameter added to the deployment's own `EchoCommander`: `TICKS_PER_COMMAND` (U32, default `ECHO_COMMANDER_TICKS_PER_COMMAND` = 10) with channel `TicksPerCommand` reporting the value in use. No harness-only component.
- Bench: one Linux host running `core-cpu1` under a supervising script (restart with `--reset PR` after a cFE processor reset, `--reset PO` on request), the F Prime GDS over `ci_lab`/`to_lab`, and `cmdUtil` for cFE ES and TBL commands.
- Ground system: F Prime GDS with the `cfs-lab` and `cfs` plugins; archive = GDS logs.
- Out of scope: concurrency of gets and sets (REQ-021), Table Services error returns, table-full and value-too-large paths, Critical Data Store faults: unit tests.

## 1 Entry gates
- L0: desk-checked; bench confirmation pending.
- Stage-1 close: `fprime-util check` on `FPrimeCfs/TblPrmDb` passes with every row of the SDD unit-test list implemented, and the component integration tests pass on the reference deployment.
- Marker round-trip: `cmdDisp.CMD_NO_OP_STRING("<id>")` echoed as `NoOpStringReceived` with the same decimal id (L0-1). Desk check: the reference GDS tests already send `CMD_NO_OP_STRING "hello_cfs"`.
- Downlink budget: the plan emits fewer than 5 events per second (two per command); the reference downlinks events on topic 0x0802 without rate limiting.
- Reset detection: a reset window needs an FSW-clock backstep of at least `reboot_min_backstep_s`. cFE TIME restores its clock from the reset area on a processor reset, so the backstep may be under 1 s; to confirm on the bench at stage 2, and to replace by a start-up event rule if it is.
- Bench recipe: `bench.json` actions `processor_reset`, `power_on_reset`, `tbl_load`, `tbl_validate`, `tbl_activate`, `tbl_dump`, `make_table`, `make_table_invalid`, `remove_table_file`, `truncate_table_file`.

## 2 Test levels
L0 provenance/feasibility · L2 functional · L3 persistence/reset · L4 endurance · L5 fault paths · L6 negative controls · L7 final state for independent verification.

## 3 Test entries

Window rule: rows from the **last** `cmdDisp.NoOpStringReceived(id=START)` row that precedes the first `cmdDisp.NoOpStringReceived(id=END)` row following it, through that END row plus the END `cmdDisp.CMD_NO_OP_STRING` command's own `cmdDisp` rows (at most two), inclusive; ordering key `t = epoch·1e6 + fsw`, archive index on ties. Channel rows are those with `t` between the first and last window event. `commands_sent` = commands from the matching START sending (its last sending if re-sent) through the END sending, inclusive.

Standard `complete` block (STD): both markers present; commands_sent == count(event cmdDisp.OpCodeDispatched); event cmdDisp.OpCodeError count == 0; Prm samples >= 2.
Standard absence block (ABS): event tblPrmDb.TableFull count == 0; event tblPrmDb.ValueTooLarge count == 0; event tblPrmDb.TableNotLoaded count == 0.
Packets (named channel sets for `<packet> samples >= n`): Prm = tblPrmDb.TableState, echoCommander.TicksPerCommand.

ID:        L0-1
Title:     Marker round trip and downlink
Purpose:   Confirms window markers return unchanged and the telemetry packet carrying the plan's channels arrives.
Covers:    —
Setup:     cFS started with a power-on reset, GDS attached.
Procedure: MARK(10); bracket (2 samples); MARK(11).
Window:    Marker(id=10) … Marker(id=11)
Pass rule: named checks declared in the integration test (test_L0_1).
Evidence:  NoOpStringReceived rows for both markers; 2 or more samples of each plan channel.
Planted faults:none

ID:        L0-2
Title:     Image identity
Purpose:   Confirms the running image is built from the manifest's repositories.
Covers:    —
Setup:     L0-1 passed.
Procedure: MARK(12); VERSION(ALL); bracket (2 samples); MARK(13).
Window:    Marker(id=12) … Marker(id=13)
Pass rule: named checks declared in the integration test (test_L0_2).
Evidence:  Svc.Version payloads equal the manifest describe strings.
Planted faults:none

ID:        L3-1
Title:     Saved parameter survives a processor reset
Purpose:   Shows a saved parameter value is served to its component after a cFE processor reset.
Covers:    REQ-TblPrmDb-013
Setup:     Table file absent; power-on reset; TableState EMPTY.
Procedure: MARK(30); TICKS_PER_COMMAND_PRM_SET(15); TICKS_PER_COMMAND_PRM_SAVE(); wait 2 s; bracket (2 samples); MARK(31); action: processor_reset (cFE ES restart, processor reset; bench restarts core-cpu1 with --reset PR); MARK(32); bracket (2 samples); MARK(33).
Window:    W1 = Marker(id=30) … Marker(id=31); R = Marker(id=31) … Marker(id=32) (reset window); W2 = Marker(id=32) … Marker(id=33)
Pass rule: named checks declared in the integration test (test_L3_1).
Evidence:  W1: TableState EMPTY. W2: TableState RECOVERED, TicksPerCommand 15, CommandSent events 15 ticks apart.
Planted faults:set_wrong_value

ID:        L3-2
Title:     Overwritten parameter survives a processor reset
Purpose:   Shows the latest of two saved values, not the first, is served after a cFE processor reset.
Covers:    REQ-TblPrmDb-013
Setup:     L3-1 state (table holds 15).
Procedure: MARK(34); TICKS_PER_COMMAND_PRM_SET(16); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(17); TICKS_PER_COMMAND_PRM_SAVE(); wait 2 s; bracket (2 samples); MARK(35); action: processor_reset (cFE ES restart, processor reset; bench restarts core-cpu1 with --reset PR); MARK(36); bracket (2 samples); MARK(37).
Window:    W1 = Marker(id=34) … Marker(id=35); R = Marker(id=35) … Marker(id=36) (reset window); W2 = Marker(id=36) … Marker(id=37)
Pass rule: named checks declared in the integration test (test_L3_2).
Evidence:  W2: TableState RECOVERED, TicksPerCommand 17.
Planted faults:none

ID:        L3-3
Title:     Dumped table survives a power-on reset
Purpose:   Shows values dumped to the table file are served after a power-on reset.
Covers:    REQ-TblPrmDb-012
Setup:     Table holds 17 (L3-2).
Procedure: MARK(40); TICKS_PER_COMMAND_PRM_SET(20); TICKS_PER_COMMAND_PRM_SAVE(); wait 2 s; action: tbl_dump (cFE TBL dump of the active table to TABLE_FILE); bracket (2 samples); MARK(41); action: power_on_reset (bench stops core-cpu1 and starts it with --reset PO); MARK(42); bracket (2 samples); MARK(43).
Window:    W1 = Marker(id=40) … Marker(id=41); R = Marker(id=41) … Marker(id=42) (reset window); W2 = Marker(id=42) … Marker(id=43)
Pass rule: named checks declared in the integration test (test_L3_3).
Evidence:  W2: TableState FROM_FILE, TicksPerCommand 20.
Planted faults:overwrite_after_save

ID:        L2-1
Title:     Ground-activated table is served
Purpose:   Shows a table loaded, validated and activated from the ground replaces the stored values.
Covers:    REQ-TblPrmDb-010, REQ-TblPrmDb-011
Setup:     Table holds 20 (L3-3).
Procedure: MARK(50); action: make_table (independent encoder writes a table file holding TICKS_PER_COMMAND = 33); action: tbl_load; action: tbl_validate; wait 3 s; action: tbl_activate; wait 3 s; bracket (2 samples); MARK(51); action: processor_reset (cFE ES restart, processor reset; bench restarts core-cpu1 with --reset PR); MARK(52); bracket (2 samples); MARK(53).
Window:    W1 = Marker(id=50) … Marker(id=51); R = Marker(id=51) … Marker(id=52) (reset window); W2 = Marker(id=52) … Marker(id=53)
Pass rule: named checks declared in the integration test (test_L2_1).
Evidence:  W1: one TableUpdated event, TableUpdatedCount +1, TableState FROM_GROUND. W2: TableState RECOVERED, TicksPerCommand 33.
Planted faults:none

ID:        L5-1
Title:     Image with too many used slots is rejected
Purpose:   Shows a ground image whose used-slot count exceeds the capacity is not activated.
Covers:    REQ-TblPrmDb-008
Setup:     Table holds 33 (L2-1).
Procedure: MARK(60); TICKS_PER_COMMAND_PRM_SET(21); TICKS_PER_COMMAND_PRM_SAVE(); action: make_table_invalid (numUsed = SLOT_CAPACITY + 1); action: tbl_load; action: tbl_validate; wait 3 s; action: tbl_activate; wait 3 s; bracket (2 samples); MARK(61); action: processor_reset (cFE ES restart, processor reset; bench restarts core-cpu1 with --reset PR); MARK(62); bracket (2 samples); MARK(63).
Window:    W1 = Marker(id=60) … Marker(id=61); R = Marker(id=61) … Marker(id=62) (reset window); W2 = Marker(id=62) … Marker(id=63)
Pass rule: named checks declared in the integration test (test_L5_1).
Evidence:  W1: no TableUpdated event, TableUpdatedCount unchanged, TableState not FROM_GROUND. W2: TicksPerCommand 21.
Planted faults:overwrite_after_save

ID:        L5-2
Title:     Image with a duplicate ID is rejected
Purpose:   Shows a ground image holding one parameter ID in two used slots is not activated.
Covers:    REQ-TblPrmDb-008
Setup:     Table holds 21 (L5-1).
Procedure: MARK(64); action: make_table_invalid (two used slots with the TICKS_PER_COMMAND ID, values 44 and 45); action: tbl_load; action: tbl_validate; wait 3 s; action: tbl_activate; wait 3 s; bracket (2 samples); MARK(65); action: processor_reset (cFE ES restart, processor reset; bench restarts core-cpu1 with --reset PR); MARK(66); bracket (2 samples); MARK(67).
Window:    W1 = Marker(id=64) … Marker(id=65); R = Marker(id=65) … Marker(id=66) (reset window); W2 = Marker(id=66) … Marker(id=67)
Pass rule: named checks declared in the integration test (test_L5_2).
Evidence:  W1: no TableUpdated event. W2: TicksPerCommand 21.
Planted faults:none

ID:        L6-1
Title:     No table file at power-on
Purpose:   Shows the component starts with an empty table and default values when the table file is absent.
Covers:    REQ-TblPrmDb-025
Setup:     Any.
Procedure: MARK(70); action: remove_table_file; bracket (2 samples); MARK(71); action: power_on_reset (bench stops core-cpu1 and starts it with --reset PO); MARK(72); bracket (2 samples); MARK(73).
Window:    W1 = Marker(id=70) … Marker(id=71); R = Marker(id=71) … Marker(id=72) (reset window); W2 = Marker(id=72) … Marker(id=73)
Pass rule: named checks declared in the integration test (test_L6_1).
Evidence:  W2: TableState EMPTY, TicksPerCommand 10 (build default), TableServiceErrorCount 1.
Planted faults:none

ID:        L6-2
Title:     Truncated table file at power-on
Purpose:   Shows a table file cut short is not served and the component starts with an empty table.
Covers:    REQ-TblPrmDb-025
Setup:     Any.
Procedure: MARK(74); action: make_table (TICKS_PER_COMMAND = 55); action: truncate_table_file (half the table payload removed); bracket (2 samples); MARK(75); action: power_on_reset (bench stops core-cpu1 and starts it with --reset PO); MARK(76); bracket (2 samples); MARK(77).
Window:    W1 = Marker(id=74) … Marker(id=75); R = Marker(id=75) … Marker(id=76) (reset window); W2 = Marker(id=76) … Marker(id=77)
Pass rule: named checks declared in the integration test (test_L6_2).
Evidence:  W2: TableState EMPTY, TicksPerCommand 10, TableServiceErrorCount 1.
Planted faults:none

ID:        L4-1
Title:     Repeated saves
Purpose:   Shows 50 consecutive saves are each stored without a Table Services error.
Covers:    REQ-TblPrmDb-013
Setup:     Table loaded.
Procedure: MARK(80); TICKS_PER_COMMAND_PRM_SET(20); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(21); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(22); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(23); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(24); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(25); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(26); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(27); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(28); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(29); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(30); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(31); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(32); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(33); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(34); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(35); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(36); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(37); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(38); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(39); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(40); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(41); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(42); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(43); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(44); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(45); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(46); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(47); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(48); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(49); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(50); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(51); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(52); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(53); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(54); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(55); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(56); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(57); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(58); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(59); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(60); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(61); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(62); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(63); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(64); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(65); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(66); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(67); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(68); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(69); TICKS_PER_COMMAND_PRM_SAVE(); wait 2 s; bracket (2 samples); MARK(81); action: processor_reset (cFE ES restart, processor reset; bench restarts core-cpu1 with --reset PR); MARK(82); bracket (2 samples); MARK(83).
Window:    W1 = Marker(id=80) … Marker(id=81); R = Marker(id=81) … Marker(id=82) (reset window); W2 = Marker(id=82) … Marker(id=83)
Pass rule: named checks declared in the integration test (test_L4_1). metrics: delta(tblPrmDb.TableServiceErrorCount) == 0 (write-on-change counter: judged by delta in W1 only; a counter never emitted since boot has delta 0).
Evidence:  W1: TableServiceErrorCount, TableFullCount unchanged. W2: TicksPerCommand 69.
Planted faults:set_wrong_value

ID:        L7-1
Title:     Final state for independent verification
Purpose:   Leaves an activated, dumped table that is served after a power-on reset and can be decoded off-line.
Covers:    REQ-TblPrmDb-010, REQ-TblPrmDb-011, REQ-TblPrmDb-012
Setup:     Table loaded.
Procedure: MARK(90); action: make_table (TICKS_PER_COMMAND = 42); action: tbl_load; action: tbl_validate; wait 3 s; action: tbl_activate; wait 3 s; action: tbl_dump (to TABLE_FILE); bracket (2 samples); MARK(91); action: power_on_reset (bench stops core-cpu1 and starts it with --reset PO); MARK(92); bracket (2 samples); MARK(93).
Window:    W1 = Marker(id=90) … Marker(id=91); R = Marker(id=91) … Marker(id=92) (reset window); W2 = Marker(id=92) … Marker(id=93)
Pass rule: named checks declared in the integration test (test_L7_1).
Evidence:  W1: one TableUpdated event. W2: TableState FROM_FILE, TicksPerCommand 42. The dump file on disk decodes to one used slot, TICKS_PER_COMMAND = 42.
Planted faults:none

## 4 Traceability
| REQ | Tests | Note |
|---|---|---|
| REQ-TblPrmDb-001 | waived: Unit test only | Verification method is Unit Test (SDD section 2); the unit-test list in SDD section 8 names the test. |
| REQ-TblPrmDb-002 | waived: Unit test only | Verification method is Unit Test (SDD section 2); the unit-test list in SDD section 8 names the test. |
| REQ-TblPrmDb-003 | waived: Unit test only | Verification method is Unit Test (SDD section 2); the unit-test list in SDD section 8 names the test. |
| REQ-TblPrmDb-004 | waived: Unit test only | Verification method is Unit Test (SDD section 2); the unit-test list in SDD section 8 names the test. |
| REQ-TblPrmDb-005 | waived: Unit test only | Verification method is Unit Test (SDD section 2); the unit-test list in SDD section 8 names the test. |
| REQ-TblPrmDb-006 | waived: Unit test only | Verification method is Unit Test (SDD section 2); the unit-test list in SDD section 8 names the test. |
| REQ-TblPrmDb-007 | waived: Unit test only | Verification method is Unit Test (SDD section 2); the unit-test list in SDD section 8 names the test. |
| REQ-TblPrmDb-008 | L5-1, L5-2 | Also unit tested. |
| REQ-TblPrmDb-009 | waived: Unit test only | Verification method is Unit Test (SDD section 2); the unit-test list in SDD section 8 names the test. |
| REQ-TblPrmDb-010 | L2-1, L7-1 |  |
| REQ-TblPrmDb-011 | L2-1, L7-1 | Also unit tested. |
| REQ-TblPrmDb-012 | L3-3, L7-1 |  |
| REQ-TblPrmDb-013 | L3-1, L3-2, L4-1 |  |
| REQ-TblPrmDb-014 | waived: Unit test only | Verification method is Unit Test (SDD section 2); the unit-test list in SDD section 8 names the test. |
| REQ-TblPrmDb-015 | waived: Unit test only | Verification method is Unit Test (SDD section 2); the unit-test list in SDD section 8 names the test. |
| REQ-TblPrmDb-016 | waived: Unit test only | Verification method is Unit Test (SDD section 2); the unit-test list in SDD section 8 names the test. |
| REQ-TblPrmDb-017 | waived: Unit test only | Verification method is Unit Test (SDD section 2); the unit-test list in SDD section 8 names the test. |
| REQ-TblPrmDb-018 | waived: Unit test only | Verification method is Unit Test (SDD section 2); the unit-test list in SDD section 8 names the test. |
| REQ-TblPrmDb-019 | waived: Unit test only | Verification method is Unit Test (SDD section 2); the unit-test list in SDD section 8 names the test. |
| REQ-TblPrmDb-020 | waived: Unit test only | Verification method is Unit Test (SDD section 2); the unit-test list in SDD section 8 names the test. |
| REQ-TblPrmDb-021 | waived: Unit test only (threaded) | The reference deployment calls getPrm only during start-up, before sets can arrive, so no system test can run a get against a concurrent set or activation without a harness component; settled under the standing instruction of 2026-12-17. |
| REQ-TblPrmDb-022 | waived: Unit test only | Verification method is Unit Test (SDD section 2); the unit-test list in SDD section 8 names the test. |
| REQ-TblPrmDb-023 | waived: Unit test only | Verification method is Unit Test (SDD section 2); the unit-test list in SDD section 8 names the test. |
| REQ-TblPrmDb-024 | waived: Inspection | Build-time check. |
| REQ-TblPrmDb-025 | L6-1, L6-2 | Also unit tested. |
| REQ-TblPrmDb-026 | waived: Unit test only | Verification method is Unit Test (SDD section 2); the unit-test list in SDD section 8 names the test. |
| REQ-TblPrmDb-027 | waived: Unit test only | Verification method is Unit Test (SDD section 2); the unit-test list in SDD section 8 names the test. |

## 5 Metrics
- L4-1: delta(tblPrmDb.TableServiceErrorCount) == 0

## 6 Fault menu
Generated from `planted_faults.py` planted fault declarations (`fth planted-faults-menu`): overwrite_after_save (uut-state; L3-3, L5-1); set_wrong_value (stimulus; L3-1, L4-1).

## 7 Not covered
- REQ-021 (whole values for gets concurrent with table changes): not reachable in the system deployment; threaded unit test.
- Table Services error handling (REQ-016 to REQ-020), table full (REQ-014), value too large (REQ-015), invalid recovered table (REQ-007): not plantable on this bench; unit tests.
- Start-up events (`TableLoaded`, `TableServiceError` of a failed file load) are emitted before the GDS attaches; the plan reads the standing channels `TableState` and `TableServiceErrorCount` instead. The cFS console log shows the same events through `EvsMirror` and is kept as the flash log.
- Half-written slot in a dump taken during a set (SDD section 7): documented operator constraint, not a requirement; not tested.
- Real flight hardware resets: the bench is the native simulation; processor and power-on resets are the PSP's `--reset PR` / `--reset PO` starts.

## 8 Decision log
1. 2026-12-17 designer — deployment = reference system deployment plus one demonstration parameter in `EchoCommander`; no harness component. Settled under the requester's standing instruction of 2026-12-17 (no further gates).
2. 2026-12-17 designer — marker = `CMD_NO_OP_STRING` with a decimal id.
3. 2026-12-17 designer — REQ-021 verification moved from Integration Test to a threaded unit test (same standing instruction).
4. 2026-12-17 designer — resets are bench actions on the whole cFS process; the UUT itself stops nothing.
5. 2026-12-17 designer — system line-coverage threshold 60 % (see coverage rationale).
