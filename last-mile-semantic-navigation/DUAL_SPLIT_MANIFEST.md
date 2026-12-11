# Dual family leakage check

From this project directory, run `python3 -B dual_split_manifest.py existing-labels.json`.
This tool inspects a caller-provided label list. It never discovers
paraphrases, picks a map or creates a formal split. Use public or synthetic
labels only; do not include text, personal data or evaluator truth.
JSON keys: `rows` (list) and optional
`known_development_map_families` and `known_development_template_families`
(lists of distinct keys). Missing historical keys are not inferred.

Every row needs `case_id`, `pair_id`, `map_family`, `template_family`,
`rewrite_group`, `profile` (M1 or M2) and `split` (development,
calibration or holdout). Include one M1 and one M2 for each `pair_id`.
Prior to validation, an independent reviewer must group aliases or
mirror variants into a map family and related rewritten instruction
templates into a template family. The validator catches incorrect
rewrite-family labels only when the rewrite group is itself supplied.

Exit 0 means no conflicts in the supplied labels; exit 1 lists conflicts;
exit 2 rejects malformed input. The canonical SHA-256 values describe
only supplied label lists, not the underlying map data or experimental
protocol. Passing the check does not approve formal experiments.
