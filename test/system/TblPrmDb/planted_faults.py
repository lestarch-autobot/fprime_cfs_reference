"""Planted faults of the TblPrmDb system tests: defects put into the stimulus of a test on purpose, which the
pass rules of that test must detect.

    test/system/TblPrmDb/run.sh <run-dir> --plant L3-1=set_wrong_value -k L3_1

A planted fault receives ``(test_id, command_name, args)`` for each command the test sends and returns the
arguments to send, or a list of ``(command_name, args)`` to send instead. ``fails`` names, per test, the rules
of plan.md the fault must break: the run with the fault planted must fail on them.
"""
PRM_SET = "echoCommander.TICKS_PER_COMMAND_PRM_SET"
PRM_SAVE = "echoCommander.TICKS_PER_COMMAND_PRM_SAVE"


def _is(command_name, short):
    return command_name == short or command_name.endswith("." + short)


def set_wrong_value(test_id, command_name, args):
    """Sends PRM_SET with the planned value plus 1; the test still expects the planned value"""
    if test_id == "L3-1" and _is(command_name, PRM_SET):
        return [args[0] + 1]
    if test_id == "L4-1" and _is(command_name, PRM_SET) and args[0] == 69:
        return [args[0] + 1]
    return args


def overwrite_after_save(test_id, command_name, args):
    """Stores a second value (planned value plus 100) in the table after the planned PRM_SAVE, so the table and
    everything copied from it hold a value the plan does not expect"""
    if test_id in ("L3-3", "L5-1") and _is(command_name, PRM_SAVE):
        value = {"L3-3": 20, "L5-1": 61}[test_id] + 100
        return [(command_name, args), (PRM_SET, [value]), (PRM_SAVE, [])]
    return args


FAULTS = {
    "set_wrong_value": {
        "function": set_wrong_value,
        "fails": {
            "L3-1": ["last(echoCommander.TicksPerCommand) == 15"],
            "L4-1": ["last(echoCommander.TicksPerCommand) == 69"],
        },
    },
    "overwrite_after_save": {
        "function": overwrite_after_save,
        "fails": {
            "L3-3": ["last(echoCommander.TicksPerCommand) == 20"],
            "L5-1": ["last(echoCommander.TicksPerCommand) == 61"],
        },
    },
}
