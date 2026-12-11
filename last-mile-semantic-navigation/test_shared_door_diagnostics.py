from fractions import Fraction
import unittest

from shared_door_diagnostics import door_instance_fixture, feasible_schedules, ordering_fixture


class SharedDoorFixtureTests(unittest.TestCase):
    def test_same_observation_turnaround_changes_best_first_building(self):
        r = ordering_fixture()
        self.assertEqual(r["adaptive"], (((("A1", "B", "A2"), (3, 8, 13)),
                                           (("B", "A1", "A2"), (5, 8, 9))), Fraction(3)))
        self.assertEqual([len(s) for s, _ in r["A"][0]], [3, 2])
        self.assertEqual([len(s) for s, _ in r["B"][0]], [2, 3])
        self.assertEqual((r["A"][1], r["B"][1]), (Fraction(5, 2), Fraction(5, 2)))

    def test_copying_independent_building_side_is_not_independent_inference(self):
        r = door_instance_fixture()
        self.assertEqual(r["feasible_attempts"], (("west",), ("east",)))
        self.assertEqual(r["independent_correct"], Fraction(9, 10))
        self.assertEqual(r["mis_scoped_correct"], Fraction(1, 2))
        self.assertEqual(r["wrong_delivery"], 0)

    def test_invalid_observation_or_constraint(self):
        with self.assertRaises(ValueError):
            feasible_schedules("middle")
        with self.assertRaises(ValueError):
            feasible_schedules("west", fixed_first_building="C")
