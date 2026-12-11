# Offline paired replay of a public map window

One fictitious order and the same node-connected pedestrian graph are used for
both observation profiles. M1 sees mapped entrance markers; M2 sees the
identical road and building layers without markers. With the historical/default
`outline-proximity` method, M2 probe candidates are existing road nodes at
most 2 m from the continuous public outline; the algorithm never
creates a connector or receives a list of legal doors. The evaluator gives an
idealized positive/negative observation only after the policy reaches a candidate
and spends 4 s probing. A handoff takes 5 s and requires an evaluator-designated
door and completion at or before the limit. Simulated travel is 1.2 m/s, with a
maximum of four probes; the same case is run at 60 s and 45 s, not treated as two
independent orders. The 45 s rule prechecks whether finishing can fit and logs a
deadline failure with zero travel if the first probe cannot possibly fit.

## Reproduce

From the project directory, use Python 3.12; only standard library and the
project's existing OSM and routing modules are needed:

```sh
python -B -m unittest dev_diagnostics.test_paired_public_map_replay
python -B -m dev_diagnostics.paired_public_map_replay \
  --input /path/to/local-osm-map.json --bbox SOUTH WEST NORTH EAST \
  --public-building-way PUBLIC_BUILDING_ID --origin-node PUBLIC_ANCHOR_ID \
  --eval-entrance VERIFIED_PUBLIC_DOOR_1 VERIFIED_PUBLIC_DOOR_2
```

Alternatively use `--input -` (the default) and pipe the JSON. Acquire and
verify a small OSM map window separately. Do not treat the current snapshot as
immutable: record the raw SHA-256 and source object versions, then compare
results only when the input identity matches. The code prints anonymous door
labels and path hashes rather than raw coordinate arrays or OSM node lists.

### Opt-in discrete perimeter sampling (I1 only)

Use the same CLI with `--m2-method perimeter-sampling`. Optionally pass
`--sample-spacing-m 2` (default: 2 m). This fixed, preselected default matches
the 2 m snap radius in scale; the maximum along-ring gap between neighboring
samples is 2 m. It was not fit to replay outcomes. Change the spacing only as
an explicit development input, not from the replay's observed result.

The importer supplies a closed ring. Starting from the lexicographically
smallest (lat, lon) vertex, choose the lexicographically smaller traversal
direction and interpolate at arc lengths 0, spacing, 2 × spacing, … strictly
before closure in a local planar projection. The perimeter sample is not a
road or an entrance. Each sample may nominate its nearest original road node
within 2 m in the origin's connected component (exact ties: lower numeric
node ID); discard unmatched samples and keep only the earliest nomination
of any repeated node. A missing outline or no eligible nodes yields no
candidate, never a fallback to continuous proximity. Routing and travel
still use existing road edges only. This is a local metric approximation;
neither a snap nor a positive synthetic probe verifies physical access.

The output's M2 candidate trace relates sample index and arc length to a
run-local candidate token and snap offset. Walk and subsequent probe events
refer to the same token. Neither the trace nor these events include raw IDs
or coordinates. As in legacy reports, input/path hashes and aggregate metrics
remain; the output is not a claim of resistance to linkage given source data.

Reproduce with the fabricated fixture and the actual CLI (no real map needed):

```sh
python -B -m unittest -v dev_diagnostics.test_perimeter_sampling
```

The fixture tests a negative probe after walking 4 m and a positive probe
after walking another 5 m. An even closer disconnected node is ineligible.
On the identical graph and with the same 2 m threshold, the coarse 10 m
sampling case can only probe the first node, while continuous proximity
also nominates the second. These are deterministic interface checks,
not a policy-performance comparison. I2/I3 retain their legacy continuous
proximity method; no historical run configuration or result has been rerun
or changed.

## Recorded development run (anonymous, legacy outline proximity)

The OSM-based map had 191 road nodes, 207 segments and one approved public
building outline. The two evaluator doors were 43.877 m and 216.220 m from
the origin, respectively; both observation profiles used the same graph.

| Limit | Profile | Outcome | End (s) | Travel (m) | Probes |
|---:|:---|:---|---:|---:|---:|
| 60 s | M1 | Correct | 41.564167 | 43.877 | 0 |
| 60 s | M2 | Correct, same door and route as M1 | 45.564167 | 43.877 | 1 |
| 45 s | M1 | Correct, same route | 41.564167 | 43.877 | 0 |
| 45 s | M2 | No feasible probe plus handoff before cutoff | 45.000000 | 0 | 0 |

M2's four reachable geometry-based candidates were 43.877, 127.478, 211.013
and 216.220 m from the origin. Under this M2 policy a positive probe is
required before handoff. Even its first candidate gives a lower bound of
43.877 / 1.2 + 4 + 5 = 45.564167 s. The 45 s case did **not** actually reach
a candidate: it had zero travel and zero probes. The nearer legal door was
first in M2's distance ranking. This single public-map case demonstrates map
input and terminal accounting, not accuracy in the wild, actual probe sensor
performance or legal permission to operate a robot. No real orders, map bytes,
geometries or route coordinate lists are included. Map data attribution:
[© OpenStreetMap contributors](https://www.openstreetmap.org/copyright).

### Explicit Chinese simulation instruction

The I1 CLI defaults now pass the two Chinese fixture sentences through the
same strict address parser used in the synthetic delivery pipeline. There is
no user address inference. Add `--instruction '虚构青禾楼1单元2层，最迟第45秒完成。'`
to the same command to replay just the 45-second deadline. The fixture
interprets integer deadline values as simulation seconds; legacy 拍 wording
is accepted on that same time scale. Unit and floor are parsed fields, not
indoor navigation destinations.

### Opt-in fictional handoff markers (developer fixtures only)

The single-order replay (I1) accepts `--simulated-handoff-markers NODE [NODE ...]`
for the selected building. The two-order replay (I2/I3) accepts
`--simulated-handoff-markers NODE_A NODE_B` in the same order as
`--public-building A B`. This means **real OSM road network + fictional handoff
nodes**, not physical entrances or access authorization. Use only explicit,
preselected fixture nodes; the option does not guess a node from the outline.

Each nominated node must already occur in the sanitized road graph, be reachable
from the origin on that graph, and be within the existing 2 m outline-proximity
limit of its assigned building. The assigned building must have a verified
outline. The overlay replaces M1's marker *choices* for those buildings without
adding graph nodes, segments, geometry, or OSM entrance tags. In I2/I3 both the
visible replay and exact M1 schedule search use the same fictional choices. The
legacy real-marker checks, including the exact polygon-vertex check in I2/I3,
are unchanged when the option is omitted.

M2 sees none of the overlay, retains the chosen candidate method, and uses the
same graph and deadlines. Both profiles are scored against the separate,
unchanged `--eval-entrance` input. In overlay-mode fixtures those evaluator
arguments represent synthetic delivery truth, not a statement about real-world
entrances. A nomination need not match that truth and can therefore be scored
wrong. Only opted-in JSON includes `"simulated_handoff_markers": true`; it does
not emit the nominated raw node IDs or coordinates.
