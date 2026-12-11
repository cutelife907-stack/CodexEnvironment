"""Fixed HYP-002 diagnostic expectations, not trained parsing or sealed outcomes."""

from dataclasses import replace
import unittest

from hyp002_diagnostics import (ALIAS_ADDRESS, ALIAS_REGISTRY, ALIAS_ROADS, PHASE_ADDRESS,
                                PHASE_BLOCKED, PHASE_OPENED, REGISTRY_COST, Decision,
                                EnvironmentTruth, decide, resolve, settle)


class Hyp002FixtureTests(unittest.TestCase):
    def test_route_counterfactual_never_changes_semantic_target(self):
        resolved = resolve(PHASE_ADDRESS, output_width=2)
        self.assertEqual((resolved.selected.key, resolved.semantic_gap), ("phase2", 35))
        blocked = decide(resolved, PHASE_BLOCKED)
        opened = decide(resolved, PHASE_OPENED)
        self.assertEqual(blocked, Decision("abandon", cause="target_entrance_unreachable_or_unverified"))
        self.assertEqual(opened, Decision("deliver","phase2",entrance="西院入口"))
        self.assertEqual(settle(blocked,EnvironmentTruth("phase2",frozenset({("phase1","西院入口")}))), "abandon")
        self.assertEqual(settle(opened,EnvironmentTruth("phase2",frozenset({("phase1","西院入口"),("phase2","西院入口")}))), "correct")
        self.assertEqual(resolve(PHASE_ADDRESS,output_width=2), resolved)
        self.assertEqual(settle(Decision("deliver","phase1",entrance="西院入口"),
                                EnvironmentTruth("phase2",frozenset({("phase1","西院入口")}))), "wrong_address")

    def test_same_registration_and_same_cost_can_rescue_one_best(self):
        narrow0, wide0 = [resolve(ALIAS_ADDRESS, output_width=w) for w in (1,2)]
        self.assertEqual(narrow0.exported[0].key,"recordA")  # arbitrary technical tie order
        self.assertEqual([c.key for c in wide0.exported], ["recordA","recordB"])
        self.assertIsNone(narrow0.selected)
        self.assertIsNone(wide0.selected)

        evidence = replace(ALIAS_ADDRESS,registry=ALIAS_REGISTRY)
        narrow, wide = [resolve(evidence,output_width=w,registry_budget=1) for w in (1,2)]
        self.assertEqual((narrow.registry_cost,wide.registry_cost), (REGISTRY_COST,REGISTRY_COST))
        self.assertEqual((narrow.selected.key,wide.selected.key), ("recordB","recordB"))
        expected = EnvironmentTruth("recordB",frozenset({("recordA","临巷门"),("recordB","旧院门")}))
        for result in (narrow,wide):
            self.assertEqual(settle(decide(result, ALIAS_ROADS),expected),"correct")

    def test_ambiguity_cannot_leak_nearest_or_untrusted_registry(self):
        wrong_evidence = replace(ALIAS_ADDRESS,registry=replace(ALIAS_REGISTRY,verified=False))
        real_evidence = replace(ALIAS_ADDRESS,registry=ALIAS_REGISTRY)
        for width in (1,2):
            for evidence,budget in ((ALIAS_ADDRESS,1),(wrong_evidence,1),(real_evidence,0)):
                with self.subTest(width=width,evidence=evidence,budget=budget):
                    resolved = resolve(evidence,output_width=width,registry_budget=budget)
                    self.assertEqual((resolved.semantic_gap,resolved.registry_cost),(0,0))
                    self.assertEqual(decide(resolved,ALIAS_ROADS).action,"clarify")
                    self.assertEqual(decide(resolved,ALIAS_ROADS,clarification_budget=0).action,"abandon")


if __name__ == "__main__":
    unittest.main()
