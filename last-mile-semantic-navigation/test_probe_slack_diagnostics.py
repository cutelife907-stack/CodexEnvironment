"""Controlled positive and negative fixtures, not performance claims."""

from dataclasses import replace
import unittest

from probe_slack_diagnostics import ProbeState, choose_probe, shortest_times


def evaluator(state, legitimate, reserve):
    # This evaluator is the only layer with the legitimate entrance.
    visited = []
    while (step := choose_probe(state, reserve_backup=reserve)) is not None:
        when = state.time + shortest_times(state.edges, state.position)[step] + state.scan_cost
        found = step == legitimate
        visited.append((step, when, found))
        if found:
            return ("correct", when + state.service_cost, visited)
        state = replace(state, time=when, position=step,
                        candidates=tuple(x for x in state.candidates if x != step))
    return ("abandon", state.time, visited)


class BackupSlackFixture(unittest.TestCase):
    def setUp(self):
        self.graph = ProbeState((("S", "A", 3), ("S", "B", 5),
                                 ("S", "C", 6), ("B", "C", 1)), ("A", "B", "C"), "S", 0, 9)

    def test_reserve_can_help_at_exact_deadline(self):
        self.assertEqual(evaluator(self.graph, "C", False), ("abandon", 4, [("A", 4, False)]))
        self.assertEqual(evaluator(self.graph, "C", True), ("correct", 9, [("B", 6, False), ("C", 8, True)]))

    def test_opposite_fixture_proves_no_dominance(self):
        self.assertEqual(evaluator(self.graph, "A", False), ("correct", 5, [("A", 4, True)]))
        self.assertEqual(evaluator(self.graph, "A", True), ("abandon", 8, [("B", 6, False), ("C", 8, False)]))

    def test_no_pair_uses_nearest_and_no_possible_probe_is_explicit(self):
        self.assertEqual(choose_probe(replace(self.graph, deadline=8), reserve_backup=True), "A")
        self.assertIsNone(choose_probe(replace(self.graph, deadline=4), reserve_backup=True))

    def test_tie_uses_stable_id_and_truth_cannot_affect_first_action(self):
        tied = ProbeState((("S", "A", 2), ("S", "B", 2), ("A", "B", 1)), ("B", "A"), "S", 0, 6)
        self.assertEqual(choose_probe(tied, reserve_backup=True), "A")
        for reserve, expected in ((False, "A"), (True, "B")):
            for true in ("A", "B", "C", None):
                self.assertEqual(evaluator(self.graph, true, reserve)[2][0][0], expected)

    def test_reject_invalid_input(self):
        with self.assertRaises(ValueError):
            replace(self.graph, edges=(("S", "A", -3),))
        with self.assertRaises(ValueError):
            replace(self.graph, candidates=("A", "A"))
