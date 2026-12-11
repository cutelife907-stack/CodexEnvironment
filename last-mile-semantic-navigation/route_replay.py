"""Deterministic public-graph path execution for synthetic acceptance fixtures."""

import argparse
from dataclasses import asdict, dataclass
import heapq
import json
from math import dist

from acceptance_check import read_config, view
from frontage_exploration import FrontageEvaluator, survey_then_plan
from semantic_stages import parse_instruction


@dataclass(frozen=True)
class Route:
    nodes: tuple[str, ...]
    cost: int
    heuristic: str


def route(graph, start, finish, algorithm="astar"):
    """Return a route on the visible weighted graph. Nonmetric costs force h=0."""
    if algorithm not in ("astar", "dijkstra"):
        raise ValueError("unsupported shortest-path algorithm")
    coords = graph["xy"]
    if start not in coords or finish not in coords:
        raise ValueError("route endpoint absent from visible graph")
    adjacent = {n: {} for n in coords}
    metric = True
    for a, b, w in graph["edges"]:
        if a not in coords or b not in coords or a == b or type(w) is not int or w <= 0:
            raise ValueError("visible graph requires positive integer edge weights")
        if w < dist(coords[a], coords[b]):
            metric = False
        adjacent[a][b] = adjacent[b][a] = min(w, adjacent[a].get(b, w))
    using = algorithm == "astar" and metric

    def h(node):
        return dist(coords[node], coords[finish]) if using else 0.

    queue, best = [(h(start), 0, (start,))], {start: (0, (start,))}
    while queue:
        _, cost, path = heapq.heappop(queue)
        node = path[-1]
        if (cost, path) != best[node]:
            continue
        if node == finish:
            return Route(path, cost, "euclidean" if using else "zero")
        for nxt, weight in adjacent[node].items():
            item = cost + weight, (*path, nxt)
            if nxt not in best or item < best[nxt]:
                best[nxt] = item
                heapq.heappush(queue, (item[0] + h(nxt), *item))
    return None


class DeliveryEvaluator:
    """Hidden truth stays in evaluator; input is executed location/time/building."""

    def __init__(self, truth):
        self.__legal = {
            building: frozenset(tuple(truth["entrance_xy"][d]) for d in doors)
            for building, doors in truth["legal_entrances"].items()
        }

    def settle(self, building, location, completed_at, deadline):
        if deadline is not None and completed_at > deadline:
            return "timeout"
        return "correct" if tuple(location) in self.__legal.get(building, ()) else "wrong"


@dataclass(frozen=True)
class Step:
    kind: str
    from_node: str
    to_node: str
    ticks: int
    distance: int
    clock: int
    order: str | None = None
    outcome: str | None = None


@dataclass(frozen=True)
class Replay:
    events: tuple[Step, ...]
    status: str
    total_clock: int
    total_distance: int
    survey_clock: int
    survey_distance: int
    delivery_clock: int
    delivery_distance: int


def _edge_weights(graph):
    weights = {}
    for a, b, w in graph["edges"]:
        key = frozenset((a, b))
        weights[key] = min(w, weights.get(key, w))
    return weights


class TraceClock:
    def __init__(self, start):
        self.at = start
        self.ticks = self.distance = 0
        self.events = []

    def step(self, kind, target, ticks, distance, order=None, outcome=None):
        self.ticks += ticks
        self.distance += distance
        self.events.append(Step(kind, self.at, target, ticks, distance, self.ticks, order, outcome))
        self.at = target

    def follow(self, graph, target, kind):
        astar = route(graph, self.at, target)
        dijkstra = route(graph, self.at, target, "dijkstra")
        if astar is None or dijkstra is None or astar.cost != dijkstra.cost:
            raise ValueError("no common reachable path or inconsistent A*/Dijkstra costs")
        weights = _edge_weights(graph)
        before = self.distance
        for a, b in zip(astar.nodes, astar.nodes[1:]):
            weight = weights[frozenset((a, b))]
            self.step(kind, b, weight, weight)
        if self.distance - before != astar.cost:
            raise ValueError("executed distance disagrees with route")
        return astar


def execute(target_graph, order_plan, task_rules, evaluator, clock):
    """Execute each public-plan leg, then hand completion to hidden-truth evaluator."""
    if clock.at != target_graph["start"]:
        raise ValueError("previous phase and next route start disagree")
    if len(order_plan.order) != len(order_plan.entrances) or len(set(order_plan.order)) != len(order_plan.order):
        raise ValueError("invalid ordered task membership")
    if set(order_plan.order) != set(task_rules):
        raise ValueError("order plan must account for each requested task")
    baseline_clock, baseline_distance = clock.ticks, clock.distance
    observed_finishes = []
    for oid, destination in zip(order_plan.order, order_plan.entrances):
        address, deadline, service = task_rules[oid]
        if destination not in target_graph.get("visible_entrances", {}).get(address.building, ()):
            raise ValueError("execution target not visible for requested building")
        clock.follow(target_graph, destination, "delivery_drive")
        finished = clock.ticks + service
        actual = evaluator.settle(address.building, target_graph["xy"][clock.at], finished, deadline)
        clock.step("delivery_service", clock.at, service, 0, oid, actual)
        observed_finishes.append(finished)
    if (tuple(observed_finishes) != order_plan.finishes
            or clock.distance - baseline_distance != order_plan.travel):
        raise ValueError("replayed route disagrees with schedule clock or distance")
    return clock.ticks - baseline_clock, clock.distance - baseline_distance


def replay(config, case_id, profile, *, max_probes=8, max_survey_ticks=30):
    """Run this fixture's command through survey, scheduling and path replay."""
    case = next(c for c in config["instruction_cases"] if c["id"] == case_id)
    addresses = parse_instruction(case["instruction"])
    initial = view(config, profile)
    survey = FrontageEvaluator(initial, config["evaluator_truth"],
                              max_probes=max_probes, max_ticks=max_survey_ticks)
    planned = survey_then_plan(survey, case["instruction"])
    clock = TraceClock(initial["start"])
    # Reconstruct survey movement with checked public road legs. Future discoveries
    # aren't used; they only add dead-end connectors, not shortcuts.
    for interaction in planned.attempts:
        c = interaction.candidate
        clock.follow(initial, c.anchor, "survey_drive")
        label = f"frontage:{c.building}:{c.xy[0]},{c.xy[1]}"
        clock.step("survey_approach", label, c.approach, c.approach)
        clock.step("inspect", label, 1, 0,
                   outcome="entrance_observed" if interaction.observed_entrance else "not_observed")
        clock.step("survey_return", c.anchor, c.approach, c.approach)
        if clock.ticks != interaction.elapsed:
            raise ValueError("survey replay disagrees with recorded time")
    if clock.ticks != survey.elapsed:
        raise ValueError("survey clock discrepancy")
    survey_clock, survey_distance = clock.ticks, clock.distance
    delivery_clock = delivery_distance = 0
    status = planned.reason
    if status == "planned":
        # These public fixtures fix service=1; no oracle scheduling labels or
        # hidden timing supplied to the parser. Deadlines only if stated in text.
        task_rules = {str(i): (a, a.latest_delivery, 1) for i, a in enumerate(addresses, 1)}
        delivery_clock, delivery_distance = execute(
            survey.public_view(), planned.schedules[0], task_rules,
            DeliveryEvaluator(config["evaluator_truth"]), clock,
        )
        status = "executed"
    return Replay(tuple(clock.events), status, clock.ticks, clock.distance, survey_clock,
                  survey_distance, delivery_clock, delivery_distance)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("case", choices=("I1", "I2", "I3"))
    p.add_argument("profile", choices=("M1", "M2"))
    args = p.parse_args()
    print(json.dumps(asdict(replay(read_config(), args.case, args.profile)),
                     ensure_ascii=False, indent=2))
