"""Compare A* and Dijkstra once on the same cleaned offline OSM road graph."""

import argparse
from hashlib import sha256
import heapq
import hmac
import json
import math
from pathlib import Path
import secrets
from time import perf_counter_ns

from dev_diagnostics.paired_public_map_replay import as_graph
from osm_window import load_file


def certify_candidate(adj, finish, candidate):
    """Return a nonzero, integer, consistent heuristic, or an explicit zero fallback."""
    if (candidate.keys() != adj.keys() or candidate[finish] != 0
            or any(type(v) is not int or v < 0 for v in candidate.values())
            or any(candidate[a] > w + candidate[b]
                   for a, edges in adj.items() for b, w in edges.items())):
        return dict.fromkeys(adj, 0), "zero_inconsistent_candidate"
    if not any(candidate.values()):
        return candidate, "zero_degenerate_projection"
    return candidate, "certified_scaled_local_projection"


def _projection_candidate(coords, adj, finish):
    lat0, lon0 = coords[finish]
    radius_mm_per_degree = math.pi / 180 * 6_371_008_800
    east_scale = radius_mm_per_degree * math.cos(math.radians(lat0))
    xy = {n: ((lon - lon0) * east_scale, (lat - lat0) * radius_mm_per_degree)
          for n, (lat, lon) in coords.items()}
    ratios = []
    for a, edges in adj.items():
        for b, weight in edges.items():
            distance = math.dist(xy[a], xy[b])
            if distance:
                ratios.append(weight / distance)
    scale = min(1.0, min(ratios, default=0.0)) * (1 - 1e-6)
    return {n: math.floor(scale * math.hypot(*p)) for n, p in xy.items()}


def _solve(adj, start, finish, h):
    frontier = [(h[start], 0, start)]
    best = {start: 0}
    previous = {}
    popped = 0
    while frontier:
        _, cost, node = heapq.heappop(frontier)
        if cost != best[node]:
            continue
        popped += 1
        if node == finish:
            path = [finish]
            while path[-1] != start:
                path.append(previous[path[-1]])
            return tuple(reversed(path)), cost, popped
        for neighbor, weight in adj[node].items():
            proposal = cost + weight
            if neighbor not in best or proposal < best[neighbor]:
                best[neighbor] = proposal
                previous[neighbor] = node
                heapq.heappush(frontier, (proposal + h[neighbor], proposal, neighbor))
    return None, None, popped


def compare(graph, start, finish):
    coords = graph["xy"]
    if start not in coords or finish not in coords:
        raise ValueError("route endpoint absent from cleaned graph")
    adj = {node: {} for node in coords}
    for a, b, w in graph["edges"]:
        if a not in adj or b not in adj or a == b or type(w) is not int or w <= 0:
            raise ValueError("road graph requires distinct nodes and positive integer mm weights")
        adj[a][b] = adj[b][a] = min(w, adj[a].get(b, w))
    # Build independent edge lookup from the same source weights, not from solver state.
    weight_check = {}
    for a, b, w in graph["edges"]:
        pair = frozenset((a, b))
        weight_check[pair] = min(w, weight_check.get(pair, w))
    key = secrets.token_bytes(32)
    candidate = _projection_candidate(coords, adj, finish)
    astar_h, status = certify_candidate(adj, finish, candidate)
    results = {}
    paths = {}
    for name, h in (("dijkstra", dict.fromkeys(adj, 0)), ("astar", astar_h)):
        t0 = perf_counter_ns()
        path, cost, popped = _solve(adj, start, finish, h)
        elapsed = perf_counter_ns() - t0
        if path is not None:
            check = sum(weight_check[frozenset((a, b))] for a, b in zip(path, path[1:]))
            if path[0] != start or path[-1] != finish or check != cost:
                raise RuntimeError("route failed independent edge-weight verification")
            digest = hmac.new(key, json.dumps(path).encode(), sha256).hexdigest()
        else:
            check, digest = None, None
        paths[name] = path
        results[name] = {
            "reachable": path is not None,
            "verified_path_cost_mm": check,
            "edge_count": None if path is None else len(path) - 1,
            "run_local_path_digest": digest,
            "valid_heap_pops": popped,
            "solve_elapsed_ns": elapsed,
        }
    dijkstra, astar = results["dijkstra"], results["astar"]
    if (dijkstra["reachable"] != astar["reachable"]
            or dijkstra["verified_path_cost_mm"] != astar["verified_path_cost_mm"]):
        raise RuntimeError("algorithms disagreed on reachability or optimal cost")
    return {
        "diagnostic": "offline_development_route_pair",
        "path_relation": ("unreachable" if not astar["reachable"] else
                          "same_path" if paths["astar"] == paths["dijkstra"] else
                          "different_equal_cost_paths"),
        "astar_heuristic": status,
        "astar_start_heuristic_mm": astar_h[start],
        "dijkstra": dijkstra,
        "astar": astar,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--bbox", nargs=4, type=float, required=True, metavar=("S", "W", "N", "E"))
    parser.add_argument("--origin-node", required=True)
    parser.add_argument("--target-node", required=True)
    args = parser.parse_args()
    try:
        cleaned = load_file(args.input, args.bbox).observe("M2")
        result = compare(as_graph(cleaned), args.origin_node, args.target_node)
    except (OSError, ValueError):
        # Diagnostics and invalid inputs must not reveal raw identifiers/coordinates.
        parser.error("invalid offline OSM input, bounds, road graph, or endpoint")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
