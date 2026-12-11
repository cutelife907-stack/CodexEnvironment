"""Deterministic, synthetic single-order environment, not an experiment runner."""

from dataclasses import dataclass, replace
from hashlib import sha256
from random import Random
from typing import Literal

Node = Literal["S", "A", "B"]
Target = Literal["A", "B"]
Move = Literal["inspect", "deliver", "ask", "abandon"]
Outcome = Literal["correct", "wrong", "timeout", "abandoned"]

A, B = 1, 2
# These masks represent G intersect {A, B}; 0 means the true entrance is outside.
MASKS = (A, B, A | B, 0)
BITS = {"A": A, "B": B}
PRIORS = {"complete": (.45, .45, .10, 0.), "missing": (.35, .30, .10, .25)}
DELAY_SUPPORT = (1, 2, 3, None)
DELAYS_IN = (.60, .20, .10, .10)
DELAYS_OUT = (.20, .20, .20, .40)
REPLIES = ("A", "B", "neither")
REPLY_WEIGHTS = ((.85, .05, .10), (.05, .85, .10), (.45, .45, .10), (.10, .10, .80))
WAIT_LIMIT = 2


def _draw(rng: Random, values, weights):
    return rng.choices(values, weights=weights, k=1)[0]


def _rng(*parts: int | str) -> Random:
    return Random(int.from_bytes(sha256(repr(parts).encode("utf-8")).digest(), "big"))


def _normalize(prior, likelihood):
    scores = tuple(p * q for p, q in zip(prior, likelihood))
    total = sum(scores)
    if total <= 0:
        raise ValueError("event has zero likelihood under the public model")
    return tuple(s / total for s in scores)


@dataclass(frozen=True)
class Problem:
    edges: tuple[int, int, int]  # S-A, S-B, A-B
    completeness: Literal["complete", "missing"]
    noise: Literal["low", "high"]
    deadline: int

    def __post_init__(self):
        if type(self.edges) is not tuple or len(self.edges) != 3 or any(
            type(x) is not int or x <= 0 for x in self.edges
        ):
            raise ValueError("three positive integer edge costs required")
        if self.completeness not in PRIORS or self.noise not in ("low", "high"):
            raise ValueError("unknown completeness or noise stratum")
        if type(self.deadline) is not int or self.deadline <= 0:
            raise ValueError("positive integer deadline required")

    @property
    def prior(self):
        return PRIORS[self.completeness]

    def distance(self, start: Node, end: Node) -> int:
        nodes = ("S", "A", "B")
        i, j = nodes.index(start), nodes.index(end)
        if i == j:
            return 0
        a, b, c = self.edges
        m = ((0, a, b), (a, 0, c), (b, c, 0))
        k = 3 - i - j
        return min(m[i][j], m[i][k] + m[k][j])

    def scan_likelihood(self, target: Target, supports: bool):
        tp, fp = (.90, .05) if self.noise == "low" else (.65, .25)
        positives = tuple(tp if mask & BITS[target] else fp for mask in MASKS)
        return positives if supports else tuple(1. - p for p in positives)


def unanswered(posterior, elapsed: int):
    """Update once from the belief at query start using survival through elapsed."""
    if type(elapsed) is not int or not 0 <= elapsed <= WAIT_LIMIT:
        raise ValueError("invalid query wait")
    def survival(weights):
        return sum(p for d, p in zip(DELAY_SUPPORT, weights) if d is None or d > elapsed)
    return _normalize(posterior, tuple(survival(DELAYS_IN if m else DELAYS_OUT) for m in MASKS))


def answered(posterior, elapsed: int, reply: str):
    if type(elapsed) is not int or not 1 <= elapsed <= WAIT_LIMIT:
        raise ValueError("invalid observed reply time")
    ri = REPLIES.index(reply)
    return _normalize(posterior, tuple(
        (DELAYS_IN if mask else DELAYS_OUT)[elapsed - 1] * REPLY_WEIGHTS[i][ri]
        for i, mask in enumerate(MASKS)
    ))


@dataclass(frozen=True)
class Action:
    move: Move
    target: Target | None = None


@dataclass(frozen=True)
class Event:
    action: Action
    time: int
    scan_support: bool | None = None
    reply: str | None = None
    waited: int = 0


@dataclass(frozen=True)
class Observation:
    """Pass only this immutable value to a policy, never the environment itself."""
    problem: Problem
    position: Node
    time: int
    query_used: bool
    posterior: tuple[float, ...]  # order MASKS; probabilities, not the realized mask
    event: Event | None
    outcome: Outcome | None
    queries: int
    wait_ticks: int
    travel_ticks: int
    protocol_violations: int

    def actions(self) -> tuple[Action, ...]:
        if self.outcome is not None or self.time >= self.problem.deadline:
            return ()
        options = [
            Action(move, target)
            for move in ("inspect", "deliver")
            for target in ("A", "B")
            if self.time + self.problem.distance(self.position, target) + 1
            <= self.problem.deadline
        ]
        if not self.query_used:
            options.append(Action("ask"))
        options.append(Action("abandon"))
        return tuple(options)


class Environment:
    """Evaluator-side object. Policy boundary is Observation -> Action | None."""

    def __init__(self, problem: Problem, legal_mask: int, seed: int,
                 reply_delay: int | None, reply: str):
        if legal_mask not in MASKS or problem.prior[MASKS.index(legal_mask)] == 0:
            raise ValueError("legal set outside the scenario support")
        if reply_delay not in DELAY_SUPPORT or reply not in REPLIES:
            raise ValueError("invalid query event")
        self.__mask = legal_mask
        self.__seed = seed
        self.__query = reply_delay, reply
        self.__visits = {"A": 0, "B": 0}
        self.__view = Observation(problem, "S", 0, False, problem.prior, None, None, 0, 0, 0, 0)

    def observe(self) -> Observation:
        return self.__view

    def step(self, action: Action | None) -> Observation:
        view = self.__view
        if view.outcome is not None:
            raise ValueError("order has terminated")
        if action is not None and action not in view.actions():
            self.__view = replace(view, protocol_violations=view.protocol_violations + 1)
            raise ValueError("action not available; protocol violation recorded")
        if action is None:
            self.__view = replace(view, time=view.problem.deadline, event=None, outcome="timeout")
            return self.__view

        pos, t, used, belief = view.position, view.time, view.query_used, view.posterior
        queries, waited, travel = view.queries, view.wait_ticks, view.travel_ticks
        scan, reply, step_wait, outcome = None, None, 0, None
        deadline = view.problem.deadline
        if action.move in ("inspect", "deliver"):
            target = action.target
            distance = view.problem.distance(pos, target)
            pos, t, travel = target, t + distance + 1, travel + distance
            if action.move == "deliver":
                outcome = "correct" if self.__mask & BITS[target] else "wrong"
            else:
                visit = self.__visits[target]
                self.__visits[target] += 1
                likelihood = view.problem.scan_likelihood(target, True)
                scan = _rng(self.__seed, "scan", target, visit).random() < likelihood[MASKS.index(self.__mask)]
                belief = _normalize(belief, view.problem.scan_likelihood(target, scan))
        elif action.move == "ask":
            used, queries = True, queries + 1
            delay, response = self.__query
            limit = min(WAIT_LIMIT, deadline - t)
            step_wait = min(delay, limit) if delay is not None else limit
            t, waited = t + step_wait, waited + step_wait
            if delay is not None and delay <= limit:
                reply = response
                belief = answered(belief, step_wait, reply)
            else:
                belief = unanswered(belief, step_wait)
        else:
            outcome = "abandoned"
        if outcome is None and t == deadline:
            outcome = "timeout"
        self.__view = Observation(view.problem, pos, t, used, belief,
                                  Event(action, t, scan, reply, step_wait), outcome,
                                  queries, waited, travel, view.protocol_violations)
        return self.__view


def synthetic_order(map_seed: int, order_id: int) -> Environment:
    """Shared map_seed denotes a map family; order_id varies its repeated orders."""
    map_rng = _rng(map_seed, "map")
    edges = tuple(map_rng.randint(2, 10) for _ in range(3))
    rng = _rng(map_seed, order_id, "scenario")
    completeness = rng.choice(("complete", "missing"))
    noise = rng.choice(("low", "high"))
    p = Problem(edges, completeness, noise, max(edges))
    deadline = max(p.distance("S", "A"), p.distance("S", "B")) + rng.choice((1, 4))
    p = replace(p, deadline=deadline)
    mask = _draw(rng, MASKS, p.prior)
    query_rng = _rng(map_seed, order_id, "query")
    delay = _draw(query_rng, DELAY_SUPPORT, DELAYS_IN if mask else DELAYS_OUT)
    response = _draw(query_rng, REPLIES, REPLY_WEIGHTS[MASKS.index(mask)])
    scan_seed = _rng(map_seed, order_id, "scans").getrandbits(128)
    return Environment(p, mask, scan_seed, delay, response)


def detection_fixture() -> dict[str, tuple[int, float]]:
    """T0 search-only fixture. No free submission and no main-model oracle."""
    result = {"": (0, 0.)}
    for attempts in ("A", "B", "AA", "AB", "BA", "BB"):
        elapsed = 1 + len(attempts) + sum(a != b for a, b in zip(attempts, attempts[1:]))
        rate = 0. if elapsed > 3 else sum(
            prior * (1. - miss ** attempts.count(target))
            for target, prior, miss in (("A", .6, .8), ("B", .4, .1))
        )
        result[attempts] = (elapsed, rate)
    return result
