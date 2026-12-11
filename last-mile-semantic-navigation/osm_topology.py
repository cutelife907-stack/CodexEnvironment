"""Anonymous topology diagnostic for offline OSM JSON or allowlisted API XML."""

import argparse
import heapq
import json
import math
from pathlib import Path
import xml.etree.ElementTree as ET

from osm_window import MAX_BYTES, load_bytes
from osm_xml_bridge import sanitize_map_xml


def _adjacency(nodes, edges):
    adj = {i: {} for i in nodes}
    for a,b,w in edges:
        adj[a][b] = adj[b][a] = min(w, adj[a].get(b, w))
    return adj


def _components(adj):
    result, left = [], set(adj)
    while left:
        reached = {min(left, key=int)}
        todo = list(reached)
        while todo:
            for dest in adj[todo.pop()]:
                if dest not in reached:
                    reached.add(dest)
                    todo.append(dest)
        left -= reached
        result.append(reached)
    return sorted(result, key=lambda c: (-len(c), min(map(int,c))))


def _shortest(adj, start):
    dist, todo = {start: 0.}, [(0.,start)]
    while todo:
        length, node = heapq.heappop(todo)
        if length != dist[node]:
            continue
        for target, cost in adj[node].items():
            length2 = length + cost
            if length2 < dist.get(target, math.inf):
                dist[target] = length2
                heapq.heappush(todo, (length2,target))
    return dist


def _segment_gap(origin, a, b):
    """Small-window planar estimate, not an available road or a connection."""
    meter = 6371008.8 * math.pi / 180
    east = math.cos(math.radians(origin[0]))
    ((x,y),(X,Y)) = [
        ((p[1]-origin[1])*meter*east, (p[0]-origin[0])*meter)
        for p in (a,b)
    ]
    dx, dy = X-x, Y-y
    square = dx*dx + dy*dy
    frac = max(0.,min(1.,-(x*dx+y*dy)/square)) if square else 0.
    return math.hypot(x+frac*dx, y+frac*dy)


def _gaps(marker_ids, markers, nodes, edges):
    if not edges:
        return []
    return sorted(round(min(_segment_gap(markers[i], nodes[a], nodes[b]) for a,b,_ in edges), 3)
                  for i in marker_ids)


def diagnose_json(raw, bbox):
    """Compare visible profiles; emit counts and distances, never IDs or coordinates."""
    window = load_bytes(raw,bbox)
    m1,m2 = window.observe("M1"),window.observe("M2")
    topology_same = all(m1[k] == m2[k] for k in ("road_nodes","road_segments","building_outlines"))
    nodes, edges = m1["road_nodes"], m1["road_segments"]
    adj = _adjacency(nodes, edges)
    comps = _components(adj)
    biggest = comps[0] if comps else set()
    main_edges = [row for row in edges if row[0] in biggest]
    markers = {x["node"]:x["xy"] for x in m1["entrance_markers"]}
    anchor = min(biggest - markers.keys(), key=int, default=None)
    routes = _shortest(adj, anchor) if anchor is not None else {}
    # Link a marker to a retained footprint only if the OSM way explicitly
    # referenced its node. Geometry alone cannot assign building membership.
    refs = {str(w["id"]):{str(i) for i in w["nodes"]}
            for w in json.loads(raw)["elements"]
            if w["type"] == "way" and str(w["id"]) in m1["building_outlines"]}
    unmatched = set(markers)
    building_stats = []
    for ordinal, way in enumerate(sorted(refs,key=int),1):
        owned = markers.keys() & refs[way]
        unmatched -= owned
        unlinked = owned - nodes.keys()
        building_stats.append({
            "ordinal":ordinal,
            "marker_count":len(owned),
            "shared_road_node_count":len(owned)-len(unlinked),
            "no_shared_road_node_count":len(unlinked),
            "main_component_count":len(owned & biggest),
            "graph_distances_from_main_anchor_m":sorted(round(routes[i],3) for i in owned & routes.keys()),
            "unlinked_geometric_gaps_to_any_segment_m":_gaps(unlinked,markers,nodes,edges),
            "unlinked_geometric_gaps_to_main_segment_m":_gaps(unlinked,markers,nodes,main_edges),
        })
    return {
        "road_node_count":len(nodes), "road_segment_count":len(edges),
        "components":[{"nodes":len(c),"edges":sum(len(adj[i]) for i in c)//2} for c in comps],
        "topology_same_m1_m2":topology_same,
        "m1_marker_count":len(markers), "m2_marker_layer_present":"entrance_markers" in m2,
        "markers_not_on_a_retained_footprint":len(unmatched),
        "main_non_marker_anchor_available":anchor is not None,
        "buildings":building_stats,
        "scope":"Mapped shared-node topology only. Geometric gaps are not edges. "
                "Foot-access tags do not establish robot access or legal-entrance truth.",
    }


def diagnose_xml(raw,bbox,allowlist,*,exclude_private=False):
    # Validate against the converter's size/root/entity checks before parsing
    # a second time. The sensitivity view excludes roads rather than adding links.
    allowlist = tuple(allowlist)
    clean,_ = sanitize_map_xml(raw,allowlist)
    if not exclude_private:
        return diagnose_json(clean,bbox)
    tree = ET.fromstring(raw)
    for way in tree.findall("way"):
        tags = {t.get("k"):t.get("v") for t in way.findall("tag")}
        if "highway" in tags and tags.get("access") == "private":
            tree.remove(way)
    strict,_ = sanitize_map_xml(ET.tostring(tree,encoding="utf-8"),allowlist)
    result = diagnose_json(strict,bbox)
    result["private_way_exclusion"] = True
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("file",type=Path)
    cli.add_argument("--bbox",nargs=4,type=float,required=True,metavar=("S","W","N","E"))
    cli.add_argument("--xml",action="store_true",help="input is API map XML instead of Overpass JSON")
    cli.add_argument("--allow-building",nargs="+",type=int,default=[])
    cli.add_argument("--exclude-private",action="store_true",help="drop access=private ways from XML")
    args = cli.parse_args()
    if not args.xml and (args.allow_building or args.exclude_private):
        cli.error("allow-building and exclude-private require raw API XML")
    try:
        with args.file.open("rb") as f:
            raw = f.read(MAX_BYTES+1)
        result = (diagnose_xml(raw,args.bbox,args.allow_building,exclude_private=args.exclude_private)
                  if args.xml else diagnose_json(raw,args.bbox))
    except OSError:
        cli.error("unable to read local input")
    except ValueError as exc:
        cli.error(str(exc))
    print(json.dumps(result,sort_keys=True,ensure_ascii=False,indent=2))


if __name__ == "__main__":
    main()
