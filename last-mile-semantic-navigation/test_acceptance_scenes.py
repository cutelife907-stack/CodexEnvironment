"""Scenario/configuration regression, not a navigation experiment."""

import unittest

from acceptance_check import check, paired_cases, read_config, view


class AcceptanceScenarioTests(unittest.TestCase):
    def test_six_cells_and_oracle(self):
        result = check(read_config())
        self.assertEqual(result["cells"], [
            "I1-M1", "I1-M2", "I2-M1", "I2-M2", "I3-M1", "I3-M2",
        ])
        proof = result["i3_counterexample_evaluator_only"]
        self.assertEqual(proof["near_first"], [{"complete_at": {"near": 4, "far": 14}, "late": ["far"]}])
        self.assertEqual(proof["far_first"], [{"complete_at": {"far": 7, "near": 17}, "late": []}])

    def test_visibility_only_and_projection_isolation(self):
        config = read_config()
        cells = list(paired_cases(config))
        for row1, row2 in zip(cells[::2], cells[1::2]):
            self.assertEqual((row1[0], *row1[2:4]), (row2[0], *row2[2:4]))
            self.assertEqual(row1[4]["start"], row2[4]["start"])
            self.assertNotIn("visible_entrances", row2[4])
            self.assertTrue(set(config["evaluator_truth"]["entrance_xy"]).isdisjoint(row2[4]["xy"]))
        view(config, "M1")["visible_entrances"]["虚构青禾楼"].clear()
        view(config, "M2")["xy"]["S"][0] = 99
        self.assertEqual(config["evaluator_truth"]["legal_entrances"]["虚构青禾楼"], ["E_NEAR"])
        self.assertEqual(config["base_graph"]["road_xy"]["S"], [0, 0])

    def test_rejects_disconnection_and_lost_counterexample(self):
        broken = read_config()
        broken["base_graph"]["road_edges"].pop()
        with self.assertRaisesRegex(ValueError, "disconnected backbone"):
            check(broken)
        no_conflict = read_config()
        no_conflict["instruction_cases"][2]["orders"][1]["deadline"] = 30
        with self.assertRaisesRegex(ValueError, "counterexample absent"):
            check(no_conflict)


if __name__ == "__main__":
    unittest.main()
