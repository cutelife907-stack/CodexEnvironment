"""Public fixed development fixtures for both information-action orders."""

import unittest

from baseline_policies import BudgetGreedy
from double_info_policy import DoubleInformation
from simulator import A, B, Action, Environment, Problem


class DoubleInformationTests(unittest.TestCase):
    problem = Problem((2, 2, 2), "complete", "high", 6)

    def replay(self, policy, problem, mask, seed, delay, reply, expected):
        env = Environment(problem, mask, seed, delay, reply)
        history = []
        for action in expected:
            view = env.observe()
            self.assertEqual(policy(view), action)
            self.assertIn(action, view.actions())
            history.append(env.step(action))
        self.assertIsNotNone(history[-1].outcome)
        self.assertIsNone(policy(history[-1]))
        return history

    def test_public_expected_scores_and_ask_only_baseline(self):
        view = Environment(self.problem, A, 13, 1, "A").observe()
        policy = DoubleInformation()
        scores = policy.action_values(view)
        self.assertAlmostEqual(scores[Action("ask")], .51285)
        self.assertAlmostEqual(scores[Action("inspect", "A")], .325)
        self.assertAlmostEqual(scores[Action("deliver", "A")], -.125)
        self.assertEqual(policy.plan(view)[0], Action("ask"))
        self.assertEqual(BudgetGreedy()(view), Action("ask"))
        # Legal mass .95 upon reply name, probability .72 of timely name;
        # neither and silence contribute zero for query-only continuation.
        self.assertAlmostEqual(.72 * (.95 - 1.5*.05) - (.10 + .05*1.4), .46)

    def test_named_reply_and_neither_then_scan(self):
        q = DoubleInformation()
        named = self.replay(q, self.problem, B, 13, 2, "B",
                            [Action("ask"), Action("deliver", "B")])
        self.assertAlmostEqual(named[0].posterior[1] + named[0].posterior[2], .95)
        self.assertEqual((named[-1].time, named[-1].outcome), (5, "correct"))
        neither = self.replay(q, self.problem, A, 13, 1, "neither",
                              [Action("ask"), Action("inspect", "A"), Action("deliver", "A")])
        self.assertEqual(neither[0].event.reply, "neither")
        self.assertEqual((neither[-1].time, neither[-1].outcome), (5, "correct"))

    def test_silence_late_and_deadline(self):
        q = DoubleInformation()
        deliver = [Action("ask"), Action("inspect", "A"), Action("deliver", "A")]
        silence = self.replay(q, self.problem, A, 13, None, "A", deliver)
        late = self.replay(q, self.problem, A, 13, 3, "B", deliver)
        self.assertEqual(late, silence)
        self.assertEqual((silence[-1].time, silence[-1].outcome), (6, "correct"))
        negative = self.replay(q, self.problem, A, 14, None, "A",
                               deliver[:-1] + [Action("abandon")])
        self.assertFalse(negative[1].event.scan_support)
        self.assertEqual((negative[-1].time, negative[-1].outcome), (5, "abandoned"))

    def test_scan_then_ask_and_no_third_information_action(self):
        q = DoubleInformation(3, .01, .01)
        problem = Problem((2, 5, 3), "complete", "high", 6)
        views = self.replay(q, problem, A, 13, 1, "A",
                            [Action("inspect", "A"), Action("ask"), Action("deliver", "A")])
        self.assertEqual(tuple(v.time for v in views), (3, 4, 5))
        self.assertTrue(views[0].event.scan_support)
        self.assertEqual(views[-1].outcome, "correct")
        moves = {a.move for a in q.action_values(views[1])}
        self.assertEqual(moves, {"deliver", "abandon"})

    def test_fast_query_retained_if_slow_branch_cannot_deliver(self):
        q = DoubleInformation()
        env = Environment(Problem((2, 2, 2), "complete", "high", 4), A, 13, 1, "A")
        self.assertEqual(q(env.observe()), Action("ask"))
        self.assertEqual(q(env.step(Action("ask"))), Action("deliver", "A"))
        tight = Environment(Problem((2, 2, 2), "complete", "high", 3), A, 13, 1, "A")
        self.assertNotIn(Action("ask"), q.action_values(tight.observe()))
