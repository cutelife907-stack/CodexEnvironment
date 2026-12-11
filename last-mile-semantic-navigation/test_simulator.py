import unittest
from dataclasses import FrozenInstanceError, fields, replace
from random import Random
from unittest.mock import Mock, patch

from baseline_policies import BudgetGreedy, FixedThreshold
from double_info_policy import DoubleInformation
from dev_diagnostics.opportunity_gap_decomposition import tree_for

from simulator import (
    A, B, MASKS, QUERY_B, QUERY_L, QUERY_Q, Action, Environment, Observation,
    Problem, QueryModel, answered, detection_fixture, synthetic_order, unanswered,
)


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


class QueryModelTests(unittest.TestCase):
    def env(self, model, *, deadline=4, delay=2, reply="A"):
        problem = Problem((2, 3, 2), "missing", "low", deadline, query_model=model)
        return Environment(problem, A, 12, delay, reply)

    def test_config_is_public_but_immutable(self):
        obs = self.env(QUERY_L).observe()
        self.assertIs(obs.problem.query_model, QUERY_L)
        with self.assertRaises(FrozenInstanceError):
            obs.problem.query_model.wait_limit = 2
        with self.assertRaises(ValueError):
            QueryModel(delays_in=[.60, .20, .10, .10])
        with self.assertRaises(ValueError):
            QueryModel(reply_weights=([.85, .05, .10],) + QUERY_B.reply_weights[1:])

    def test_early_release_can_deliver_exactly_on_deadline(self):
        env = self.env(QUERY_B, delay=1)
        first = env.step(Action("ask"))
        self.assertEqual((first.time, first.event.reply, first.wait_ticks), (1, "A", 1))
        self.assertIn(Action("deliver", "A"), first.actions())
        self.assertNotIn(Action("deliver", "B"), first.actions())
        delivered = env.step(Action("deliver", "A"))
        self.assertEqual((delivered.time, delivered.outcome), (4, "correct"))
        late = self.env(QUERY_B).step(Action("ask"))
        self.assertEqual((late.time, late.event.reply), (2, "A"))
        self.assertNotIn(Action("deliver", "A"), late.actions())

    def test_l_merges_second_delay_and_not_third_or_none(self):
        self.assertEqual(tuple(QUERY_L.effective_delay(d) for d in (1, 2, 3, None)), (1, 1, 3, None))
        for delay in (1, 2, 3, None):
            with self.subTest(delay=delay):
                env = self.env(QUERY_L, delay=delay)
                view = env.step(Action("ask"))
                pri = view.problem.prior
                self.assertEqual((view.time, view.wait_ticks), (1, 1))
                if delay in (1, 2):
                    self.assertEqual(view.event.reply, "A")
                    self.assertAlmostEqual(view.posterior[-1], .010 / .296)
                    self.assertEqual(view.posterior, answered(pri, 1, "A", query_model=QUERY_L))
                    self.assertEqual(env.step(Action("deliver", "A")).outcome, "correct")
                else:
                    self.assertIsNone(view.event.reply)
                    self.assertAlmostEqual(view.posterior[-1], .5)
                    self.assertEqual(view.posterior, unanswered(pri, 1, query_model=QUERY_L))

    def test_reply_at_deadline_is_observed_but_cannot_release_an_action(self):
        for model in (QUERY_B, QUERY_L):
            with self.subTest(model=model):
                env = self.env(model, delay=1)
                self.assertEqual(env.step(Action("inspect", "A")).time, 3)
                final = env.step(Action("ask"))
                self.assertEqual((final.time, final.event.reply, final.outcome), (4, "A", "timeout"))
                self.assertEqual(final.actions(), ())

    def test_q_error_mass_halved_by_legal_reply_set(self):
        self.assertEqual(QUERY_Q.reply_weights, (
            (.925, .025, .05), (.025, .925, .05), (.475, .475, .05), (.05, .05, .90),
        ))
        legal_indices = ({0}, {1}, {0, 1}, {2})
        for mask, orig, tuned, legal in zip(MASKS, QUERY_B.reply_weights, QUERY_Q.reply_weights, legal_indices):
            with self.subTest(mask=mask):
                self.assertAlmostEqual(sum(p for i, p in enumerate(tuned) if i not in legal),
                                       .5 * sum(p for i, p in enumerate(orig) if i not in legal))
        view = self.env(QUERY_Q, delay=1).step(Action("ask"))
        self.assertEqual(view.posterior, answered(view.problem.prior, 1, "A", query_model=QUERY_Q))
        self.assertAlmostEqual(view.posterior[-1], .0025 / (.19425 + .0045 + .0285 + .0025))

    def test_baseline_solvers_fail_closed_on_non_b_query_models(self):
        double = DoubleInformation()
        solvers = (BudgetGreedy(), FixedThreshold(), double, double.plan, double.action_values)
        for model in (QUERY_Q, QUERY_L):
            for solver in solvers:
                env = self.env(model)
                for view in (env.observe(), env.step(Action("abandon"))):
                    with self.subTest(model=model, solver=solver, outcome=view.outcome):
                        with self.assertRaisesRegex(ValueError, "only supports.*QUERY_B"):
                            solver(view)
            with self.assertRaisesRegex(ValueError, "only supports.*QUERY_B"):
                tree_for(self.env(model).observe().problem)

    def test_named_q_corrects_only_baseline_errors_and_keeps_latent_delay(self):
        cases = (
            # mask, original reply, legal corrected reply(s)
            (A, "A", ("A",)), (B, "B", ("B",)),
            (A | B, "A", ("A",)), (A | B, "B", ("B",)),
            (0, "neither", ("neither",)),
            (A, "B", ("A",)), (A, "neither", ("A",)),
            (B, "A", ("B",)), (B, "neither", ("B",)),
            (A | B, "neither", ("A", "B")),
            (0, "A", ("neither",)), (0, "B", ("neither",)),
        )
        for mask, original, repaired in cases:
            for coin in (.49, .5):
                for legitimate in repaired:
                    with self.subTest(mask=mask, original=original, coin=coin, chosen=legitimate):
                        correction = Mock()
                        correction.random.return_value = coin
                        redistribution = Mock()
                        redistribution.choice.return_value = legitimate

                        def keyed_rng(*parts):
                            return {"query-q-correct": correction,
                                    "query-q-redistribute": redistribution}.get(parts[-1], Random(0))

                        with patch("simulator._rng", side_effect=keyed_rng) as rng:
                            with patch("simulator._draw", side_effect=[mask, 2, original]) as draw:
                                env = synthetic_order(17, 9, query_model=QUERY_Q)
                        event = env.step(Action("ask")).event
                        self.assertEqual(event.reply, legitimate if coin < .5 else original)
                        self.assertEqual((event.time, event.waited), (2, 2))
                        self.assertEqual(draw.call_args.args[2], QUERY_B.reply_weights[MASKS.index(mask)])
                        if original in repaired:
                            correction.random.assert_not_called()
                        else:
                            rng.assert_any_call(17, 9, "query-q-correct")
                            correction.random.assert_called_once_with()
                        if coin < .5 and len(repaired) == 2:
                            rng.assert_any_call(17, 9, "query-q-redistribute")
                            redistribution.choice.assert_called_once_with(("A", "B"))
                        else:
                            redistribution.choice.assert_not_called()

    def test_custom_model_uses_its_own_cdf_not_named_q_coupling(self):
        custom = replace(QUERY_Q)
        with patch("simulator._paired_q_reply") as paired:
            with patch("simulator._draw", side_effect=[A, 1, "A"]) as draw:
                env = synthetic_order(17, 9, query_model=custom)
        self.assertEqual(env.step(Action("ask")).event.reply, "A")
        self.assertEqual(draw.call_args.args[2], custom.reply_weights[0])
        paired.assert_not_called()

    def test_synthetic_draw_preserves_default_and_reuses_latent_l_draw(self):
        baseline = synthetic_order(17, 9).step(Action("ask"))
        self.assertEqual((baseline.time, baseline.event.reply), (2, "neither"))
        self.assertEqual(baseline, synthetic_order(17, 9, query_model=QUERY_B).step(Action("ask")))
        variant = synthetic_order(17, 9, query_model=QUERY_L).step(Action("ask"))
        self.assertEqual((variant.time, variant.event.reply), (1, "neither"))
        self.assertEqual(baseline.problem.edges, variant.problem.edges)
        self.assertEqual(baseline.problem.prior, variant.problem.prior)
        early = self.env(QUERY_B, delay=1).step(Action("ask"))
        self.assertEqual(early.posterior, answered(early.problem.prior, 1, "A"))
        self.assertAlmostEqual(early.posterior[-1], .02277904328)


if __name__ == "__main__":
    unittest.main()
