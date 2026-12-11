"""Fixed public fixtures for the two comparison policies, not study data."""

import unittest

from baseline_policies import BudgetGreedy, FixedThreshold
from simulator import A, B, Action, Environment, Problem


class BaselinePolicyTests(unittest.TestCase):
    @staticmethod
    def trial(policy, problem, mask, reply_delay=None, reply="A"):
        # Fixed replay seed makes the first A scan positive even for the public
        # low-noise false-positive fixture. Only the environment sees it.
        env = Environment(problem, mask, 13, reply_delay, reply)
        views = []
        for _ in range(4):
            view = env.observe()
            if view.outcome is not None:
                return views
            action = policy(view)
            if action not in view.actions():
                raise AssertionError(f"policy returned unavailable action: {action}")
            views.append(env.step(action))
        raise AssertionError("policy exceeded the finite action horizon")

    def test_complete_loose_policies_diverge_at_start(self):
        problem = Problem((2, 2, 2), "complete", "high", 6)
        greedy = self.trial(BudgetGreedy(), problem, A, 1, "B")
        fixed = self.trial(FixedThreshold(), problem, A, 1, "B")
        self.assertEqual([v.event.action for v in greedy], [Action("ask"), Action("deliver", "B")])
        self.assertAlmostEqual(greedy[0].posterior[1] + greedy[0].posterior[2], .95)
        self.assertEqual((greedy[-1].time, greedy[-1].outcome), (4, "wrong"))
        self.assertEqual([v.event.action for v in fixed], [Action("inspect", "A"), Action("deliver", "A")])
        self.assertAlmostEqual(fixed[0].posterior[0] + fixed[0].posterior[2], .3575 / .47)
        self.assertEqual((fixed[-1].time, fixed[-1].outcome), (4, "correct"))

    def test_missing_tight_silence_futile_scan_and_late_reply(self):
        problem = Problem((2, 5, 3), "missing", "high", 6)
        greedy = self.trial(BudgetGreedy(), problem, A)
        self.assertEqual([v.event.action for v in greedy], [Action("inspect", "A"), Action("deliver", "A")])
        self.assertAlmostEqual(greedy[0].posterior[0] + greedy[0].posterior[2], .2925 / .43)
        self.assertEqual((greedy[-1].time, greedy[-1].outcome), (4, "correct"))

        fixed = self.trial(FixedThreshold(), problem, A)
        self.assertEqual([v.event.action for v in fixed], [Action("ask"), Action("abandon")])
        self.assertAlmostEqual(fixed[0].posterior[-1], .50)
        self.assertEqual((fixed[-1].time, fixed[-1].outcome), (2, "abandoned"))
        # The draft fixture's t=5 abandonment is an environment counterfactual:
        # forcing the futile scan verifies its posterior without changing policy.
        env = Environment(problem, A, 13, None, "A")
        env.step(Action("ask"))
        after_scan = env.step(Action("inspect", "A"))
        self.assertEqual(after_scan.time, 5)
        self.assertAlmostEqual(after_scan.posterior[0] + after_scan.posterior[2], .0585 / .111)
        self.assertEqual(FixedThreshold()(after_scan), Action("abandon"))

        delayed = self.trial(FixedThreshold(), problem, A, 2, "A")
        self.assertEqual([v.event.action for v in delayed], [Action("ask"), Action("deliver", "A")])
        self.assertAlmostEqual(delayed[0].posterior[0] + delayed[0].posterior[2], .0685 / .0765)
        self.assertEqual((delayed[-1].time, delayed[-1].outcome), (5, "correct"))

    def test_exact_deadline_settlement_and_visible_policy_boundary(self):
        problem = Problem((2, 3, 3), "missing", "low", 4)
        for policy in (BudgetGreedy(), FixedThreshold()):
            with self.subTest(policy=policy):
                legal = self.trial(policy, problem, A | B)
                outsider = self.trial(policy, problem, 0)
                self.assertEqual(legal[0], outsider[0])
                self.assertEqual([v.event.action for v in legal],
                                 [Action("inspect", "A"), Action("deliver", "A")])
                self.assertAlmostEqual(legal[0].posterior[0] + legal[0].posterior[2], .405 / .4325)
                self.assertEqual((legal[-1].time, legal[-1].outcome), (4, "correct"))
                self.assertEqual((outsider[-1].time, outsider[-1].outcome), (4, "wrong"))
                self.assertIsNone(policy(legal[-1]))


if __name__ == "__main__":
    unittest.main()
