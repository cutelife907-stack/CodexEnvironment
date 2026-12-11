"""Public-only development probe ranking; not a calibrated policy."""

from dataclasses import dataclass
import heapq
import math


@dataclass(frozen=True)
class ProbeState:
    edges: tuple[tuple[str, str, int], ...]
    candidates: tuple[str, ...]
    position: str
    time: int
    deadline: int
    scan_cost: int = 1
    service_cost: int = 1

    def __post_init__(self):
        def name(x):
            return isinstance(x, str) and bool(x)
        if (not name(self.position)
                or not isinstance(self.edges, tuple)
                or any(not isinstance(e, tuple) or len(e) != 3
                       or not name(e[0]) or not name(e[1]) or e[0] == e[1]
                       or type(e[2]) is not int or e[2] <= 0 for e in self.edges)
                or not isinstance(self.candidates, tuple)
                or not all(map(name, self.candidates))
                or len(set(self.candidates)) != len(self.candidates)
                or any(type(x) is not int for x in
                       (self.time, self.deadline, self.scan_cost, self.service_cost))
                or not 0 <= self.time <= self.deadline
                or min(self.scan_cost, self.service_cost) < 1):
            raise ValueError("invalid public graph, candidates or timing")


def shortest_times(edges, start):
    neighbors = {}
    for a, b, cost in edges:
        neighbors.setdefault(a, []).append((b, cost))
        neighbors.setdefault(b, []).append((a, cost))
    dist, queue = {start: 0}, [(0, start)]
    while queue:
        cost, node = heapq.heappop(queue)
        if cost != dist[node]:
            continue
        for to, step in neighbors.get(node, ()):
            if cost + step < dist.get(to, math.inf):
                dist[to] = cost + step
                heapq.heappush(queue, (cost + step, to))
    return dist


def choose_probe(view: ProbeState, *, reserve_backup: bool) -> str | None:
    """Choose using only shared visible graph, candidates and hard time left.

    Positive scans may permit delivery; after a negative scan, the caller
    advances the clock and drops that candidate before calling again.
    """
    dist = shortest_times(view.edges, view.position)
    arrival = {c: view.time + dist[c] for c in view.candidates if c in dist
               and view.time + dist[c] + view.scan_cost + view.service_cost <= view.deadline}
    if not arrival:
        return None
    nearest = min(arrival, key=lambda c: (arrival[c], c))
    if not reserve_backup:
        return nearest

    choices = []
    for first, t_first in arrival.items():
        onward = shortest_times(view.edges, first)
        pair_slack = [
            view.deadline - (t_first + view.scan_cost + onward[second]
                             + view.scan_cost + view.service_cost)
            for second in view.candidates if first != second and second in onward
        ]
        if pair_slack and (best := max(pair_slack)) >= 0:
            choices.append((-best, t_first, first))
    return min(choices)[2] if choices else nearest
