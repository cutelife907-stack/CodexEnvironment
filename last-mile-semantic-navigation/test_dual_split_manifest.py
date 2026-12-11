import unittest

from dual_split_manifest import validate_manifest


def pair(prefix, map_key, template_key, split):
    return [dict(case_id=f"{prefix}/{p}", pair_id=prefix, map_family=map_key,
                 template_family=template_key, rewrite_group=f"{prefix}-text",
                 profile=p, split=split) for p in ("M1", "M2")]


class DualSplitManifestTests(unittest.TestCase):
    def setUp(self):
        self.dev = pair("p", "m1", "t1", "development")

    def test_map_only_crosses(self):
        r = validate_manifest(self.dev + pair("q", "m1", "t2", "calibration"))
        self.assertFalse(r["ok"])
        self.assertEqual([x["kind"] for x in r["conflicts"]], ["map_family"])
        self.assertEqual(r["manifest_sha256"], "f7dfead6377aa540370f693b78b31d2273bce37185d525336cf1407961709bb1")

    def test_template_only_crosses(self):
        r = validate_manifest(self.dev + pair("q", "m2", "t1", "calibration"))
        self.assertEqual([x["kind"] for x in r["conflicts"]], ["template_family"])

    def test_both_cross(self):
        r = validate_manifest(self.dev + pair("q", "m1", "t1", "calibration"))
        self.assertEqual([x["kind"] for x in r["conflicts"]], ["map_family", "template_family"])

    def test_clean_split_is_order_invariant(self):
        rows = self.dev + pair("q", "m2", "t2", "calibration") + pair("r", "m3", "t3", "holdout")
        result = validate_manifest(rows)
        self.assertTrue(result["ok"])
        self.assertEqual(result, validate_manifest(reversed(rows)))
        self.assertEqual(result["manifest_sha256"], "0fdd0a746735a7b5d1ad95907a4dcad2330e5015ee705159f87a1c021b6fb05d")

    def test_mask_and_rewrite_are_consistent(self):
        rows = [self.dev[0], dict(self.dev[1], template_family="t2", split="calibration")]
        r = validate_manifest(rows)
        self.assertEqual([x["kind"] for x in r["conflicts"]], ["map_family", "rewrite_group", "paired_mask"])
        self.assertEqual(validate_manifest([rows[0]])["conflicts"][0]["kind"], "paired_mask")

    def test_existing_development_keys_are_reserved(self):
        r = validate_manifest(pair("r", "old-m", "old-t", "holdout"),
                              known_development_map_families=["old-m"],
                              known_development_template_families=["old-t"])
        self.assertEqual([x["splits"] for x in r["conflicts"]],
                         [["development", "holdout"], ["development", "holdout"]])

    def test_malformed_or_repeated_labels_are_rejected(self):
        with self.assertRaises(ValueError):
            validate_manifest(self.dev + self.dev)
        with self.assertRaises(ValueError):
            validate_manifest(self.dev, known_development_map_families="not a key list")
