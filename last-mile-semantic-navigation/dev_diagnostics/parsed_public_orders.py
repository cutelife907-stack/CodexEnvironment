"""Restricted Chinese fixture commands bound to public-map simulation slots."""

import re
from semantic_stages import FIXTURE_DIRECTORY, ParseError, parse_instruction

SLOTS = {("虚构青禾楼", 1, 2): "A", ("虚构云帆楼", 2, 3): "B"}
I1_COMMANDS = tuple(f"虚构青禾楼1单元2层一单，最迟第{d}秒完成。" for d in (60, 45))
PAIR_COMMANDS = {
    kind: f"送两单：虚构青禾楼1单元2层，最迟第{a}秒完成；虚构云帆楼2单元3层，最迟第{b}秒完成。"
    for kind, a, b in (("I2", 500, 500), ("I3", 450, 220))
}
_SECONDS = re.compile(r"(最迟第[1-9][0-9]*)秒完成")


def parsed_deadlines(instruction, expected_slots):
    """Run the existing parser; return slot->seconds regardless of clause order."""
    if not isinstance(instruction, str):
        raise ParseError("missing command text")
    expected = tuple(expected_slots)
    if not expected or len(set(expected)) != len(expected) or not set(expected) <= set(SLOTS.values()):
        raise ValueError("invalid public building slot set")
    # Only the explicit time-unit token is normalized for the shared grammar.
    # Public-map replay interprets the numeric deadlines as simulation seconds;
    # legacy fixture wording with 拍 is accepted with the same time scale.
    compatible = _SECONDS.sub(r"\1拍完成", instruction)
    result = {}
    for address in parse_instruction(compatible, FIXTURE_DIRECTORY):
        slot = SLOTS.get((address.building, address.unit, address.floor))
        if slot is None or slot not in expected or slot in result:
            raise ParseError("unbound or repeated public building slot")
        if address.latest_delivery is None:
            raise ParseError("an explicit deadline is required per order")
        result[slot] = address.latest_delivery
    if result.keys() != set(expected):
        raise ParseError("missing required public building slot")
    return {slot: result[slot] for slot in expected}


def single_deadlines(instruction=None):
    texts = I1_COMMANDS if instruction is None else (instruction,)
    return tuple(parsed_deadlines(t, ("A",))["A"] for t in texts)
