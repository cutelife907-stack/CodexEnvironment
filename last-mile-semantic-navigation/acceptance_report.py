"""Export the six public synthetic acceptance replays, not research estimates."""

import argparse
import csv
from dataclasses import asdict
from html import escape
from itertools import permutations
from pathlib import Path

from acceptance_check import clock_oracle, paired_cases, read_config, view
from route_replay import replay
from semantic_stages import ParseError, parse_instruction

NA = "NA"


def address_fields(order):
    return order["building"], order["unit"], order["floor"]


def correct_address(actual, expected):
    return (actual.building, actual.unit, actual.floor) == address_fields(expected)


def rate(num, den):
    return format(num / den, ".6f") if den else NA


def feasible_orders(config, start, clock, expected):
    """Evaluator-only existence/order oracle at the *actual* post-survey state."""
    graph = view(config, "M1")
    entrances = config["evaluator_truth"]["legal_entrances"]
    eligible = set()
    for sequence in permutations(range(len(expected))):
        tasks = [dict(expected[i], deadline=expected[i]["deadline"] - clock) for i in sequence]
        if any(not result["late"] for result in clock_oracle(graph, entrances, start, tasks)):
            eligible.add(tuple(str(i + 1) for i in sequence))
    return eligible


def check_trace(result, start):
    ticks = distance = survey_ticks = survey_distance = 0
    phase = "survey"
    post_survey = start
    for event in result.events:
        if event.from_node != start or min(event.ticks, event.distance) < 0:
            raise ValueError("trace is not continuous")
        ticks += event.ticks
        distance += event.distance
        if ticks != event.clock:
            raise ValueError("trace clock does not match event ticks")
        if event.kind in ("survey_drive", "survey_approach", "inspect", "survey_return"):
            if phase != "survey":
                raise ValueError("survey event after delivery started")
            survey_ticks += event.ticks
            survey_distance += event.distance
            post_survey = event.to_node
        elif event.kind in ("delivery_drive", "delivery_service"):
            phase = "delivery"
        else:
            raise ValueError("unknown replay event kind")
        start = event.to_node
    if (ticks, distance, survey_ticks, survey_distance, ticks - survey_ticks, distance - survey_distance) != (
        result.total_clock, result.total_distance, result.survey_clock, result.survey_distance,
        result.delivery_clock, result.delivery_distance,
    ):
        raise ValueError("recorded totals disagree with the emitted event trace")
    return post_survey


def collect(config):
    """Fixture labels only enter this evaluator, never its replay's policy."""
    cells, orders, events = [], [], []
    for case, profile, instruction, expected, graph in paired_cases(config):
        info = {"cell": f"{case}-{profile}", "instruction_case": case, "profile": profile}
        try:
            parsed = parse_instruction(instruction)
        except ParseError:
            parsed = None
        matches = [
            parsed is not None and i < len(parsed) and correct_address(parsed[i], order)
            for i, order in enumerate(expected)
        ]
        whole = parsed is not None and len(parsed) == len(expected) and all(matches)
        before = feasible_orders(config, graph["start"], 0, expected)
        status, trace, service, ends = "parse_error", (), [], {}
        totals = dict(total_clock=0, total_distance=0, survey_clock=0, survey_distance=0,
                      delivery_clock=0, delivery_distance=0)
        start, after = graph["start"], None
        if parsed is not None:
            actual = replay(config, case, profile)
            start = check_trace(actual, start)
            trace, status = actual.events, actual.status
            totals = {k: getattr(actual, k) for k in totals}
            after = feasible_orders(config, start, actual.survey_clock, expected)
            service = [e for e in trace if e.kind == "delivery_service"]
            if len({e.order for e in service}) != len(service):
                raise ValueError("duplicate order settlement")
            ends = {e.order: e for e in service}
            if any(i not in {str(k + 1) for k in range(len(parsed))} for i in ends):
                raise ValueError("trace refers to an unknown parsed task")
            if status == "executed" and len(service) != len(parsed):
                raise ValueError("execution did not settle the entire logged sequence")
            if status != "executed" and service:
                raise ValueError("fixture reports service before execution")
        sequence = tuple(e.order for e in service)
        seq_correct = int(whole and sequence in after) if after else NA
        no_solution_correct = int(whole and status == "no_feasible_schedule") if after == set() else NA

        count_correct = count_wrong = count_timeout = count_not_attempted = 0
        order_rows = []
        for i, ref in enumerate(expected):
            end = ends.get(str(i + 1))
            if end is None:
                raw, scored, finish = "not_attempted", "not_attempted", NA
                count_not_attempted += 1
            else:
                raw, finish = end.outcome, end.clock
                if raw not in ("correct", "wrong", "timeout"):
                    raise ValueError("unrecognized evaluator terminal status")
                if raw == "wrong" or not matches[i]:
                    scored = "wrong"
                    count_wrong += 1
                elif raw == "timeout" or finish > ref["deadline"]:
                    scored = "timeout"
                    count_timeout += 1
                else:
                    scored = "correct"
                    count_correct += 1
            order_rows.append(dict(
                **info, fixture_order=ref["id"], task_index=i + 1,
                address_correct=int(matches[i]), reference_deadline=ref["deadline"],
                finish_clock=finish, replay_outcome=raw, scored_outcome=scored,
            ))
        # A parser emitting an extra task is outside the expected-order
        # denominator; report it separately rather than silently including it.
        extra = len(set(ends) - {str(i + 1) for i in range(len(expected))})
        cells.append(dict(
            **info, expected_orders=len(expected), parsed_orders=len(parsed) if parsed is not None else 0,
            addresses_correct=sum(matches), instruction_parse_correct=int(whole),
            start_truth_feasible=int(bool(before)),
            planning_truth_feasible=int(bool(after)) if after is not None else NA,
            feasible_reference_sequences=len(after) if after is not None else NA,
            sequence_score=seq_correct, no_solution_report_score=no_solution_correct,
            observed_task_sequence=";".join(sequence) or NA, replay_status=status,
            correct=count_correct, wrong=count_wrong, timeout=count_timeout,
            not_attempted=count_not_attempted, extra_service_events=extra,
            cell_fully_completed=int(whole and count_correct == len(expected) and not extra), **totals,
        ))
        orders.extend(order_rows)
        events.extend(dict(**info, step=i, **asdict(e)) for i, e in enumerate(trace, 1))
    return cells, orders, events


def aggregate(cells):
    result = []
    for name in ("ALL", "M1", "M2"):
        chosen = [r for r in cells if name in ("ALL", r["profile"])]
        counts = {k: sum(x[k] for x in chosen) for k in (
            "expected_orders", "addresses_correct", "instruction_parse_correct", "start_truth_feasible",
            "total_distance", "survey_distance", "delivery_distance", "total_clock",
            "correct", "wrong", "timeout", "not_attempted", "extra_service_events", "cell_fully_completed",
        )}
        seq = [x["sequence_score"] for x in chosen if x["sequence_score"] != NA]
        nos = [x["no_solution_report_score"] for x in chosen if x["no_solution_report_score"] != NA]
        result.append(dict(
            scope=name, sample_cells=len(chosen), **counts, sequence_feasible_denom=len(seq),
            sequence_correct=sum(seq), correct_sequence_rate=rate(sum(seq), len(seq)),
            no_solution_denom=len(nos), no_solution_report_correct=sum(nos),
            no_solution_report_rate=rate(sum(nos), len(nos)),
            planning_oracle_na_cells=sum(x["planning_truth_feasible"] == NA for x in chosen),
            correct_address_rate=rate(counts["addresses_correct"], counts["expected_orders"]),
            parse_instruction_rate=rate(counts["instruction_parse_correct"], len(chosen)),
            task_completion_rate=rate(counts["correct"], counts["expected_orders"]),
        ))
    return result


def csv_table(path, rows, fields=None):
    fields = list(rows[0]) if fields is None and rows else fields
    if fields is None:
        raise ValueError("an empty table needs explicit column names")
    with path.open("w", newline="", encoding="utf-8") as handle:
        out = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        out.writeheader()
        out.writerows(rows)


def make_svg(cells, all_summary):
    width, height = 870, 138 + 48 * len(cells)
    output = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">',
        '<title id="title">Synthetic acceptance replay distance and terminal status</title>',
        '<desc id="desc">Survey plus delivery distance for all six quality fixtures, including failure.</desc>',
        f'<rect width="{width}" height="{height}" fill="white"/>',
    ]

    def words(x, y, label, size=14):
        output.append(f'<text x="{x}" y="{y}" font-family="sans-serif" font-size="{size}" '
                      f'fill="#172536">{escape(str(label))}</text>')

    words(24, 29, "Synthetic acceptance | cumulative executed path", 20)
    words(24, 53, f'Quality fixtures, not statistical estimates | n={all_summary["sample_cells"]} cells; '
          f'{all_summary["correct"]}/{all_summary["expected_orders"]} orders completed')
    output.extend(('<rect x="24" y="69" width="14" height="12" fill="#e29a27"/>',
                   '<rect x="190" y="69" width="14" height="12" fill="#356fc2"/>'))
    words(46, 80, "survey path")
    words(212, 80, "delivery path")
    words(400, 80, "synthetic distance units; dwell excluded")
    scale = 330 / max(1, max(x["total_distance"] for x in cells))
    for i, row in enumerate(cells):
        y = 103 + i * 48
        a, b = row["survey_distance"] * scale, row["delivery_distance"] * scale
        words(24, y + 15, row["cell"])
        output.append(f'<rect x="101" y="{y}" width="{a:.3f}" height="20" fill="#e29a27"/>')
        output.append(f'<rect x="{101+a:.3f}" y="{y}" width="{b:.3f}" height="20" fill="#356fc2"/>')
        words(445, y + 15, f'{row["total_distance"]} units | {row["correct"]}/{row["expected_orders"]} correct | '
              f'{row["replay_status"]}')
    output.append("</svg>")
    return "\n".join(output) + "\n"


def export(output, config):
    cells, orders, steps = collect(config)
    summary = aggregate(cells)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    csv_table(output / "cells.csv", cells)
    csv_table(output / "orders.csv", orders)
    csv_table(output / "steps.csv", steps, (
        "cell", "instruction_case", "profile", "step", "kind", "from_node", "to_node",
        "ticks", "distance", "clock", "order", "outcome",
    ))
    csv_table(output / "summary.csv", summary)
    (output / "replay_distance.svg").write_text(make_svg(cells, summary[0]), encoding="utf-8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="directory for generated local files")
    options = parser.parse_args()
    report = export(options.output, read_config())
    print(f'Exported {report[0]["sample_cells"]} synthetic acceptance cells, '
          f'{report[0]["expected_orders"]} orders to {options.output}')
