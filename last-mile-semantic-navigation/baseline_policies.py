"""Two synthetic comparison policies consuming only public simulator observations."""

import math
from dataclasses import dataclass

from simulator import (
    BITS, DELAYS_IN, DELAYS_OUT, DELAY_SUPPORT, MASKS, REPLIES,
    REPLY_WEIGHTS, WAIT_LIMIT, Action, Observation, Problem, Target, require_baseline_query_model,
)

EPSILON = 1e-12
TARGETS: tuple[Target, ...] = ("A", "B")


def _legal_probability(belief, target: Target) -> float:
    return sum(p for p, mask in zip(belief, MASKS) if mask & BITS[target])


def _delivery(problem, position, now, belief, score, *, floor=0.):
    """Best feasible terminal score above the floor; A wins ties."""
    best_action, best = Action("abandon"), floor
    for target in TARGETS:
        if now + problem.distance(position, target) + 1 <= problem.deadline:
            value = score(_legal_probability(belief, target))
            if value > best + EPSILON:
                best_action, best = Action("deliver", target), value
    return best_action, best


def _bayes_branch(belief, likelihood):
    joint = tuple(p * q for p, q in zip(belief, likelihood))
    mass = sum(joint)
    if mass > 0:
        return mass, tuple(x / mass for x in joint)
    return 0., ()


def _scan_score(view: Observation, target: Target, score) -> float:
    problem = view.problem
    time = view.time + problem.distance(view.position, target) + 1
    if time + 1 > problem.deadline:
        return 0.
    result = 0.
    for supports in (True, False):
        mass, posterior = _bayes_branch(view.posterior, problem.scan_likelihood(target, supports))
        if mass:
            result += mass * _delivery(problem, target, time, posterior, score)[1]
    return result


def _reply_branches(view: Observation):
    """Finite tree of observable reply events; yields probability, belief and ticks."""
    limit = min(WAIT_LIMIT, view.problem.deadline - view.time)
    delays = tuple(DELAYS_IN if mask else DELAYS_OUT for mask in MASKS)
    for elapsed in range(1, limit + 1):
        for j, _ in enumerate(REPLIES):
            likelihood = tuple(d[elapsed - 1] * r[j] for d, r in zip(delays, REPLY_WEIGHTS))
            mass, posterior = _bayes_branch(view.posterior, likelihood)
            if mass:
                yield mass, posterior, elapsed
    likelihood = tuple(sum(p for d, p in zip(DELAY_SUPPORT, w) if d is None or d > limit)
                       for w in delays)
    mass, posterior = _bayes_branch(view.posterior, likelihood)
    if mass:
        yield mass, posterior, limit


@dataclass(frozen=True)
class BudgetGreedy:
    """Positive-utility one-step lookahead; at most one scan OR one query."""

    wrong_penalty: float = 1.5
    query_cost: float = .10

    def __post_init__(self):
        if not all(math.isfinite(v) and v >= 0 for v in (self.wrong_penalty, self.query_cost)):
            raise ValueError("penalties must be finite and nonnegative")

    def __call__(self, view: Observation) -> Action | None:
        require_baseline_query_model(view.problem)
        problem, position, now, belief = view.problem, view.position, view.time, view.posterior
        if view.outcome is not None or now >= problem.deadline:
            return None

        def score(p):
            return p - self.wrong_penalty * (1. - p)

        action, best = _delivery(problem, position, now, belief, score)
        if view.event is not None:
            return action

        for target in TARGETS:
            value = _scan_score(view, target, score)
            if value > best + EPSILON:
                action, best = Action("inspect", target), value
        if not view.query_used:
            value = sum(
                mass * (_delivery(problem, position, now + elapsed, posterior, score)[1]
                        - self.query_cost * (1 + elapsed / 2))
                for mass, posterior, elapsed in _reply_branches(view)
            )
            if value > best + EPSILON:
                action = Action("ask")
        return action


@dataclass(frozen=True)
class FixedThreshold:
    """Start-only query threshold; direct delivery or at most one scan."""

    delivery_threshold: float = .65
    query_threshold: float = .47

    def __post_init__(self):
        if not all(0 <= v <= 1 for v in (self.delivery_threshold, self.query_threshold)):
            raise ValueError("thresholds must be probabilities")

    def __call__(self, view: Observation) -> Action | None:
        require_baseline_query_model(view.problem)
        problem, position, now, belief = view.problem, view.position, view.time, view.posterior
        if view.outcome is not None or now >= problem.deadline:
            return None
        if (view.event is None and not view.query_used
                and max(_legal_probability(belief, x) for x in TARGETS) + EPSILON < self.query_threshold
                and now + min(problem.distance(position, x) for x in TARGETS) + WAIT_LIMIT + 1
                <= problem.deadline):
            return Action("ask")

        def score(p):
            return p if p + EPSILON >= self.delivery_threshold else 0.

        action, _ = _delivery(
            problem, position, now, belief,
            lambda p: p if p + EPSILON >= self.delivery_threshold else -1., floor=-1.,
        )
        if action.move == "deliver" or (view.event is not None and view.event.action.move == "inspect"):
            return action
        best = 0.
        for target in TARGETS:
            value = _scan_score(view, target, score)
            if value > best + EPSILON:
                action, best = Action("inspect", target), value
        return action
