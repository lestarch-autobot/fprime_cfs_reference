"""Planted faults for the TblPrmDb system test plan.

Loaded by ``fth`` through ``plan.json: helpers_module``. A planted fault receives
``(test_id, command_name, args)`` and returns rewritten ``args`` or a list of
``(command_name, args)`` to send instead. Each ``fails`` list names, verbatim, the checks of the
stimulus test that the fault must break.
"""
from fth.registry import planted_fault

PRM_SET = "echoCommander.TICKS_PER_COMMAND_PRM_SET"
PRM_SAVE = "echoCommander.TICKS_PER_COMMAND_PRM_SAVE"


def _is(command_name, short):
    return command_name == short or command_name.endswith("." + short)


@planted_fault("set_wrong_value", applies_to=["L3-1", "L4-1"], cls="stimulus",
               mechanism="harness sends PRM_SET with the planned value plus 1 and still expects the planned value",
               fails={
                   "L3-1": ["last(echoCommander.TicksPerCommand) == 15"],
                   "L4-1": ["last(echoCommander.TicksPerCommand) == 69"],
               })
def set_wrong_value(test_id, command_name, args):
    if test_id == "L3-1" and _is(command_name, PRM_SET):
        return [args[0] + 1]
    if test_id == "L4-1" and _is(command_name, PRM_SET) and args[0] == 69:
        return [args[0] + 1]
    return args


@planted_fault("overwrite_after_save", applies_to=["L3-3", "L5-1"], cls="uut-state", kind="insert",
               mechanism="harness stores a second value (planned value plus 100) in the table after the planned "
                         "PRM_SAVE, so the table and everything copied from it hold a value the plan does not expect",
               fails={
                   "L3-3": ["last(echoCommander.TicksPerCommand) == 20"],
                   "L5-1": ["last(echoCommander.TicksPerCommand) == 21"],
               },
               ripples_to={"L5-2": ["last(echoCommander.TicksPerCommand) == 21"]})
def overwrite_after_save(test_id, command_name, args):
    if test_id in ("L3-3", "L5-1") and _is(command_name, PRM_SAVE):
        value = {"L3-3": 20, "L5-1": 21}[test_id] + 100
        return [(command_name, args), (PRM_SET, [value]), (PRM_SAVE, [])]
    return args
