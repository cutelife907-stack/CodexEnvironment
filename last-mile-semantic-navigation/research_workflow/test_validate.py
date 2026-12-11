import json
import subprocess
import sys
import unittest
from pathlib import Path

from research_workflow.validate import validate


ROOT = Path(__file__).resolve().parent
SAMPLE = ROOT / "example_maintenance.json"


def maintenance():
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


def formal():
    # Structurally valid declaration, not evidence of a real formal dataset.
    result = maintenance()
    del result["maintenance_scope"]
    result.update(
        project_state="RUNNING", action="submit_research", stage="formal",
        data_kind="formal_independent", formal_authorized=True,
        authorization_ref="DEMO-G3-DECISION", preregistration_id="DEMO-REG",
        freeze_sha256="a" * 64, reviewer="different-reviewer",
        dual_split_acceptance={
            "manifest_sha256": "b" * 64,
            "map_family": {"accepted": True, "evidence_ref": "DEMO-Map"},
            "instruction_template": {"accepted": True, "evidence_ref": "DEMO-Template"},
        },
    )
    return result


class WorkflowTests(unittest.TestCase):
    def test_maintenance_works_in_pause_and_by_default(self):
        record = maintenance()
        self.assertEqual(validate(record), [])
        del record["project_state"]
        self.assertEqual(validate(record), [])

    def test_pause_rejects_schedule_submit_and_unknown_state(self):
        for action in ("schedule_research", "submit_research"):
            for state in (None, "PAUSED", "unknown"):
                record = dict(formal(), action=action)
                if state is None:
                    del record["project_state"]
                else:
                    record["project_state"] = state
                self.assertTrue(any("explicitly RUNNING" in e for e in validate(record)))

    def test_maintenance_cannot_bypass_research_gate(self):
        self.assertTrue(validate(dict(formal(), action="maintenance")))
        self.assertTrue(validate(dict(maintenance(), maintenance_scope="dispatch")))

    def test_incomplete_schema_rejected(self):
        for record in (None, [], {}, dict(maintenance(), schema_version=True),
                       dict(maintenance(), input_version=" "), dict(maintenance(), evidence=[]),
                       dict(maintenance(), limitations=[None]), dict(maintenance(), acceptance="pass")):
            self.assertTrue(validate(record))

    def test_independent_declaration_passes_structure_only(self):
        self.assertEqual(validate(formal()), [])

    def test_unregistered_formal_rejected(self):
        record = formal()
        del record["preregistration_id"]
        self.assertTrue(any("preregistration_id" in e for e in validate(record)))

    def test_self_review_normalizes_whitespace_and_case(self):
        record = formal()
        record["reviewer"] = " EXAMPLE-COORDINATOR "
        self.assertTrue(any("reviewer distinct" in e for e in validate(record)))

    def test_synthetic_or_development_data_not_formal(self):
        for kind in ("synthetic_example", "development", None):
            self.assertTrue(any("synthetic" in e for e in validate(dict(formal(), data_kind=kind))))

    def test_both_axes_and_frozen_hash_required(self):
        record = formal()
        record["freeze_sha256"] = "bad-digest"
        del record["dual_split_acceptance"]["instruction_template"]
        errors = validate(record)
        self.assertTrue(any("freeze_sha256" in e for e in errors))
        self.assertTrue(any("instruction_template" in e for e in errors))

    def test_authorization_is_explicit_boolean_with_ref(self):
        record = dict(formal(), formal_authorized="true", authorization_ref="")
        errors = validate(record)
        self.assertTrue(any("explicitly declared" in e for e in errors))
        self.assertTrue(any("authorization_ref" in e for e in errors))

    def test_cli_example(self):
        result = subprocess.run(
            [sys.executable, "-B", "-m", "research_workflow.validate", str(SAMPLE)],
            cwd=ROOT.parent, capture_output=True, check=False, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("No verification, authorization, or dispatch", result.stdout)
