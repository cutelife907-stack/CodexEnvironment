import unittest
from dataclasses import FrozenInstanceError, fields

from simulator import A, B, Action, Environment, Observation, Problem, answered, detection_fixture, synthetic_order, unanswered


class SimulatorTests(unittest.TestCase):
    def env(self, mask=A, deadline=3, delay=2, reply="A", edges=(2, 2, 2)):
        return Environment(Problem(edges, "missing", "low", deadline), mask, 12, delay, reply)

    def test_detection_fixture(self):
        results = detection_fixture()
        self.assertAlmostEqual(results["AA"][1], .216)
        self.assertAlmostEqual(results["BB"][1], .396)
        self.assertAlmostEqual(results["A"][1], .12)
        self.assertAlmostEqual(results["B"][1], .36)
        self.assertEqual(results["AB"], (4, 0.))
        self.assertEqual(results["BA"], (4, 0.))
        self.assertEqual(max(results, key=lambda key: results[key][1]), "BB")

    def test_actual_t0_geometry_and_deadline(self):
        for target in ("A", "B"):
            with self.subTest(target=target):
                env = self.env(edges=(1, 1, 1), deadline=3)
                first = env.step(Action("inspect", target))
                self.assertEqual((first.time, first.travel_ticks), (2, 1))
                other = "B" if target == "A" else "A"
                crossing = Action("inspect", other)
                self.assertNotIn(crossing, first.actions())
                with self.assertRaises(ValueError):
                    env.step(crossing)
                self.assertEqual((env.observe().time, env.observe().protocol_violations), (2, 1))
                second = env.step(Action("inspect", target))
                self.assertEqual((second.time, second.travel_ticks, second.outcome), (3, 1, "timeout"))
                self.assertIsNotNone(second.event.scan_support)
                self.assertEqual(second.protocol_violations, 1)

    def test_exact_reply_posterior_from_independent_calculation(self):
        env = self.env(deadline=5, delay=2, reply="A")
        response = env.step(Action("ask"))
        self.assertEqual(response.event.reply, "A")
        # Exact D=2 likelihood is .20 for all masks, not survival past D=1.
        self.assertAlmostEqual(response.posterior[-1], .005 / (.0595 + .003 + .009 + .005))
        self.assertAlmostEqual(response.posterior[-1], .065359477124183)
        early = self.env(deadline=5, delay=1, reply="A").step(Action("ask"))
        self.assertEqual(early.event.reply, "A")
        self.assertAlmostEqual(early.posterior[-1], .005 / (.1785 + .009 + .027 + .005))
        self.assertAlmostEqual(early.posterior[-1], .0227790433)

    def test_positive_scan_posterior_from_independent_calculation(self):
        env = self.env(deadline=5)
        result = env.step(Action("inspect", "A"))
        self.assertIs(result.event.scan_support, True)
        self.assertAlmostEqual(result.posterior[-1], .0125 / (.315 + .015 + .09 + .0125))
        self.assertAlmostEqual(result.posterior[-1], .0289017341)

    def test_shortest_path_via_candidate_does_not_scan(self):
        env = self.env(mask=B, edges=(2, 9, 2), deadline=5)
        before = env.observe()
        self.assertIn(Action("deliver", "B"), before.actions())
        result = env.step(Action("deliver", "B"))
        self.assertEqual((result.time, result.travel_ticks, result.outcome), (5, 4, "correct"))
        self.assertIsNone(result.event.scan_support)
        self.assertEqual(result.posterior, before.posterior)

    def test_silence_posterior(self):
        zero = self.env().observe().posterior
        self.assertAlmostEqual(unanswered(zero, 1)[-1], .40)
        self.assertAlmostEqual(unanswered(zero, 2)[-1], .50)
        observed = self.env(delay=None).step(Action("ask"))
        self.assertAlmostEqual(observed.posterior[-1], .50)
        self.assertEqual((observed.queries, observed.wait_ticks), (1, 2))
        self.assertNotIn(Action("ask"), observed.actions())

    def test_query_at_deadline_seen_but_no_action(self):
        env = self.env(deadline=2, delay=2)
        final = env.step(Action("ask"))
        self.assertEqual((final.event.reply, final.outcome, final.wait_ticks), ("A", "timeout", 2))
        self.assertEqual(final.actions(), ())
        self.assertAlmostEqual(final.posterior[-1], answered(final.problem.prior, 2, "A")[-1])
        with self.assertRaises(ValueError):
            env.step(Action("abandon"))

    def test_reply_ties_wait_limit_but_not_deadline(self):
        env = self.env(deadline=5, delay=2)
        response = env.step(Action("ask"))
        self.assertEqual((response.event.reply, response.outcome, response.time), ("A", None, 2))
        self.assertEqual(env.step(Action("deliver", "A")).outcome, "correct")

    def test_late_reply_is_invisible(self):
        late = self.env(deadline=1, delay=2).step(Action("ask"))
        self.assertEqual((late.event.reply, late.outcome, late.wait_ticks), (None, "timeout", 1))
        self.assertAlmostEqual(late.posterior[-1], .40)
        beyond_wait_limit = self.env(deadline=5, delay=3).step(Action("ask"))
        self.assertIsNone(beyond_wait_limit.event.reply)
        self.assertEqual(beyond_wait_limit.wait_ticks, 2)

    def test_delivery_exact_deadline(self):
        for target, expected in (("A", "correct"), ("B", "wrong")):
            with self.subTest(target=target):
                env = self.env(deadline=3)
                final = env.step(Action("deliver", target))
                self.assertEqual((final.time, final.outcome, final.travel_ticks), (3, expected, 2))

    def test_both_legal_and_all_outside(self):
        for entrance in ("A", "B"):
            self.assertEqual(self.env(A | B).step(Action("deliver", entrance)).outcome, "correct")
        env = self.env(0, deadline=5, delay=1)
        self.assertEqual(env.step(Action("ask")).event.reply, "A")
        for candidate in ("A", "B"):
            trial = self.env(0, deadline=5, delay=1)
            trial.step(Action("ask"))
            self.assertEqual(trial.step(Action("deliver", candidate)).outcome, "wrong")

    def test_no_action_and_abandon_distinct(self):
        self.assertEqual(self.env().step(None).outcome, "timeout")
        self.assertEqual(self.env().step(Action("abandon")).outcome, "abandoned")

    def test_invalid_action_recorded(self):
        env = self.env(deadline=2)
        for action in [Action("deliver", "A"), Action("ask", "A")]:
            with self.assertRaises(ValueError):
                env.step(action)
        self.assertEqual((env.observe().protocol_violations, env.observe().time), (2, 0))

    def test_path_and_inspection_time(self):
        env = self.env(deadline=5, edges=(2, 9, 2))
        first = env.step(Action("inspect", "A"))
        self.assertEqual((first.time, first.travel_ticks), (3, 2))
        self.assertIsNotNone(first.event.scan_support)
        second = env.step(Action("inspect", "A"))
        self.assertEqual((second.time, second.travel_ticks), (4, 2))
        self.assertEqual(env.step(Action("deliver", "A")).outcome, "correct")

    def test_public_interface_does_not_expose_actual_truth_or_future(self):
        one, two = self.env(A, delay=1), self.env(B, delay=3)
        self.assertEqual(one.observe(), two.observe())
        self.assertEqual({x.name for x in fields(Observation)}, {
            "problem", "position", "time", "query_used", "posterior", "event", "outcome",
            "queries", "wait_ticks", "travel_ticks", "protocol_violations",
        })
        self.assertEqual(one.observe().problem.edges, (2, 2, 2))
        with self.assertRaises(FrozenInstanceError):
            one.observe().time = 10

    def test_invalid_problem_rejected(self):
        with self.assertRaises(ValueError):
            Problem((0, 2, 2), "missing", "low", 1)
        with self.assertRaises(ValueError):
            Problem((2, 2, 2), "missing", "low", 0)
        with self.assertRaises(ValueError):
            Problem([2, 2, 2], "missing", "low", 3)

    def test_synthetic_replay_and_map_family(self):
        one, two = synthetic_order(17, 4), synthetic_order(17, 4)
        self.assertEqual(one.observe(), two.observe())
        self.assertEqual(one.observe().problem.edges, synthetic_order(17, 5).observe().problem.edges)
        for action in [Action("inspect", "A"), Action("ask"), None]:
            if one.observe().outcome is not None:
                break
            if action is None or action in one.observe().actions():
                self.assertEqual(one.step(action), two.step(action))


if __name__ == "__main__":
    unittest.main()
