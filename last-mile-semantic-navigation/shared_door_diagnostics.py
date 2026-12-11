"""Two public examples of evidence scope, not general algorithm comparisons."""

from fractions import Fraction
from itertools import permutations

A_DOORS = {"west": -1, "east": 5}
TASKS = {"A1": ("A", 9), "B": ("B", 8), "A2": ("A", 14)}


def feasible_schedules(observed_side, *, fixed_first_building=None):
    """Given a common one-tick observation, enumerate feasible service prefixes.

    In this perfect-observation fixture, observed_side is a public outcome.
    It is not a hidden-state read by one policy but not the other.
    """
    if observed_side not in A_DOORS or fixed_first_building not in (None, "A", "B"):
        raise ValueError("invalid observation or first-building constraint")
    result = [((), ())]
    for size in range(1, len(TASKS) + 1):
        for sequence in permutations(TASKS, size):
            if fixed_first_building is not None and TASKS[sequence[0]][0] != fixed_first_building:
                continue
            position, clock, finishes = 0, 1, []
            for order in sequence:
                building, cutoff = TASKS[order]
                target = A_DOORS[observed_side] if building == "A" else 3
                clock += abs(target - position) + 1
                position = target
                if clock > cutoff:
                    break
                finishes.append(clock)
            else:
                result.append((sequence, tuple(finishes)))
    return tuple(result)


def ordering_fixture():
    comparisons = {}
    for first in (None, "A", "B"):
        cases = tuple(min(feasible_schedules(side, fixed_first_building=first),
                          key=lambda item: (-len(item[0]), sum(item[1]), item[0]))
                      for side in ("west", "east"))
        comparisons[first or "adaptive"] = (cases, Fraction(sum(len(s) for s, _ in cases), 2))
    return comparisons


def door_instance_fixture():
    # The first observed A-side is known. The true B-side is independent.
    # A policy can spend at most the three remaining ticks: move, scan, serve.
    pri_b = {"west": Fraction(9, 10), "east": Fraction(1, 10)}
    pri_a_observation = {"west": Fraction(1, 2), "east": Fraction(1, 2)}
    attempts = tuple(seq for n in (1, 2) for seq in permutations(pri_b, n)
                     if 1 + (n - 1) * 2 + n + 1 <= 3)
    independently_preferred = max((seq[0] for seq in attempts), key=pri_b.__getitem__)
    joint = {(a, b): pa * pb for a, pa in pri_a_observation.items() for b, pb in pri_b.items()}
    assert sum(joint.values()) == 1
    return {
        "feasible_attempts": attempts,
        "independent_correct": sum(p for (_, b), p in joint.items() if b == independently_preferred),
        "mis_scoped_correct": sum(p for (a, b), p in joint.items() if a == b),
        "wrong_delivery": Fraction(0),
    }
