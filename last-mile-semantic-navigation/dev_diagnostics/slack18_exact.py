"""EXP-20261212-011: exact public development evaluation, not a sealed run."""

from fractions import Fraction as F
from itertools import product
import json

from probe_slack_diagnostics import ProbeState, choose_probe, shortest_times

EDGES = (("S", "N", 3), ("S", "M", 5), ("M", "F", 2))
DOORS = ("N", "M", "F")
PRIORS = {"near": (F(80, 100), F(12, 100), F(8, 100)),
          "tilted": (F(49, 100), F(31, 100), F(20, 100)),
          "equal": (F(1, 3),) * 3}
NOISE = {"low": (F(5, 100), F(5, 100)), "high": (F(25, 100), F(20, 100))}
METRICS = ("correct", "wrong", "coverage", "probe_count", "travel_ticks",
           "elapsed_ticks", "abandon", "inquiries")


def replay(deadline, reserve, observations):
    """No true door, prior, noise or latent future observations in policy state."""
    position, clock, travel, nprobe = "S", 0, 0, 0
    remaining = DOORS
    delivered = None
    while nprobe < 2:
        visible = ProbeState(EDGES, remaining, position, clock, deadline)
        chosen = choose_probe(visible, reserve_backup=reserve)
        if chosen is None:
            break
        delta = shortest_times(EDGES, position)[chosen]
        travel += delta
        clock += delta + 1
        nprobe += 1
        position = chosen
        if observations[chosen]:
            delivered = chosen
            clock += 1
            break
        remaining = tuple(d for d in remaining if d != chosen)
    assert clock <= deadline
    return delivered, nprobe, travel, clock


def exact(deadline, reserve, prior, fn, fp):
    """Enumerate all true doors x shared fixed per-door potential scan outcomes."""
    totals = dict.fromkeys(METRICS, F(0))
    mass = F(0)
    for truth, p_true in zip(DOORS, prior):
        for signs in product((False, True), repeat=len(DOORS)):
            probability = p_true
            for door, positive in zip(DOORS, signs):
                p_yes = 1 - fn if truth == door else fp
                probability *= p_yes if positive else 1 - p_yes
            mass += probability
            delivered, probes, travel, clock = replay(
                deadline, reserve, dict(zip(DOORS, signs)))
            values = (delivered == truth, delivered not in (None, truth),
                      delivered is not None, probes, travel, clock,
                      delivered is None, 0)
            for metric, value in zip(METRICS, values):
                totals[metric] += probability * value
    assert mass == 1
    assert totals["correct"] + totals["wrong"] == totals["coverage"]
    assert totals["coverage"] + totals["abandon"] == 1
    assert totals["elapsed_ticks"] == (
        totals["travel_ticks"] + totals["probe_count"] + totals["coverage"])
    return totals


def independent_t10(prior, fn, fp, reserve):
    """Closed-form by paths, independently of policy/graph/latent enumeration.

    Near probes N (3+1 ticks), and no second fits. Reserve probes M (5+1);
    a negative permits F exactly at the deadline (2 travel + 1 scan + 1 service).
    """
    n, m, f = prior
    yes = 1 - fn
    if not reserve:
        correct, wrong = n * yes, (m + f) * fp
        probes, travel = 1, 3
    else:
        correct = m * yes + f * (1 - fp) * yes
        wrong = (n + f) * fp + n * (1 - fp) * fp + m * fn * fp
        neg_m = (n + f) * (1 - fp) + m * fn
        probes, travel = 1 + neg_m, 5 + 2 * neg_m
    coverage = correct + wrong
    return dict(zip(METRICS, (correct, wrong, coverage, probes, travel,
                              travel + probes + coverage, 1 - coverage, 0)))


def report():
    rows = []
    for name, prior in PRIORS.items():
        for deadline in (9, 10, 14):
            for noise, (fn, fp) in NOISE.items():
                results = {}
                for policy, reserve in (("near", False), ("reserve", True)):
                    scores = exact(deadline, reserve, prior, fn, fp)
                    if deadline == 10:
                        assert scores == independent_t10(prior, fn, fp, reserve)
                    results[policy] = scores
                if deadline == 9:
                    assert results["near"] == results["reserve"]
                rows.append(dict(prior=name, deadline=deadline, noise=noise, **results))
    return rows


if __name__ == "__main__":
    print(json.dumps(report(), default=str, indent=2))
