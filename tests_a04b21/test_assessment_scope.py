"""RI-A04B.2.1 correction acceptance on actual existing local owner APIs.

No clock/source authority or new purpose. Old negative comparison remains
in exact #28 and its CI against frozen #27, not rewritten to expect PASS.
"""
from dataclasses import fields, replace
import json
import unittest
from unittest.mock import patch

import test_supplied_view as fixture
from reality_ingress import supplied_view as ri
from reality_ingress import temporal_review as a06
from reality_ingress import evidence_access as a04
from reality_ingress import integrity_inspection as a05
from reality_ingress.generic import canonical_json
from scripts import check_live_consolidation as guard


class CoherenceTests(unittest.TestCase):
    def setUp(self):
        f = fixture.SuppliedViewTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.f = f
        f.register()

    def supply(self, *, payload=True, purpose="calibration", temporal=None):
        f = self.f
        ch = f.grant(purpose=purpose, payload=payload, max_reads=2)
        result = ri.supply_view(f.reader, temporal or f.temporal, f.owner, ch, f.obs,
            purpose=purpose, include_payload=payload,
            expected_checkpoint_sha256=f.cp.sha256 if payload else None)
        self.assertEqual(result.status, "SUPPLIED")
        return result.view

    def ledger(self):
        f = self.f
        temp = a06.TemporalReview(owner=f.owner,
            clock=a06.HostClock("synthetic-host", "synthetic-domain", "synthetic-boot"),
            clock_ns=f.clock)
        self.addCleanup(temp.close, f.owner)
        return temp

    def pair(self):
        meta = self.supply(payload=False)
        payload = self.supply(temporal=self.ledger())
        self.assertEqual(meta.observation_id, payload.observation_id)
        self.assertEqual(meta.reference_content_sha256, payload.reference_content_sha256)
        self.assertNotEqual(meta.historical_commitment_sha256, payload.historical_commitment_sha256)
        return meta, payload

    def check(self, view, *, original=None, payload=True, purpose="calibration", **kw):
        f = self.f
        ch = f.grant(purpose=purpose, payload=payload, max_reads=2)
        # Default is an independently retained original fixture value.
        # Tests with an inconsistent supplied report can intentionally set
        # a separately selected digest to exercise semantic checks first.
        original = view if original is None else original
        args = dict(purpose=purpose, view=view, include_payload=payload,
            expected_checkpoint_sha256=f.cp.sha256 if payload else None,
            expected_assessment_sha256=original.assessment_sha256,
            expected_view_sha256=original.historical_commitment_sha256)
        args.update(kw)
        return ri.recheck_view(f.reader, f.owner, ch, f.obs, **args)

    def rejected(self, result, reason):
        self.assertEqual(result.status, "BLOCKED")
        self.assertEqual(result.reason, reason)
        self.assertIsNone(result.view)
        self.assertIs(result.current_authority_verified, False)
        self.assertNotIn(self.f.obs, repr(result))

    def matched(self, result):
        self.assertEqual(result.status, "MATCHED_LOCAL_CONTENT")
        self.assertIsNone(result.view)
        self.assertIs(result.current_authority_verified, False)

    def transplant(self, view, assessment):
        return replace(view, assessment_json=assessment.assessment_json,
                       assessment_sha256=assessment.assessment_sha256)

    def test_genuine_metadata_assessment_cannot_match_payload_view(self):
        meta, payload = self.pair()
        changed = self.transplant(payload, meta)
        # Even with matching genuine assessment pin and newly calculated
        # view digest, the semantic mismatch must fail, not merely pin drift.
        self.rejected(self.check(changed), "ASSESSMENT_VIEW_INCOHERENT")
        self.matched(self.check(payload))
        print("F01 corrected: metadata report / payload view refused")

    def test_genuine_payload_assessment_cannot_match_metadata_view(self):
        meta, payload = self.pair()
        self.rejected(self.check(self.transplant(meta, payload), payload=False),
                      "ASSESSMENT_VIEW_INCOHERENT")
        self.matched(self.check(meta, payload=False))
        print("F01 corrected: reverse payload report / metadata view refused")

    def test_complete_source_receipt_detail_and_exact_scalar_types(self):
        v = self.supply()
        mutations = (
            ("source_session_id", None),
            ("source_session_id", "z"*32),
            ("sequence_relation", "NOT_RESOLVED"),
            ("original_receipt.received_monotonic_ns", True),
            ("original_receipt.received_monotonic_ns", 123456789.0),
            ("original_receipt.clock_domain_id", "another-clock"),
            ("original_receipt.boot_id", "another-boot"),
            ("original_receipt.received_unix_estimate_ns", None),
            ("original_receipt.received_unix_estimate_ns", 0),
            ("original_receipt.host_wall_pair_span_ns", None),
            ("original_receipt.host_wall_pair_span_ns", 101),
            ("original_receipt.receive_timestamp_method", "different"),
        )
        for field, value in mutations:
            with self.subTest(field=field, value=value):
                changed = json.loads(v.assessment_json)
                if "." in field:
                    outer, inner = field.split(".")
                    changed[outer][inner] = value
                else:
                    changed[field] = value
                raw = canonical_json(changed)
                candidate = replace(v, assessment_json=raw,
                                    assessment_sha256=fixture.digest(raw))
                self.rejected(self.check(candidate), "ASSESSMENT_VIEW_INCOHERENT")
        self.matched(self.check(v))
        print("F01 12 session/receipt/type mutations refused")

    def test_closed_historical_shape_and_no_clock_claim(self):
        v = self.supply()
        mutations = (
            ("publisher_host_label", "synthetic-host"),
            ("source_time_uncertainty_ns", 0),
            ("chronograf_status", "QUALIFIED"),
            ("receipt_clock_relation", "HOST_SAME_BOOT_ASSERTED"),
            ("receipt_age_ns", 0),
            ("receipt_age_state", "RECENT_RECEIPT"),
            ("assessment_monotonic_ns", True),
            ("assessment_monotonic_ns", 2**64),
            ("receipt_age_limit_ns", 0),
            ("receipt_age_limit_ns", a06.MAX_RECEIPT_AGE_NS+1),
            ("assessment_clock", {"host_label": "synthetic-host"}),
            ("import_mark", {}),
            ("verification_mark", {}),
            ("decision_eligible", 0),
            ("history_committed", True),
            ("presentation", "LIVE"),
            ("extra", None),
        )
        for field, value in mutations:
            with self.subTest(field=field):
                changed = json.loads(v.assessment_json)
                changed[field] = value
                raw = canonical_json(changed)
                candidate = replace(v, assessment_json=raw,
                                    assessment_sha256=fixture.digest(raw))
                self.rejected(self.check(candidate), "ASSESSMENT_VIEW_INCOHERENT")
        for raw in (canonical_json({k:x for k,x in json.loads(v.assessment_json).items()
                                    if k!="publisher_host_label"}),
                    json.dumps(json.loads(v.assessment_json), indent=2).encode()):
            candidate = replace(v, assessment_json=raw,
                                assessment_sha256=fixture.digest(raw))
            self.rejected(self.check(candidate), "ASSESSMENT_VIEW_INCOHERENT")
        print("F01 19 historical shape/no-authority variants refused")

    def test_actual_supply_does_not_issue_incoherent_assessment(self):
        f = self.f
        assess = f.temporal.assess
        def wrong(*a, **kw):
            result = assess(*a, **kw)
            data = json.loads(result.assessment_json)
            data["source_session_id"] = None
            return replace(result, assessment_json=canonical_json(data))
        with patch.object(f.temporal, "assess", side_effect=wrong):
            result = f.supply(f.grant(max_reads=2))
        self.rejected(result, "ASSESSMENT_VIEW_INCOHERENT")
        self.assertEqual(f.reader.stats(f.owner)["payload_releases"], 1)
        self.assertEqual(f.temporal.stats(f.owner)["records"], 1)

    def test_scope_commitment_manifest_is_exact_and_domain_separated(self):
        v = self.supply()
        manifest = json.loads(v.historical_commitment_json)
        self.assertEqual(v.profile, "ri.supplied-evidence-view.local.v0.2-candidate")
        self.assertEqual(manifest["commitment_profile"], ri.COMMITMENT_PROFILE)
        self.assertEqual(set(manifest["view"]), {f.name for f in fields(v)})
        self.assertEqual(manifest["view"]["purpose"], "calibration")
        self.assertEqual(manifest["view"]["access_status"], "PAYLOAD_RESOLVED")
        for name in ("reference_json", "payload_bytes", "checkpoint_json", "assessment_json"):
            raw = getattr(v, name)
            self.assertEqual(manifest["view"][name],
                             {"sha256": fixture.digest(raw), "size_bytes": len(raw)})
        self.assertEqual(fixture.digest(v.historical_commitment_json),
                         v.historical_commitment_sha256)
        self.assertNotIn(v.historical_commitment_sha256, repr(v))
        self.assertNotIn("channel", manifest["view"])
        self.assertNotIn("generation", manifest["view"])
        self.matched(self.check(v))

    def test_different_purpose_with_new_valid_grant_cannot_relabel_history(self):
        v = self.supply()
        changed = replace(v, purpose="cognition")
        self.assertNotEqual(changed.historical_commitment_sha256,
                            v.historical_commitment_sha256)
        self.rejected(self.check(changed, original=v, purpose="cognition"),
                      "HISTORICAL_VIEW_COMMITMENT_MISMATCH")
        # A genuinely newly supplied view has its own purpose and commitment.
        other = self.supply(purpose="cognition", temporal=self.ledger())
        self.matched(self.check(other, purpose="cognition"))
        self.rejected(self.check(other, original=v, purpose="cognition"),
                      "HISTORICAL_VIEW_COMMITMENT_MISMATCH")
        print("F02 corrected: historical purpose relabel under a new grant refused")

    def test_independent_view_pin_required_before_read(self):
        f = self.f
        v = self.supply()
        ch = f.grant(max_reads=2)
        with patch.object(f.reader, "_read_at", side_effect=AssertionError("unapproved IO")):
            for kw in ({}, {"expected_view_sha256": None},
                       {"expected_view_sha256": True},
                       {"expected_view_sha256": "X"*64}):
                with self.subTest(kw=kw):
                    result = ri.recheck_view(f.reader, f.owner, ch, f.obs,
                        purpose="calibration", view=v, include_payload=True,
                        expected_checkpoint_sha256=f.cp.sha256,
                        expected_assessment_sha256=v.assessment_sha256, **kw)
                    self.rejected(result, "EXPLICIT_OWNER_SCOPE_REQUIRED")

    def test_old_profile_does_not_fall_back_to_old_recheck(self):
        v = self.supply()
        old = replace(v, profile="ri.supplied-evidence-view.local.v0.1-candidate")
        with patch.object(self.f.reader, "_read_at", side_effect=AssertionError("old profile IO")):
            self.rejected(self.check(old, original=v), "EXPLICIT_OWNER_SCOPE_REQUIRED")

    def test_report_and_whole_view_pins_independent(self):
        v = self.supply()
        data = json.loads(v.assessment_json)
        data["assessment_monotonic_ns"] += 1
        raw = canonical_json(data)
        changed = replace(v, assessment_json=raw, assessment_sha256=fixture.digest(raw))
        self.rejected(self.check(changed, original=v),
                      "ASSESSMENT_COMMITMENT_MISMATCH")
        self.rejected(self.check(changed, original=v,
                                 expected_assessment_sha256=changed.assessment_sha256),
                      "HISTORICAL_VIEW_COMMITMENT_MISMATCH")
        self.rejected(self.check(v, expected_view_sha256="0"*64),
                      "HISTORICAL_VIEW_COMMITMENT_MISMATCH")

    def test_metadata_manifest_never_claims_payload_verification_or_checkpoint(self):
        v = self.supply(payload=False)
        m = json.loads(v.historical_commitment_json)["view"]
        self.assertIsNone(m["payload_bytes"])
        self.assertIsNone(m["checkpoint_json"])
        self.assertIsNone(m["envelope_sha256"])
        self.assertEqual(m["payload_commitment_status"], "DECLARED_ONLY")
        self.f.payload_path.unlink()
        with patch.object(a05,"verify_selected",side_effect=AssertionError("metadata A05")), \
                patch.object(self.f.reader,"_read_at",wraps=self.f.reader._read_at) as io:
            self.matched(self.check(v, payload=False))
            self.assertEqual(io.call_count,2)

    def test_independent_same_purpose_access_not_historical_generation(self):
        f = self.f
        ch = f.grant(max_reads=4)
        v = f.supply(ch).view
        before = v.historical_commitment_sha256
        f.reader.revoke(f.owner, ch)
        result = f.recheck(ch, v)
        self.assertEqual(result.status, "BLOCKED")
        self.assertIsNone(result.view)
        self.matched(self.check(v))
        self.assertEqual(v.historical_commitment_sha256, before)
        self.assertFalse(v.current_authority_verified)
        self.assertEqual(f.temporal.stats(f.owner)["records"], 1)

    def test_unsupported_prop_and_evol_purpose_remains_hold(self):
        f = self.f
        with patch.object(f.reader, "_read_at", side_effect=AssertionError("unapproved IO")):
            for purpose in ("proprioception", "evolution"):
                with self.assertRaises(a04.AccessError):
                    f.grant(purpose=purpose)
                result = ri.supply_view(f.reader, f.temporal, f.owner, object(), f.obs,
                                        purpose=purpose)
                self.rejected(result, "EXPLICIT_OWNER_SCOPE_REQUIRED")
        print("F02 HOLD: no silent purpose admission")

    def test_valid_historical_sequence_relations_preserved_not_recomputed(self):
        f=self.f
        first=self.supply()
        # Existing A06 ledger can classify later observations without
        # inventing a clock relation or reissuing earlier history.
        for seq,tick,relation in ((3,123456791,"IN_ORDER"),(2,123456790,"OUT_OF_ORDER")):
            row=f.make_row(f.scope,seq,tick)
            obs,ref,cp=f.import_row(row,f.scope)
            f.register(ref=ref)
            ch=f.grant(obs=obs,max_reads=4)
            result=ri.supply_view(f.reader,f.temporal,f.owner,ch,obs,purpose="calibration",
                include_payload=True,expected_checkpoint_sha256=cp.sha256)
            self.assertEqual(result.status,"SUPPLIED")
            v=result.view
            self.assertEqual(json.loads(v.assessment_json)["sequence_relation"],relation)
            self.matched(ri.recheck_view(f.reader,f.owner,ch,obs,purpose="calibration",
                view=v,include_payload=True,expected_checkpoint_sha256=cp.sha256,
                expected_assessment_sha256=v.assessment_sha256,
                expected_view_sha256=v.historical_commitment_sha256))
        self.assertEqual(json.loads(first.assessment_json)["sequence_relation"],"FIRST_IN_SCOPE")


class CorrectedScopeTests(unittest.TestCase):
    def test_exact_successor_paths_and_historical_guards(self):
        baseline=guard.tree(guard.A04B2)
        current=guard.tree("HEAD")
        guard.verify_a04b21_scope(baseline,current)
        self.assertEqual((len(baseline),len(current)),(141,145))
        self.assertEqual(baseline[b"src/reality_ingress/evidence_access.py"],
                         current[b"src/reality_ingress/evidence_access.py"])

    def test_out_of_scope_and_reverting_correction_rejected(self):
        baseline=guard.tree(guard.A04B2)
        current=guard.tree("HEAD")
        for path in (b"src/reality_ingress/evidence_access.py",
                     b"src/reality_ingress/temporal_review.py",
                     b"tests_a04b2/test_consumer_preflight.py",
                     b"contracts/temporal-assessment.v0.1-candidate.schema.json"):
            with self.subTest(path=path):
                changed=dict(current)
                changed[path]=b"100644 blob "+b"0"*40
                with self.assertRaises(guard.ScopeError):
                    guard.verify_a04b21_scope(baseline,changed)
        changed=dict(current)
        path=b"src/reality_ingress/supplied_view.py"
        changed[path]=baseline[path]
        with self.assertRaises(guard.ScopeError):
            guard.verify_a04b21_scope(baseline,changed)


if __name__ == "__main__":
    unittest.main()
