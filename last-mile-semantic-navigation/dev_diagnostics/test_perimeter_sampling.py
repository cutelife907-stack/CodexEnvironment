"""Hand-built anonymous geometry; no real map or field result."""

import json
import math
import subprocess
import sys
import unittest

from dev_diagnostics.perimeter_sampling import sampled_candidates

DEGREES_PER_M = 180 / math.pi / 6371008.8


def fixture():
    # (east, north) in an artificial local plane.
    points = {1: (-4, -1), 2: (0, -1), 3: (5, -1), 4: (4, 0), 5: (4, 3),
              11: (0, 0), 12: (10, 0), 13: (10, 10), 14: (0, 10)}
    elements = [{"type": "node", "id": i, "lat": y * DEGREES_PER_M,
                 "lon": x * DEGREES_PER_M,
                 **({"tags": {"entrance": "main"}} if i == 3 else {})}
                for i, (x, y) in points.items()]
    elements.extend([{"type": "way", "id": 100, "nodes": [11, 12, 13, 14, 11],
                      "tags": {"building": "yes"}},
                     {"type": "way", "id": 101, "nodes": [1, 2, 3],
                      "tags": {"highway": "footway"}},
                     {"type": "way", "id": 102, "nodes": [4, 5],
                      "tags": {"highway": "footway"}}])
    return json.dumps({"version": .6, "elements": elements})


class PerimeterSamplingTests(unittest.TestCase):
    def cli(self, *args):
        proc = subprocess.run(
            [sys.executable, "-B", "-m", "dev_diagnostics.paired_public_map_replay",
             "--bbox", "-0.001", "-0.001", "0.001", "0.001",
             "--public-building-way", "100", "--origin-node", "1",
             "--eval-entrance", "3", *args], input=fixture(), text=True,
            capture_output=True, check=True)
        return json.loads(proc.stdout)

    def test_actual_i1_cli_negative_then_positive_walk_and_probe(self):
        run = self.cli("--m2-method", "perimeter-sampling")
        self.assertEqual(run["sample_spacing_m"], 2.0)
        self.assertEqual(run["evaluator_only_shortest_m"], {"door-1": 9.0})
        m2 = next(r for r in run["runs"] if r["profile"] == "M2")
        self.assertEqual(m2["outcome"], "correct")
        self.assertEqual(m2["road_m"], 9.0)
        self.assertEqual(m2["anonymous_candidate_trace"], [
            {"sample_index": 0, "arc_m": 0.0, "node_token": "candidate-1", "snap_offset_m": 1.0},
            {"sample_index": 2, "arc_m": 4.0, "node_token": "candidate-2", "snap_offset_m": 1.414214},
        ])
        self.assertEqual([(e["kind"], e.get("node_token"), e.get("positive"))
                          for e in m2["events"]], [
            ("walk", "candidate-1", None), ("probe", "candidate-1", False),
            ("walk", "candidate-2", None), ("probe", "candidate-2", True),
            ("handoff", None, None)])
        self.assertEqual([e["m"] for e in m2["events"] if e["kind"] == "walk"], [4.0, 5.0])
        self.assertEqual(m2["anonymous_handoff_target"], "door-1")

    def test_actual_i1_cli_coarse_spacing_not_a_legacy_fallback(self):
        default = self.cli()
        explicit = self.cli("--m2-method", "outline-proximity")
        self.assertEqual(default, explicit)
        coarse = self.cli("--m2-method", "perimeter-sampling", "--sample-spacing-m", "10")
        self.assertEqual(coarse["outline_proximity_m"], default["outline_proximity_m"])
        for key in ("raw_sha256", "sanitized_sha256", "graph_nodes", "graph_segments"):
            self.assertEqual(coarse[key], default[key])
        self.assertEqual(default["anonymous_reachable_m2_candidate_distances_m"], [4.0, 9.0])
        self.assertEqual(coarse["anonymous_reachable_m2_candidate_distances_m"], [4.0])
        m2 = next(r for r in coarse["runs"] if r["profile"] == "M2")
        self.assertEqual(m2["outcome"], "probe_cap_or_no_candidate")
        self.assertEqual([x["positive"] for x in m2["events"] if x["kind"] == "probe"], [False])

    def test_invalid_snap_gap_fails_before_geometry(self):
        for gap in (0, -1, math.nan, math.inf, -math.inf):
            with self.subTest(gap=gap), self.assertRaisesRegex(ValueError, "maximum snap gap"):
                sampled_candidates({}, None, "1", spacing_m=2, max_gap_m=gap)

    def test_tie_break_dedup_and_ring_representation(self):
        d = DEGREES_PER_M
        graph = {"xy": {"1": [-4*d, 0], "2": [-d, 0], "3": [-d, 0], "4": [0, 0]},
                 "edges": [("1", "3", 3000), ("1", "2", 3000)]}
        ring = [(0, 0), (0, 2*d), (2*d, 2*d), (2*d, 0), (0, 0)]
        kwargs = {"spacing_m": .25, "max_gap_m": 2}
        a = sampled_candidates(graph, ring, "1", **kwargs)
        self.assertEqual(list(a), ["2"])  # exact distance tie; near-isolated 4 is ineligible
        self.assertEqual(a["2"]["sample_index"], 0)  # keep first of many nominations
        self.assertEqual(a, sampled_candidates(graph, list(reversed(ring)), "1", **kwargs))
        self.assertEqual(a, sampled_candidates(graph, ring[2:] + ring[1:3], "1", **kwargs))
        self.assertEqual({}, sampled_candidates(graph, ring, "missing", **kwargs))
        self.assertEqual({}, sampled_candidates(graph, None, "1", **kwargs))
        with self.assertRaisesRegex(ValueError, "sample cap"):
            sampled_candidates(graph, ring, "1", spacing_m=1e-8, max_gap_m=2)


if __name__ == "__main__":
    unittest.main()
