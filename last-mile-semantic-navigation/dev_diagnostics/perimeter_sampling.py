"""Discrete outline sampling and snapping to existing, reachable road nodes."""

from collections import defaultdict
import math

DEFAULT_SPACING_M = 2.0
_METERS_PER_DEG = math.pi / 180 * 6371008.8
_MAX_SAMPLES = 100_000


def _reachable(graph, origin):
    adjacent = {node: [] for node in graph["xy"]}
    for a, b, _ in graph["edges"]:
        adjacent[a].append(b)
        adjacent[b].append(a)
    seen = {origin} if origin in adjacent else set()
    pending = list(seen)
    while pending:
        for other in adjacent[pending.pop()]:
            if other not in seen:
                seen.add(other)
                pending.append(other)
    return seen


def sampled_candidates(graph, ring, origin, *, spacing_m, max_gap_m):
    """Return {node: anonymous sample provenance} in first-snapping order."""
    if not math.isfinite(spacing_m) or spacing_m <= 0:
        raise ValueError("sample spacing must be positive and finite")
    if not math.isfinite(max_gap_m) or max_gap_m <= 0:
        raise ValueError("maximum snap gap must be positive and finite")
    if not ring:
        return {}
    if len(ring) < 4 or tuple(ring[0]) != tuple(ring[-1]):
        raise ValueError("expected a closed building outline")

    # Canonical start and orientation make equivalent ring rotations/reversals
    # independent of OSM's representation; no vertices are added to the graph.
    vertices = [tuple(p) for p in ring[:-1]]
    start = min(range(len(vertices)), key=vertices.__getitem__)
    at_start = vertices[start:] + vertices[:start]
    ordered = min(at_start, at_start[:1] + at_start[:0:-1])
    lat0, lon0 = ordered[0]
    east_scale = _METERS_PER_DEG * math.cos(math.radians(lat0))

    def metric(latlon):
        lat, lon = latlon
        return ((lon - lon0) * east_scale, (lat - lat0) * _METERS_PER_DEG)

    projected = [metric(p) for p in ordered + ordered[:1]]
    segments = []
    total = 0.0
    for (x, y), (u, v) in zip(projected, projected[1:]):
        length = math.hypot(u - x, v - y)
        if length:
            segments.append((total, x, y, u - x, v - y, length))
            total += length
    if total / spacing_m > _MAX_SAMPLES:
        raise ValueError("outline exceeds the per-ring sample cap; increase spacing")
    buckets = defaultdict(list)

    def cell(x, y):
        return math.floor(x / max_gap_m), math.floor(y / max_gap_m)

    for node in _reachable(graph, origin):
        x, y = metric(graph["xy"][node])
        buckets[cell(x, y)].append((node, x, y))
    if not segments or not buckets:
        return {}

    result = {}
    segment = 0
    for index in range(math.ceil(total / spacing_m)):
        arc = index * spacing_m
        if arc >= total:  # do not resample the closed-ring start
            break
        while (segment + 1 < len(segments)
               and arc >= segments[segment + 1][0]):
            segment += 1
        offset, x, y, dx, dy, length = segments[segment]
        t = (arc - offset) / length
        sx, sy = x + t * dx, y + t * dy
        # Only consider the origin's graph component. Nearest by unrounded
        # Euclidean distance; exact distance ties go to the lower numeric ID.
        ix, iy = cell(sx, sy)
        nearby = (item for j in range(ix - 1, ix + 2)
                  for k in range(iy - 1, iy + 2) for item in buckets.get((j, k), ()))
        ranked = ((math.hypot(nx - sx, ny - sy), int(node), node)
                  for node, nx, ny in nearby)
        winner = min(ranked, default=None)
        if winner is None:
            continue
        gap, _, node = winner
        if gap <= max_gap_m and node not in result:
            result[node] = {"sample_index": index, "arc_m": round(arc, 6),
                            "node_token": f"candidate-{len(result) + 1}",
                            "snap_offset_m": round(gap, 6)}
    return result
