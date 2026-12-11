"""Fictional Overpass-format fixture; positions do not represent real OSM data."""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from osm_window import load_bytes, load_file


def nd(i, lat, lon, **tags):
    return dict(type="node", id=i, lat=lat, lon=lon, tags=tags)


def way(i, nodes, **tags):
    return dict(type="way", id=i, nodes=nodes, tags=tags)


BBOX = (-.006, -.006, .006, .006)
ELEMENTS = [
    nd(1,0,-.004), nd(2,0,-.001,entrance="yes"),
    nd(3,0,.004), nd(4,-.004,.002), nd(5,.004,.002),
    nd(6,.003,-.001,barrier="gate",access="private"),
    nd(7,.005,-.001), nd(8,0,.008), nd(9,.001,-.001),
    nd(10,.001,0,entrance="main",name="DO_NOT_EXPORT_NAME",**{"addr:street":"DO_NOT_EXPORT_ADDRESS"}),
    nd(11,.002,0), nd(12,.002,-.001), nd(13,.001,-.002), nd(14,.003,-.002),
    nd(15,.004,-.004), nd(16,.004,-.003),
    way(20,[1,2,3],highway="residential"),
    way(21,[4,5],highway="footway",bridge="yes",layer="1"),
    way(22,[2,6,7],highway="footway"),
    way(23,[3,8],highway="path"),
    way(24,[9,10,11,12,9],building="yes",contact="DO_NOT_EXPORT_PERSON"),
    way(25,[1,13,14],highway="service",access="private"),
    way(26,[7,14],highway="motorway"),
    way(27,[1,15,16],highway="service",access="private",foot="permissive"),
    way(28,[16,7],highway="path",**{"foot:conditional":"yes @ (Mo-Fr)"}),
    way(29,[9,10,11],building="residential"),
    way(30,[4,9999,3],highway="footway"),
    dict(type="relation", id=30, members=[], tags={"type":"multipolygon","building":"yes"}),
]


def raw(**overrides):
    body = {
        "version": .6, "generator": "synthetic fixture",
        "osm3s": {"timestamp_osm_base":"2026-01-01T00:00:00Z","copyright":"DO_NOT_EXPORT_OTHER"},
        "elements": ELEMENTS,
    }
    return json.dumps({**body, **overrides}).encode("utf-8")


def component(edges, start):
    reached = {start}
    while True:
        updated = reached | {b for a,b,_ in edges if a in reached} | {a for a,b,_ in edges if b in reached}
        if updated == reached:
            return reached
        reached = updated


class OsmWindowTests(unittest.TestCase):
    def test_provenance_exact_hash_version_and_offline_file(self):
        bytes0 = raw()
        want = hashlib.sha256(bytes0).hexdigest()
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "synthetic-overpass.json"
            p.write_bytes(bytes0)
            w = load_file(p, BBOX, expected_sha256=want)
        self.assertEqual((w.manifest["schema"], w.manifest["osm_api_version"],
                          w.manifest["source_sha256"], w.manifest["source_base_timestamp_utc"]),
                         ("osm-window/1","0.6",want,"2026-01-01T00:00:00Z"))
        self.assertNotEqual(load_bytes(bytes0+b" ", BBOX).manifest["source_sha256"], want)
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            load_bytes(bytes0+b" ", BBOX, expected_sha256=want)
        with self.assertRaisesRegex(ValueError, "version 0.6"):
            load_bytes(raw(version=.5), BBOX)
        self.assertIsNone(load_bytes(raw(osm3s={"timestamp_osm_base":"UNTRUSTED"}), BBOX)
                          .manifest["source_base_timestamp_utc"])

    def test_conservative_topology_and_access(self):
        result = load_bytes(raw(), BBOX)
        visible = result.observe("M1")
        segments = visible["road_segments"]
        self.assertEqual(component(segments,"1"), {"1","2","3","15","16"})
        self.assertEqual(component(segments,"4"), {"4","5"})
        # 4--5 geometrically crosses 2--3 but no OSM shared node means no link.
        self.assertEqual({tuple(edge[:2]) for edge in segments},
                         {("1","2"),("2","3"),("4","5"),("1","15"),("15","16")})
        self.assertTrue(all(edge[2] > 0 for edge in segments))
        self.assertEqual(set(visible["building_outlines"]), {"24"})
        self.assertEqual(result.manifest["omission_counts"]["unsupported_building_relations"], 1)
        self.assertEqual(result.manifest["omission_counts"]["omitted_outside_or_unresolved_segments"], 3)

    def test_observation_mask_does_not_leak_tags_or_hidden_marker_layer(self):
        result = load_bytes(raw(), BBOX)
        m1, m2 = result.observe("M1"), result.observe("M2")
        self.assertNotIn("entrance_markers", m2)
        self.assertNotIn("source_sha256", m2)
        self.assertEqual(m1["road_nodes"], m2["road_nodes"])
        self.assertIn("2",m2["road_nodes"])   # shared road node retained, not classified as entrance
        self.assertNotIn("10",m2["road_nodes"])
        self.assertEqual(m1["building_outlines"], m2["building_outlines"])
        self.assertEqual(m1["entrance_markers"], [
            {"node":"2","xy":[0.,-.001],"evidence":"map_marker_only"},
            {"node":"10","xy":[.001,0.],"evidence":"map_marker_only"},
        ])
        self.assertNotIn("DO_NOT_EXPORT",json.dumps([result.manifest,m1,m2]))
        m1["entrance_markers"].clear()
        self.assertEqual(len(result.observe("M1")["entrance_markers"]), 2)
        self.assertTrue(all("truth" not in key for key in result.observe("M1")))

    def test_refuses_partial_response_wide_bbox_and_duplicate_ids(self):
        with self.assertRaisesRegex(ValueError, "incomplete"):
            load_bytes(raw(remark="DO_NOT_EXPORT"), BBOX)
        with self.assertRaisesRegex(ValueError, "local"):
            load_bytes(raw(), (-1,-1,1,1))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            load_bytes(raw(elements=[*deepcopy(ELEMENTS), ELEMENTS[0]]), BBOX)


if __name__ == "__main__":
    unittest.main()
