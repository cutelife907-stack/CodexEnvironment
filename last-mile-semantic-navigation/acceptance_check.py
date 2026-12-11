"""Public scenario acceptance, not address parsing, policy evaluation, or a simulator."""

import heapq
import itertools
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def read_config(path=ROOT / "acceptance_scenes.json"):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def view(config, profile):
    """Only this map projection may reach a future policy."""
    graph = config["base_graph"]
    result = {
        "start": graph["start"],
        "xy": {k: list(v) for k, v in graph["road_xy"].items()},
        "edges": [list(e) for e in graph["road_edges"]],
        "building_outlines": {
            k: [list(xy) for xy in v] for k, v in graph["building_outlines"].items()
        },
    }
    if config["map_profiles"][profile]["entrances_visible"]:
        truth = config["evaluator_truth"]
        result["xy"].update({k: list(v) for k, v in truth["entrance_xy"].items()})
        result["edges"].extend(list(e) for e in truth["entrance_edges"])
        result["visible_entrances"] = {
            k: list(v) for k, v in truth["legal_entrances"].items()
        }
    return result


def paired_cases(config):
    """Common input is built once per instruction; only public map view varies."""
    for case in config["instruction_cases"]:
        for name in ("M1", "M2"):
            yield case["id"], name, case["instruction"], case["orders"], view(config, name)


def distances(graph, start):
    xy = graph["xy"]
    require(start in xy, "start node missing")
    neighbors = {p: [] for p in xy}
    for i, j, c in graph["edges"]:
        require(i in xy and j in xy and i != j and type(c) is int and c > 0,
                "invalid positive-cost map edge")
        neighbors[i].append((j, c))
        neighbors[j].append((i, c))
    best, todo = {start: 0}, [(0, start)]
    while todo:
        cost, at = heapq.heappop(todo)
        if cost != best[at]:
            continue
        for nxt, weight in neighbors[at]:
            total = cost + weight
            if total < best.get(nxt, float("inf")):
                best[nxt] = total
                heapq.heappush(todo, (total, nxt))
    return best


def frontage_contains(point, corners):
    """Boundary membership for this fixture's axis-aligned polygons."""
    x, y = point
    for (a, b), (c, d) in zip(corners, corners[1:] + corners[:1]):
        if a == c == x and min(b, d) <= y <= max(b, d):
            return True
        if b == d == y and min(a, c) <= x <= max(a, c):
            return True
    return False


def clock_oracle(graph, legal, start, orders):
    """All candidate entrance assignments for one fixed order sequence."""
    outcomes = []
    for assigned in itertools.product(*(legal[o["building"]] for o in orders)):
        at, tick, arrivals = start, 0, {}
        for order, entrance in zip(orders, assigned):
            tick += distances(graph, at)[entrance] + order["service"]
            arrivals[order["id"]] = tick
            at = entrance
        late = [o["id"] for o in orders if arrivals[o["id"]] > o["deadline"]]
        outcomes.append({"complete_at": arrivals, "late": late})
    return outcomes


def check(config):
    m1, m2 = view(config, "M1"), view(config, "M2")
    truth, roads = config["evaluator_truth"], config["base_graph"]
    entrances = set(truth["entrance_xy"])
    require(config["schema_version"] == 1, "unsupported schema version")
    require(set(config["map_profiles"]) == {"M1", "M2"}, "expected two map profiles")
    require(entrances and entrances.isdisjoint(roads["road_xy"]), "entrance/road ID alias")
    require(m1["start"] == m2["start"] == roads["start"], "paired start changed")
    require(m1["building_outlines"] == m2["building_outlines"], "paired outlines changed")
    require(m2["edges"] == roads["road_edges"] and m2["xy"] == roads["road_xy"],
            "masking changed the backbone")
    require("visible_entrances" not in m2 and entrances.isdisjoint(m2["xy"]),
            "hidden entrance identifiers leaked")
    require(set(distances(m2, m2["start"])) == set(roads["road_xy"]), "disconnected backbone")
    require(set(m1["xy"]) == set(roads["road_xy"]) | entrances
            and set(distances(m1, m1["start"])) == set(m1["xy"]), "unreachable truth entrance")
    require(all(set(entrances_at) <= entrances and entrances_at
                for entrances_at in truth["legal_entrances"].values()), "invalid entrant set")
    for building, doors in truth["legal_entrances"].items():
        for door in doors:
            require(frontage_contains(truth["entrance_xy"][door], m1["building_outlines"][building]),
                    "entrance is not on its declared footprint")
    cells = list(paired_cases(config))
    require(len(cells) == 6 and {(x[0], x[1]) for x in cells}
            == set(itertools.product(("I1", "I2", "I3"), ("M1", "M2"))), "missing or repeated cell")
    cases = {c["id"]: c for c in config["instruction_cases"]}
    for case in cases.values():
        orders = case["orders"]
        require(case["instruction"] and len({o["id"] for o in orders}) == len(orders), "invalid order IDs")
        for o in orders:
            require(o["building"] in truth["legal_entrances"] and all(
                type(o[k]) is int and o[k] > 0 for k in ("unit", "floor", "deadline", "service")
            ), "invalid order fields")
    require(len(cases["I1"]["orders"]) == 1 and all(len(cases[k]["orders"]) >= 2 for k in ("I2", "I3")),
            "instruction cardinalities do not exercise single and multiple orders")
    require(all(not outcome["late"] for seq in itertools.permutations(cases["I2"]["orders"])
                for outcome in clock_oracle(m1, truth["legal_entrances"], m1["start"], seq)),
            "I2 unexpectedly has deadline urgency")
    i3 = {o["id"]: o for o in cases["I3"]["orders"]}
    near, far = i3["near"], i3["far"]
    ds = distances(m1, m1["start"])
    legal = truth["legal_entrances"]
    require(min(ds[x] for x in legal[near["building"]]) < min(ds[x] for x in legal[far["building"]]),
            "I3 nearest-first precondition absent")
    first_near, first_far = (
        clock_oracle(m1, legal, m1["start"], seq) for seq in ((near, far), (far, near))
    )
    require(all("far" in o["late"] for o in first_near)
            and any(not o["late"] for o in first_far), "I3 counterexample absent")
    return {
        "cells": [f"{case}-{profile}" for case, profile, *_ in cells],
        "pairing": "same ground-truth scene, instruction, start and orders; entrance visibility only",
        "i3_counterexample_evaluator_only": {"near_first": first_near, "far_first": first_far},
        "scope": "synthetic configuration and travel/service-time oracle; not an end-to-end run",
    }


if __name__ == "__main__":
    print(json.dumps(check(read_config()), ensure_ascii=False, indent=2))
