"""Offline, conservative small-window OSM import; not a pedestrian-access oracle."""

import argparse
from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path

SCHEMA = "osm-window/1"
MAX_BYTES = 10_000_000
ROAD = frozenset(("footway", "pedestrian", "residential", "living_street", "service",
                  "unclassified", "tertiary", "tertiary_link", "path", "track", "steps"))
DISALLOWED = frozenset(("no", "private", "restricted", "permit", "customers", "delivery",
                        "agricultural", "forestry", "use_sidepath"))
WALK_OVERRIDE = frozenset(("yes", "designated", "permissive", "official"))


def bounds(value):
    if len(value) != 4 or any(type(v) not in (int, float) or not math.isfinite(v) for v in value):
        raise ValueError("bbox requires four finite numeric coordinates")
    s, w, n, e = value
    if not (-90 <= s < n <= 90 and -180 <= w < e <= 180 and n-s <= .050001 and e-w <= .050001):
        raise ValueError("bbox must be a local non-antimeridian window (up to 0.05 degrees per axis)")
    return s, w, n, e


def _tags(element):
    raw = element.get("tags", {})
    return raw if isinstance(raw, dict) else {}


def _walk_allowed(tags):
    if any(k in tags for k in ("access:conditional", "foot:conditional", "oneway:foot")):
        return False
    if any(k in tags for k in ("foot:forward", "foot:backward")):
        return False
    foot, access = tags.get("foot"), tags.get("access")
    if foot is not None:
        return isinstance(foot, str) and foot in WALK_OVERRIDE
    return access is None or (isinstance(access, str) and access in WALK_OVERRIDE)


def _blocked_node(tags):
    if not _walk_allowed(tags):
        return True
    return bool(tags.get("barrier")) and tags.get("foot") not in tuple(WALK_OVERRIDE)


def _meters(a, b):
    a1, b1, a2, b2 = map(math.radians, (*a, *b))
    value = math.sin((a1-a2)/2)**2 + math.cos(a1)*math.cos(a2)*math.sin((b1-b2)/2)**2
    return round(2*6371008.8*math.asin(math.sqrt(min(1., value))), 3)


def _node_point(element):
    lat, lon = element.get("lat"), element.get("lon")
    if not (type(lat) in (int, float) and type(lon) in (int, float)
            and -90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("invalid node coordinate")
    return float(lat), float(lon)


def _marker(tags):
    raw = tags.get("entrance")
    return (isinstance(raw, str) and raw in (
        "yes", "main", "secondary", "staircase", "service", "emergency",
        "exit", "entrance", "home", "garage", "shop", "exit_only"
    ))


@dataclass(frozen=True)
class Window:
    manifest: dict
    _layers: dict

    def observe(self, profile):
        """Return a detached visible map; no evaluator-truth field exists."""
        if profile not in ("M1", "M2"):
            raise ValueError("unknown observation profile")
        data = deepcopy(self._layers)
        if profile == "M2":
            data.pop("entrance_markers")
        return {"schema": SCHEMA, "profile": profile, **data}


def load_bytes(raw, bbox, *, expected_sha256=None):
    """Import raw Overpass JSON; verified hash is for exact supplied bytes."""
    if not isinstance(raw, bytes) or not (0 < len(raw) <= MAX_BYTES):
        raise ValueError("input must be nonempty bytes within the offline size cap")
    s, w, n, e = bounds(bbox)
    sha256 = hashlib.sha256(raw).hexdigest()
    if expected_sha256 is not None and expected_sha256 != sha256:
        raise ValueError("source SHA-256 mismatch")
    try:
        body = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("invalid Overpass JSON encoding or syntax") from None
    if not isinstance(body, dict) or type(body.get("version")) not in (int, float) or body["version"] != .6:
        raise ValueError("expected Overpass JSON API version 0.6")
    if body.get("remark"):
        raise ValueError("Overpass reported an incomplete/error result")
    if not isinstance(body.get("elements"), list):
        raise ValueError("Overpass result requires an elements array")
    counts = Counter()
    points, node_flags, marker_nodes, ways = {}, {}, {}, []
    identifiers = set()
    for el in body["elements"]:
        if not isinstance(el, dict):
            raise ValueError("invalid Overpass element")
        kind, i = el.get("type"), el.get("id")
        if type(i) is not int or i <= 0 or not isinstance(kind, str) or kind not in ("node","way","relation"):
            raise ValueError("invalid Overpass element type or ID")
        if (kind, i) in identifiers:
            raise ValueError("duplicate Overpass element")
        identifiers.add((kind, i))
        tags = _tags(el)
        if kind == "node":
            p = _node_point(el)
            if s <= p[0] <= n and w <= p[1] <= e:
                points[i] = p
                node_flags[i] = _blocked_node(tags)
                if _marker(tags):
                    marker_nodes[i] = p
        elif kind == "way":
            ways.append(el)
        else:
            if tags.get("type") == "multipolygon" and tags.get("building") not in (None, "", "no"):
                counts["unsupported_building_relations"] += 1
    edges, rings = {}, {}
    for el in ways:
        i, tags, refs = el["id"], _tags(el), el.get("nodes")
        if not isinstance(refs, list) or len(refs) < 2 or any(type(j) is not int or j <= 0 for j in refs):
            counts["omitted_incomplete_ways"] += 1
            continue
        highway = tags.get("highway")
        if isinstance(highway, str) and highway in ROAD and _walk_allowed(tags):
            for a, b in zip(refs, refs[1:]):
                if a not in points or b not in points:
                    counts["omitted_outside_or_unresolved_segments"] += 1
                    continue
                if node_flags[a] or node_flags[b]:
                    counts["omitted_restricted_node_segments"] += 1
                    continue
                if a != b:
                    weight = _meters(points[a], points[b])
                    if weight > 0:
                        edges[tuple(sorted((a, b)))] = weight
                    else:
                        counts["omitted_zero_length_segments"] += 1
        elif highway is not None:
            counts["omitted_road_ways"] += 1
        building = tags.get("building")
        if isinstance(building, str) and building not in ("", "no"):
            if (len(refs) < 4 or refs[-1] != refs[0] or len(set(refs[:-1])) != len(refs)-1
                    or not all(j in points for j in refs)):
                counts["omitted_open_or_unresolved_buildings"] += 1
            else:
                ring = [points[j] for j in refs]
                x0, y0 = ring[0]
                # Reject collinear or canceling rings; simple polygon is not warranted
                # by a closed nonzero area alone, so validity remains unverified.
                area2 = sum((x-x0)*(Y-y0)-(X-x0)*(y-y0)
                            for (x,y),(X,Y) in zip(ring, ring[1:]))
                if not area2:
                    counts["omitted_zero_area_buildings"] += 1
                else:
                    rings[i] = ring
    graph_nodes = {i for edge in edges for i in edge}
    layers = {
        "coordinate_order": "lat,lon",
        "road_nodes": {str(i): list(points[i]) for i in sorted(graph_nodes)},
        "road_segments": [[str(a),str(b),v] for (a,b),v in sorted(edges.items())],
        "edge_units": "meters",
        "building_outlines": {str(i): [list(p) for p in ring] for i,ring in sorted(rings.items())},
        "entrance_markers": [
            {"node": str(i), "xy": list(p), "evidence": "map_marker_only"}
            for i,p in sorted(marker_nodes.items())
        ],
    }
    stamp = None
    osm3s = body.get("osm3s")
    provided_stamp = osm3s.get("timestamp_osm_base") if isinstance(osm3s, dict) else None
    if isinstance(provided_stamp, str) and len(provided_stamp) == 20:
        try:
            stamp = datetime.strptime(provided_stamp, "%Y-%m-%dT%H:%M:%SZ").strftime("%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            pass
    manifest = {
        "schema": SCHEMA, "osm_api_version": "0.6", "source_sha256": sha256,
        "source_base_timestamp_utc": stamp, "bbox_swne": [s,w,n,e],
        "omission_counts": dict(sorted(counts.items())),
        "limits": [
            "Only consecutive shared OSM node IDs form connectivity; crossings/grade separation are not inferred.",
            "No automatic endpoint legality, entrance walk access, opening hours, or address verification.",
            "No partial polygon clipping, building multipolygon assembly, or relation restriction evaluation.",
            "Access filters are conservative candidate-road filters, not legal or field verification.",
        ],
    }
    return Window(manifest, layers)


def load_file(path, bbox, *, expected_sha256=None):
    with Path(path).open("rb") as f:
        return load_bytes(f.read(MAX_BYTES+1), bbox, expected_sha256=expected_sha256)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("file", type=Path)
    p.add_argument("--bbox", nargs=4, type=float, required=True, metavar=("S","W","N","E"))
    p.add_argument("--sha256")
    p.add_argument("--profile", choices=("M1","M2"), default="M1")
    p.add_argument("--manifest", action="store_true", help="show provenance instead of policy view")
    args = p.parse_args()
    result = load_file(args.file, args.bbox, expected_sha256=args.sha256)
    print(json.dumps(result.manifest if args.manifest else result.observe(args.profile),
                     ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
