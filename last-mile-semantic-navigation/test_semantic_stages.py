import unittest

from acceptance_check import paired_cases, read_config, view
from semantic_stages import (Address, ParseError, Task, UnresolvedEntrance, evaluate_order,
                             feasible_sequences, greedy_order, parse_instruction,
                             shortest_feasible)


class SemanticStageTests(unittest.TestCase):
    def test_actual_six_cells_have_exact_address_labels(self):
        seen = set()
        for case, profile, instruction, orders, _ in paired_cases(read_config()):
            seen.add((case, profile))
            expected = tuple(Address(o["building"], o["unit"], o["floor"],
                                     o["deadline"] if case == "I3" else None) for o in orders)
            self.assertEqual(parse_instruction(instruction), expected)
        self.assertEqual(len(seen), 6)

    def test_rejects_missing_unknown_ambiguous_or_trailing_fields(self):
        examples = (
            "虚构青禾楼1单元", "虚构不存在楼1单元2层", "虚构青禾楼3单元2层",
            "虚构青禾楼1单元5层", "虚构青禾楼1单元2层或3层",
            "虚构青禾楼1单元2层，可能送错也行", "送两单：虚构青禾楼1单元2层",
            "虚构青禾楼1单元2层；虚构青禾楼1单元2层",
        )
        for text in examples:
            with self.subTest(text=text), self.assertRaises(ParseError):
                parse_instruction(text)

    def test_visible_map_near_first_late_and_soft_priority_definition(self):
        for case, profile, text, orders, graph in paired_cases(read_config()):
            if (case, profile) == ("I3", "M1"):
                break
        parsed = parse_instruction(text)
        # Service durations are supplied public configuration, not parsed or guessed.
        tasks = tuple(Task(o["id"], addr, o["service"], 5 if o["id"] == "far" else 0)
                      for o, addr in zip(orders, parsed))
        nearest = greedy_order(graph, tasks)
        self.assertEqual((nearest.order, nearest.finishes, nearest.late),
                         (("near", "far"), (4, 14), ("far",)))
        priorities = greedy_order(graph, tasks, priority_first=True)
        self.assertEqual((priorities.order, priorities.finishes, priorities.late),
                         (("far", "near"), (7, 17), ()))
        self.assertEqual(tuple(s.order for s in feasible_sequences(graph, tasks)), (("far", "near"),))
        # Conflicting soft priority cannot force the exact scheduler to miss a hard deadline.
        reversed_priorities = (Task("near", parsed[0], 1, 10), Task("far", parsed[1], 1))
        self.assertEqual(tuple(s.order for s in shortest_feasible(graph, reversed_priorities)),
                         (("far", "near"),))
        with self.assertRaises(UnresolvedEntrance):
            feasible_sequences(view(read_config(), "M2"), tasks)

    def test_accepts_tied_sequences_and_exact_deadline(self):
        graph = {"start": "S", "xy": {"S": [0, 0], "A": [-1, 0], "B": [1, 0]},
                 "edges": [["S","A",1], ["S","B",1]],
                 "visible_entrances": {"虚构青禾楼": ["A"], "虚构云帆楼": ["B"]}}
        a = Task("a", Address("虚构青禾楼", 1, 2, 5), 1)
        b = Task("b", Address("虚构云帆楼", 2, 3, 5), 1)
        self.assertEqual(tuple(s.order for s in shortest_feasible(graph, (a,b))),
                         (("a","b"), ("b","a")))
        self.assertEqual(evaluate_order(graph, (a,b), ("A","B")).finishes, (2,5))

    def test_no_hard_feasible_schedule(self):
        graph = view(read_config(), "M1")
        task = Task("near", Address("虚构青禾楼", 1, 2, 3), 1)
        self.assertEqual(shortest_feasible(graph, (task,)), ())
        self.assertEqual(greedy_order(graph, (task,)).late, ("near",))


if __name__ == "__main__":
    unittest.main()
