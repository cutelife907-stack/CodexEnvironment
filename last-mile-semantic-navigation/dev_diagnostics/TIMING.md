# Timing evidence: development diagnostics

From `last-mile-semantic-navigation/`, with Python 3.10+ and no extra dependencies:

```sh
python3 -B dev_diagnostics/timing_evidence_ablation.py
python3 -B dev_diagnostics/timing_finite_grid.py
```

Both scripts use the same 32 public development families (62 labeled edge draws
by eight strata, 496 cases), the same physical clock and observation generator,
and the same actions. The masked planner uses a fixed public marginal for delay
and updates on reply content alone. The fixed-penalty replay asserts integer
totals against the development record, with denominator 49,600,000,000 per arm.
The finite grid additionally checks its recorded differences using exact
fractions; it does not need a previously generated result file. By default only
stdout is written. Setting `CERTIFICATE_FILE` explicitly exports a local JSON
result, which is not part of this directory.

At fixed penalties (2, .16, .08), all tested arms met the common aggregate
limits: at most 7% wrong delivery, 45% inquiry, 0.67 ticks mean waiting, and at
least 50% coverage. Full minus masked on-time correct was −0.6070 percentage
points at rho=1 and −0.9574 points at rho=0.5; at rho=0 both policies agreed.
The preregistered seven-point grid (allowing a mixture of at most two points
before an order) gave −0.5994 and +0.1119 points, respectively. Both best arms
were pure at (1.5, .16, .08). Aggregate qualification is not a per-stratum
guarantee. The grid is not a bound for arbitrary public-history policies, and
these scripts do not run or access the sealed experiment.
