# Development opportunity gap

Run from `last-mile-semantic-navigation/`. Witness generation uses the SciPy
dependencies in `dev_diagnostics/requirements.txt`; decomposition itself
only needs the standard library.

```sh
out=$(mktemp -d)
OPENBLAS_NUM_THREADS=1 CERTIFICATE_FILE="$out/two_info_witness.json" \
  python3 -B -m dev_diagnostics.maximize_two_info_correct
python3 -B -m dev_diagnostics.opportunity_gap_decomposition \
  --witness "$out/two_info_witness.json"
```

The reader takes an explicitly supplied local witness. It validates the fixed
32-family development case table (62 labeled edge draws by eight strata),
integer flow denominator, allowable action histories, aggregate resources,
and both objective bounds. The upper bound is recomputed from nonnegative
witness multipliers by exact rational recursion. Do not add the generated
witness to Git; neither command uses real maps, people, or sealed cases.

- **G**: legal set revealed, same geometry and clock. Every labeled legal
  entrance can be reached by direct delivery on this fixture. A true entrance
  outside both candidates remains impossible to deliver to.
- **I**: exact on-time correct optimum using public history, the same clock,
  and up to one scan and one inquiry in either order, but without aggregate
  resource limits.
- **C**: the same policy space with at most 7% wrong deliveries, 45% inquiries,
  0.67 waiting ticks per order, and at least 50% timely coverage. The global
  optimum is bounded above and below. Each stratum's C is the replay of one
  globally feasible witness, not an independently optimized or qualified arm.

Reference overall rates are G = 87.50%, I = 62.5542%, and C about 51.1567%.
G − I is 37.50 vs. 12.39 percentage points under tight vs. loose deadlines.
G − I combines the observation and clock restrictions, not the standalone
value of timing evidence; I − C combines all aggregate constraints. These
figures are public development diagnostics, not field results or sealed tests.
