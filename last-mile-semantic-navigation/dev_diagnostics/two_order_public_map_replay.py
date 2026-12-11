"""Offline, two fictitious orders on one strict OSM pedestrian geometry."""

import argparse
from fractions import Fraction
from hashlib import sha256
import json
from itertools import permutations, product
import math
from pathlib import Path
import sys

from osm_window import MAX_BYTES, ROAD, bounds, load_bytes
from semantic_stages import ParseError
from dev_diagnostics.parsed_public_orders import PAIR_COMMANDS, parsed_deadlines
from dev_diagnostics.perimeter_sampling import DEFAULT_SPACING_M
from dev_diagnostics.paired_public_map_replay import (
    CAP, HANDOFF_S, INSPECTION_S, SIMULATED_MARKERS, SPEED_MM_PER_S, as_graph, m2_candidates,
    shortest, with_simulated_markers,
)

PUBLIC = frozenset((None, "yes", "designated", "permissive", "official"))
FIELDS = frozenset(("access", "foot", "barrier", "foot:conditional", "access:conditional",
                    "foot:forward", "foot:backward", "oneway:foot"))
DIRECTIONAL = FIELDS - {"access", "foot", "barrier"}
ORDERS = PAIR_COMMANDS


def sanitize(raw, buildings):
    d = json.loads(raw)
    if d.get("version") not in (.6, "0.6") or d.get("remark") or not isinstance(d.get("elements"), list):
        raise ValueError("invalid or incomplete OSM map response")
    elements = d["elements"]
    keep_ways, seen, outlines = [], set(), set()
    for e in elements:
        if e.get("type") != "way":
            continue
        t = e.get("tags", {})
        i = e["id"]
        keep_building = i in buildings and t.get("building") not in (None, "", "no")
        linear = (t.get("highway") in ROAD and t.get("area") != "yes"
                  and t.get("indoor") not in ("yes", "room", "corridor")
                  and t.get("access") in PUBLIC and t.get("foot") in PUBLIC
                  and not any(k in t for k in DIRECTIONAL))
        if not (keep_building or linear):
            continue
        ns = e["nodes"]
        seen.update(ns)
        if keep_building:
            outlines.update(ns)
        keep_ways.append({"type":"way", "id":i, "nodes":ns,
                          "tags":{"building":"yes"} if keep_building else {"highway":t["highway"]}})
    keep_nodes = []
    for e in elements:
        if e.get("type") != "node" or e.get("id") not in seen:
            continue
        t = e.get("tags", {})
        tags = {k:(t[k] if k in ("access","foot") and t[k] in PUBLIC else "no")
                for k in FIELDS if k in t}
        if e["id"] in outlines and t.get("entrance") == "main":
            tags["entrance"] = "main"
        keep_nodes.append(dict(type="node", id=e["id"], lat=e["lat"], lon=e["lon"], tags=tags))
    return json.dumps({"version":.6, "elements":[*sorted(keep_nodes,key=lambda x:x["id"]),
                                               *sorted(keep_ways,key=lambda x:x["id"])]},
                      sort_keys=True, ensure_ascii=True, separators=(",",":")).encode()


class PrivateTruth:
    def __init__(self, true_doors):
        self.__truth = dict(true_doors)

    def inspect(self, letter, node):
        return self.__truth[letter] == node

    def settle(self, letter, node, now, deadline):
        return "timeout" if now > deadline else ("correct" if self.inspect(letter, node) else "wrong")


def markers_for(public, item):
    if SIMULATED_MARKERS in public:
        return set(public[SIMULATED_MARKERS][item])
    polygon = public["building_outlines"][item]
    return {z["node"] for z in public["entrance_markers"]
            if z["xy"] in polygon and z["node"] in public["road_nodes"]}


def exact_m1_schedules(public, places, origin, scenario, *, instruction=None):
    graph = as_graph(public)
    td = parsed_deadlines(ORDERS[scenario] if instruction is None else instruction, places)
    feasible = []
    pool = {k: markers_for(public, v) for k, v in places.items()}
    examined = 0
    for seq in permutations(td):
        for pair in product(*(pool[k] for k in seq)):
            at, clock_s, total, finish = origin, Fraction(), 0, []
            examined += 1
            for k, node in zip(seq, pair):
                path = shortest(graph, at, (node,))
                if path is None:
                    break
                total += path[0]
                at = node
                clock_s += Fraction(path[0], SPEED_MM_PER_S) + HANDOFF_S
                if clock_s > td[k]:
                    break
                finish.append(float(clock_s))
            if len(finish) == 2:
                feasible.append({"sequence":seq,"path_m":total/1000,"finish_s":finish})
    return {"enumerated_marked_sequences":examined,"feasible_both":len(feasible),
            "min_path_m":min((x["path_m"] for x in feasible),default=None),
            "feasible_orderings": sorted({tuple(x["sequence"]) for x in feasible})}


def replay_visible(public, mapped_buildings, anchor, scenario, priority, inspect, settle, *,
                   instruction=None, m2_method="outline-proximity", sample_spacing_m=DEFAULT_SPACING_M):
    if public["profile"] == "M2" and ("entrance_markers" in public or SIMULATED_MARKERS in public):
        raise AssertionError("M2 entrance metadata leaked")
    graph = as_graph(public)
    if anchor not in graph["xy"] or any(b not in public["building_outlines"] for b in mapped_buildings.values()):
        raise ValueError("anchor or public outline missing")
    tasks = parsed_deadlines(ORDERS[scenario] if instruction is None else instruction, mapped_buildings)
    preferred = {}
    nominations = {}
    sampled = public["profile"] == "M2" and m2_method == "perimeter-sampling"
    for letter, item in mapped_buildings.items():
        if public["profile"] == "M1":
            preferred[letter] = markers_for(public, item)
        else:
            offered = m2_candidates(public, item, anchor, m2_method, sample_spacing_m)
            preferred[letter] = offered
            if sampled:
                nominations[letter] = {node: {**entry, "node_token": f"{letter}-{entry['node_token']}"}
                                       for node, entry in offered.items()}
    now, position, events, trace, road = Fraction(), anchor, [], [], 0
    last_site = "origin"

    def walk(choice, letter, node_token=None):
        nonlocal now, position, road
        cost, _, segment = choice
        assert segment.nodes[0] == position
        now += Fraction(cost, SPEED_MM_PER_S)
        road += cost
        position = segment.nodes[-1]
        trace.append({"order":letter, "event":"walk", "time_s":float(now), "distance_m":cost/1000,
                      "path_sha256":sha256(",".join(segment.nodes).encode()).hexdigest(),
                      "path_nodes":len(segment.nodes)})
        if node_token is not None:
            trace[-1]["node_token"] = node_token

    while tasks:
        seq = []
        destination = {}
        for letter, deadline in tasks.items():
            s = shortest(graph, position, preferred[letter])
            destination[letter] = s
            travel = s[0] if s else math_inf
            seq.append(((travel, deadline, letter) if priority == "near" else
                        (deadline, travel, letter), letter))
        _, letter = min(seq)
        deadline = tasks.pop(letter)
        before, distance0 = now, road
        starting_site = last_site
        searches, ended, candidate_bounds = 0, None, []
        if public["profile"] == "M1":
            choice = destination[letter]
            if choice is None:
                ended = "no_reachable_marked_entrance"
            else:
                estimate = now + Fraction(choice[0], SPEED_MM_PER_S) + HANDOFF_S
                if estimate > deadline:
                    ended = "timeout_no_feasible_handoff"
                else:
                    walk(choice, letter)
                    now += HANDOFF_S
                    ended = settle(letter, position, now, deadline)
        else:
            local = set(preferred[letter])
            choice = destination[letter]
            while choice is not None and searches < CAP:
                estimate = now + Fraction(choice[0], SPEED_MM_PER_S) + INSPECTION_S + HANDOFF_S
                if estimate > deadline:
                    ended = "timeout_no_feasible_probe"
                    reachable = [shortest(graph, position, (node,)) for node in local]
                    candidate_bounds = sorted((r[0],now + Fraction(r[0],SPEED_MM_PER_S)
                                               + INSPECTION_S + HANDOFF_S) for r in reachable if r)
                    assert candidate_bounds and candidate_bounds[0][1] == estimate
                    break
                node_token = nominations[letter][choice[2].nodes[-1]]["node_token"] if sampled else None
                walk(choice, letter, node_token)
                now += INSPECTION_S
                searches += 1
                local.remove(position)
                positive = inspect(letter, position)
                trace.append({"order":letter, "event":"probe", "time_s":float(now), "positive":positive})
                if node_token is not None:
                    trace[-1]["node_token"] = node_token
                if positive:
                    now += HANDOFF_S
                    ended = settle(letter, position, now, deadline)
                    break
                choice = shortest(graph, position, local)
            if ended is None:
                ended = "probe_cap_or_no_candidate"
        if ended in ("correct", "wrong"):
            last_site = f"order-{letter}-handoff-site"
            trace.append({"order":letter, "event":"handoff", "time_s":float(now), "outcome":ended})
        elif road > distance0 or searches:
            last_site = f"order-{letter}-last-probed-site"
        events.append({"order":letter, "deadline_s":deadline, "anonymous_start_site":starting_site,
                       "remaining_time_at_start_s":float(max(0,deadline-before)), "completion_or_decision_s":float(now),
                       "attempt_started_s":float(before), "path_m":(road-distance0)/1000, "probes":searches,
                       "outcome":ended,
                       "remaining_m2_candidates_at_rejection":[{"distance_m":m/1000,"earliest_finish_s":float(t)}
                                                                 for m,t in candidate_bounds], **({"earliest_finish_if_next_action_s":float(estimate)}
                                         if ended.startswith("timeout_no_feasible_") else {})})
    return {"profile":public["profile"], "scenario":scenario, "ordering":priority,
            "public_candidate_counts":{k:len(v) for k,v in preferred.items()},
            "outcomes":events, "trace":trace, "total_path_m":road/1000,
            **({"m2_method": m2_method, "sample_spacing_m": sample_spacing_m,
                "anonymous_candidate_trace": {k:list(v.values()) for k,v in nominations.items()}}
               if sampled else {})}


math_inf = float("inf")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", default="-")
    p.add_argument("--cleaned-input", action="store_true")
    p.add_argument("--bbox", nargs=4, type=float, required=True, metavar=("S","W","N","E"))
    p.add_argument("--public-building", nargs=2, type=int, required=True, metavar=("A","B"))
    p.add_argument("--eval-entrance", nargs=2, required=True, metavar=("A","B"))
    p.add_argument("--origin-node", required=True)
    p.add_argument("--simulated-handoff-markers", nargs=2, metavar=("A", "B"),
                   help="use explicit fictional M1 road handoff nodes for buildings A and B")
    p.add_argument('--instruction-i2', help='explicit Chinese text for the I2 fixture')
    p.add_argument('--instruction-i3', help='explicit Chinese text for the I3 fixture')
    p.add_argument('--m2-method', choices=('outline-proximity', 'perimeter-sampling'),
                   default='outline-proximity')
    p.add_argument('--sample-spacing-m', type=float,
                   help='positive spacing for perimeter-sampling (default: 2 m)')
    cmd = p.parse_args()
    if cmd.sample_spacing_m is not None and (
            cmd.m2_method != 'perimeter-sampling' or not math.isfinite(cmd.sample_spacing_m)
            or cmd.sample_spacing_m <= 0):
        p.error('--sample-spacing-m requires perimeter-sampling and a positive finite value')
    spacing_m = DEFAULT_SPACING_M if cmd.sample_spacing_m is None else cmd.sample_spacing_m
    instructions = {'I2': cmd.instruction_i2, 'I3': cmd.instruction_i3}
    try:
        parsed = {k: parsed_deadlines(ORDERS[k] if v is None else v, ('A','B'))
                  for k, v in instructions.items()}
    except ParseError as exc:
        p.error(str(exc))
    if len(set(cmd.public_building)) != 2 or len(set(cmd.eval_entrance)) != 2:
        p.error("the two fictitious orders need different buildings and evaluator entrances")
    if cmd.input == "-":
        raw = sys.stdin.buffer.read(MAX_BYTES + 1)
    else:
        with Path(cmd.input).open("rb") as f:
            raw = f.read(MAX_BYTES + 1)
    if not 0 < len(raw) <= MAX_BYTES:
        p.error("invalid input size")
    reference = raw if cmd.cleaned_input else sanitize(raw, cmd.public_building)
    view = load_bytes(reference, bounds(cmd.bbox))
    m1, m2 = view.observe("M1"), view.observe("M2")
    if {k:v for k,v in m1.items() if k not in ("profile","entrance_markers")} != {
        k:v for k,v in m2.items() if k != "profile"}:
        raise AssertionError("paired input roads/geometry differ")
    if not set(cmd.eval_entrance) <= set(m1["road_nodes"]):
        p.error("evaluator must use existing, independently verified public graph nodes")
    model = PrivateTruth(zip(("A","B"), cmd.eval_entrance))
    places = dict(zip(("A","B"),map(str,cmd.public_building)))
    if cmd.simulated_handoff_markers is not None:
        try:
            m1 = with_simulated_markers(m1, {building: (node,) for building, node in
                                             zip(places.values(), cmd.simulated_handoff_markers)},
                                        cmd.origin_node)
        except ValueError as exc:
            p.error(str(exc))
    routes = [replay_visible(public, places, cmd.origin_node, scenario, rule, model.inspect, model.settle,
                             instruction=instructions[scenario], m2_method=cmd.m2_method,
                             sample_spacing_m=spacing_m)
              for scenario in ORDERS for rule in ("near","deadline_then_near") for public in (m1,m2)]
    print(json.dumps({"source_sha256":sha256(raw).hexdigest(), "cleaned_sha256":sha256(reference).hexdigest(),
                      "parsed_deadlines_s":parsed, "shared_nodes":len(m1["road_nodes"]), "shared_edges":len(m1["road_segments"]),
                      "m1_exact_visible_search":{i:exact_m1_schedules(m1, places, cmd.origin_node, i,
                                                                                  instruction=instructions[i])
                                                 for i in ORDERS},
                      "runs":routes,
                      **({SIMULATED_MARKERS: True} if cmd.simulated_handoff_markers is not None else {})},ensure_ascii=True,sort_keys=True,indent=2))


if __name__ == "__main__":
    main()
