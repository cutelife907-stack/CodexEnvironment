import unittest

from dev_diagnostics.parsed_public_orders import SLOTS, parsed_deadlines, single_deadlines
from semantic_stages import ParseError


class PublicOrderBinding(unittest.TestCase):
    def test_reversed_text_binds_by_whole_address_not_position(self):
        flipped = "送两单：虚构云帆楼2单元3层，最迟第220秒完成；虚构青禾楼1单元2层，最迟第450秒完成。"
        self.assertEqual(parsed_deadlines(flipped, ("A", "B")), {"A": 450, "B": 220})

    def test_missing_unknown_or_unbound_rejected(self):
        for text in ("", "虚构青禾楼1单元2层。", "虚构青禾楼1单元3层，最迟第45秒完成。",
                     "虚构云帆楼2单元3层，最迟第45秒完成。", "陌生楼1单元2层，最迟第45秒完成。"):
            with self.subTest(text=text), self.assertRaises(ParseError):
                parsed_deadlines(text, ("A",))

    def test_single_deadline_preserved_and_legacy_form_compatible(self):
        self.assertEqual(single_deadlines(), (60, 45))
        for unit in ("秒", "拍"):
            self.assertEqual(single_deadlines(f"虚构青禾楼1单元2层，最迟第61{unit}完成。"), (61,))

    def test_public_binding_has_no_map_or_entrance_truth(self):
        self.assertEqual(set(SLOTS.values()), {"A", "B"})
