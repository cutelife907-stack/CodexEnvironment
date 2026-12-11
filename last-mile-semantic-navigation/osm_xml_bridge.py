"""Strip OSM map XML into the importer's narrow offline JSON schema."""

import hashlib
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

from osm_window import MAX_BYTES, ROAD, _walk_allowed


ROAD_INPUT = frozenset((
    "access", "access:conditional", "foot", "foot:conditional", "foot:forward",
    "foot:backward", "oneway:foot", "highway", "barrier",
))
ALLOWED_ENTRANCE = ("yes", "main", "secondary")
# Only normalized values needed to express the gate. Unknown tag values are
# encoded as a fixed non-public token rather than carrying arbitrary text.
PUBLIC_ACCESS = frozenset(("yes", "designated", "permissive", "official"))


def _tags(element):
    return {t.get("k"): t.get("v", "") for t in element.findall("tag") if t.get("k") is not None}


def _positive_id(text):
    if not text or not text.isascii() or not text.isdecimal() or int(text) <= 0:
        raise ValueError("invalid OSM element identifier")
    return int(text)


def _normalize_walk(raw):
    clean = {}
    for tag in ROAD_INPUT:
        if tag not in raw:
            continue
        value = raw[tag]
        if tag in ("access", "foot"):
            clean[tag] = value if value in PUBLIC_ACCESS else "no"
        elif tag == "highway":
            if value in ROAD:
                clean[tag] = value
        elif tag == "barrier":
            if value:
                clean[tag] = "barrier_present"
        else:
            clean[tag] = "unverified"  # presence alone already excludes the way
    return clean


def sanitize_map_xml(raw: bytes, allowed_building_ways) -> tuple[bytes, dict]:
    """Return sanitized, deterministic JSON bytes and their provenance hashes."""
    allowed = frozenset(allowed_building_ways)
    if not allowed or any(type(i) is not int or i <= 0 for i in allowed):
        raise ValueError("explicit positive-ID building allowlist required")
    if (not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_BYTES
            or b"\x00" in raw or re.search(rb"<!\s*(?:DOCTYPE|ENTITY)", raw, flags=re.I)):
        raise ValueError("invalid or unsafe OSM XML")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        raise ValueError("malformed OSM XML") from None
    if root.tag != "osm" or root.get("version") != "0.6":
        raise ValueError("expected OSM API XML 0.6")
    ways, retained_refs, entrance_sites = [], set(), set()
    found = set()
    for item in root.findall("way"):
        identifier = _positive_id(item.get("id"))
        tags = _tags(item)
        is_building = identifier in allowed and tags.get("building") not in (None,"","no")
        is_road = tags.get("highway") in ROAD and _walk_allowed(tags)
        if not is_road and not is_building:
            continue
        refs = [_positive_id(t.get("ref")) for t in item.findall("nd")]
        retained_refs.update(refs)
        clean = {}
        if is_road:
            clean["highway"] = tags["highway"]
        if is_building:
            clean["building"] = "yes"
            entrance_sites.update(refs)
            found.add(identifier)
        ways.append({"type":"way","id":identifier,"nodes":refs,"tags":clean})

    nodes = []
    for item in root.findall("node"):
        identifier = _positive_id(item.get("id"))
        if identifier not in retained_refs:
            continue
        try:
            lat, lon = float(item.get("lat")), float(item.get("lon"))
        except (ValueError, TypeError):
            raise ValueError("invalid OSM node coordinates") from None
        tags, clean = _tags(item), {}
        raw_walk = _normalize_walk(tags)
        clean.update((k,v) for k,v in raw_walk.items() if k != "highway")
        # Only generic marks on whitelisted footprints. A restriction does not
        # become a walk-in entrance merely because it is named "main".
        if (identifier in entrance_sites and tags.get("entrance") in ALLOWED_ENTRANCE
                and _walk_allowed(tags)
                and tags.get("emergency") not in ("yes","designated")
                and (not tags.get("barrier") or tags.get("foot") in PUBLIC_ACCESS)):
            clean["entrance"] = tags["entrance"]
        nodes.append({"type":"node","id":identifier,"lat":lat,"lon":lon,"tags":clean})
    converted = json.dumps(
        {"version": .6, "elements": [*sorted(nodes,key=lambda x:x["id"]),
                                     *sorted(ways,key=lambda x:x["id"])]},
        sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(",",":"),
    ).encode("ascii")
    return converted, {
        "source_osm_xml_version":"0.6",
        "xml_sha256":hashlib.sha256(raw).hexdigest(),
        "sanitized_json_sha256":hashlib.sha256(converted).hexdigest(),
        "allowed_building_way_ids":sorted(allowed),
        "allowlisted_building_ways_in_xml":sorted(found),
    }


def load_map_xml(path: Path, allowed_building_ways):
    with Path(path).open("rb") as f:
        return sanitize_map_xml(f.read(MAX_BYTES+1), allowed_building_ways)
