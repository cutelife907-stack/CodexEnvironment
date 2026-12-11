"""Small replayable interface fixtures, not a policy effect evaluation."""

import unittest

from shared_clarification_dev import fixed_shared_clarification_dev as policy
from simulator import A, B, QUERY_B, QUERY_L, QUERY_Q, Action, Environment, Problem

ARMS = (("B", QUERY_B), ("Q", QUERY_Q), ("L", QUERY_L))
ASK = Action("ask")
ABANDON = Action("abandon")
TO_A = Action("deliver", "A")
TO_B = Action("deliver", "B")


class FixedSharedClarificationDevTests(unittest.TestCase):
    @staticmethod
    def env(deadline, model=QUERY_B, *, mask=B, delay=2, reply="B",
            edges=(2, 3, 2), completeness="complete"):
        return Environment(Problem(edges, completeness, "low", deadline, query_model=model),
                           mask, 12, delay, reply)

    def trace(self, env, deadline):
        rows = []
        for _ in range(2):
            view = env.observe()
            self.assertEqual(view.problem.deadline, deadline)
            action = policy(view)
            self.assertIsNotNone(action)
            self.assertIn(action, view.actions())
            self.assertNotEqual(action.move, "inspect")
            after = env.step(action)
            self.assertEqual(after.protocol_violations, 0)
            rows.append((action, after.time, after.event.reply, after.outcome))
            if after.outcome is not None:
                self.assertIsNone(policy(after))
                return rows
        self.fail("expected a terminal decision within one query and one service action")

    def test_latent_second_tick_same_deadline_in_every_arm(self):
        for deadline in (5, 6):
            for arm, model in ARMS:
                with self.subTest(deadline=deadline, arm=arm):
                    rows = self.trace(self.env(deadline, model), deadline)
                    if deadline == 5 and arm != "L":
                        self.assertEqual(rows, [(TO_A, 3, None, "wrong")])
                    else:
                        wait = 1 if arm == "L" else 2
                        self.assertEqual(rows, [(ASK, wait, "B", None),
                                                (TO_B, wait + 4, None, "correct")])

    def test_early_reply_is_used_immediately(self):
        for arm, model in ARMS:
            with self.subTest(arm=arm):
                self.assertEqual(self.trace(self.env(6, model, delay=1), 6),
                                 [(ASK, 1, "B", None), (TO_B, 5, None, "correct")])

    def test_silence_falls_back_to_near_door(self):
        for deadline in (5, 6):
            for arm, model in ARMS:
                with self.subTest(deadline=deadline, arm=arm):
                    rows = self.trace(self.env(deadline, model, delay=None), deadline)
                    prefix = [] if deadline == 5 and arm != "L" else [
                        (ASK, model.wait_limit, None, None)
                    ]
                    self.assertEqual(rows, prefix + [
                        (TO_A, 3 + (model.wait_limit if prefix else 0), None, "wrong")
                    ])

    def test_outside_missing_map_explicit_neither_silence_and_wrong_label(self):
        for deadline in (5, 6):
            for arm, model in ARMS:
                for label, delay in (("neither", 2), ("neither", None), ("B", 2)):
                    with self.subTest(deadline=deadline, arm=arm, reply=label, delay=delay):
                        env = self.env(deadline, model, mask=0, delay=delay, reply=label,
                                       completeness="missing")
                        rows = self.trace(env, deadline)
                        if deadline == 5 and arm != "L":
                            self.assertEqual(rows, [(TO_A, 3, None, "wrong")])
                            continue
                        wait = model.wait_limit
                        terminal = ((TO_A, wait + 3, None, "wrong") if delay is None else
                                    (ABANDON, wait, None, "abandoned") if label == "neither" else
                                    (TO_B, wait + 4, None, "wrong"))
                        self.assertEqual(rows, [(ASK, wait, label if delay else None, None),
                                                terminal])

    def test_unreachable_answer_falls_back_without_a_second_query(self):
        # Manual test prelude: the policy itself correctly declines this unsafe ask.
        env = self.env(5)
        self.assertEqual(policy(env.observe()), TO_A)
        answer = env.step(ASK)
        self.assertEqual((answer.time, answer.event.reply), (2, "B"))
        self.assertNotIn(TO_B, answer.actions())
        self.assertEqual(policy(answer), TO_A)
        self.assertEqual(env.step(TO_A).outcome, "wrong")

    def test_exact_deadline_reply_is_terminal(self):
        for arm, model in ARMS:
            with self.subTest(arm=arm):
                # Force the Environment boundary; the policy would not choose this ask.
                deadline = model.wait_limit
                env = self.env(deadline, model)
                self.assertEqual(policy(env.observe()), ABANDON)
                final = env.step(ASK)
                self.assertEqual((final.time, final.event.reply, final.outcome),
                                 (deadline, "B", "timeout"))
                self.assertFalse(final.actions())
                self.assertIsNone(policy(final))
                with self.assertRaisesRegex(ValueError, "order has terminated"):
                    env.step(TO_B)

    def test_shortest_path_and_candidate_order_are_public(self):
        detour = self.env(6, edges=(1, 8, 2))
        self.assertEqual(self.trace(detour, 6), [(ASK, 2, "B", None),
                                                 (TO_B, 6, None, "correct")])
        for mask in (A, B):
            tied = self.env(3, mask=mask, edges=(2, 2, 2))
            expected = "correct" if mask == A else "wrong"
            self.assertEqual(self.trace(tied, 3), [(TO_A, 3, None, expected)])
