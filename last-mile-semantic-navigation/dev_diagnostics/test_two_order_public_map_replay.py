"""Small synthetic guards for the two-order offline development replay."""

import unittest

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


if __name__ == "__main__":
    unittest.main()
