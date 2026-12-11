"""Fictional API XML fixture for the privacy-preserving converter."""

import hashlib
import json
import unittest

from osm_window import load_bytes
from osm_xml_bridge import sanitize_map_xml


XML = b"""<?xml version="1.0"?>
<osm version="0.6" generator="sensitive-value">
<node id="1" lat="0" lon="0" user="sensitive-value" uid="400"/>
<node id="2" lat="0" lon=".001">
  <tag k="entrance" v="main"/><tag k="name" v="sensitive-value"/>
  <tag k="addr:housenumber" v="sensitive-value"/>
</node>
<node id="3" lat=".001" lon=".002"><tag k="entrance" v="emergency"/></node>
<node id="4" lat=".001" lon=".001"><tag k="entrance" v="secondary"/><tag k="access" v="private"/></node>
<node id="5" lat="0" lon=".002"><tag k="entrance" v="main"/><tag k="emergency" v="designated"/></node>
<node id="6" lat=".001" lon="0"><tag k="entrance" v="yes"/></node>
<way id="11"><nd ref="1"/><nd ref="2"/><nd ref="5"/><tag k="highway" v="footway"/>
  <tag k="name" v="sensitive-value"/>
</way>
<way id="12"><nd ref="2"/><nd ref="5"/><nd ref="3"/><nd ref="4"/><nd ref="2"/>
  <tag k="building" v="public"/><tag k="owner" v="sensitive-value"/>
</way>
<way id="13"><nd ref="1"/><nd ref="4"/><nd ref="6"/><nd ref="1"/>
  <tag k="building" v="private"/><tag k="addr:street" v="sensitive-value"/>
</way>
<way id="14"><nd ref="2"/><nd ref="4"/><tag k="highway" v="footway"/><tag k="access" v="private"/></way>
</osm>
"""


class XmlBridgeTests(unittest.TestCase):
    def test_import_and_provenance(self):
        clean, trace = sanitize_map_xml(XML, [12])
        self.assertEqual(trace["xml_sha256"], hashlib.sha256(XML).hexdigest())
        self.assertEqual(trace["sanitized_json_sha256"], hashlib.sha256(clean).hexdigest())
        self.assertEqual(trace["allowlisted_building_ways_in_xml"], [12])
        self.assertEqual(clean, sanitize_map_xml(XML, {12})[0])
        self.assertNotIn(b"sensitive-value", clean)
        elements = json.loads(clean)["elements"]
        self.assertEqual({x["id"] for x in elements if x["type"] == "way"}, {11,12})
        self.assertNotIn(6, {x["id"] for x in elements if x["type"] == "node"})
        w = load_bytes(clean, (-.006,-.006,.006,.006), expected_sha256=trace["sanitized_json_sha256"])
        m1,m2 = w.observe("M1"),w.observe("M2")
        self.assertEqual(m1["road_segments"], m2["road_segments"])
        self.assertEqual(set(m1["building_outlines"]), {"12"})
        self.assertEqual([x["node"] for x in m1["entrance_markers"]], ["2"])
        self.assertNotIn("entrance_markers", m2)

    def test_rejects_unknown_version_empty_allowlist_and_entities(self):
        with self.assertRaisesRegex(ValueError,"allowlist"):
            sanitize_map_xml(XML, [])
        with self.assertRaisesRegex(ValueError,"version|0.6"):
            sanitize_map_xml(XML.replace(b'osm version="0.6"', b'osm version="0.5"'), [12])
        with self.assertRaisesRegex(ValueError,"unsafe"):
            sanitize_map_xml(b'<!DOCTYPE osm [<!ENTITY x SYSTEM "file:///etc/passwd">]>'
                             b'<osm version="0.6">&x;</osm>', [12])


if __name__ == "__main__":
    unittest.main()
