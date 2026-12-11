# Public development certificates

These offline diagnostics use 32 previously inspected synthetic map families
(62 ordered raw edge draws, each in 8 strata, 496 equally weighted cases).
The stable selection label in the scripts identifies this public development
subset only: it is not a calibration or sealed-test partition. The diagnostics
contain no real order data, OSM extracts, or task-book materials. They do not
establish a method's performance outside this finite model.

The common development point is wrong delivery ≤ 0.07, query rate ≤ 0.45,
mean wait ≤ 0.67 ticks per order, and (for correct-rate optimization) on-time
submission coverage ≥ 0.50. Coverage counts both correct and wrong deliveries.
The coverage-only script maximizes coverage under the three resource caps, so
its result answers whether the fourth constraint can be met. Caps apply to the
overall weighted distribution, not to every stratum.

## Environment and execution

Run from `last-mile-semantic-navigation/`. The scripts import the adjacent
`simulator.py` and `map_families.py` and use no other project packages.
The diagnostics have separate optional dependencies; the core simulator has
no need for NumPy or SciPy. Tested with CPython 3.12.16, NumPy 2.3.5 and
SciPy 1.17.0 (bundled HiGHS). Do not run with `python -O`, which disables
audit assertions.

```sh
venv="$(mktemp -d)/venv"
python3 -m venv "$venv"
. "$venv/bin/activate"
python -m pip install -r dev_diagnostics/requirements.txt
python -B -m dev_diagnostics.maximize_coverage
python -B -m dev_diagnostics.maximize_correct
python -B -m dev_diagnostics.maximize_two_info_correct
for order in both ask-scan scan-ask; do
    ACTION_ORDER="$order" python -B -m dev_diagnostics.maximize_order_ablation
done
```

Default output is a summary on stdout. Optionally set `CERTIFICATE_FILE` to
a path in a temporary directory **outside the checkout** to generate the
per-case policy witness JSON; no input JSON is needed. For example:

```sh
out="$(mktemp -d)"
CERTIFICATE_FILE="$out/ask-scan.json" ACTION_ORDER=ask-scan \
    python -B -m dev_diagnostics.maximize_order_ablation
```

## Verification checkpoints

With the pinned dependencies, the development results were:

| Script / action space | Feasible witness (lower bound) | Certified upper bound |
| --- | ---: | ---: |
| Coverage, at most one info action | 0.5524756862 | 0.5524759190 |
| On-time correct, at most one info action | 0.4824757862 | 0.4824759190 |
| On-time correct, both orders | 0.5115673981 | 0.5115675392 |
| On-time correct, query then scan allowed, reverse prohibited | 0.5104692890 | 0.5104694300 |
| On-time correct, scan then query allowed, reverse prohibited | 0.4888506977 | 0.4888508323 |

One-info allows a scan **or** a query; the larger spaces allow one of each.
Either single action or no information action remains legal in every
ordering ablation. The larger-space optimizer and `ACTION_ORDER=both` must
agree. Solver choices among tied policies can change; treat rational
feasibility, a small primal/dual gap, and the independent belief-tree replay
as the certificate, not byte identity of an exported policy. A line labeled
`deterministic rounded` is an intermediate that can violate a cap; only the
later verified `det certificate` is a feasible deterministic witness. These
are class-specific development bounds, not baselines' empirical results or
a claim of generalization.

### Optional same-graph A*/Dijkstra diagnostic

Run locally from the project directory with an offline OSM 0.6 JSON response:

```bash
python3 -B -m dev_diagnostics.route_pair --input synthetic.json \
  --bbox S W N E --origin-node START_ID --target-node TARGET_ID
```

Both endpoints must be on the cleaned road graph. The command reuses the
conservative OSM window importer and existing integer millimetre conversion.
It does not change edge weights or default planning. Dijkstra and A* use the
same search implementation, with zero and certified geometric heuristics,
respectively. For the fixed destination, A* uses a local equirectangular
projection in millimetres scaled conservatively by the minimum
edge-weight/projected-length ratio (capped at one), then rounded down. The
command checks the actual integer heuristic for consistency against every
edge in both directions and checks that the destination heuristic is zero.
Those checks imply admissibility by summing along a path. A failed check
or all-zero projection is explicitly reported as zero fallback.

Each returned route is independently checked against source graph edge
weights. Equal-cost paths can differ. Path digests are keyed with a fresh,
discarded per-run key: compare them only within one report. They do not
expose raw node IDs or coordinates. Valid heap pops exclude stale entries
and include the destination when reached. Elapsed nanoseconds cover each
single search and path reconstruction, not graph loading, heuristic setup
or route verification. These are descriptive development diagnostics,
not benchmark timings or a speedup claim. No access or delivery legality
is inferred.
