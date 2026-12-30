"""Offline dated registry tests. No network, runtime admission or hardware."""
from copy import deepcopy
import unittest

from scripts import check_compat_registry_v02 as v02
from scripts import check_compat_registry as old
from scripts import check_live_consolidation as guard


class DatedRegistryTests(unittest.TestCase):
    def setUp(self):
        self.doc = old.load_json(v02.SNAPSHOT)
        self.schema = old.load_json(v02.SCHEMA)

    def rejected(self, edit):
        changed = deepcopy(self.doc)
        edit(changed)
        with self.assertRaises(old.RegistryError):
            v02.validate_snapshot(changed, self.schema)

    def record(self, doc, name):
        return next(row for row in doc["checkpoints"] if row["id"] == name)

    def test_exact_snapshot_and_reproducible_summary(self):
        v02.validate_snapshot(self.doc, self.schema)
        v02.verify_local(self.doc)
        result = v02.summary(self.doc)
        self.assertEqual(result, v02.summary(deepcopy(self.doc)))
        self.assertEqual((result["returned_routes"], result["historical_routes"],
                          result["supplemental_routes"]), (8, 10, 2))
        self.assertEqual((result["checkpoints"], result["local_pins"]), (19, 34))
        self.assertEqual(result["independent_a04b_accepts"], 0)

    def test_original_and_cal_supplement_remain_valid(self):
        schema = old.load_json(v02.ROOT / old.SCHEMA)
        for path in (v02.ROOT / old.REGISTRY,
                     v02.FOLDER / "registry.snapshot-2026-11-26-cal-021-c.json"):
            with self.subTest(path=path.name):
                doc = old.load_json(path)
                old.validate_registry(doc, schema)
                old.verify_git_baseline(doc, v02.ROOT)
                old.verify_files(doc, v02.ROOT)

    def test_authority_truth_and_operational_determinism_not_promoted(self):
        for key in ("normative", "runtime_authority", "physical_commissioning",
                    "remote_ci_reexecuted"):
            with self.subTest(key=key):
                self.rejected(lambda d: d.update({key: True}))
        for key in ("physical_truth_guaranteed", "operational_determinism_proven"):
            with self.subTest(key=key):
                self.rejected(lambda d: d["principles"].update({key: True}))

    def test_historical_negative_dispositions_and_draft_preserved(self):
        for key in ("RI-LIVE-22", "RI-A04B-27", "RI-A04B-28"):
            with self.subTest(key=key):
                self.rejected(lambda d: self.record(d, key).update(disposition="accept_scoped"))
        self.rejected(lambda d: self.record(d, "RI-A04B-29").update(state_at_review="merged"))

    def test_ci_head_and_event_counts_not_misrepresented(self):
        self.rejected(lambda d: self.record(d, "RI-MAIN")["ci"].update(tested_commit="0"*40))
        self.rejected(lambda d: self.record(d, "RI-MAIN")["ci"].update(success=16))
        self.rejected(lambda d: self.record(d, "RI-MAIN")["ci"].update(success=14))
        self.rejected(lambda d: self.record(d, "CONSOLE-OBSERVED").update(
            ci=deepcopy(self.record(d, "CONSOLE-24")["ci"])))

    def test_review_only_does_not_claim_executed_conformance(self):
        self.rejected(lambda d: self.record(d, "PULSE-14").update(disposition="accept_scoped"))
        self.rejected(lambda d: self.record(d, "EVOL-REVIEW").update(evidence_kind="synthetic_conformance"))
        self.rejected(lambda d: self.record(d, "CHR-16").update(evidence_kind="ri_led_preflight"))

    def test_original_route_count_and_missing_evidence(self):
        self.rejected(lambda d: d["historical_routes"][0].update(checkpoints=["IMU-A5"]))
        self.rejected(lambda d: d["historical_routes"][1].update(checkpoints=["unknown"]))
        self.rejected(lambda d: d["historical_routes"][1].update(checkpoints=[]))
        self.rejected(lambda d: d["historical_routes"][1].update(id="RI-X01"))
        self.rejected(lambda d: d["historical_routes"].pop())

    def test_no_independent_accept_or_new_purpose_without_review(self):
        self.rejected(lambda d: d["a04b_review"].update(independent_accepts=["CAL"], pending=["PROP","COG","EVOL"]))
        self.rejected(lambda d: d["a04b_review"]["purpose_holds"].remove("evolution"))
        self.rejected(lambda d: d["a04b_review"].update(source_merge_authorized=True))

    def test_duplicate_checkpoint_or_run_refused(self):
        self.rejected(lambda d: d["checkpoints"].append(deepcopy(d["checkpoints"][0])))
        def repeat_run(d):
            self.record(d, "RI-A04B-29")["ci"]["example_run_id"] = self.record(d, "RI-A04B-28")["ci"]["example_run_id"]
        self.rejected(repeat_run)

    def test_pin_paths_and_exact_baseline_inventory(self):
        self.rejected(lambda d: d["baseline"].update(commit="0"*40))
        self.rejected(lambda d: d["baseline"]["frozen_files"][0].update(path="../escape"))
        self.rejected(lambda d: d["baseline"]["frozen_files"].pop())
        changed = deepcopy(self.doc)
        changed["baseline"]["frozen_files"][0]["git_blob_sha1"] = "0"*40
        v02.validate_snapshot(changed, self.schema)
        with self.assertRaises(old.RegistryError):
            v02.verify_local(changed)

    def test_documentary_delta_and_runtime_drift_refusal(self):
        baseline, current = guard.tree(guard.A01B_BASE), guard.tree(guard.REMEDIATION_BASE)
        guard.verify_a01b_scope(baseline, current)
        for path in (b"src/reality_ingress/evidence_access.py",
                     b"docs/compatibility/registry.v0.1.json",
                     b"docs/compatibility/registry.snapshot-2026-11-26-cal-021-c.json",
                     b"pyproject.toml"):
            with self.subTest(path=path):
                changed = dict(current)
                changed[path] = b"100644 blob " + b"0"*40
                with self.assertRaises(guard.ScopeError):
                    guard.verify_a01b_scope(baseline, changed)

    def test_explicit_remediation_scope_refuses_unrelated_or_unpinned_drift(self):
        before, current = guard.tree(guard.REMEDIATION_BASE), guard.tree(guard.BOUNDARY_BASE)
        guard.verify_remediation_scope(before, current)
        for path in (guard.REMEDIATION_APP, b"src/reality_ingress/evidence.py",
                     b"docs/compatibility/registry.snapshot-2026-12-23.json",
                     b"unexpected-file"):
            with self.subTest(path=path):
                changed = dict(current)
                changed[path] = b"100644 blob " + b"0"*40
                with self.assertRaises(guard.ScopeError):
                    guard.verify_remediation_scope(before, changed)

    def test_explicit_boundary_scope_refuses_unrelated_or_unpinned_drift(self):
        before, current = guard.tree(guard.BOUNDARY_BASE), guard.tree(guard.COVERAGE_BASE)
        guard.verify_boundary_scope(before, current)
        for path in (guard.REMEDIATION_APP, guard.BOUNDARY_MODULE,
                     b"src/reality_ingress/evidence.py",
                     b"contracts/consumer-observation-ref.v0.1-candidate.schema.json",
                     b"unexpected-file"):
            with self.subTest(path=path):
                changed = dict(current)
                changed[path] = b"100644 blob " + b"0"*40
                with self.assertRaises(guard.ScopeError):
                    guard.verify_boundary_scope(before, changed)

    def test_explicit_coverage_scope_refuses_unrelated_or_unpinned_drift(self):
        before, current = guard.tree(guard.COVERAGE_BASE), guard.tree(guard.MEMBERSHIP_BASE)
        guard.verify_coverage_scope(before, current)
        for path in (guard.BOUNDARY_MODULE, guard.REMEDIATION_APP,
                     b"src/reality_ingress/evidence.py",
                     b"contracts/consumer-observation-ref.v0.1-candidate.schema.json",
                     b"unexpected-file"):
            with self.subTest(path=path):
                changed = dict(current)
                changed[path] = b"100644 blob " + b"0"*40
                with self.assertRaises(guard.ScopeError):
                    guard.verify_coverage_scope(before, changed)

    def test_explicit_membership_scope_refuses_unrelated_or_unpinned_drift(self):
        before, current = guard.tree(guard.MEMBERSHIP_BASE), guard.tree(guard.P01_BASE)
        guard.verify_membership_scope(before, current)
        for path in (guard.MEMBERSHIP_MODULE, guard.BOUNDARY_MODULE, guard.REMEDIATION_APP,
                     b"src/reality_ingress/evidence.py",
                     b"contracts/consumer-observation-ref.v0.1-candidate.schema.json",
                     b"unexpected-file"):
            with self.subTest(path=path):
                changed = dict(current)
                changed[path] = b"100644 blob " + b"0"*40
                with self.assertRaises(guard.ScopeError):
                    guard.verify_membership_scope(before, changed)

    def test_explicit_p01_scope_refuses_application_or_harness_drift(self):
        before, current = guard.tree(guard.P01_BASE), guard.tree("HEAD")
        guard.verify_p01_scope(before, current)
        for path in (guard.MEMBERSHIP_MODULE, guard.BOUNDARY_MODULE, guard.REMEDIATION_APP,
                     b"scripts/pilot_review.py", b"tests_integration_owner/test_private_producer.py",
                     b"contracts/consumer-observation-ref.v0.1-candidate.schema.json",
                     b"unexpected-file"):
            with self.subTest(path=path):
                changed = dict(current)
                changed[path] = b"100644 blob " + b"0"*40
                with self.assertRaises(guard.ScopeError):
                    guard.verify_p01_scope(before, changed)


if __name__ == "__main__":
    unittest.main()
