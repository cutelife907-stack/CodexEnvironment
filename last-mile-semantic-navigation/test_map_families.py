from collections import Counter
from fractions import Fraction
import unittest

from map_families import (
    family_key,
    family_multiplicities,
    family_weights,
    labeled_distances,
    raw_geometry_support,
    validate_partition,
)
from simulator import Problem


class MapFamiliesTests(unittest.TestCase):
    def setUp(self):
        self.a, self.alias, self.mirror = (2, 8, 2), (2, 4, 2), (8, 2, 2)
        self.b, self.c = (2, 2, 2), (3, 3, 3)
        self.support = (self.a, self.alias, self.mirror, self.b, self.c)
        self.toy = dict(development=self.support[:3],
                        calibration=(self.b,), holdout=(self.c,))

    def test_exact_population_support_weights_and_interface(self):
        raw = raw_geometry_support()
        self.assertEqual(len(raw), 729)
        self.assertEqual(len(set(raw)), 729)
        labeled = set()
        for edges in raw:
            problem = Problem(edges, "missing", "high", 10)
            expected = tuple(problem.distance(x, y)
                             for x, y in (("S", "A"), ("S", "B"), ("A", "B")))
            self.assertEqual(labeled_distances(edges), expected)
            labeled.add(expected)
        self.assertEqual(len(labeled), 561)
        counts = family_multiplicities()
        self.assertEqual(len(counts), 315)
        self.assertEqual(counts.total(), 729)
        self.assertEqual(Counter(counts.values()),
                         {1: 66, 2: 216, 3: 1, 4: 9, 5: 1, 6: 7,
                          7: 1, 8: 6, 10: 4, 12: 3, 14: 1})
        self.assertEqual(sum(count * count for count in counts.values()), 2821)
        weights = family_weights()
        self.assertEqual(sum(weights.values()), 1)
        self.assertEqual(weights[family_key(self.a)], Fraction(counts[family_key(self.a)], 729))

    def test_mirror_and_alias_share_key_but_labels_remain_distinct(self):
        self.assertEqual(labeled_distances(self.a), (2, 4, 2))
        self.assertEqual(labeled_distances(self.alias), (2, 4, 2))
        self.assertEqual(labeled_distances(self.mirror), (4, 2, 2))
        self.assertEqual(family_key(self.a), family_key(self.mirror))
        self.assertEqual(family_key(self.a), family_key(self.alias))
        result = validate_partition(self.toy, support=self.support)
        self.assertEqual(result["development"], {family_key(self.a): 3})
        self.assertEqual(result["holdout"], {family_key(self.c): 1})
        with self.assertRaisesRegex(ValueError, "missing raw draws: 724"):
            validate_partition(self.toy)

    def test_reject_mirror_or_alias_leak(self):
        for leaked in (self.mirror, self.alias):
            toy = self.toy | {
                "development": tuple(edge for edge in self.toy["development"] if edge != leaked),
                "holdout": (self.c, leaked),
            }
            with self.assertRaisesRegex(ValueError, "crosses partitions"):
                validate_partition(toy, support=self.support)

    def test_reject_duplicates_missing_unknown_or_empty(self):
        cases = (
            (self.toy | {"development": self.toy["development"] + (self.a,)}, "duplicate draw"),
            (self.toy | {"development": (self.a, self.alias)}, "missing raw draws"),
            (self.toy | {"holdout": ((10, 10, 10),)}, "unknown draw"),
            (self.toy | {"holdout": ()}, "empty partition"),
            ({"development": self.support}, "expected development"),
        )
        for partitions, message in cases:
            with self.subTest(message=message):
                with self.assertRaisesRegex(ValueError, message):
                    validate_partition(partitions, support=self.support)
        with self.assertRaisesRegex(ValueError, "duplicate draw in support"):
            validate_partition(self.toy, support=self.support + (self.c,))
        with self.assertRaisesRegex(ValueError, "expected three integer"):
            validate_partition(self.toy | {"holdout": ((True, 3, 3),)}, support=self.support)


if __name__ == "__main__":
    unittest.main()
