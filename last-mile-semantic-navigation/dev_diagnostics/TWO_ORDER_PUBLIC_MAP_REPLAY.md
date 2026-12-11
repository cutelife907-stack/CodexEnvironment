# Two fictional orders on one public-map window

Run from the project directory with standard-library Python and the preceding
paired public-map replay module. Acquire a small map independently:

```sh
python -B -m dev_diagnostics.two_order_public_map_replay \
  --input /path/to/local-osm-map.json --bbox SOUTH WEST NORTH EAST \
  --public-building BUILDING_A BUILDING_B --origin-node PUBLIC_ANCHOR \
  --eval-entrance EVALUATOR_DOOR_A EVALUATOR_DOOR_B
python -B -m unittest dev_diagnostics.test_two_order_public_map_replay
```

Input defaults to stdin. Normal mode preserves outdoor linear ways, excludes
private/restricted/conditional ways, and includes just two whitelisted outlines
and their mapped main-door labels. Coordinates never create routing edges.
Use `--cleaned-input` only for a previously audited input of the same scope.
No map, coordinates, real order or robot-access authorization is included.

One fictional pair is parsed in I2 (both deadlines 500 s) and I3 (A 450 s,
B 220 s). One tick is one simulated second. Unit and floor are fictional
parser fields, not indoor paths. Travel speed 1.2 m/s; handoff 5 s. Scheduling
is either nearest public candidate or earliest deadline then nearest. M1
uses visible map markers. M2 uses the same graph and outlines without those
labels: it tries the closest untried existing road node within 2 m of the outline,
four probes at most; probing costs 4 s and only a positive evaluator observation
permits a handoff. The out-of-band evaluator uses one designated entrance per
building for this synthetic pair. Policy is given no evaluator entrance list.

A second order starts at the actual prior handoff location and clock. A rejected
action consumes neither travel nor probe time; the trace distinguishes actual
decision time from the candidate's hypothetical earliest completion. The
per-order rejection list includes all remaining reachable candidate bounds.
The observation channel is deterministic, idealized, and not empirically
calibrated.

## Optional discrete perimeter sampling

Add `--m2-method perimeter-sampling` to use the same sampler as the I1
replay for each order in I2 and I3. Sampling follows the public building
outline at 2 m intervals by default; optionally pass a positive finite
`--sample-spacing-m`. A sample can only nominate an existing road node
in the origin's reachable component and within the fixed 2 m snap gap.
Duplicate nominations retain the first sample and no nodes or edges are
added. Dispatch, deadlines, probe cap and evaluator behavior are unchanged.

Sampled M2 runs include `anonymous_candidate_trace` keyed by fictional
order. Each entry links its ring sample index to a run-local, order-scoped
candidate token. The same token on a walk and probe shows which candidate
was actually investigated; a nominated but rejected stop has no such
events. No raw node IDs or coordinates are printed. M1 and the default
`outline-proximity` mode keep their existing output. The CLI tests use
hand-built synthetic geometry; they are not a new real-map result.

## Anonymous fixed-window development result

The following historical result uses the default continuous
`outline-proximity` method, not discrete sampling.

The same graph has 422 road nodes and 467 links. Public candidates A/B are
2/1 in M1 and 4/3 in M2. Times below are seconds; travel is meters.

| Case | View | Rule | Actual handoff(s), in order | Travel | Probes |
|---|---|---|---|---:|---:|
| I2 | M1 | either | A 19.103333, B 234.796667 | 269.756 | 0 |
| I2 | M2 | either | A 23.103333, B 242.796667 | 269.756 | 2 |
| I3 | M1 | near | A 19.103333; no B | 16.924 | 0 |
| I3 | M1 | deadline | B 201.590000, A 417.283333 | 488.740 | 0 |
| I3 | M2 | near | A 23.103333; no B | 16.924 | 1 |
| I3 | M2 | deadline | B 205.590000; no A | 406.657 | 2 |

Under I3 near, B is rejected from A's handoff at 19.103333 s (M1)
or 23.103333 s (M2), with 200.896667 or 196.896667 s remaining. Its
earliest finish is 234.796667 or 242.796667 s, above 220 s. B travels zero.
Under I3 deadline-first M2, A starts at B's handoff at 205.590000 s
with 244.410000 s remaining. It walks 170.749 m and receives a negative probe.
At 351.880833 s even the nearest remaining candidate cannot finish probe
and handoff before 450 s. Remaining candidate distances are 123.957, 127.773
and 155.478 m, yielding bounds 464.178333, 467.358333 and 490.445833 s.
No rejected leg is walked. This local route choice is not a proof of M2
structural infeasibility.

Visible-only M1 exact enumeration checks both orders and all mapped door
choices: 4 total, all 4 feasible in I2, and only the 2 B→A choices in I3.
Min feasible travel is 269.756 m in I2 and 488.740 m in I3. This is not a
general optimality claim about either dispatch heuristic. Eight replays
reuse one fictional pair and cannot be treated as independent samples.
Map data: [© OpenStreetMap contributors](https://www.openstreetmap.org/copyright).

### Deadline binding from Chinese text

The defaults now use explicit deadlines for both fictitious address clauses
(I2 500/500, I3 450/220). For example, add
`--instruction-i3 '送两单：虚构云帆楼2单元3层，最迟第220秒完成；虚构青禾楼1单元2层，最迟第450秒完成。'`
to reverse the input clauses without swapping the building-to-deadline
association. Unknown, repeated, missing, or unbound addresses and omitted
deadlines stop the CLI before replay. This is a restricted development
grammar, not a real customer address or indoor delivery.

For explicitly nominated fictional handoff nodes, see [the separate simulation-only
overlay](PUBLIC_MAP_REPLAY.md#opt-in-fictional-handoff-markers-developer-fixtures-only).
Omitting it preserves the physical marker-to-building gate.
