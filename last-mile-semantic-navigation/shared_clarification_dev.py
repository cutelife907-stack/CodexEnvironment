"""Fixed development-only clarification policy; not a legacy solver or study."""

from simulator import Action, Observation, Target

TARGETS: tuple[Target, ...] = ("A", "B")
SERVICE_TICKS = 1


def fixed_shared_clarification_dev(view: Observation) -> Action | None:
    """Use only public geometry, clock, query window and last reply."""
    problem = view.problem
    if view.outcome is not None or view.time >= problem.deadline:
        return None

    distance = {door: problem.distance(view.position, door) for door in TARGETS}
    fits = {
        door: view.time + distance[door] + SERVICE_TICKS <= problem.deadline
        for door in TARGETS
    }
    if (
        view.position == "S"
        and view.time == 0
        and view.event is None
        and not view.query_used
        and all(
            view.time + problem.query_model.wait_limit + distance[door] + SERVICE_TICKS
            <= problem.deadline
            for door in TARGETS
        )
    ):
        return Action("ask")

    if view.event is not None and view.event.action.move == "ask":
        reply = view.event.reply
        if reply == "neither":
            return Action("abandon")
        if reply in TARGETS and fits[reply]:
            return Action("deliver", reply)

    reachable = [door for door in TARGETS if fits[door]]
    if not reachable:
        return Action("abandon")
    return Action("deliver", min(reachable, key=lambda door: (distance[door], door)))
