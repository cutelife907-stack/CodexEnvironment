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
