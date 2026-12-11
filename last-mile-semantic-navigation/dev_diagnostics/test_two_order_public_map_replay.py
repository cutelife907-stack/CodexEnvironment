"""Small synthetic guards for the two-order offline development replay."""

import json
import subprocess
import sys
import unittest

from dev_diagnostics.test_perimeter_sampling import DEGREES_PER_M, fixture as single_order_fixture

from dev_diagnostics.two_order_public_map_replay import (
    PrivateTruth, exact_m1_schedules, replay_visible,
)


class TwoOrderReplayTests(unittest.TestCase):
    def setUp(self):
        self.places = {"A":"201", "B":"202"}
        self.truth = PrivateTruth({"A":"2","B":"3"})
        self.public = {
            "road_nodes":{"1":[0,0], "2":[0,.001], "3":[0,-.001]},
            "road_segments":[["1","2",16.924],["1","3",235.908]],
            "building_outlines":{
                "201":[[0,.001],[.0001,.001],[.0001,.0011],[0,.0011],[0,.001]],
                "202":[[0,-.001],[.0001,-.001],[.0001,-.0011],[0,-.0011],[0,-.001]],
            },
            "profile":"M1",
            "entrance_markers":[{"node":"2","xy":[0,.001]},{"node":"3","xy":[0,-.001]}],
        }

    def test_near_misses_hard_cutoff_while_deadline_first_feasible(self):
        for rule, outcomes in (("near",["correct","timeout_no_feasible_handoff"]),
                               ("deadline_then_near",["correct","correct"])):
            r = replay_visible(self.public,self.places,"1","I3",rule,
                               self.truth.inspect,self.truth.settle)
            self.assertEqual(outcomes,[x["outcome"] for x in r["outcomes"]])
            self.assertEqual(r["outcomes"][1]["anonymous_start_site"],
                             "order-"+r["outcomes"][0]["order"]+"-handoff-site")
            self.assertEqual(r["outcomes"][1]["attempt_started_s"],
                             r["outcomes"][0]["completion_or_decision_s"])
        exact = exact_m1_schedules(self.public, self.places, "1", "I3")
        self.assertEqual(exact["feasible_orderings"], [("B","A")])

    def test_masked_instructions_then_probe_and_reject(self):
        data = {**self.public, "profile":"M2"}
        with self.assertRaisesRegex(AssertionError,"leaked"):
            replay_visible(data,self.places,"1","I2","near",self.truth.inspect,self.truth.settle)
        data.pop("entrance_markers")
        r = replay_visible(data,self.places,"1","I2","near",self.truth.inspect,self.truth.settle)
        self.assertEqual([x["probes"] for x in r["outcomes"]], [1,1])
        self.assertTrue(all(x["outcome"]=="correct" for x in r["outcomes"]))
        s = replay_visible(data,self.places,"1","I3","near",self.truth.inspect,self.truth.settle)
        bounds = s["outcomes"][1]["remaining_m2_candidates_at_rejection"]
        self.assertEqual([z["distance_m"] for z in bounds],[252.832])
        self.assertGreater(bounds[0]["earliest_finish_s"],220)


def artificial_pair():
    data = json.loads(single_order_fixture())
    elements = data["elements"]
    building_a = next(el for el in elements if el["type"] == "way" and el["id"] == 100)
    building_a["nodes"] = [11, 12, 13, 14, 3, 11]  # shared perimeter and footway node
    for node, (east, north) in {
        6: (-240, -1), 7: (-245, 0), 21: (-250, 0), 22: (-240, 0),
        23: (-240, 10), 24: (-250, 10),
    }.items():
        elements.append({"type": "node", "id": node, "lat": north * DEGREES_PER_M,
                         "lon": east * DEGREES_PER_M,
                         "tags": {"entrance": "main"} if node == 7 else {}})
    elements.extend([
        {"type": "way", "id": 200, "nodes": [21, 7, 22, 23, 24, 21], "tags": {"building": "yes"}},
        {"type": "way", "id": 201, "nodes": [1, 6, 7], "tags": {"highway": "footway"}},
    ])
    return json.dumps(data)


class TwoOrderPerimeterCLITests(unittest.TestCase):
    def invoke(self, *args, check=True):
        return subprocess.run(
            [sys.executable, "-B", "-m", "dev_diagnostics.two_order_public_map_replay",
             "--bbox", "-0.01", "-0.01", "0.01", "0.01",
             "--public-building", "100", "200", "--origin-node", "1",
             "--eval-entrance", "3", "7", *args],
            input=artificial_pair(), text=True, capture_output=True, check=check,
        )

    def test_i2_and_i3_real_cli_order_scoped_provenance_and_probe_cutoff(self):
        result = json.loads(self.invoke(
            "--m2-method", "perimeter-sampling", "--instruction-i3",
            "送两单：虚构云帆楼2单元3层，最迟第220秒完成；虚构青禾楼1单元2层，最迟第450秒完成。"
        ).stdout)
        self.assertEqual(result["parsed_deadlines_s"], {"I2": {"A": 500, "B": 500},
                                                        "I3": {"A": 450, "B": 220}})
        expected = {
            ("I2", "near"): [("A", "correct"), ("B", "correct")],
            ("I2", "deadline_then_near"): [("A", "correct"), ("B", "correct")],
            ("I3", "near"): [("A", "correct"), ("B", "timeout_no_feasible_probe")],
            ("I3", "deadline_then_near"): [("B", "correct"), ("A", "correct")],
        }
        for run in result["runs"]:
            if run["profile"] == "M1":
                self.assertNotIn("anonymous_candidate_trace", run)
                self.assertFalse(any("node_token" in e for e in run["trace"]))
                continue
            self.assertEqual(run["m2_method"], "perimeter-sampling")
            self.assertEqual(run["sample_spacing_m"], 2.0)
            key = (run["scenario"], run["ordering"])
            self.assertEqual([(o["order"], o["outcome"]) for o in run["outcomes"]], expected[key])
            provenance = run["anonymous_candidate_trace"]
            self.assertEqual(run["public_candidate_counts"], {"A": 2, "B": 2})
            for order, indices in (("A", [0, 2]), ("B", [2, 5])):
                self.assertEqual([c["sample_index"] for c in provenance[order]], indices)
                self.assertEqual([c["node_token"] for c in provenance[order]],
                                 [f"{order}-candidate-1", f"{order}-candidate-2"])
                for c in provenance[order]:
                    self.assertEqual(c.keys(), {"sample_index", "arc_m", "node_token", "snap_offset_m"})
            expected_actions = [
                (order, f"{order}-candidate-{n}", yes)
                for order, outcome in expected[key] if outcome == "correct"
                for n, yes in ((2, False), (1, True))
            ]
            self.assertEqual([(e["order"], e["node_token"], e["positive"])
                              for e in run["trace"] if e["event"] == "probe"], expected_actions)
            self.assertEqual([(e["order"], e["node_token"])
                              for e in run["trace"] if e["event"] == "walk"],
                             [(order, token) for order, token, _ in expected_actions])
            if key == ("I3", "near"):
                self.assertEqual(run["outcomes"][1]["path_m"], 0)
                self.assertEqual(run["outcomes"][1]["probes"], 0)

    def test_cli_preserves_default_output_and_spacing_is_opt_in(self):
        legacy = self.invoke().stdout
        self.assertEqual(legacy, self.invoke("--m2-method", "outline-proximity").stdout)
        baseline = json.loads(legacy)
        sampled = json.loads(self.invoke("--m2-method", "perimeter-sampling",
                                         "--sample-spacing-m", "10").stdout)
        for k in baseline.keys() - {"runs"}:
            self.assertEqual(baseline[k], sampled[k])
        m1 = [x for x in baseline["runs"] if x["profile"] == "M1"]
        self.assertEqual(m1, [x for x in sampled["runs"] if x["profile"] == "M1"])
        m2 = [x for x in sampled["runs"] if x["profile"] == "M2"]
        self.assertTrue(all(x["sample_spacing_m"] == 10 for x in m2))
        self.assertTrue(all(x["public_candidate_counts"] == {"A": 1, "B": 1} for x in m2))
        for opts in (("--sample-spacing-m", "2"), *(
            ("--m2-method", "perimeter-sampling", f"--sample-spacing-m={value}")
            for value in ("0", "-1", "nan", "inf")
        )):
            bad = self.invoke(*opts, check=False)
            self.assertEqual(bad.returncode, 2)
            self.assertIn("positive finite", bad.stderr)
            self.assertEqual(bad.stdout, "")


if __name__ == "__main__":
    unittest.main()
