"""Public-state, finite-horizon candidate policy for development fixtures only."""

from dataclasses import dataclass
from math import isfinite

from simulator import (
    Action, BITS, DELAYS_IN, DELAYS_OUT, DELAY_SUPPORT, MASKS,
    REPLIES, REPLY_WEIGHTS, WAIT_LIMIT, Observation, Target, require_baseline_query_model,
)

_TARGETS: tuple[Target, ...] = ("A", "B")
_EPS = 1e-12


def _branch(belief, likelihood):
    joint = tuple(p * q for p, q in zip(belief, likelihood))
    mass = sum(joint)
    return (mass, tuple(p / mass for p in joint)) if mass else (0., ())


def _queries(belief, limit):
    delays = tuple(DELAYS_IN if mask else DELAYS_OUT for mask in MASKS)
    for ticks in range(1, limit + 1):
        for j in range(len(REPLIES)):
            likelihood = (row[ticks - 1] * weight[j]
                          for row, weight in zip(delays, REPLY_WEIGHTS))
            mass, posterior = _branch(belief, likelihood)
            if mass:
                yield ticks, mass, posterior
    likelihood = (sum(p for d, p in zip(DELAY_SUPPORT, row) if d is None or d > limit)
                  for row in delays)
    mass, posterior = _branch(belief, likelihood)
    if mass:
        yield limit, mass, posterior


@dataclass(frozen=True)
class DoubleInformation:
    """One scan and one query, in either order, with optional second action.

    Parameters are illustrative, not a frozen same-budget operating point.
    Expected utility is P(correct) - wrong_penalty*P(wrong), minus the
    query and actual wait costs. A missed deadline allows no more actions.
    """

    wrong_penalty: float = 1.5
    query_cost: float = .10
    wait_cost: float = .05

    def __post_init__(self):
        if not all(isfinite(x) and x >= 0 for x in (
            self.wrong_penalty, self.query_cost, self.wait_cost
        )):
            raise ValueError("penalties must be finite and nonnegative")

    def __call__(self, view: Observation) -> Action | None:
        return self.plan(view)[0]

    def plan(self, view: Observation) -> tuple[Action | None, float]:
        """Return the action and modeled continuation value; no past cost."""
        require_baseline_query_model(view.problem)
        if view.outcome is not None or view.time >= view.problem.deadline:
            return None, 0.
        # In this interface only a nonterminal inspect can leave S: ask
        # preserves position and delivery always terminates. Thus this also
        # remembers a scan after its Event is overwritten by an ask Event.
        scores = self.action_values(view)
        best_action, best_value = Action("abandon"), 0.
        for action, value in scores.items():
            if value > best_value + _EPS:
                best_action, best_value = action, value
        return best_action, best_value

    def action_values(self, view: Observation) -> dict[Action, float]:
        """Values of non-pruned root actions; ties preserve insertion order."""
        require_baseline_query_model(view.problem)
        if view.outcome is not None or view.time >= view.problem.deadline:
            return {}
        problem, deadline = view.problem, view.problem.deadline

        def best(pos, now, belief, can_scan, can_ask):
            if now >= deadline:
                return 0.
            incumbent = 0.
            for value in evaluate(pos, now, belief, can_scan, can_ask).values():
                if value > incumbent + _EPS:
                    incumbent = value
            return incumbent

        def evaluate(pos, now, belief, can_scan, can_ask):
            values = {Action("abandon"): 0.}
            for target in _TARGETS:
                if now + problem.distance(pos, target) + 1 <= deadline:
                    legal_probability = sum(p for p, mask in zip(belief, MASKS)
                                            if mask & BITS[target])
                    values[Action("deliver", target)] = (
                        legal_probability - self.wrong_penalty * (1 - legal_probability)
                    )
            if can_scan:
                for target in _TARGETS:
                    when = now + problem.distance(pos, target) + 1
                    if when + 1 > deadline:
                        continue
                    value = 0.
                    for supports in (True, False):
                        mass, posterior = _branch(
                            belief, problem.scan_likelihood(target, supports)
                        )
                        if mass:
                            value += mass * best(target, when, posterior, False, can_ask)
                    values[Action("inspect", target)] = value
            if can_ask and now + 2 + min(problem.distance(pos, x) for x in _TARGETS) <= deadline:
                # Check fastest possible useful query only, never eliminate a
                # timely reply just because slow replies or silence cannot help.
                limit = min(WAIT_LIMIT, deadline - now)
                values[Action("ask")] = -self.query_cost + sum(
                    mass * (best(pos, now + ticks, posterior, can_scan, False)
                            - ticks * self.wait_cost)
                    for ticks, mass, posterior in _queries(belief, limit)
                )
            return values

        return evaluate(view.position, view.time, view.posterior,
                        view.position == "S", not view.query_used)
