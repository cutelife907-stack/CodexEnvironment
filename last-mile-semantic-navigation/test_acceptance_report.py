import csv
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree

from acceptance_check import read_config
from acceptance_report import NA, aggregate, collect, export


class AcceptanceReportTests(unittest.TestCase):
    def test_actual_replay_has_five_plans_and_one_correct_no_solution(self):
        cells, orders, steps = collect(read_config())
        self.assertEqual([r["cell"] for r in cells],
                         ["I1-M1", "I1-M2", "I2-M1", "I2-M2", "I3-M1", "I3-M2"])
        self.assertEqual(len(orders), 10)
        self.assertEqual([r["total_distance"] for r in cells], [3, 5, 12, 26, 15, 13])
        self.assertEqual([r["survey_distance"] for r in cells], [0, 4, 0, 16, 0, 13])
        self.assertEqual([r["total_clock"] for r in cells], [4, 7, 14, 30, 17, 15])
        self.assertEqual(cells[4]["observed_task_sequence"], "2;1")
        missing = cells[-1]
        self.assertEqual((missing["start_truth_feasible"], missing["planning_truth_feasible"]), (1, 0))
        self.assertEqual((missing["sequence_score"], missing["no_solution_report_score"]), (NA, 1))
        self.assertEqual(missing["replay_status"], "no_feasible_schedule")
        self.assertEqual([r["scored_outcome"] for r in orders if r["cell"] == missing["cell"]],
                         ["not_attempted", "not_attempted"])
        self.assertEqual(sum(e["distance"] for e in steps), 74)
        combined, complete, missing = aggregate(cells)
        self.assertEqual((combined["addresses_correct"], combined["correct"], combined["not_attempted"]),
                         (10, 8, 2))
        self.assertEqual((combined["sequence_correct"], combined["sequence_feasible_denom"]), (5, 5))
        self.assertEqual((combined["no_solution_report_correct"], combined["no_solution_denom"]), (1, 1))
        self.assertEqual((combined["cell_fully_completed"], combined["sample_cells"]), (5, 6))
        self.assertEqual((complete["task_completion_rate"], missing["task_completion_rate"]),
                         ("1.000000", "0.600000"))

    def test_cli_artifact_equivalence_and_svg_terminal(self):
        with TemporaryDirectory() as cache:
            target = Path(cache) / "acceptance"
            self.assertEqual(export(target, read_config())[0]["total_distance"], 74)
            with (target / "summary.csv").open(encoding="utf-8", newline="") as f:
                summary = list(csv.DictReader(f))[0]
            with (target / "steps.csv").open(encoding="utf-8", newline="") as f:
                steps = list(csv.DictReader(f))
            self.assertEqual(sum(int(row["distance"]) for row in steps), int(summary["total_distance"]))
            self.assertEqual(sum(int(row["ticks"]) for row in steps), int(summary["total_clock"]))
            self.assertEqual(summary["task_completion_rate"], "0.800000")
            svg = ElementTree.parse(target / "replay_distance.svg").getroot()
            svg_text = " ".join(svg.itertext())
            self.assertIn("n=6 cells", svg_text)
            self.assertIn("13 units | 0/2 correct | no_feasible_schedule", svg_text)

    def test_failed_parse_is_not_an_inferred_planning_terminal(self):
        cfg = read_config()
        cfg["instruction_cases"][0]["instruction"] = "未知地址"
        cells, orders, _ = collect(cfg)
        bad = cells[0]
        self.assertEqual((bad["instruction_parse_correct"], bad["replay_status"]), (0, "parse_error"))
        self.assertEqual((bad["planning_truth_feasible"], bad["sequence_score"]), (NA, NA))
        self.assertEqual((bad["no_solution_report_score"], bad["total_distance"]), (NA, 0))
        self.assertEqual(orders[0]["scored_outcome"], "not_attempted")
