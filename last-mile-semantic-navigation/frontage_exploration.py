"""Bounded public-frontage survey in integer synthetic 2D units.

This is an axis-aligned fixture, not an OSM, sensing, or obstacle simulator.
Selection reads only public candidates. The evaluator owns all hidden entrances.
"""

from copy import deepcopy
from dataclasses import dataclass, replace

from acceptance_check import distances
from semantic_stages import Schedule, Task, parse_instruction, shortest_feasible

Point = tuple[int, int]


@dataclass(frozen=True)
class Candidate:
    building: str
    xy: Point
    anchor: str
    approach: int


@dataclass(frozen=True)
class Probe:
    candidate: Candidate
    observed_entrance: bool
    elapsed: int


@dataclass(frozen=True)
class SurveyStep:
    reason: str
    attempts: tuple[Probe, ...]
    elapsed: int
    schedules: tuple[Schedule, ...] = ()


def _boxes(graph):
    for polygon in graph["building_outlines"].values():
        xs, ys = zip(*polygon)
        bounds = min(xs), min(ys), max(xs), max(ys)
        lo, bot, hi, top = bounds
        if len(polygon) != 4 or {(x, y) for x, y in polygon} != {
            (lo, bot), (hi, bot), (hi, top), (lo, top)
        } or not (lo < hi and bot < top) or not all(type(v) is int for v in bounds):
            raise ValueError("fixture needs integer axis-aligned rectangular outlines")
        yield bounds


def _clear(a, b, boxes):
    (x, y), (X, Y) = a, b
    if y == Y:
        return all(not (bot < y < top and max(min(x, X), lo) < min(max(x, X), hi))
                   for lo, bot, hi, top in boxes)
    if x == X:
        return all(not (lo < x < hi and max(min(y, Y), bot) < min(max(y, Y), top))
                   for lo, bot, hi, top in boxes)
    return False


def boundary_candidates(public_graph, building):
    """Sample unique lattice points on the public outline, connected to road anchors.

    The connector must be a clear straight axial segment. In this fixture a road
    node may share a frontage coordinate only via a nonzero connector, so such
    coincident points are omitted. Existing visible/discovered doors are not road anchors.
    """
    boxes = tuple(_boxes(public_graph))
    polygon = public_graph["building_outlines"][building]
    xs, ys = zip(*polygon)
    lo, bot, hi, top = min(xs), min(ys), max(xs), max(ys)
    points = {(x, y) for x in range(lo, hi + 1) for y in (bot, top)}
    points.update((x, y) for y in range(bot, top + 1) for x in (lo, hi))
    known = {d for names in public_graph.get("visible_entrances", {}).values() for d in names}
    result = []
    for front in sorted(points):
        for anchor, a in sorted(public_graph["xy"].items()):
            a = tuple(a)
            cost = abs(a[0] - front[0]) + abs(a[1] - front[1])
            if anchor not in known and cost and _clear(a, front, boxes):
                result.append(Candidate(building, front, anchor, cost))
    return tuple(result)


def choose_candidate(candidates, publicly_reachable, tested, remaining):
    """Pure selection function; each survey returns to its public road anchor."""
    options = [
        (publicly_reachable[c.anchor] + 2 * c.approach + 1, c.xy, c.anchor, c)
        for c in candidates
        if c.xy not in tested and c.anchor in publicly_reachable
        and publicly_reachable[c.anchor] + 2 * c.approach + 1 <= remaining
    ]
    return min(options, key=lambda x: x[:3])[-1] if options else None


class FrontageEvaluator:
    """Evaluate arrival-conditioned exact-coordinate observations, then expose new map state."""

    def __init__(self, public_graph, truth, *, max_probes=8, max_ticks=30):
        if type(max_probes) is not int or type(max_ticks) is not int or min(max_probes, max_ticks) < 0:
            raise ValueError("finite nonnegative integral bounds required")
        self.__graph = deepcopy(public_graph)
        self.__truth = {
            b: {tuple(truth["entrance_xy"][d]) for d in doors}
            for b, doors in truth["legal_entrances"].items()
        }
        self.__position = self.__graph["start"]
        self.__max_probes = max_probes
        self.__max_ticks = max_ticks
        self.__elapsed = 0
        self.__probes = []

    def public_view(self):
        view = deepcopy(self.__graph)
        view["start"] = self.__position
        return view

    @property
    def elapsed(self):
        return self.__elapsed

    @property
    def probes(self):
        return tuple(self.__probes)

    @property
    def remaining(self):
        return self.__max_ticks - self.__elapsed

    @property
    def probe_slots(self):
        return self.__max_probes - len(self.__probes)

    def attempt(self, candidate):
        if (self.probe_slots <= 0
                or candidate not in boundary_candidates(self.__graph, candidate.building)
                or any(p.candidate.building == candidate.building and p.candidate.xy == candidate.xy
                       for p in self.__probes)):
            raise ValueError("unavailable or repeated public probe")
        road = distances(self.__graph, self.__position).get(candidate.anchor)
        if road is None or road + 2 * candidate.approach + 1 > self.remaining:
            raise ValueError("probe and return to road anchor exceed survey budget")
        # Arrival at the candidate is a prerequisite. Exact match is the configured
        # recognition criterion (zero radius); there are no long-range observations.
        arrival = self.__elapsed + road + candidate.approach
        seen = candidate.xy in self.__truth.get(candidate.building, ())
        self.__elapsed = arrival + 1 + candidate.approach
        self.__position = candidate.anchor
        if seen:
            # Use own public identifiers, never hidden IDs, and expose just this point.
            x, y = candidate.xy
            public = f"survey:{candidate.building}:{x},{y}"
            self.__graph["xy"][public] = [x, y]
            self.__graph["edges"].append([candidate.anchor, public, candidate.approach])
            self.__graph.setdefault("visible_entrances", {}).setdefault(
                candidate.building, []
            ).append(public)
        report = Probe(candidate, seen, self.__elapsed)
        self.__probes.append(report)
        return report


def survey_then_plan(evaluator, instruction, service_duration=1):
    """Demo orchestration, stopping at an unevaluated schedule (not delivery execution)."""
    addresses = parse_instruction(instruction)
    for building in dict.fromkeys(a.building for a in addresses):
        graph = evaluator.public_view()
        while not graph.get("visible_entrances", {}).get(building):
            if evaluator.probe_slots == 0:
                return SurveyStep("probe_limit", evaluator.probes, evaluator.elapsed)
            tested = {p.candidate.xy for p in evaluator.probes if p.candidate.building == building}
            options = boundary_candidates(graph, building)
            known_cost = distances(graph, graph["start"])
            reachable = [c for c in options if c.xy not in tested and c.anchor in known_cost]
            if not reachable:
                return SurveyStep("entrance_not_observed", evaluator.probes, evaluator.elapsed)
            candidate = choose_candidate(reachable, known_cost, tested, evaluator.remaining)
            if candidate is None:
                return SurveyStep("time_limit", evaluator.probes, evaluator.elapsed)
            evaluator.attempt(candidate)
            graph = evaluator.public_view()
    elapsed = evaluator.elapsed
    tasks = [
        Task(str(i), replace(a, latest_delivery=a.latest_delivery - elapsed)
             if a.latest_delivery is not None else a, service_duration)
        for i, a in enumerate(addresses, 1)
    ]
    plans = shortest_feasible(evaluator.public_view(), tasks)
    # Public schedules report absolute completion clocks, including the survey.
    absolute = tuple(replace(s, finishes=tuple(t + elapsed for t in s.finishes)) for s in plans)
    return SurveyStep("planned" if absolute else "no_feasible_schedule",
                      evaluator.probes, elapsed, absolute)
