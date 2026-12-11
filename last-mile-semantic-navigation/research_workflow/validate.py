"""Read-only structure check for a single research handoff declaration."""

import argparse
import json
import re
import sys
from pathlib import Path


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _items(value):
    return isinstance(value, list) and bool(value) and all(map(_text, value))


def _sha256(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _same_actor(author, reviewer):
    return author.strip().casefold() == reviewer.strip().casefold()


def validate(record):
    """Return structural errors; never dispatch, write, or authorize anything."""
    if not isinstance(record, dict):
        return ["Record must be a JSON object."]
    errors = []
    if type(record.get("schema_version")) is not int or record["schema_version"] != 1:
        errors.append("schema_version must be 1.")
    for name in ("task_id", "input_version", "author"):
        if not _text(record.get(name)):
            errors.append(f"{name} must be non-empty text.")
    for name in ("evidence", "limitations", "acceptance"):
        if not _items(record.get(name)):
            errors.append(f"{name} must be a non-empty list of non-empty text items.")

    state = record.get("project_state", "PAUSED")
    if state not in ("PAUSED", "RUNNING"):
        errors.append("project_state must be PAUSED or RUNNING.")
    action = record.get("action")
    stage = record.get("stage")
    if action == "maintenance":
        if stage != "maintenance":
            errors.append("Maintenance actions may only declare the maintenance stage.")
        if record.get("maintenance_scope") not in ("preservation", "architecture_migration"):
            errors.append("Maintenance scope must be preservation or architecture_migration.")
    elif action in ("schedule_research", "submit_research"):
        if stage not in ("development", "formal"):
            errors.append("Research actions must declare development or formal stage.")
        if state != "RUNNING":
            errors.append("Project is not explicitly RUNNING; research action rejected.")
    else:
        errors.append("Unknown action.")

    if stage == "formal":
        if record.get("data_kind") not in ("formal_independent",):
            errors.append("Formal stage rejects synthetic examples, development data and unknown data kinds.")
        if record.get("formal_authorized") is not True:
            errors.append("Formal authorization must be explicitly declared true.")
        if not _text(record.get("authorization_ref")):
            errors.append("authorization_ref must cite the gate decision.")
        if not _text(record.get("preregistration_id")):
            errors.append("preregistration_id must be non-empty text.")
        if not _sha256(record.get("freeze_sha256")):
            errors.append("freeze_sha256 must be 64 lowercase hexadecimal characters.")
        author, reviewer = record.get("author"), record.get("reviewer")
        if not (_text(author) and _text(reviewer)) or _same_actor(author, reviewer):
            errors.append("Formal review must name a reviewer distinct from the author.")
        split = record.get("dual_split_acceptance")
        if not isinstance(split, dict):
            errors.append("dual_split_acceptance must record both map and template axes.")
        else:
            if not _sha256(split.get("manifest_sha256")):
                errors.append("dual_split_acceptance.manifest_sha256 must be a SHA-256 digest.")
            for axis in ("map_family", "instruction_template"):
                check = split.get(axis)
                if (not isinstance(check, dict)
                        or check.get("accepted") is not True
                        or not _text(check.get("evidence_ref"))):
                    errors.append(f"Dual-split acceptance requires accepted {axis} with evidence_ref.")
    return errors


def _no_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON field: {key}")
        result[key] = value
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path)
    args = parser.parse_args(argv)
    try:
        with args.record.open(encoding="utf-8") as source:
            record = json.load(source, object_pairs_hook=_no_duplicate_keys)
    except (ValueError, OSError) as error:
        print(f"Invalid input: {error}", file=sys.stderr)
        return 2
    errors = validate(record)
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 1
    print("Structure check passed. No verification, authorization, or dispatch was performed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
