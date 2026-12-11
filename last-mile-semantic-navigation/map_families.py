"""Public geometry support and partition checks; no split is chosen here."""

from collections import Counter
from fractions import Fraction
from itertools import product
from typing import Iterable

Edges = tuple[int, int, int]
Family = tuple[int, int, int]
Partition = dict[str, Iterable[Edges]]
PARTS = ("development", "calibration", "holdout")
EDGE_COSTS = range(2, 11)


def raw_geometry_support() -> tuple[Edges, ...]:
    """All equally likely ordered (S–A, S–B, A–B) edge draws."""
    return tuple(product(EDGE_COSTS, repeat=3))


def labeled_distances(edges: Edges) -> Edges:
    """Shortest distances in original A/B label order, not the family key."""
    if type(edges) is not tuple or len(edges) != 3 or any(
        type(cost) is not int or cost not in EDGE_COSTS for cost in edges
    ):
        raise ValueError("expected three integer raw edge costs in 2..10")
    a, b, c = edges
    return (min(a, b + c), min(b, a + c), min(c, a + b))


def family_key(edges: Edges) -> Family:
    """Group distance aliases and A/B mirrors, without relabeling any case."""
    a, b, c = labeled_distances(edges)
    return (min(a, b), max(a, b), c)


def family_multiplicities() -> Counter[Family]:
    return Counter(map(family_key, raw_geometry_support()))


def family_weights() -> dict[Family, Fraction]:
    """Population mass, not a holdout sampling or inference weight."""
    counts = family_multiplicities()
    return {key: Fraction(count, counts.total()) for key, count in counts.items()}


def validate_partition(
    partitions: Partition, *, support: Iterable[Edges] | None = None
) -> dict[str, Counter[Family]]:
    """Reject any leak, duplicate, or missing raw draw.

    Production callers omit support (all 729 public draws). Explicit toy
    support permits public fixtures. No sampler, seed or split is selected.
    Return counts rather than flattening labels or rounding population weight.
    """
    if set(partitions) != set(PARTS):
        raise ValueError("expected development, calibration, and holdout")
    allowed: set[Edges] = set()
    for edges in raw_geometry_support() if support is None else support:
        labeled_distances(edges)
        if edges in allowed:
            raise ValueError(f"duplicate draw in support: {edges}")
        allowed.add(edges)
    if not allowed:
        raise ValueError("empty geometry support")

    seen: set[Edges] = set()
    owners: dict[Family, str] = {}
    observed: dict[str, Counter[Family]] = {name: Counter() for name in PARTS}
    for name in PARTS:
        for edges in partitions[name]:
            key = family_key(edges)
            if edges not in allowed:
                raise ValueError(f"unknown draw: {edges}")
            if edges in seen:
                raise ValueError(f"duplicate draw: {edges}")
            if owners.setdefault(key, name) != name:
                raise ValueError(f"map family crosses partitions: {key}")
            seen.add(edges)
            observed[name][key] += 1
        if not observed[name]:
            raise ValueError(f"empty partition: {name}")
    if seen != allowed:
        raise ValueError(f"missing raw draws: {len(allowed - seen)}")
    return observed
