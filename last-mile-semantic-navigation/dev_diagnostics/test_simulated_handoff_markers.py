"""Opt-in fictional handoff overlay, tested exclusively on artificial maps."""

from copy import deepcopy
import json
import subprocess
import sys
import unittest

from dev_diagnostics.paired_public_map_replay import (
    SIMULATED_MARKERS, as_graph, clean_input, public_replay, with_simulated_markers,
)
from dev_diagnostics.test_perimeter_sampling import fixture
from dev_diagnostics.test_two_order_public_map_replay import artificial_pair
from dev_diagnostics.two_order_public_map_replay import markers_for, replay_visible
from osm_window import load_bytes


class SimulatedHandoffMarkersTests(unittest.TestCase):
    def cli(self, pair, options=(), evaluator=None, check=True):
        base = (["--public-building", "100", "200"] if pair
                else ["--public-building-way", "100"])
        if evaluator is None:
            evaluator = ("3", "7") if pair else ("3",)
        return subprocess.run(
            [sys.executable, "-B", "-m", "dev_diagnostics." + (
                "two_order_public_map_replay" if pair else "paired_public_map_replay"),
             "--bbox", "-0.01", "-0.01", "0.01", "0.01", *base, "--origin-node", "1",
             "--eval-entrance", *evaluator, *options],
            input=artificial_pair() if pair else fixture(), text=True, capture_output=True, check=check,
        )

    def test_views_and_legacy_vertex_gate(self):
        window = load_bytes(clean_input(fixture(), 100), (-.01, -.01, .01, .01))
        m1, m2 = window.observe("M1"), window.observe("M2")
        untouched = deepcopy(m1)
        self.assertNotIn(m1["road_nodes"]["3"], m1["building_outlines"]["100"])
        self.assertEqual(markers_for(m1, "100"), set())
        overlay = with_simulated_markers(m1, {"100": ("3",)}, "1")
        self.assertEqual(markers_for(overlay, "100"), {"3"})
        self.assertEqual(m1, untouched)
        self.assertEqual({k: v for k, v in overlay.items() if k != SIMULATED_MARKERS}, m1)
        self.assertEqual(as_graph(overlay), as_graph(m2))
        self.assertNotIn(SIMULATED_MARKERS, m2)
        leaked = {**m2, SIMULATED_MARKERS: overlay[SIMULATED_MARKERS]}
        with self.assertRaisesRegex(AssertionError, "leaked"):
            public_replay(leaked, "100", "1", 60, None, None)
        with self.assertRaisesRegex(AssertionError, "leaked"):
            replay_visible(leaked, {"A": "100", "B": "200"}, "1", "I2", "near", None, None)
        with self.assertRaisesRegex(ValueError, "outline"):
            with_simulated_markers(m1, {"900006": ("3",)}, "1")

    def test_i1_real_cli_separates_simulated_marker_from_truth(self):
        method = ("--m2-method", "perimeter-sampling")
        legacy = json.loads(self.cli(False, method).stdout)
        simulated = json.loads(self.cli(False, (*method, "--simulated-handoff-markers", "2")).stdout)
        self.assertNotIn(SIMULATED_MARKERS, legacy)
        self.assertIs(simulated.pop(SIMULATED_MARKERS), True)
        for key in legacy.keys() - {"runs", "same_handoff_target_by_deadline"}:
            self.assertEqual(simulated[key], legacy[key], key)
        self.assertEqual([r for r in simulated["runs"] if r["profile"] == "M2"],
                         [r for r in legacy["runs"] if r["profile"] == "M2"])
        runs = [r for r in simulated["runs"] if r["profile"] == "M1"]
        self.assertEqual([r["outcome"] for r in runs], ["wrong", "wrong"])
        self.assertEqual([r["deadline_s"] for r in runs], [60, 45])
        self.assertTrue(all(r["anonymous_handoff_target"] is None for r in runs))

    def test_i2_i3_real_cli_uses_nonvertex_in_exact_and_visible_replays(self):
        method = ("--m2-method", "perimeter-sampling")
        baseline = json.loads(self.cli(True, method, ("3", "6")).stdout)
        options = (*method, "--simulated-handoff-markers", "3", "6")
        simulated = json.loads(self.cli(True, options, ("3", "6")).stdout)
        self.assertNotIn(SIMULATED_MARKERS, baseline)
        self.assertIs(simulated.pop(SIMULATED_MARKERS), True)
        for key in baseline.keys() - {"runs", "m1_exact_visible_search"}:
            self.assertEqual(simulated[key], baseline[key], key)
        m2 = lambda result: [r for r in result["runs"] if r["profile"] == "M2"]
        self.assertEqual(m2(simulated), m2(baseline))
        for scenario, possible in (("I2", 2), ("I3", 1)):
            exact = simulated["m1_exact_visible_search"][scenario]
            self.assertEqual(exact["enumerated_marked_sequences"], 2)
            self.assertEqual(exact["feasible_both"], possible)
        old_b = next(r["outcomes"][1] for r in baseline["runs"]
                     if r["profile"] == "M1" and r["scenario"] == "I2")
        self.assertEqual((old_b["order"], old_b["outcome"]), ("B", "wrong"))
        new_b = next(r["outcomes"][1] for r in simulated["runs"]
                     if r["profile"] == "M1" and r["scenario"] == "I2")
        self.assertEqual((new_b["order"], new_b["outcome"]), ("B", "correct"))

    def test_real_cli_rejects_invalid_nominations_without_echoing_raw_ids(self):
        for pair, nodes, error in (
            (False, ("900006",), "absent"),
            (False, ("1",), "proximity limit"),
            (False, ("4",), "unreachable"),
            (False, ("3", "3"), "distinct"),
            (True, ("3", "900006"), "absent"),
            (True, ("6", "3"), "proximity limit"),
        ):
            with self.subTest(pair=pair, nodes=nodes):
                bad = self.cli(pair, ("--simulated-handoff-markers", *nodes), check=False)
                self.assertEqual(bad.returncode, 2)
                self.assertEqual(bad.stdout, "")
                self.assertIn(error, bad.stderr)
                self.assertNotIn("900006", bad.stderr)
