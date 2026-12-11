import unittest

from acceptance_check import distances, read_config, view
from frontage_exploration import (FrontageEvaluator, boundary_candidates, choose_candidate,
                                  survey_then_plan)


class PublicFrontageTests(unittest.TestCase):
    def setUp(self):
        self.config = read_config()
        self.truth = self.config["evaluator_truth"]

    def make(self, profile, truth=None, **bounds):
        return FrontageEvaluator(view(self.config, profile), self.truth if truth is None else truth,
                                 **bounds)

    def instruction(self, i):
        return self.config["instruction_cases"][i]["instruction"]

    def test_m1_skips_exploration(self):
        e = self.make("M1", max_probes=0, max_ticks=0)
        result = survey_then_plan(e, self.instruction(0))
        self.assertEqual((result.reason, result.elapsed, result.attempts), ("planned", 0, ()))
        self.assertEqual(result.schedules[0].finishes, (4,))

    def test_m2_two_order_parsing_survey_and_schedule(self):
        e = self.make("M2")
        result = survey_then_plan(e, self.instruction(1))
        self.assertEqual((result.reason, result.elapsed), ("planned", 18))
        self.assertEqual([p.candidate.xy for p in result.attempts], [(1,5), (2,1)])
        self.assertEqual(result.schedules[0].order, ("2", "1"))
        self.assertEqual(result.schedules[0].finishes, (20, 30))
        self.assertTrue(set(self.truth["entrance_xy"]).isdisjoint(e.public_view()["xy"]))
        self.assertEqual(len(e.public_view()["visible_entrances"]), 2)

    def test_public_choice_independent_of_hidden_truth_and_no_entrance_fails(self):
        empty = {"entrance_xy": {}, "legal_entrances": {}}
        yes, no = self.make("M2"), self.make("M2", truth=empty)
        graph = no.public_view()
        self.assertEqual(yes.public_view(), graph)
        candidates = boundary_candidates(graph, "虚构青禾楼")
        candidate = choose_candidate(candidates, distances(graph, graph["start"]), set(), 30)
        self.assertEqual(candidate.xy, (2,1))
        self.assertTrue(yes.attempt(candidate).observed_entrance)
        self.assertFalse(no.attempt(candidate).observed_entrance)
        self.assertNotIn("visible_entrances", no.public_view())
        failed = survey_then_plan(self.make("M2", truth=empty, max_probes=1), self.instruction(0))
        self.assertEqual((failed.reason, len(failed.attempts), failed.schedules), ("probe_limit", 1, ()))
        exhaustive = survey_then_plan(self.make("M2", truth=empty, max_probes=100, max_ticks=1000),
                                      self.instruction(0))
        self.assertEqual(exhaustive.reason, "entrance_not_observed")

    def test_hard_time_budget_and_schedule_clock(self):
        e = self.make("M2", max_ticks=4)
        result = survey_then_plan(e, self.instruction(0))
        self.assertEqual((result.reason, result.elapsed, result.attempts), ("time_limit", 0, ()))
        e = self.make("M2", max_ticks=5)
        result = survey_then_plan(e, "虚构青禾楼1单元2层一单，最迟第6拍完成。")
        self.assertEqual((result.reason, result.elapsed, result.schedules),
                         ("no_feasible_schedule", 5, ()))
        result = survey_then_plan(self.make("M2", max_ticks=5),
                                  "虚构青禾楼1单元2层一单，最迟第7拍完成。")
        self.assertEqual((result.reason, result.schedules[0].finishes), ("planned", (7,)))


if __name__ == "__main__":
    unittest.main()
