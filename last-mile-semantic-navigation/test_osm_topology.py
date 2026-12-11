"""Regression using fictional source records only."""

import json
import unittest

from osm_topology import diagnose_json, diagnose_xml
from test_osm_window import BBOX, raw
from test_osm_xml_bridge import XML


class OsmTopologyTests(unittest.TestCase):
    def test_only_explicit_shared_nodes_count_as_connected(self):
        r = diagnose_json(raw(),BBOX)
        self.assertEqual(r["components"],[{"nodes":5,"edges":4},{"nodes":2,"edges":1}])
        self.assertTrue(r["topology_same_m1_m2"])
        self.assertEqual(r["m1_marker_count"],2)
        self.assertFalse(r["m2_marker_layer_present"])
        b = r["buildings"][0]
        self.assertEqual((b["marker_count"],b["shared_road_node_count"],b["main_component_count"]),
                         (1,0,0))
        self.assertEqual(r["markers_not_on_a_retained_footprint"],1)
        self.assertGreater(b["unlinked_geometric_gaps_to_any_segment_m"][0],0)
        self.assertEqual(b["graph_distances_from_main_anchor_m"],[])
        self.assertNotIn("DO_NOT_EXPORT",json.dumps(r))

    def test_xml_private_sensitivity_is_explicit(self):
        src = XML.replace(b'<tag k="highway" v="footway"/>\n  <tag k="name"',
                          b'<tag k="highway" v="footway"/><tag k="access" v="private"/>'
                          b'<tag k="foot" v="yes"/>\n  <tag k="name"',1)
        original = diagnose_xml(src,BBOX,[12])
        strict = diagnose_xml(src,BBOX,[12],exclude_private=True)
        self.assertEqual(original["road_segment_count"],2)
        self.assertEqual(original["buildings"][0]["shared_road_node_count"],1)
        self.assertEqual(strict["road_segment_count"],0)
        self.assertEqual(strict["buildings"][0]["shared_road_node_count"],0)
        self.assertEqual(strict["buildings"][0]["marker_count"],1)
        self.assertTrue(strict["private_way_exclusion"])
        self.assertNotIn("sensitive-value",json.dumps([original,strict]))


if __name__ == "__main__":
    unittest.main()
