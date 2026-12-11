"""Fail-closed check of labels on caller-supplied development split manifests.

A successful check certifies only the supplied family labels. It does not
discover semantic paraphrases, assign splits, or open a sealed dataset.
"""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path

SCHEMA = "dual-key-split/1"
SPLITS = ("development", "calibration", "holdout")
PROFILES = ("M1", "M2")
FIELDS = frozenset(("case_id", "pair_id", "map_family", "template_family",
                    "rewrite_group", "profile", "split"))
ROOT = frozenset(("rows", "known_development_map_families", "known_development_template_families"))


def _valid_key(value):
    return isinstance(value, str) and bool(value) and value == value.strip()


def _hash(value):
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return sha256(encoded).hexdigest()


def _known(keys):
    if isinstance(keys, (str, bytes, dict)):
        raise ValueError("known development keys must be a list of distinct family keys")
    keys = tuple(keys)
    if not all(map(_valid_key, keys)) or len(set(keys)) != len(keys):
        raise ValueError("known development keys must be a list of distinct family keys")
    return sorted(keys)


def validate_manifest(rows, *, known_development_map_families=(), known_development_template_families=()):
    """Find both cross-split family collisions and broken M1/M2 pairing."""
    rows = tuple(rows)
    known_maps = _known(known_development_map_families)
    known_templates = _known(known_development_template_families)
    if not rows:
        raise ValueError("expected a nonempty existing manifest")
    maps, templates, rewrites, pairs = (defaultdict(list) for _ in range(4))
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or row.keys() != FIELDS or not all(map(_valid_key, row.values())):
            raise ValueError("manifest rows need seven nonempty labels")
        if row["case_id"] in seen:
            raise ValueError("manifest case_id must be unique")
        if row["split"] not in SPLITS or row["profile"] not in PROFILES:
            raise ValueError("unknown split or observation profile")
        seen.add(row["case_id"])
        for registry, field in ((maps, "map_family"), (templates, "template_family"),
                                (rewrites, "rewrite_group"), (pairs, "pair_id")):
            registry[row[field]].append(row)
    conflicts = []
    for registry, kind, previously_used in ((maps, "map_family", set(known_maps)),
                                              (templates, "template_family", set(known_templates))):
        for key, group in sorted(registry.items()):
            labels = {r["split"] for r in group}
            if key in previously_used:
                labels.add("development")
            if len(labels) > 1:
                conflicts.append(dict(kind=kind, key=key, splits=sorted(labels, key=SPLITS.index)))
    for key, group in sorted(rewrites.items()):
        aliases = sorted({r["template_family"] for r in group})
        if len(aliases) > 1:
            conflicts.append(dict(kind="rewrite_group", key=key, template_families=aliases))
    for key, group in sorted(pairs.items()):
        profiles = sorted(r["profile"] for r in group)
        inconsistent = [field for field in ("map_family", "template_family", "rewrite_group", "split")
                        if len({r[field] for r in group}) > 1]
        if profiles != list(PROFILES) or inconsistent:
            conflicts.append(dict(kind="paired_mask", key=key, profiles=profiles,
                                  inconsistent_fields=inconsistent))
    return dict(schema=SCHEMA, ok=not conflicts, rows=len(rows),
                map_family_count=len(maps), template_family_count=len(templates),
                known_development_map_count=len(known_maps),
                known_development_template_count=len(known_templates),
                manifest_sha256=_hash(dict(schema=SCHEMA, rows=sorted(rows, key=lambda r: r["case_id"]))),
                known_development_map_sha256=_hash(known_maps),
                known_development_template_sha256=_hash(known_templates), conflicts=conflicts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="existing local JSON manifest; does not assign cases")
    args = parser.parse_args()
    try:
        data = json.loads(args.input.read_text(encoding="utf-8"))
        if (not isinstance(data, dict) or "rows" not in data or not set(data) <= ROOT
                or any(not isinstance(v, list) for v in data.values())):
            raise ValueError("manifest must be a rows list with optional known development key lists")
        result = validate_manifest(**data)
    except (OSError, TypeError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, sort_keys=True, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["ok"] else 1)


if __name__ == "__main__":
    main()
