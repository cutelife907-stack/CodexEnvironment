# Last-mile semantic navigation

A minimal **synthetic single-order simulator and deterministic fixtures**. It
does not implement competing policies, run formal experiments, or report
research findings. It uses the Python 3.10+ standard library only.

From this project directory:

```sh
python3 -B -m unittest discover -v
```

The evaluator owns the environment and calls `observe()` and `step(action)`.
Pass only the frozen `Observation` to a policy; it exposes public constraints,
beliefs, past observations, eligible actions and costs, not the hidden entrance
set, random streams or future replies. This is an interface boundary, not an
in-process Python security sandbox. A policy that elects to stop without
explicitly abandoning returns `None`, which settles as timeout. Invalid
actions raise and are recorded without advancing time; a runner must not
repeatedly retry policy violations.

`synthetic_order(map_seed, order_id)` creates paired scenarios. Repeat
`map_seed` to retain the same map family; keep entire families together when
partitioning data. Outcomes are correct delivery, wrong delivery, timeout and
explicit abandonment. The separate T0 fixture mathematically enumerates search-only detection
probabilities; .396 is neither simulated nor a delivery score. A separate
environment test checks the same unit-cost geometry and deadline. No real addresses, unpublished manuscripts or sealed data are included.

### Query configuration (development fixtures only)

Simulator entry points default to immutable `QUERY_B`. To exercise a named
prototype, pass `query_model=QUERY_Q` or `query_model=QUERY_L` to `Problem`
or `synthetic_order`. The case law is visible in `Observation.problem`;
the realized delay, reply and hidden entrance set are not. Direct
`Environment` fixtures supply a **latent** reply delay: L maps +2 to +1 but
retains latent +3 and never-reply mass. Q halves incorrect labels for each
legal set and reallocates the removed mass to legal labels. The public
posterior helpers accept the same `query_model` keyword.

These prototypes only change the simulator and public posterior helpers.
Under the named Q prototype, synthetic sampling preserves every originally
correct B reply. An independently keyed draw corrects half of originally wrong
replies; for two legal labels, a separate draw chooses where to return the mass.
A custom model samples its own CDF and does not promise this coupling.
Legacy solvers remain B-only and reject other models rather than using mismatched
likelihoods or wait limits.
No formal comparison or experiment is part of this change.

### Offline map topology diagnostic

Run `python3 -B osm_topology.py local-cleaned.json --bbox S W N E` with an
offline Overpass-format input. For official map API XML, add `--xml
--allow-building WAY_ID [WAY_ID ...]`; optionally add `--exclude-private`
to exclude every XML road way tagged `access=private`, even when a foot
override is present. The report contains anonymous counts and distances, no
raw IDs or coordinates. Shared-node routes and geometric gaps are separate;
neither proves a legal entrance or robot access. No example real data is stored.

## 科研工作流与交接

公开的角色职责、科研验收门和只读交接校验命令见 [research_workflow/README.md](research_workflow/README.md)。这不是实验运行或正式审批入口。
