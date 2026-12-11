import itertools
import unittest

from acceptance_check import read_config, view
from route_replay import DeliveryEvaluator, TraceClock, execute, replay, route
from semantic_stages import Task, greedy_order, parse_instruction


class RouteReplayTests(unittest.TestCase):
    def setUp(self):
        self.config = read_config()

    def test_shortest_path_cost_agreement_and_nonmetric_fallback(self):
        for profile in ("M1", "M2"):
            graph = view(self.config, profile)
            for start, finish in itertools.product(graph["xy"], repeat=2):
                a, d = route(graph, start, finish), route(graph, start, finish, "dijkstra")
                self.assertIsNotNone(a)
                self.assertEqual((a.cost, a.heuristic, d.heuristic), (d.cost, "euclidean", "zero"))
        graph = {"xy": {"S": [0,0], "A": [10,0], "B": [0,10]},
                 "edges": [["S","A",1], ["A","B",1], ["S","B",3]]}
        a = route(graph, "S", "B")
        self.assertEqual((a.nodes, a.cost, a.heuristic), (("S","A","B"), 2, "zero"))
        graph["edges"] = [["S","A",1]]
        self.assertIsNone(route(graph, "S", "B"))

    def test_i1_m1_has_executed_single_order(self):
        result = replay(self.config, "I1", "M1")
        self.assertEqual(result.status, "executed")
        self.assertEqual((result.total_clock, result.total_distance, result.survey_clock), (4, 3, 0))
        self.assertEqual([(e.to_node, e.clock, e.outcome) for e in result.events],
                         [("N", 2, None), ("E_NEAR", 3, None), ("E_NEAR", 4, "correct")])

    def test_i2_m2_replays_discovery_driving_and_actual_delivery(self):
        result = replay(self.config, "I2", "M2")
        self.assertEqual(result, replay(self.config, "I2", "M2"))
        self.assertEqual(result.status, "executed")
        self.assertEqual((result.survey_clock, result.survey_distance), (18, 16))
        self.assertEqual((result.delivery_clock, result.delivery_distance), (12, 10))
        self.assertEqual((result.total_clock, result.total_distance), (30, 26))
        self.assertEqual([(s.order, s.clock, s.outcome) for s in result.events
                          if s.kind == "delivery_service"], [("2", 20, "correct"), ("1", 30, "correct")])
        self.assertEqual(sum(s.ticks for s in result.events), result.total_clock)
        self.assertEqual(sum(s.distance for s in result.events), result.total_distance)
        hidden = set(self.config["evaluator_truth"]["entrance_xy"])
        self.assertTrue(all(not ({e.from_node,e.to_node} & hidden) for e in result.events))

    def test_execution_settles_wrong_timeout_and_multiple_legal_entrances(self):
        truth = self.config["evaluator_truth"]
        actual = DeliveryEvaluator(truth)
        self.assertEqual(actual.settle("虚构青禾楼", (2,1), 4, 4), "correct")
        self.assertEqual(actual.settle("虚构青禾楼", (1,5), 4, 4), "wrong")
        self.assertEqual(actual.settle("虚构青禾楼", (2,1), 5, 4), "timeout")
        truth["entrance_xy"]["E_ALT"] = [1, 1]
        truth["legal_entrances"]["虚构青禾楼"].append("E_ALT")
        self.assertEqual(DeliveryEvaluator(truth).settle("虚构青禾楼", (1,1), 4, 4), "correct")

        g = view(self.config, "M1")
        addresses = parse_instruction(self.config["instruction_cases"][2]["instruction"])
        tasks = [Task(str(i), a, 1) for i, a in enumerate(addresses, 1)]
        plan = greedy_order(g, tasks)  # deliberate nearest-first counterexample
        clock = TraceClock(g["start"])
        execute(g, plan, {t.id: (t.address, t.address.latest_delivery, t.service) for t in tasks},
                actual, clock)
        self.assertEqual([(s.clock, s.outcome) for s in clock.events if s.kind == "delivery_service"],
                         [(4, "correct"), (14, "timeout")])

    def test_survey_failure_is_not_a_fake_delivery(self):
        limited = replay(self.config, "I2", "M2", max_probes=0)
        self.assertEqual((limited.status, limited.delivery_clock, limited.events),
                         ("probe_limit", 0, ()))
        infeasible = replay(self.config, "I3", "M2")
        self.assertEqual((infeasible.status, infeasible.delivery_clock),
                         ("no_feasible_schedule", 0))


if __name__ == "__main__":
    unittest.main()
