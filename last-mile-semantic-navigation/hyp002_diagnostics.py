"""Two hand-injected fictional HYP-002 challenge cases; not a language parser."""

from dataclasses import dataclass

INJECTION_SEED = "HYP002-public-fixtures-v1"  # deterministic fixture ID; no random draws
MARGIN = 10  # injected score units; not a probability or calibrated threshold
REGISTRY_COST = 1  # same externally observable cost for either representation


@dataclass(frozen=True)
class Candidate:
    key: str
    address: str
    entrance: str
    injected_score: int


@dataclass(frozen=True)
class Registry:
    phrase: str
    candidate: str
    verified: bool = True


@dataclass(frozen=True)
class AddressEvidence:
    text: str
    injected_candidates: tuple[Candidate, ...]
    registry: Registry | None = None


@dataclass(frozen=True)
class Resolution:
    exported: tuple[Candidate, ...]
    selected: Candidate | None
    semantic_gap: int
    registry_cost: int


@dataclass(frozen=True)
class RouteEvidence:
    key: str
    reachable: bool
    distance: int | None


@dataclass(frozen=True)
class EnvironmentTruth:
    addressee_key: str
    open_entrances: frozenset[tuple[str, str]]


@dataclass(frozen=True)
class Decision:
    action: str
    destination: str | None = None
    cause: str | None = None
    entrance: str | None = None


def resolve(evidence: AddressEvidence, *, output_width: int, registry_budget: int = 1):
    """Use the shared injected parser output; export only specified width.

    On new evidence both widths rerun the same scoring against the same original
    text and candidate source. A rank-1 shortlist is not a ban on re-parsing.
    No travel or truth information enters here.
    """
    if type(output_width) is not int or output_width < 1:
        raise ValueError("output width must be positive")
    candidates = evidence.injected_candidates
    if len({c.key for c in candidates}) != len(candidates):
        raise ValueError("distinct semantic candidate identities required")
    reg = evidence.registry
    usable = (registry_budget >= REGISTRY_COST and reg is not None and reg.verified
              and bool(reg.phrase) and reg.phrase in evidence.text
              and any(c.key == reg.candidate for c in candidates))
    scores = sorted(
        ((c.injected_score + (40 if usable and c.key == reg.candidate else 0), c)
         for c in candidates),
        key=lambda x: (-x[0], x[1].key),
    )
    margin = scores[0][0] - scores[1][0] if len(scores) >= 2 else 0
    # This fixture has two competing addresses per case. A supplied singleton
    # without proof is not treated as confident by altering candidate count.
    accepted = scores[0][1] if len(scores) >= 2 and margin >= MARGIN else None
    return Resolution(tuple(c for _,c in scores[:output_width]), accepted, margin,
                      REGISTRY_COST if usable else 0)


def decide(resolution: Resolution, road_view: tuple[RouteEvidence, ...], *, clarification_budget=1):
    if resolution.selected is None:
        return Decision("clarify" if clarification_budget >= 1 else "abandon", cause="ambiguous_address")
    target = resolution.selected.key
    observed = next((r for r in road_view if r.key == target), None)
    if observed is None or not observed.reachable:
        # No fallback to another building because its entrance is accessible.
        return Decision("abandon", cause="target_entrance_unreachable_or_unverified")
    return Decision("deliver", target, entrance=resolution.selected.entrance)


def settle(decision: Decision, environment: EnvironmentTruth):
    if decision.action != "deliver":
        return decision.action
    if (decision.destination, decision.entrance) not in environment.open_entrances:
        return "unreachable"
    return "correct" if decision.destination == environment.addressee_key else "wrong_address"


PHASE_ADDRESS = AddressEvidence(
    "栖棠里二期6号楼2单元4层，西院入口",
    (
        Candidate("phase1", "栖棠里一期6号楼2单元4层", "西院入口", 58),
        Candidate("phase2", "栖棠里二期6号楼2单元4层", "西院入口", 93),
    ),
)
PHASE_BLOCKED = (RouteEvidence("phase1", True, 12), RouteEvidence("phase2", False, None))
PHASE_OPENED = (RouteEvidence("phase1", True, 12), RouteEvidence("phase2", True, 25))

ALIAS_ADDRESS = AddressEvidence(
    "梅汀苑老六栋一单元三楼，从写着‘槐河巷18号’的门牌进去",
    (
        Candidate("recordA", "梅汀苑甲档一单元三楼", "临巷门", 59),
        Candidate("recordB", "梅汀苑乙档一单元三楼", "旧院门", 59),
    ),
)
ALIAS_REGISTRY = Registry("槐河巷18号", "recordB")
ALIAS_ROADS = (RouteEvidence("recordA", True, 9), RouteEvidence("recordB", True, 25))
