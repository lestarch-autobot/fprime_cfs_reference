# TblPrmDb system test plan

## 0 Scope
- UUT: `FPrimeCfs.TblPrmDb`, SHA recorded in the manifest at stage 2.
- Deployment: the `fprime_cfs_reference` **system deployment** (`fprime_app` in cFS cpu1, native simulation) with `tblPrmDb` instantiated, `loadParameters()` called, and one parameter added to the deployment's own `EchoCommander`: `TICKS_PER_COMMAND` (U32, default `ECHO_COMMANDER_TICKS_PER_COMMAND` = 10) with channel `TicksPerCommand` reporting the value in use. No harness-only component.
- Bench: one Linux host running `core-cpu1` under `bench.py` (restart with `--reset PR` after a cFE processor reset, `--reset PO` on request), the F Prime GDS over `ci_lab`/`to_lab`, and `bench.py` sending cFE ES and TBL commands to `ci_lab`.
- Ground system: F Prime GDS with the `cfs-lab` and `cfs` plugins; archive = GDS logs.
- Out of scope: concurrency of gets and sets (REQ-021), Table Services error returns, table-full and value-too-large paths, Critical Data Store faults: unit tests.

## 1 Entry gates
- L0: confirmed on the bench (L0-1, L0-2).
- Stage-1 close: `fprime-util check` on `FPrimeCfs/TblPrmDb` passes with every row of the SDD unit-test list implemented.
- Marker round-trip: `cmdDisp.CMD_NO_OP_STRING("<id>")` echoed as `NoOpStringReceived` with the same decimal id (L0-1).
- Downlink budget: the plan emits fewer than 5 events per second (two per command); the reference downlinks events on topic 0x0802 without rate limiting.
- Resets: the native cFE restarts its clock at 1001001 s on a power-on and on a processor reset, so flight software time steps back at every reset. A window is therefore read in order of arrival at the ground, not of flight software time (`conftest.py`).
- Bench: `run.sh` starts cFS and the GDS; the bench actions are calls of `bench.py`, which supervises `core-cpu1` and sends cFE ES and TBL commands to `ci_lab`.
- Telemetry: all judged channels are in the reference's one telemetry packet (`FPrimeDeploymentPackets.fppi`), declared as packet `Prm`.

## 2 Test levels
L0 provenance/feasibility · L2 functional · L3 persistence/reset · L4 endurance · L5 fault paths · L6 negative controls · L7 final state for independent verification.

## 3 Test entries

Window rule: the events and telemetry samples the F Prime GDS integration test API (`fprime_test_api`) receives, in order of arrival, from the sending of the START marker `cmdDisp.CMD_NO_OP_STRING("<START>")` until its END marker has returned as `cmdDisp.NoOpStringReceived`. `commands_sent` = the stimulus commands of the window, without the two markers; the `OpCodeCompleted` events of the marker commands are not counted either. Rules declared with `require` are the completeness of the record, rules declared with `check` judge the UUT; a test fails when any rule of one of its windows does not hold, and the failure text names the rule and its kind.

Standard `complete` block (STD): both markers present; commands_sent == count(event cmdDisp.OpCodeCompleted); Prm samples >= 2.
Standard absence block (ABS): event tblPrmDb.TableFull count == 0; event tblPrmDb.ValueTooLarge count == 0; event tblPrmDb.TableNotLoaded count == 0; event cmdDisp.OpCodeError count == 0.
Packets (named channel sets for `<packet> samples >= n`): Prm = tblPrmDb.TableState, echoCommander.TicksPerCommand, tblPrmDb.TableUpdatedCount, tblPrmDb.TableFullCount, tblPrmDb.ValueTooLargeCount, tblPrmDb.TableNotLoadedCount, tblPrmDb.TableServiceErrorCount.

ID:        L0-1
Title:     Markers and telemetry packet
Purpose:   Confirms window markers return unchanged and the telemetry packet carrying the plan's channels arrives.
Covers:    —
Setup:     cFS running, GDS attached.
Procedure: MARK(10); bracket (3 samples); MARK(11).
Window:    Marker(id=10) … Marker(id=11)
Pass rule: named checks declared in the integration test (test_L0_1).
Evidence:  NoOpStringReceived rows for both markers; 2 or more samples of each plan channel.
Planted faults:none

ID:        L0-2
Title:     Image version
Purpose:   Confirms the running image reports its framework and project versions.
Covers:    —
Setup:     L0-1 passed.
Procedure: MARK(12); VERSION(ALL); bracket (3 samples); MARK(13).
Window:    Marker(id=12) … Marker(id=13)
Pass rule: named checks declared in the integration test (test_L0_2).
Evidence:  One FrameworkVersion and one ProjectVersion event; The describe strings are in the GDS event log of the run.
Planted faults:none

ID:        L3-1
Title:     Saved parameter survives a processor reset
Purpose:   Shows a saved parameter value is served to its component after a cFE processor reset.
Covers:    REQ-TblPrmDb-013
Setup:     None: window S removes the table file and power-on resets.
Procedure: MARK(28); wait 1.5 s; action: remove_table_file; action: power_on_reset (the bench kills core-cpu1 and starts it with --reset PO); wait 3 s; bracket (3 samples); MARK(29); bracket (3 samples); TICKS_PER_COMMAND_PRM_SET(15); TICKS_PER_COMMAND_PRM_SAVE(); wait 2 s; bracket (3 samples); MARK(30); wait 1.5 s; action: processor_reset (cFE ES restart command, processor reset; the bench restarts core-cpu1 with --reset PR); wait 3 s; bracket (3 samples); MARK(31); bracket (3 samples); MARK(32).
Window:    S = Marker(id=28) … Marker(id=29) (reset window); W1 = Marker(id=29) … Marker(id=30); R = Marker(id=30) … Marker(id=31) (reset window); W2 = Marker(id=31) … Marker(id=32)
Pass rule: named checks declared in the integration test (test_L3_1).
Evidence:  S: TableState EMPTY, TicksPerCommand 10. R: TableState RECOVERED. W2: TicksPerCommand 15.
Planted faults:set_wrong_value

ID:        L3-2
Title:     Latest saved value survives a processor reset
Purpose:   Shows the latest of two saved values, not the first, is served after a cFE processor reset.
Covers:    REQ-TblPrmDb-013
Setup:     Table loaded (L3-1).
Procedure: MARK(34); bracket (3 samples); TICKS_PER_COMMAND_PRM_SET(16); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(17); TICKS_PER_COMMAND_PRM_SAVE(); wait 2 s; bracket (3 samples); MARK(35); wait 1.5 s; action: processor_reset (cFE ES restart command, processor reset; the bench restarts core-cpu1 with --reset PR); wait 3 s; bracket (3 samples); MARK(36); bracket (3 samples); MARK(37).
Window:    W1 = Marker(id=34) … Marker(id=35); R = Marker(id=35) … Marker(id=36) (reset window); W2 = Marker(id=36) … Marker(id=37)
Pass rule: named checks declared in the integration test (test_L3_2).
Evidence:  W1: TicksPerCommand 17. W2: TableState RECOVERED, TicksPerCommand 17.
Planted faults:none

ID:        L3-3
Title:     Dumped table survives a power-on reset
Purpose:   Shows values dumped to the table file are served after a power-on reset.
Covers:    REQ-TblPrmDb-012
Setup:     Table loaded.
Procedure: MARK(40); bracket (3 samples); TICKS_PER_COMMAND_PRM_SET(20); TICKS_PER_COMMAND_PRM_SAVE(); wait 2 s; action: dump_to_table_file (cFE TBL dump of the active table to TABLE_FILE; the bench then zeroes the reserved and offset fields of the dump's table header, SDD section 7); bracket (3 samples); MARK(41); wait 1.5 s; action: power_on_reset (the bench kills core-cpu1 and starts it with --reset PO); wait 3 s; bracket (3 samples); MARK(42); bracket (3 samples); MARK(43).
Window:    W1 = Marker(id=40) … Marker(id=41); R = Marker(id=41) … Marker(id=42) (reset window); W2 = Marker(id=42) … Marker(id=43)
Pass rule: named checks declared in the integration test (test_L3_3).
Evidence:  R: TableState FROM_FILE. W2: TicksPerCommand 20.
Planted faults:overwrite_after_save

ID:        L2-1
Title:     Ground-activated table is served
Purpose:   Shows a table loaded, validated and activated from the ground is announced, stores a later set, and is served after the next restart.
Covers:    REQ-TblPrmDb-010, REQ-TblPrmDb-011
Setup:     Table loaded.
Procedure: MARK(50); bracket (3 samples); action: make_table 33 (the bench's encoder writes a load file holding TICKS_PER_COMMAND = 33); action: tbl_load (cFE TBL load; console confirms the load into the working buffer); action: tbl_validate (cFE TBL validate; console confirms a successful validation); action: tbl_activate (cFE TBL activate; console confirms the update); wait 3 s; action: expect_dump 33 (cFE TBL dump; the bench decodes the file and requires one used slot holding 33); bracket (3 samples); MARK(51); bracket (3 samples); TICKS_PER_COMMAND_PRM_SET(34); TICKS_PER_COMMAND_PRM_SAVE(); wait 2 s; action: expect_dump 34 (cFE TBL dump; the bench decodes the file and requires one used slot holding 34); bracket (3 samples); MARK(52); wait 1.5 s; action: processor_reset (cFE ES restart command, processor reset; the bench restarts core-cpu1 with --reset PR); wait 3 s; bracket (3 samples); MARK(53); bracket (3 samples); MARK(54).
Window:    W1 = Marker(id=50) … Marker(id=51); W2 = Marker(id=51) … Marker(id=52); R = Marker(id=52) … Marker(id=53) (reset window); W3 = Marker(id=53) … Marker(id=54)
Pass rule: named checks declared in the integration test (test_L2_1).
Evidence:  W1: one TableUpdated event, TableUpdatedCount +1, TableState FROM_GROUND, TicksPerCommand unchanged, dump decodes to 33. W2: dump decodes to 34. W3: TicksPerCommand 34.
Planted faults:none

ID:        L5-1
Title:     Invalid image rejected (V1_USED_COUNT)
Purpose:   Shows a ground image whose used-slot count exceeds the capacity fails validation and is not activated.
Covers:    REQ-TblPrmDb-008
Setup:     Table recovered after a processor reset.
Procedure: MARK(60); bracket (3 samples); TICKS_PER_COMMAND_PRM_SET(61); TICKS_PER_COMMAND_PRM_SAVE(); wait 2 s; action: make_table_invalid V1_USED_COUNT (the bench's encoder writes a load file violating V1_USED_COUNT only); action: tbl_load (cFE TBL load; console confirms the load into the working buffer); action: tbl_validate V1_USED_COUNT (cFE TBL validate; console must report the validation failure with this rule's status); action: tbl_activate_refused (cFE TBL activate; console must report the refusal); wait 3 s; bracket (3 samples); MARK(61); wait 1.5 s; action: processor_reset (cFE ES restart command, processor reset; the bench restarts core-cpu1 with --reset PR); wait 3 s; bracket (3 samples); MARK(62); bracket (3 samples); MARK(63).
Window:    W1 = Marker(id=60) … Marker(id=61); R = Marker(id=61) … Marker(id=62) (reset window); W2 = Marker(id=62) … Marker(id=63)
Pass rule: named checks declared in the integration test (test_L5_1).
Evidence:  W1: no TableUpdated event, TableUpdatedCount unchanged, TableState RECOVERED. W2: TicksPerCommand 61.
Planted faults:overwrite_after_save

ID:        L5-2
Title:     Invalid image rejected (V3_DUPLICATE_ID)
Purpose:   Shows a ground image holding one parameter ID in two used slots fails validation and is not activated.
Covers:    REQ-TblPrmDb-008
Setup:     Table recovered after a processor reset.
Procedure: MARK(64); bracket (3 samples); TICKS_PER_COMMAND_PRM_SET(62); TICKS_PER_COMMAND_PRM_SAVE(); wait 2 s; action: make_table_invalid V3_DUPLICATE_ID (the bench's encoder writes a load file violating V3_DUPLICATE_ID only); action: tbl_load (cFE TBL load; console confirms the load into the working buffer); action: tbl_validate V3_DUPLICATE_ID (cFE TBL validate; console must report the validation failure with this rule's status); action: tbl_activate_refused (cFE TBL activate; console must report the refusal); wait 3 s; bracket (3 samples); MARK(65); wait 1.5 s; action: processor_reset (cFE ES restart command, processor reset; the bench restarts core-cpu1 with --reset PR); wait 3 s; bracket (3 samples); MARK(66); bracket (3 samples); MARK(67).
Window:    W1 = Marker(id=64) … Marker(id=65); R = Marker(id=65) … Marker(id=66) (reset window); W2 = Marker(id=66) … Marker(id=67)
Pass rule: named checks declared in the integration test (test_L5_2).
Evidence:  W1: no TableUpdated event, TableUpdatedCount unchanged, TableState RECOVERED. W2: TicksPerCommand 62.
Planted faults:none

ID:        L5-3
Title:     Invalid image rejected (V0_LAYOUT)
Purpose:   Shows a ground image whose layout fields differ from the build configuration fails validation and is not activated.
Covers:    REQ-TblPrmDb-008
Setup:     Table recovered after a processor reset.
Procedure: MARK(100); bracket (3 samples); TICKS_PER_COMMAND_PRM_SET(63); TICKS_PER_COMMAND_PRM_SAVE(); wait 2 s; action: make_table_invalid V0_LAYOUT (the bench's encoder writes a load file violating V0_LAYOUT only); action: tbl_load (cFE TBL load; console confirms the load into the working buffer); action: tbl_validate V0_LAYOUT (cFE TBL validate; console must report the validation failure with this rule's status); action: tbl_activate_refused (cFE TBL activate; console must report the refusal); wait 3 s; bracket (3 samples); MARK(101); wait 1.5 s; action: processor_reset (cFE ES restart command, processor reset; the bench restarts core-cpu1 with --reset PR); wait 3 s; bracket (3 samples); MARK(102); bracket (3 samples); MARK(103).
Window:    W1 = Marker(id=100) … Marker(id=101); R = Marker(id=101) … Marker(id=102) (reset window); W2 = Marker(id=102) … Marker(id=103)
Pass rule: named checks declared in the integration test (test_L5_3).
Evidence:  W1: no TableUpdated event, TableUpdatedCount unchanged, TableState RECOVERED. W2: TicksPerCommand 63.
Planted faults:none

ID:        L5-4
Title:     Invalid image rejected (V2_VALUE_SIZE)
Purpose:   Shows a ground image whose used slot holds a value larger than the slot value size fails validation and is not activated.
Covers:    REQ-TblPrmDb-008
Setup:     Table recovered after a processor reset.
Procedure: MARK(104); bracket (3 samples); TICKS_PER_COMMAND_PRM_SET(64); TICKS_PER_COMMAND_PRM_SAVE(); wait 2 s; action: make_table_invalid V2_VALUE_SIZE (the bench's encoder writes a load file violating V2_VALUE_SIZE only); action: tbl_load (cFE TBL load; console confirms the load into the working buffer); action: tbl_validate V2_VALUE_SIZE (cFE TBL validate; console must report the validation failure with this rule's status); action: tbl_activate_refused (cFE TBL activate; console must report the refusal); wait 3 s; bracket (3 samples); MARK(105); wait 1.5 s; action: processor_reset (cFE ES restart command, processor reset; the bench restarts core-cpu1 with --reset PR); wait 3 s; bracket (3 samples); MARK(106); bracket (3 samples); MARK(107).
Window:    W1 = Marker(id=104) … Marker(id=105); R = Marker(id=105) … Marker(id=106) (reset window); W2 = Marker(id=106) … Marker(id=107)
Pass rule: named checks declared in the integration test (test_L5_4).
Evidence:  W1: no TableUpdated event, TableUpdatedCount unchanged, TableState RECOVERED. W2: TicksPerCommand 64.
Planted faults:none

ID:        L6-1
Title:     No table file: empty table accepts sets
Purpose:   Shows the component starts with an empty table that stores sets when the table file is absent.
Covers:    REQ-TblPrmDb-025
Setup:     Any.
Procedure: MARK(70); action: remove_table_file; bracket (3 samples); MARK(71); wait 1.5 s; action: power_on_reset (the bench kills core-cpu1 and starts it with --reset PO); wait 3 s; bracket (3 samples); MARK(72); bracket (3 samples); TICKS_PER_COMMAND_PRM_SET(23); TICKS_PER_COMMAND_PRM_SAVE(); wait 2 s; action: expect_dump 23 (cFE TBL dump; the bench decodes the file and requires one used slot holding 23); bracket (3 samples); MARK(73).
Window:    W1 = Marker(id=70) … Marker(id=71); R = Marker(id=71) … Marker(id=72) (reset window); W2 = Marker(id=72) … Marker(id=73)
Pass rule: named checks declared in the integration test (test_L6_1).
Evidence:  R: TableState EMPTY. W2: TicksPerCommand 10 (build default), TableServiceErrorCount 1, no TableNotLoaded; the dump decodes to one slot holding 23.
Planted faults:none

ID:        L6-2
Title:     Short table file is not served
Purpose:   Shows a table file cut short is not served and the component starts with an empty table.
Covers:    REQ-TblPrmDb-025
Setup:     Any.
Procedure: MARK(74); action: write_short_table_file 55 (table file holding 55 whose header and contents both end after the first slot); bracket (3 samples); MARK(75); wait 1.5 s; action: power_on_reset (the bench kills core-cpu1 and starts it with --reset PO); wait 3 s; bracket (3 samples); MARK(76); bracket (3 samples); action: remove_table_file; MARK(77).
Window:    W1 = Marker(id=74) … Marker(id=75); R = Marker(id=75) … Marker(id=76) (reset window); W2 = Marker(id=76) … Marker(id=77)
Pass rule: named checks declared in the integration test (test_L6_2).
Evidence:  R: TableState EMPTY. W2: TicksPerCommand 10, not 55; TableServiceErrorCount 1.
Planted faults:none

ID:        L4-1
Title:     50 consecutive saves
Purpose:   Shows the last of 50 consecutive saves is served after a processor reset, with no Table Services error.
Covers:    REQ-TblPrmDb-013
Setup:     Table loaded.
Procedure: MARK(80); bracket (3 samples); TICKS_PER_COMMAND_PRM_SET(20); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(21); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(22); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(23); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(24); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(25); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(26); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(27); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(28); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(29); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(30); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(31); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(32); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(33); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(34); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(35); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(36); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(37); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(38); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(39); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(40); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(41); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(42); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(43); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(44); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(45); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(46); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(47); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(48); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(49); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(50); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(51); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(52); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(53); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(54); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(55); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(56); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(57); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(58); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(59); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(60); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(61); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(62); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(63); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(64); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(65); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(66); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(67); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(68); TICKS_PER_COMMAND_PRM_SAVE(); TICKS_PER_COMMAND_PRM_SET(69); TICKS_PER_COMMAND_PRM_SAVE(); wait 2 s; bracket (3 samples); MARK(81); wait 1.5 s; action: processor_reset (cFE ES restart command, processor reset; the bench restarts core-cpu1 with --reset PR); wait 3 s; bracket (3 samples); MARK(82); bracket (3 samples); MARK(83).
Window:    W1 = Marker(id=80) … Marker(id=81); R = Marker(id=81) … Marker(id=82) (reset window); W2 = Marker(id=82) … Marker(id=83)
Pass rule: named checks declared in the integration test (test_L4_1).
Evidence:  W1: TableServiceErrorCount unchanged, TableFullCount 0. W2: TicksPerCommand 69.
Planted faults:set_wrong_value

ID:        L7-1
Title:     Final state
Purpose:   Leaves an activated, dumped table that is served after a power-on reset, then a stored value the bench decodes from a dump.
Covers:    REQ-TblPrmDb-010, REQ-TblPrmDb-011, REQ-TblPrmDb-012
Setup:     Table loaded.
Procedure: MARK(90); bracket (3 samples); action: make_table 42 (the bench's encoder writes a load file holding TICKS_PER_COMMAND = 42); action: tbl_load (cFE TBL load; console confirms the load into the working buffer); action: tbl_validate (cFE TBL validate; console confirms a successful validation); action: tbl_activate (cFE TBL activate; console confirms the update); wait 3 s; action: dump_to_table_file (cFE TBL dump to TABLE_FILE plus the ground correction of the dump header); bracket (3 samples); MARK(91); wait 1.5 s; action: power_on_reset (the bench kills core-cpu1 and starts it with --reset PO); wait 3 s; bracket (3 samples); MARK(92); bracket (3 samples); TICKS_PER_COMMAND_PRM_SET(43); TICKS_PER_COMMAND_PRM_SAVE(); wait 2 s; action: expect_dump 43 (cFE TBL dump; the bench decodes the file and requires one used slot holding 43); action: remove_table_file; bracket (3 samples); MARK(93).
Window:    W1 = Marker(id=90) … Marker(id=91); R = Marker(id=91) … Marker(id=92) (reset window); W2 = Marker(id=92) … Marker(id=93)
Pass rule: named checks declared in the integration test (test_L7_1).
Evidence:  W1: one TableUpdated event, TableState FROM_GROUND. R: TableState FROM_FILE. W2: TicksPerCommand 42; the dump `cf/prm_dump.tbl` decodes to one used slot, TICKS_PER_COMMAND = 43.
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
| REQ-TblPrmDb-008 | L5-1, L5-2, L5-3, L5-4 | Also unit tested. The validation status Table Services reports is read on the cFS console by the bench action `tbl_validate <rule>`: a wrong status fails the test as an unconfirmed bench action. The named checks judge that the image is not activated and the saved value survives. |
| REQ-TblPrmDb-009 | waived: Unit test only | Verification method is Unit Test (SDD section 2); the unit-test list in SDD section 8 names the test. |
| REQ-TblPrmDb-010 | L2-1, L7-1 | The deployment's components read parameters at start-up only, so the served value is seen after a restart. Without a restart, L2-1 W2 saves a value after the activation and Table Services dumps it from the active table: a component still holding the replaced buffer would not store it there. Gets on the activated buffer before a restart: unit test TickActivates. |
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
- (none)

## 6 Fault menu
Declared in `planted_faults.py` and planted with `run.sh <run-dir> --plant <test>=<fault>`; the planted test must then fail on the rule the fault names. overwrite_after_save (UUT state; L3-3, L5-1); set_wrong_value (stimulus; L3-1, L4-1).

## 7 Not covered
- REQ-021 (whole values for gets concurrent with table changes): not reachable in the system deployment; threaded unit test.
- Table Services error handling (REQ-016 to REQ-020), table full (REQ-014), value too large (REQ-015), invalid recovered table (REQ-007): not plantable on this bench; unit tests.
- Start-up events (`TableLoaded`, `TableServiceError` of a failed file load) are emitted before telemetry output is enabled; the plan reads the standing channels `TableState` and `TableServiceErrorCount` instead. The cFS console log, kept in the run's raw record, shows the same events through `EvsMirror`.
- Half-written slot in a dump taken during a set (SDD section 7): documented operator constraint, not a requirement; not tested.
- Real flight hardware resets: the bench is the native simulation; processor and power-on resets are the PSP's `--reset PR` / `--reset PO` starts.
- cFE Table Services events (load, validation result, activation, dump) are not in the GDS record: a bench action reads them on the cFS console and fails when one is absent, which fails the test with the text `Bench action ... not confirmed`. The console log is kept in the run's raw record.
- A dump file used as `TABLE_FILE` without the ground correction of its header (SDD section 7): cFE 7.0.1 rejects it; not a requirement of the component.
- A saved value that is not dumped is lost at a power-on reset (SDD section 7): not shown by a plan test.
- Run for record (frozen manifest, sealed fault draw, blind audit): not performed. The plan is run with plain pytest on the stock F Prime GDS integration test API; a failed completeness rule and a failed UUT rule both fail the test and are told apart by the failure text only.
- Gets served from a ground-activated table before the next restart (REQ-010): the deployment has no component that reads a parameter after start-up; unit test `TickActivates`. L2-1 W2 shows a set stored in the activated table.
- Planted faults reach only the `PRM_SET`/`PRM_SAVE` stream (L3-1, L3-3, L4-1, L5-1): faults are planted on commands, not on bench actions, so the sensitivity of the checks of L2-1, L7-1, L6-1, L6-2 and L5-2 to L5-4 is not demonstrated by a planted fault.
- Test order: the tests run in plan order in one session. L5-x W1 expects the state `RECOVERED` left by the processor reset of the preceding test; only L3-1 and L6-x set their own start state.
- L4-1 observes the last of the 50 saves (after the reset) and the error counters, not each of the 49 earlier stores.

## 8 Decision log
1. 2026-12-17 designer — deployment = reference system deployment plus one demonstration parameter in `EchoCommander`; no harness component. Settled under the requester's standing instruction of 2026-12-17 (no further gates).
2. 2026-12-17 designer — marker = `CMD_NO_OP_STRING` with a decimal id.
3. 2026-12-17 designer — REQ-021 verification moved from Integration Test to a threaded unit test (same standing instruction).
4. 2026-12-17 designer — resets are bench actions on the whole cFS process; the UUT itself stops nothing.
5. 2026-12-17 designer — system line-coverage threshold 60 % (see coverage rationale).
6. 2026-12-17 designer — each L5 test saves its own value, so a planted fault on L5-1 does not ripple to another REQ-008 test (test-design review TD-06).
7. 2026-12-17 designer — the checks live in `test_plan.py`; cFE-side confirmation is a failing bench action (test-design review TD-01, TD-02).
8. 2026-12-17 designer — the table is registered double-buffered and a dump used as `TABLE_FILE` gets a ground correction of its header (cFE 7.0.1 behavior, SDD section 7).
9. 2026-12-17 designer — command completeness counts `OpCodeCompleted`, not `OpCodeDispatched`: this deployment logs Dispatched before a command's own events and Completed after them, so the Completed rows of a window's marker commands fall inside the window.
10. 2026-12-17 designer — `OpCodeError` is a named check (in ABS). It cannot decide a verdict: a command that ends in `OpCodeError` fails the completeness rule first, and `setPrm` returns no status, so the UUT cannot cause one (system-test review ST-05, ST-15).
11. 2026-12-17 designer — the reset type is taken from cFE ES console lines, not from the PSP banner that echoes the bench's own `--reset` argument (system-test review ST-02).
12. 2026-12-21 designer — the tests use only the stock F Prime GDS integration test API and plain pytest (`conftest.py`); the private `fprime-testing-harness` and its `plan.json`, `bench.json`, recorder and sender are removed. This file is now the source of the plan. Requester's instruction of 2026-12-21.
