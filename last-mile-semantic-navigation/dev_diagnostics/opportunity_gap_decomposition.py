"""Recheck the G/I/C decomposition on the fixed public development subset."""

import argparse
from collections import defaultdict
from fractions import Fraction
from hashlib import sha256
from itertools import product
import json
from pathlib import Path

from map_families import family_key, raw_geometry_support
from simulator import (
    BITS, DELAYS_IN, DELAYS_OUT, DELAY_SUPPORT, MASKS, REPLIES, REPLY_WEIGHTS,
    WAIT_LIMIT, Problem, require_baseline_query_model,
)

SCOPE = "EXP-20261212-001:PILOT-DEVELOPMENT-v1"
TARGETS = ("A", "B")
MASS = 100_000_000
FLOW_DENOMINATOR = 10**9
METRICS = ["coverage", "wrong", "inquiry", "wait"]
LIMITS = (Fraction(7, 100), Fraction(45, 100), Fraction(67, 100), -Fraction(1, 2))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def development_cases():
    groups = defaultdict(list)
    for edges in raw_geometry_support():
        groups[family_key(edges)].append(edges)
    selected = sorted(groups, key=lambda k: sha256(repr((SCOPE, k)).encode()).digest())[:32]
    edges = tuple(e for k in selected for e in groups[k])
    require(len(selected) == 32 and len(edges) == 62, "public development subset changed")
    return list(product(edges, ("complete", "missing"), ("low", "high"), (1, 4)))


def hundredths(probabilities):
    rounded = tuple(round(x * 100) for x in probabilities)
    require(all(abs(q / 100 - p) < 1e-12 for q, p in zip(rounded, probabilities)),
            "registered model no longer uses exact hundredths")
    return rounded


def integer_joint(joint, likelihood, denominator):
    terms = tuple(a * b for a, b in zip(joint, likelihood))
    require(all(term % denominator == 0 for term in terms), "non-integral registered probability")
    return tuple(term // denominator for term in terms)


def tree_for(problem):
    """Rebuild the declared two-information-action public observation tree."""
    require_baseline_query_model(problem)
    delays = tuple(hundredths(DELAYS_IN if mask else DELAYS_OUT) for mask in MASKS)
    messages = tuple(hundredths(weights) for weights in REPLY_WEIGHTS)

    def node(pos, now, joint, can_scan, can_ask):
        mass = sum(joint)
        if not mass:
            return {}
        node_actions = {}
        deliver_at = {x: now + problem.distance(pos, x) + 1 for x in TARGETS}
        for x, at in deliver_at.items():
            if at <= problem.deadline:
                wrong = sum(w for w, mask in zip(joint, MASKS) if not mask & BITS[x])
                node_actions["deliver" + x] = ((mass, wrong, 0, 0), {})
            if can_scan and at + 1 <= problem.deadline:
                branches = {}
                for supports in (True, False):
                    ls = hundredths(problem.scan_likelihood(x, supports))
                    branches[str(supports)] = node(
                        x, at, integer_joint(joint, ls, 100), False, can_ask,
                    )
                node_actions["scan" + x] = ((0, 0, 0, 0), branches)
        if can_ask and min(deliver_at.values()) + 1 <= problem.deadline:
            limit = min(WAIT_LIMIT, problem.deadline - now)
            observed = {}
            for elapsed in range(1, limit + 1):
                for j, message in enumerate(REPLIES):
                    likelihood = (d[elapsed - 1] * l[j] for d, l in zip(delays, messages))
                    observed[elapsed, message] = integer_joint(joint, likelihood, 10_000)
            silent = (sum(p for time, p in zip(DELAY_SUPPORT, d)
                          if time is None or time > limit) for d in delays)
            observed[limit, "silence"] = integer_joint(joint, silent, 100)
            require(sum(map(sum, observed.values())) == mass, "query mass does not sum")
            waited = sum(dt * sum(hidden) for (dt, _), hidden in observed.items())
            node_actions["ask"] = ((0, 0, mass, waited), {
                repr(key): node(pos, now + key[0], hidden, can_scan, False)
                for key, hidden in observed.items()
            })
        return node_actions

    prior = tuple(p * (MASS // 100) for p in hundredths(problem.prior))
    return node("S", 0, prior, True, True)


def scalar_optimum(tree, score):
    return max([0] + [
        score(values) + sum(scalar_optimum(subtree, score) for subtree in children.values())
        for values, children in tree.values()
    ])


def read_witness(path, cases):
    record = json.loads(Path(path).read_text(encoding="utf-8"))
    require(isinstance(record, dict), "witness must be a JSON object")
    require(record.get("scope") == SCOPE and record.get("objective") == "on-time-correct"
            and record.get("metrics") == METRICS, "wrong witness scope, objective, or metrics")
    require(type(record.get("denominator")) is int and record["denominator"] == FLOW_DENOMINATOR,
            "wrong witness flow denominator")
    require(record.get("case_table") == json.loads(json.dumps(cases)),
            "witness case table differs from the registered public development cases")
    require(all(isinstance(record.get(k), str) for k in ("lower", "upper")),
            "missing or malformed objective bounds")
    raw_multipliers = record.get("multipliers")
    require(isinstance(raw_multipliers, list) and len(raw_multipliers) == 4
            and all(isinstance(q, str) for q in raw_multipliers), "invalid dual multipliers")
    multipliers = tuple(Fraction(q) for q in raw_multipliers)
    require(all(q >= 0 for q in multipliers), "negative dual multiplier")
    recorded_bounds = Fraction(record["lower"]), Fraction(record["upper"])
    require(0 <= recorded_bounds[0] <= recorded_bounds[1] <= 1, "invalid objective interval")
    rows = record.get("positive_flows")
    require(isinstance(rows, list) and rows, "missing positive policy flows")
    flows = {}
    for row in rows:
        require(isinstance(row, list) and len(row) == 2 and isinstance(row[0], list),
                "malformed flow row")
        seq, count = row
        require(seq and type(seq[0]) is int and all(isinstance(x, str) for x in seq[1:])
                and type(count) is int and 0 < count <= FLOW_DENOMINATOR, "invalid action flow")
        seq = tuple(seq)
        require(seq not in flows, "duplicate action flow")
        flows[seq] = count
    return recorded_bounds, multipliers, flows


def replay_flows(tree, parent, history, flows):
    """Validate all persisted conditional action masses while tallying exact costs."""
    total = [0] * len(METRICS)
    assigned = 0
    for action, (values, children) in tree.items():
        key = (*history, action)
        count = flows.pop(key, 0)
        assigned += count
        for j, v in enumerate(values):
            total[j] += count * v
        for label, child in children.items():
            for j, v in enumerate(replay_flows(child, count, (*key, label), flows)):
                total[j] += v
    require(assigned <= parent, "child action mass exceeds its visible parent")
    return total


def evaluate(path):
    cases = development_cases()
    (lower, upper), multipliers, flows = read_witness(path, cases)
    groups = defaultdict(list)
    total_metrics = [0] * len(METRICS)
    total_dual = Fraction(0)
    for i, (edges, complete, noise, slack) in enumerate(cases):
        initial = Problem(edges, complete, noise, 1)
        deadline = max(initial.distance("S", x) for x in TARGETS) + slack
        p = Problem(edges, complete, noise, deadline)
        require(all(p.distance("S", x) + 1 <= p.deadline for x in TARGETS),
                "direct legal-entry oracle construction changed")
        g = 1 - Fraction(str(p.prior[-1]))
        tree = tree_for(p)
        visible = Fraction(scalar_optimum(tree, lambda v: v[0] - v[1]), MASS)
        metrics = replay_flows(tree, FLOW_DENOMINATOR, (i,), flows)
        constrained = Fraction(metrics[0] - metrics[1], MASS * FLOW_DENOMINATOR)
        require(0 <= constrained <= visible <= g, "inconsistent opportunity ordering")
        for j, value in enumerate(metrics):
            total_metrics[j] += value

        def dual_score(v):
            costs = (*v[1:], -v[0])
            return v[0] - v[1] - sum(a * b for a, b in zip(multipliers, costs))

        total_dual += scalar_optimum(tree, dual_score)
        urgency = "tight" if slack == 1 else "loose"
        for key in ("all", complete, urgency, f"{complete}-{urgency}", f"{complete}-{noise}-{urgency}"):
            groups[key].append((g, visible, constrained))
    require(not flows, "witness contains unknown or prohibited action histories")
    denominator = len(cases) * MASS * FLOW_DENOMINATOR
    coverage, wrong, inquiry, wait = (Fraction(x, denominator) for x in total_metrics)
    require(all(x <= limit for x, limit in zip((wrong, inquiry, wait, -coverage), LIMITS)),
            "witness does not meet common aggregate budgets")
    require(coverage - wrong == lower, "recorded L does not match the replayed policy")
    certified_upper = (total_dual / (len(cases) * MASS)
                       + sum(a * b for a, b in zip(multipliers, LIMITS)))
    require(certified_upper == upper, "recorded U does not match the exact dual bound")
    return groups, lower, certified_upper


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--witness", required=True, type=Path, help="local two-information LP witness JSON")
    args = parser.parse_args()
    try:
        groups, lower, upper = evaluate(args.witness)
    except (OSError, ValueError, ZeroDivisionError) as exc:
        parser.error(str(exc))
    print(f"C optimum in [{float(lower):.12f}, {float(upper):.12f}] (exact: {lower}, {upper})")
    print("stratum n G I C_witness G_minus_I I_minus_C_witness")
    for key, rows in groups.items():
        g, visible, constrained = (sum(column) / len(rows) for column in zip(*rows))
        numbers = (g, visible, constrained, g - visible, visible - constrained)
        print(key, len(rows), *(f"{float(x):.10f}" for x in numbers))
    visible = sum(row[1] for row in groups["all"]) / len(groups["all"])
    print(f"Exact overall I - C optimum interval: [{visible - upper}, {visible - lower}]")


if __name__ == "__main__":
    main()
