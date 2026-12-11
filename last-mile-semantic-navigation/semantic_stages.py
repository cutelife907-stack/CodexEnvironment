"""Public synthetic rule parser and small visible-map scheduling audit.

This stage does not discover entrances, and does not own evaluator ground truth.
"""

import itertools
import re
from dataclasses import dataclass

from acceptance_check import distances

# Fictional public building directory (units map to available floors), not an
# entrance directory. No aliases, geocoding, or default address inference.
FIXTURE_DIRECTORY = {"虚构青禾楼": {1: {2}}, "虚构云帆楼": {2: {3}}}
TOKEN = re.compile(
    r"(?:请将一单送到)?(?P<building>[^：:，,。；;\d]+?楼)"
    r"(?P<unit>[1-9][0-9]*)单元(?P<floor>[1-9][0-9]*)层(?:一单)?"
    r"(?:[，,]最迟第(?P<deadline>[1-9][0-9]*)拍完成)?"
)
PREFIX = re.compile(r"^送两单[：:]")
SEPARATOR = re.compile(r"[；;]|[，,](?!最迟第)")


class ParseError(ValueError):
    """The restricted grammar did not produce an unambiguous request."""


class UnresolvedEntrance(ValueError):
    """A map does not reveal enough information to schedule this request."""


@dataclass(frozen=True)
class Address:
    building: str
    unit: int
    floor: int
    latest_delivery: int | None = None


@dataclass(frozen=True)
class Task:
    id: str
    address: Address
    service: int
    priority: int = 0  # soft only; does not modify latest_delivery

    def __post_init__(self):
        if not self.id or type(self.service) is not int or self.service < 1:
            raise ValueError("each task needs a nonempty ID and positive integer service")
        if type(self.priority) is not int:
            raise ValueError("priority must be an integer")


def parse_instruction(text: str, directory=None) -> tuple[Address, ...]:
    """Recognize only the public fixture grammar; unknown clauses fail closed."""
    directory = FIXTURE_DIRECTORY if directory is None else directory
    text = text.strip()
    if text.endswith("。"):
        text = text[:-1]
    declared_two = PREFIX.match(text) is not None
    chunks = SEPARATOR.split(PREFIX.sub("", text))
    if declared_two and len(chunks) != 2:
        raise ParseError("declared count conflicts with address clauses")
    if not chunks or len(chunks) > 2:
        raise ParseError("unsupported or ambiguous address clause count")
    addresses = []
    for chunk in chunks:
        match = TOKEN.fullmatch(chunk.strip())
        if not match:
            raise ParseError("address clause contains unsupported, missing or ambiguous fields")
        building, unit, floor, deadline = match.groups()
        if building not in directory:
            raise ParseError("unknown building")
        unit, floor = int(unit), int(floor)
        if unit not in directory[building] or floor not in directory[building][unit]:
            raise ParseError("unknown unit or floor")
        address = Address(building, unit, floor, int(deadline) if deadline else None)
        if any((a.building, a.unit, a.floor) == (building, unit, floor) for a in addresses):
            raise ParseError("repeated address needs an explicit supported multiplicity")
        addresses.append(address)
    return tuple(addresses)


@dataclass(frozen=True)
class Schedule:
    order: tuple[str, ...]
    entrances: tuple[str, ...]
    finishes: tuple[int, ...]
    late: tuple[str, ...]
    travel: int


def _nodes(tasks, graph):
    ids = [t.id for t in tasks]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate task ID")
    allow = graph.get("visible_entrances", {})
    lookup = {}
    for t in tasks:
        names = allow.get(t.address.building)
        if not names or any(x not in graph["xy"] for x in names):
            raise UnresolvedEntrance(f"no known map entry for {t.address.building}")
        lookup[t.id] = tuple(sorted(set(names)))
    return lookup


def _late(task, time):
    return task.address.latest_delivery is not None and time > task.address.latest_delivery


def evaluate_order(graph, sequence, entrances) -> Schedule | None:
    """One nominated entrance sequence, using only nodes in the public graph."""
    sequence, entrances = tuple(sequence), tuple(entrances)
    allowed = _nodes(sequence, graph)
    if len(sequence) != len(entrances):
        raise ValueError("task/entrance length mismatch")
    time = travel = 0
    at = graph["start"]
    ends, late = [], []
    for task, entry in zip(sequence, entrances):
        if entry not in allowed[task.id]:
            raise ValueError("entrance not listed in the public map for this building")
        cost = distances(graph, at).get(entry)
        if cost is None:
            return None
        travel += cost
        time += cost + task.service
        ends.append(time)
        if _late(task, time):
            late.append(task.id)
        at = entry
    return Schedule(tuple(t.id for t in sequence), entrances, tuple(ends), tuple(late), travel)


def greedy_order(graph, tasks, *, priority_first=False) -> Schedule | None:
    """Nearest or soft-priority first; diagnostic records rather than hides lateness."""
    left = list(tasks)
    options = _nodes(left, graph)
    at = graph["start"]
    sequence, chosen = [], []
    while left:
        ds = distances(graph, at)
        possible = [
            (-(t.priority if priority_first else 0), ds[node], t.id, node, t)
            for t in left for node in options[t.id] if node in ds
        ]
        if not possible:
            return None
        _, _, _, at, task = min(possible, key=lambda x: x[:4])
        sequence.append(task)
        chosen.append(at)
        left.remove(task)
    return evaluate_order(graph, sequence, chosen)


def feasible_sequences(graph, tasks, *, limit=6) -> tuple[Schedule, ...]:
    """Exact visible-map hard-deadline reference for small fixtures only."""
    tasks = tuple(tasks)
    if len(tasks) > limit:
        raise ValueError("exhaustive scheduling limited to small fixtures")
    options = _nodes(tasks, graph)
    result = []
    for ordering in itertools.permutations(tasks):
        for picks in itertools.product(*(options[t.id] for t in ordering)):
            schedule = evaluate_order(graph, ordering, picks)
            if schedule is not None and not schedule.late:
                result.append(schedule)
    return tuple(sorted(result, key=lambda s: (s.order, s.entrances)))


def shortest_feasible(graph, tasks) -> tuple[Schedule, ...]:
    """Retain all globally cost-equivalent feasible schedules, not a fake single label."""
    candidates = feasible_sequences(graph, tasks)
    if not candidates:
        return ()
    optimum = min(s.travel for s in candidates)
    return tuple(s for s in candidates if s.travel == optimum)
