import json
import unittest

from dev_diagnostics.paired_public_map_replay import (
    Evaluator, clean_input, public_replay,
)


class PairedPublicMapReplayTests(unittest.TestCase):
    def setUp(self):
        self.public = {
            "road_nodes": {"1": [0, 0], "2": [0, .0001], "3": [.002, 0]},
            "road_segments": [["1", "2", 43.877], ["1", "3", 216.22]],
            "building_outlines": {"100": [[0, .0001], [.0001, .0001], [.0001, .0002],
                                          [0, .0002], [0, .0001]]},
        }
        self.eval = Evaluator(("2",))

    def run_case(self, profile, deadline):
        data = {**self.public, "profile": profile}
        if profile == "M1":
            data["entrance_markers"] = [{"node": "2"}]
        return public_replay(data, "100", "1", deadline,
                             self.eval.inspect, self.eval.settle)

    def test_same_path_with_one_probe(self):
        e1, a = self.run_case("M1", 60)
        e2, b = self.run_case("M2", 60)
        self.assertEqual(e1, e2)
        self.assertEqual(a["road_m"], b["road_m"])
        self.assertEqual(a["events"][0]["path_sha256"], b["events"][0]["path_sha256"])
        self.assertEqual([x["kind"] for x in b["events"]], ["walk", "probe", "handoff"])
        self.assertAlmostEqual(b["finish_or_end_s"] - a["finish_or_end_s"], 4.)

    def test_deadline_counterpart_no_launch(self):
        _, m1 = self.run_case("M1", 45)
        end, m2 = self.run_case("M2", 45)
        self.assertEqual(m1["outcome"], "correct")
        self.assertIsNone(end)
        self.assertEqual(m2["outcome"], "timeout_no_feasible_probe")
        self.assertEqual(m2["events"], [])

    def test_sanitize_private_indoor_and_metadata(self):
        raw = {"version": "0.6", "elements": [
            {"type":"way","id":100,"nodes":[1,2,3,1],"tags":{"building":"library","name":"do not copy"}},
            {"type":"way","id":101,"nodes":[1,3],"tags":{"highway":"footway","access":"private","foot":"yes"}},
            {"type":"way","id":102,"nodes":[2,3],"tags":{"highway":"pedestrian","indoor":"yes"}},
            {"type":"way","id":103,"nodes":[1,2],"tags":{"highway":"pedestrian","name":"strip"}},
        ]}
        raw["elements"] += [{"type":"node","id":n,"lat":0,"lon":n/100,"user":"strip",
                            "tags":{"name":"strip","entrance":"main"} if n==2 else {}}
                           for n in (1,2,3)]
        x = json.loads(clean_input(json.dumps(raw).encode(), 100))
        self.assertEqual([i["id"] for i in x["elements"] if i["type"]=="way"], [100,103])
        self.assertNotIn("strip", json.dumps(x))
        self.assertEqual(x["elements"][1]["tags"], {"entrance":"main"})


if __name__ == "__main__":
    unittest.main()
