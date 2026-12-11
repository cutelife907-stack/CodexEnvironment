# Synthetic acceptance report

From the project directory, using Python 3.10+ standard library:

```sh
python3 -B acceptance_report.py --output /tmp/last-mile-acceptance
python3 -B -m unittest test_acceptance_report -v
```

The command executes the existing public parser, survey, scheduler, and route
replay for all three instruction types × both entrance-visibility profiles. It
writes `cells.csv` (one row per replay), `orders.csv` (one row per expected
order), `steps.csv` (emitted replay events), `summary.csv` (all cells and each
profile), and `replay_distance.svg`. Generated files are not tracked. This
fixture uses fictional addresses and synthetic distance units/ticks, not real
OSM topology, clients, or a statistical sample.

## Metric definitions

- Address success: correct building, unit, and floor for an expected parsed
  clause in its original position ÷ expected address clauses. Exact whole
  instructions are counted separately (all clauses, no extra clauses).
- Sequence success: executed order IDs from delivery service events match one
  of the feasible sequences under an evaluator-only truth-graph clock oracle,
  after accounting for actual survey elapsed time and position. The denominator
  is replays with at least one feasible sequence at that phase and a parsed
  input; orders that were never attempted cannot count as a correct sequence.
  The separate no-solution check counts explicit `no_feasible_schedule` on
  the oracle-infeasible replays. It does not count a parse error or an unresolved
  survey as a correct no-solution report. Start-time truth feasibility is also
  reported to distinguish a failure caused by consuming time during the survey.
  The oracle uses the fixture's configured evaluator deadlines, including the
  default deadline where the instruction did not explicitly state one.
- Cumulative path: sum of emitted movement distance, including survey road
  legs, approaches, returns, and movement before a failed plan. Dwell and
  service contribute to elapsed ticks, not distance. No hypothetical travel is
  charged for never-attempted orders.
- Completion: correctly delivered expected orders, at the legal entrance and
  within the configured deadline, ÷ all expected orders. A cell that stops
  before service lists those orders as `not_attempted`, not timeout. Rates or
  planning labels without an applicable denominator are `NA`.

These six fixtures give 10/10 parsed addresses (6/6 instructions), 5/5
sequences at the feasible planning stage, 1/1 correct no-solution reports,
and 8/10 expected orders completed (five of six cells fully complete).
All six cells were feasible at time zero on the truth graph. I3-M2 consumed
15 ticks and 13 distance units during its survey before it reported no
feasible schedule. The 13 units remain in the cumulative path total of 74.
