"""Paired offline public-map replay. No networking, orders, or access grants."""

import argparse
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import sys

from osm_window import MAX_BYTES, ROAD, bounds, load_bytes
from route_replay import route
from dev_diagnostics.parsed_public_orders import single_deadlines
from dev_diagnostics.perimeter_sampling import DEFAULT_SPACING_M, sampled_candidates
from semantic_stages import ParseError

SPEED_MM_PER_S = 1200
HANDOFF_S = 5
INSPECTION_S = 4
CAP = 4
MAX_GAP_M = 2
BLOCK = frozenset(("private", "no", "permit", "customers", "restricted", "delivery"))
WALK_KEYS = frozenset(("access", "access:conditional", "foot", "foot:conditional",
                      "foot:forward", "foot:backward", "oneway:foot", "barrier"))


def clean_input(raw, building):
    """Accept official API/Overpass JSON, keep solely a narrow visible schema."""
    original = json.loads(raw)
    if original.get("version") not in (.6, "0.6") or not isinstance(original.get("elements"), list):
        raise ValueError("not an OSM 0.6 map JSON response")
    if original.get("remark"):
        raise ValueError("incomplete upstream response")
    entries = original["elements"]
    keep_ways = []
    refs, doors = set(), set()
    for el in entries:
        if el.get("type") != "way":
            continue
        t = el.get("tags", {})
        if el["id"] == building and t.get("building") not in (None, "", "no"):
            doors.update(el["nodes"])
            refs.update(el["nodes"])
            keep_ways.append({"type": "way", "id": el["id"], "nodes": el["nodes"],
                              "tags": {"building": "yes"}})
        elif (t.get("highway") in ROAD and t.get("area") != "yes"
                and t.get("indoor") not in ("yes", "room", "corridor")
                and t.get("access") not in BLOCK and t.get("foot") not in BLOCK):
            refs.update(el["nodes"])
            tags = {k: t[k] for k in WALK_KEYS if k in t}
            tags["highway"] = t["highway"]
            keep_ways.append({"type": "way", "id": el["id"], "nodes": el["nodes"], "tags": tags})
    if not doors:
        raise ValueError("allowlisted public building absent")
    keep_nodes = []
    for el in entries:
        if el.get("type") != "node" or el.get("id") not in refs:
            continue
        t = el.get("tags", {})
        tags = {k: t[k] for k in WALK_KEYS if k in t}
        if (el["id"] in doors and t.get("entrance") in ("main", "secondary", "yes")
                and t.get("access") not in BLOCK and t.get("foot") not in BLOCK
                and t.get("emergency") not in ("yes", "designated")):
            tags["entrance"] = t["entrance"]
        keep_nodes.append({"type": "node", "id": el["id"], "lat": el["lat"],
                           "lon": el["lon"], "tags": tags})
    return json.dumps({"version": .6, "elements": [*keep_nodes, *keep_ways]},
                      sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def as_graph(public):
    return {"xy": public["road_nodes"],
            "edges": [(a, b, round(m * 1000)) for a, b, m in public["road_segments"]]}


def outline_gap_m(point, outline):
    # Local projection is used only to nominate nodes, never to create edges.
    r = math.pi / 180 * 6371008.8
    coslat = math.cos(math.radians(point[0]))
    pts = [((lon-point[1])*r*coslat, (lat-point[0])*r) for lat, lon in outline]
    distances = []
    for (x, y), (u, v) in zip(pts, pts[1:]):
        dx, dy = u-x, v-y
        den = dx*dx+dy*dy
        t = max(0, min(1, -(x*dx+y*dy)/den)) if den else 0
        distances.append(math.hypot(x+t*dx, y+t*dy))
    return min(distances)


def outline_candidates(public, building):
    ring = public["building_outlines"][building]
    return {n for n, xy in public["road_nodes"].items() if outline_gap_m(xy, ring) <= MAX_GAP_M}


def m2_candidates(public, building, origin, method, spacing_m):
    if method == "outline-proximity":
        return dict.fromkeys(outline_candidates(public, building))
    if method == "perimeter-sampling":
        return sampled_candidates(as_graph(public), public["building_outlines"].get(building),
                                  origin, spacing_m=spacing_m, max_gap_m=MAX_GAP_M)
    raise ValueError("unknown M2 candidate method")


def shortest(graph, origin, candidates):
    good = []
    for node in candidates:
        if node not in graph["xy"]:
            continue
        answer = route(graph, origin, node, "dijkstra")
        if answer is not None:
            good.append((answer.cost, int(node), answer))
    return min(good, default=None)


SIMULATED_MARKERS = "simulated_handoff_markers"


def with_simulated_markers(public, building_nodes, origin):
    """Copy the M1 view with explicit fixture nominations, never search for a node."""
    if public["profile"] != "M1" or SIMULATED_MARKERS in public or not building_nodes:
        raise ValueError("simulated handoff overlay requires an unmodified M1 view")
    graph = as_graph(public)
    if origin not in graph["xy"]:
        raise ValueError("anchor is not in verified graph")
    validated = {}
    for building, nodes in building_nodes.items():
        ring = public["building_outlines"].get(building)
        if not ring:
            raise ValueError("simulated handoff building has no verified outline")
        if not nodes or len(set(nodes)) != len(nodes):
            raise ValueError("simulated handoff nodes must be nonempty and distinct per building")
        for node in nodes:
            if node not in graph["xy"]:
                raise ValueError("simulated handoff node is absent from the verified road graph")
            if outline_gap_m(graph["xy"][node], ring) > MAX_GAP_M:
                raise ValueError("simulated handoff node is outside the building proximity limit")
            if shortest(graph, origin, (node,)) is None:
                raise ValueError("simulated handoff node is unreachable from the anchor")
        validated[building] = tuple(nodes)
    return {**public, SIMULATED_MARKERS: validated}


class Evaluator:
    """Synthetic truth supplied out-of-band; only return an observation at a node."""

    def __init__(self, ids):
        self.__legal = frozenset(ids)

    def inspect(self, reached_node):
        return reached_node in self.__legal

    def settle(self, reached_node, finish, deadline):
        if finish > deadline:
            return "timeout"
        return "correct" if reached_node in self.__legal else "wrong"


def public_replay(public, building, origin, deadline, inspect, settle, *,
                  m2_method="outline-proximity", sample_spacing_m=DEFAULT_SPACING_M):
    graph = as_graph(public)
    events = []
    cost_total = 0
    now = Fraction()
    here = origin
    candidate_trace = None

    def walk(choice, node_token=None):
        nonlocal here, now, cost_total
        cost, _, detail = choice
        now += Fraction(cost, SPEED_MM_PER_S)
        cost_total += cost
        here = detail.nodes[-1]
        events.append({"kind": "walk", "m": cost / 1000, "time_s": round(float(now), 6),
                       "path_nodes": len(detail.nodes),
                       "path_sha256": hashlib.sha256(",".join(detail.nodes).encode()).hexdigest()})
        if node_token is not None:
            events[-1]["node_token"] = node_token

    def finish():
        nonlocal now
        now += HANDOFF_S
        outcome = settle(here, now, deadline)
        events.append({"kind": "handoff", "time_s": round(float(now), 6), "outcome": outcome})
        return outcome

    if public["profile"] == "M1":
        markers = (public[SIMULATED_MARKERS][building] if SIMULATED_MARKERS in public
                   else [x["node"] for x in public["entrance_markers"]])
        choice = shortest(graph, here, markers)
        candidate_count = len(markers)
        if choice is None:
            outcome = "no_reachable_marked_entrance"
        elif now + Fraction(choice[0], SPEED_MM_PER_S) + HANDOFF_S > deadline:
            now, outcome = Fraction(deadline), "timeout_no_feasible_handoff"
        else:
            walk(choice)
            outcome = finish()
    else:
        if "entrance_markers" in public or SIMULATED_MARKERS in public:
            raise AssertionError("hidden-entrance profile leaked door labels")
        nominations = m2_candidates(public, building, origin, m2_method, sample_spacing_m)
        candidates = set(nominations)
        if m2_method == "perimeter-sampling":
            candidate_trace = list(nominations.values())
        candidate_count = len(candidates)
        outcome = "probe_cap_or_no_candidate"
        for _ in range(CAP):
            choice = shortest(graph, here, candidates)
            if choice is None:
                break
            if now + Fraction(choice[0], SPEED_MM_PER_S) + INSPECTION_S + HANDOFF_S > deadline:
                now, outcome = Fraction(deadline), "timeout_no_feasible_probe"
                break
            nomination = nominations[choice[2].nodes[-1]]
            walk(choice, nomination["node_token"] if nomination is not None else None)
            candidates.remove(here)
            now += INSPECTION_S
            yes = inspect(here)
            events.append({"kind": "probe", "time_s": round(float(now), 6), "positive": yes})
            if nomination is not None:
                events[-1]["node_token"] = nomination["node_token"]
            if yes:
                outcome = finish()
                break

    return here if outcome in ("correct", "wrong") else None, {
            "profile": public["profile"], "deadline_s": deadline,
            "finish_or_end_s": round(float(now), 6), "road_m": cost_total/1000,
            "public_candidate_count": candidate_count, "outcome": outcome, "events": events,
            **({"anonymous_candidate_trace": candidate_trace} if candidate_trace is not None else {})}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", default="-", help="local OSM 0.6 JSON file, or - for stdin")
    ap.add_argument("--bbox", nargs=4, type=float, required=True, metavar=("S", "W", "N", "E"))
    ap.add_argument("--public-building-way", type=int, required=True)
    ap.add_argument("--origin-node", required=True)
    ap.add_argument("--eval-entrance", nargs="+", required=True,
                    help="offline evaluator-only independently verified public entrances")
    ap.add_argument("--simulated-handoff-markers", nargs="+", metavar="NODE",
                    help="use explicit fictional M1 road handoff nodes for the selected building")
    ap.add_argument('--instruction', help='explicit Chinese fixture address and deadline; default runs the two I1 texts')
    ap.add_argument("--m2-method", choices=("outline-proximity", "perimeter-sampling"),
                    default="outline-proximity")
    ap.add_argument("--sample-spacing-m", type=float,
                    help="positive spacing for perimeter-sampling (default: 2 m)")
    args = ap.parse_args()
    if args.sample_spacing_m is not None and (
            args.m2_method != "perimeter-sampling" or not math.isfinite(args.sample_spacing_m)
            or args.sample_spacing_m <= 0):
        ap.error("--sample-spacing-m requires perimeter-sampling and a positive finite value")
    spacing_m = DEFAULT_SPACING_M if args.sample_spacing_m is None else args.sample_spacing_m
    try:
        deadlines = single_deadlines(args.instruction)
    except ParseError as exc:
        ap.error(str(exc))
    if args.input == "-":
        raw = sys.stdin.buffer.read(MAX_BYTES + 1)
    else:
        with Path(args.input).open("rb") as f:
            raw = f.read(MAX_BYTES + 1)
    if not 0 < len(raw) <= MAX_BYTES:
        ap.error("input is empty/too large")
    box = bounds(args.bbox)
    sanitized = clean_input(raw, args.public_building_way)
    data = load_bytes(sanitized, box)
    full, hidden = data.observe("M1"), data.observe("M2")
    assert {k: v for k, v in full.items() if k not in ("profile", "entrance_markers")} == {
        k: v for k, v in hidden.items() if k != "profile"}
    if args.origin_node not in hidden["road_nodes"]:
        ap.error("anchor is not in verified graph")
    if not set(args.eval_entrance) <= set(full["road_nodes"]):
        ap.error("a verified evaluator entrance is absent from the road graph")
    if args.simulated_handoff_markers is not None:
        try:
            full = with_simulated_markers(
                full, {str(args.public_building_way): args.simulated_handoff_markers}, args.origin_node)
        except ValueError as exc:
            ap.error(str(exc))
    eval_only = Evaluator(args.eval_entrance)
    door_label = {node: f"door-{i+1}" for i, node in enumerate(sorted(set(args.eval_entrance), key=int))}
    try:
        nominations = m2_candidates(hidden, str(args.public_building_way), args.origin_node,
                                    args.m2_method, spacing_m)
    except ValueError as exc:
        ap.error(str(exc))
    evaluated = []
    same = {}
    for deadline in deadlines:
        pair = []
        for v in (full, hidden):
            endpoint, summary = public_replay(v, str(args.public_building_way), args.origin_node, deadline,
                                              eval_only.inspect, eval_only.settle,
                                              m2_method=args.m2_method, sample_spacing_m=spacing_m)
            summary["anonymous_handoff_target"] = door_label.get(endpoint)
            pair.append(endpoint)
            evaluated.append(summary)
        same[str(deadline)] = pair[0] == pair[1] if all(x is not None for x in pair) else None
    distances = {}
    for node, label in door_label.items():
        p = shortest(as_graph(hidden), args.origin_node, [node])
        distances[label] = p[0]/1000 if p else None
    audit_graph = as_graph(hidden)
    reachable_candidate_routes = [shortest(audit_graph, args.origin_node, [node])
                                  for node in nominations]
    candidate_m = sorted(p[0]/1000 for p in reachable_candidate_routes if p is not None)
    result = {"raw_sha256": hashlib.sha256(raw).hexdigest(),
              "sanitized_sha256": hashlib.sha256(sanitized).hexdigest(),
              "graph_nodes": len(full["road_nodes"]), "graph_segments": len(full["road_segments"]),
              "building_count": len(full["building_outlines"]),
              "parsed_deadlines_s": list(deadlines), "paired_same_public_roads": True, "speed_m_s": SPEED_MM_PER_S/1000,
              "handoff_s": HANDOFF_S, "inspection_s": INSPECTION_S, "probe_cap": CAP,
              "outline_proximity_m": MAX_GAP_M, "synthetic_perfect_probe": True,
              "m2_candidate_method": args.m2_method,
              "sample_spacing_m": spacing_m if args.m2_method == "perimeter-sampling" else None,
              "evaluator_only_shortest_m": distances, "anonymous_reachable_m2_candidate_distances_m": candidate_m, "same_handoff_target_by_deadline": same,
              "runs": evaluated}
    if args.simulated_handoff_markers is not None:
        result[SIMULATED_MARKERS] = True
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
