"""Synthetic OSM fixtures executed through the development CLI."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from dev_diagnostics.route_pair import certify_candidate, compare


class RoutePairTest(unittest.TestCase):
    def cli(self, lon_step, *, disconnected=False, count=4):
        ids = [7890001001, 7890002002, 7890003003, 7890004004][:count]
        ways = [ids[:2], ids[2:]] if disconnected else [ids]
        points = [{"type": "node", "id": i, "lat": 12.3456789, "lon": 23.4567891 + k * lon_step}
                  for k, i in enumerate(ids)]
        paths = [{"type": "way", "id": k, "nodes": ns, "tags": {"highway": "footway"}}
                 for k, ns in enumerate(ways, 1)]
        with TemporaryDirectory() as d:
            p = Path(d) / "synthetic.json"
            p.write_text(json.dumps({"version": .6, "elements": points + paths}))
            proc = subprocess.run(
                [sys.executable, "-B", "-m", "dev_diagnostics.route_pair", "--input", str(p),
                 "--bbox", "12.34", "23.45", "12.36", "23.47",
                 "--origin-node", str(ids[0]), "--target-node", str(ids[-1])],
                check=True, capture_output=True, text=True)
        for secret in (*map(str, ids), "12.3456789", "23.4567891", "synthetic.json"):
            self.assertNotIn(secret, proc.stdout + proc.stderr)
        return json.loads(proc.stdout)

    def test_nonzero_heuristic_and_same_anonymous_route(self):
        report = self.cli(.0001)
        self.assertEqual("certified_scaled_local_projection", report["astar_heuristic"])
        self.assertGreater(report["astar_start_heuristic_mm"], 30_000)
        self.assertEqual("same_path", report["path_relation"])
        a, d = report["astar"], report["dijkstra"]
        self.assertEqual(a["run_local_path_digest"], d["run_local_path_digest"])
        self.assertEqual(a["verified_path_cost_mm"], d["verified_path_cost_mm"])
        self.assertEqual(3, a["edge_count"])
        self.assertEqual(4, a["valid_heap_pops"])

    def test_disconnected_and_zero_heuristic_cli(self):
        report = self.cli(.0001, disconnected=True)
        self.assertEqual("unreachable", report["path_relation"])
        for name in ("astar", "dijkstra"):
            self.assertFalse(report[name]["reachable"])
            self.assertIsNone(report[name]["run_local_path_digest"])
            self.assertEqual(2, report[name]["valid_heap_pops"])
        # The edge rounds to 1 mm; projected distance is below 1 mm.
        report = self.cli(.000000006, count=2)
        self.assertEqual("zero_degenerate_projection", report["astar_heuristic"])
        self.assertEqual(1, report["astar"]["verified_path_cost_mm"])

    def test_inconsistent_candidate_falls_back_both_directions(self):
        adj = {"a": {"z": 1}, "z": {"a": 1, "t": 1}, "t": {"z": 1}}
        for candidate in ({"a": 3, "z": 1, "t": 0}, {"a": 0, "z": 2, "t": 0}):
            fallback, status = certify_candidate(adj, "t", candidate)
            self.assertEqual("zero_inconsistent_candidate", status)
            self.assertEqual(dict.fromkeys(adj, 0), fallback)

    def test_different_equal_cost_paths(self):
        # Dijkstra prefers b (cost-so-far 1); A* prefers a (closer to t).
        graph = {
            "xy": {"s": (0, .000004), "a": (0, .000001), "b": (0, .000004), "t": (0, 0)},
            "edges": [("s", "a", 400), ("a", "t", 211),
                      ("s", "b", 165), ("b", "t", 446)],
        }
        report = compare(graph, "s", "t")
        self.assertEqual(611, report["astar"]["verified_path_cost_mm"])
        self.assertEqual(611, report["dijkstra"]["verified_path_cost_mm"])
        self.assertEqual("different_equal_cost_paths", report["path_relation"])
        self.assertNotEqual(report["astar"]["run_local_path_digest"], report["dijkstra"]["run_local_path_digest"])


if __name__ == "__main__":
    unittest.main()
