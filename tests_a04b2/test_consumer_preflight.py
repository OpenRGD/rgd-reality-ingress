"""RI-led test-only compatibility preflight against frozen A04B.1.

Actual public owner consumers, existing interfaces only. These are not
independent owner acceptance or a production adapter. Synthetic disposable
data; diagnostic-only PROP/EVOL fixture scope is NOT an admitted purpose.
Characterization PASS can document a remaining CHANGE or HOLD.
"""
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from test_supplied_view import SuppliedViewTests
from reality_ingress import evidence_access as a04
from reality_ingress import supplied_view as ri
from reality_ingress import temporal_review as a06

ROOT = Path(os.environ["RI_A04B2_SOURCE"]).resolve()
OWNERS = Path(os.environ["RI_A04B2_OWNERS"]).resolve()


def sha(raw):
    return sha256(raw).hexdigest()


class ReviewFixture(unittest.TestCase):
    def setUp(self):
        f = SuppliedViewTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.f = f
        f.register()

    def supply(self, purpose, payload=True, *, temporal=None):
        f = self.f
        channel = f.grant(purpose=purpose, payload=payload, max_reads=2)
        result = ri.supply_view(f.reader, temporal or f.temporal, f.owner,
            channel, f.obs, purpose=purpose, include_payload=payload,
            expected_checkpoint_sha256=f.cp.sha256 if payload else None)
        self.assertEqual(result.status, "SUPPLIED")
        return result.view

    def new_temporal(self):
        f = self.f
        temporal = a06.TemporalReview(owner=f.owner,
            clock=a06.HostClock("synthetic-host", "synthetic-domain", "synthetic-boot"),
            clock_ns=f.clock)
        self.addCleanup(temporal.close, f.owner)
        return temporal

    def recheck(self, purpose, view, *, assessment=None, payload=True):
        f = self.f
        ch = f.grant(purpose=purpose, payload=payload, max_reads=2)
        return ri.recheck_view(f.reader, f.owner, ch, f.obs,
            purpose=purpose, view=view, include_payload=payload,
            expected_checkpoint_sha256=f.cp.sha256 if payload else None,
            expected_assessment_sha256=(assessment if assessment is not None
                                         else view.assessment_sha256))

    def metadata_and_payload(self, purpose):
        # Independent historical assessments, not reissuing a duplicate in
        # the same ledger. Both assessment hashes are genuine.
        meta = self.supply(purpose, False)
        payload = self.supply(purpose, True, temporal=self.new_temporal())
        self.assertEqual(meta.observation_id, payload.observation_id)
        self.assertEqual(meta.reference_content_sha256, payload.reference_content_sha256)
        self.assertNotEqual(meta.reference_sha256, payload.reference_sha256)
        self.assertNotEqual(meta.assessment_sha256, payload.assessment_sha256)
        self.assertIsNone(json.loads(meta.assessment_json)["source_session_id"])
        self.assertIsNotNone(json.loads(payload.assessment_json)["source_session_id"])
        return meta, payload

    def no_view(self, result):
        self.assertIsNone(result.view)
        self.assertFalse(result.current_authority_verified)


class ScopeReview(ReviewFixture):
    def test_named_prop_evol_purposes_are_not_admitted(self):
        f = self.f
        with patch.object(f.reader, "_read_at", side_effect=AssertionError("unapproved IO")):
            for purpose in ("proprioception", "evolution"):
                with self.subTest(purpose=purpose):
                    self.assertNotIn(purpose, a04.PURPOSES)
                    with self.assertRaises(a04.AccessError):
                        f.grant(purpose=purpose)
                    result = ri.supply_view(f.reader, f.temporal, f.owner, object(),
                        f.obs, purpose=purpose)
                    self.assertEqual((result.status, result.stage), ("BLOCKED", "CONFIGURATION"))
                    self.no_view(result)
        print("HOLD PROP/EVOL dedicated purpose not admitted; no silent mapping")

    def test_new_authorized_purpose_is_not_original_delivery_proof(self):
        v = self.supply("calibration")
        # An unchanged view from another purpose is refused. Reconstructing
        # the purpose field under a separately granted cognition channel can
        # match local content, not prove the old delivery scope.
        refused = self.recheck("cognition", v)
        self.assertEqual(refused.status, "BLOCKED")
        relabeled = replace(v, purpose="cognition")
        result = self.recheck("cognition", relabeled, assessment=v.assessment_sha256)
        self.assertEqual(result.status, "MATCHED_LOCAL_CONTENT")
        self.no_view(result)
        self.assertEqual(relabeled.assessment_sha256, v.assessment_sha256)
        print("CHARACTERIZED independent new authorized read != historical purpose binding")

    def test_metadata_assessment_transplant_is_local_match_on_frozen_candidate(self):
        meta, payload = self.metadata_and_payload("calibration")
        candidate = replace(payload, assessment_json=meta.assessment_json,
                            assessment_sha256=meta.assessment_sha256)
        result = self.recheck("calibration", candidate, assessment=meta.assessment_sha256)
        # Characterize the actual frozen source, NOT desired acceptance.
        # A04B checks common ref fingerprint/receipt labels but does not
        # compare all metadata-vs-payload assessment fields.
        self.assertEqual(result.status, "MATCHED_LOCAL_CONTENT")
        self.no_view(result)
        print("CHANGE frozen A04B local match accepts metadata assessment in payload view")


class CALReview(ReviewFixture):
    def test_actual_cal_passive_native_gate_rejects_a04b_payload(self):
        # Reuse actual owner fixture/Reviewer, not a CAL implementation.
        sys.path.insert(0, str(OWNERS / "cal/tests"))
        import test_cal_passive_reference as cal_fixture
        from jsonschema import ValidationError

        owner = cal_fixture.Tests()
        owner.setUp()
        self.addCleanup(owner.doCleanups)
        v = self.supply("calibration")
        fixture = owner.fixture(pos=v.payload_bytes, kind="owner_observation_unresolved",
                                pid="CAL-PROC-ENCODER-01")
        result = owner.call(fixture)
        self.assertEqual(result["observations"][0]["status"], "owner_contract_unresolved")
        self.assertIsNone(result["observations"][0]["value"])
        self.assertIsNone(result["qualified_measurement_time"])
        self.assertTrue(all(value is False for value in result["authority"].values()))
        self.assertEqual(result["physical_execution"], "HOLD")
        fixture[3][fixture[0]["links"][0]["evidence_event"]["event_id"]] = v.payload_bytes
        with self.assertRaisesRegex(ValueError, "UNSUPPORTED_OWNER_PAYLOAD"):
            owner.call(fixture)
        with self.assertRaises(ValidationError):
            cal_fixture.R.position.validate(json.loads(v.reference_json))
        print("CAL scoped negative conformance: native remains unresolved, actual payload refused")


class PROPReview(ReviewFixture):
    def test_actual_prop_body_state_keeps_supplied_ref_unqualified(self):
        from rgd_proprioception.body_state import BodyScope, JointSlot, FixtureLink, FixtureReviewer, ReviewError
        reviewer = FixtureReviewer(
            cal_schema_bytes=(OWNERS / "cal-position/contracts/position-observation.v0.1.schema.json").read_bytes(),
            ri_schema_bytes=(ROOT / "contracts/consumer-observation-ref.v0.1-candidate.schema.json").read_bytes())
        # Diagnostic fixture projection only. No proprioception-purpose grant.
        v = self.supply("diagnostics")
        scope = BodyScope("fixture.arm", "fixture.rev1")
        slot = JointSlot("joint.a", "coordinate.a", "frame.a", "APPLICABLE")
        link = FixtureLink(scope, slot.joint_ref, slot.coordinate_ref,
                           slot.frame_ref, "SUPPLIED", ri_reference_bytes=v.reference_json)
        out = reviewer.review(scope, (slot,), (link,))
        row = out["rows"][0]
        self.assertEqual(row["evidence_status"], "SUPPLIED_UNQUALIFIED_FIXTURE")
        self.assertEqual(row["current_knowledge"], "UNKNOWN")
        self.assertIsNone(row["current_position"])
        self.assertEqual(row["cross_record_association"], "UNRESOLVED")
        self.assertEqual(row["ri_reference_metadata"]["reference_record_sha256"], v.reference_sha256)
        for key in ("physical_identity_verified", "source_access_verified", "time_qualified",
                    "body_binding_verified", "grants_actuation", "grants_operation_authorization", "may_arm_runtime"):
            self.assertIs(out[key], False)
        with self.assertRaises(ReviewError):
            reviewer.review(scope, (slot,), (replace(link, availability="WITHHELD"),))
        held = reviewer.review(scope, (slot,), (replace(link, availability="WITHHELD",
                                                        ri_reference_bytes=None),))
        self.assertEqual(held["rows"][0]["evidence_status"], "WITHHELD")
        self.assertIsNone(held["rows"][0]["current_position"])
        print("PROP diagnostic reference projection only; native and purpose admission HOLD")


class COGReview(ReviewFixture):
    def test_actual_cog_stored_ref_consumer_remains_inert(self):
        from rgd_cognition.ri_observation_ref import (
            RIReferenceContract, RIReferenceConsumer, RIHostPolicy, RILocalOwners, RIRefError)
        v = self.supply("cognition")
        ref = json.loads(v.reference_json)
        owners = RILocalOwners()
        policy = RIHostPolicy(local_alias="synthetic-cog", allowed_source_id=ref["source_id"],
            allowed_modality=ref["modality"], allowed_frame_id=ref["reference_frame_id"],
            clock_domain_id=ref["time"]["clock_domain_id"], same_boot_clock_trusted=False,
            metadata_access=True, payload_access=True, consent=True)
        consumer = RIReferenceConsumer(
            RIReferenceContract((ROOT / "contracts/consumer-observation-ref.v0.1-candidate.schema.json").read_bytes()),
            policy=policy, owners=owners, clock_ns=self.f.clock)
        self.addCleanup(consumer.close)
        # Existing reference consumer is not an A04B-native consumer.
        with self.assertRaises(RIRefError):
            consumer.accept(owners.reader, v)
        result = consumer.accept(owners.reader, ref, evidence_state="AVAILABLE",
                                 payload_bytes=v.payload_bytes)
        self.assertEqual(result["status"], "ACCEPTED_REFERENCE")
        notice = result["notice"]
        self.assertEqual(notice["freshness"], "UNKNOWN")
        self.assertEqual(notice["time_alignment"], "NOT_ESTABLISHED")
        self.assertIsNone(notice["life_id"])
        self.assertIsNone(notice["chronon_id"])
        for key in ("may_actuate", "can_generate_goal", "grants_authority"):
            self.assertIs(notice[key], False)
        self.assertTrue(notice["payload_checked_at_cog"])
        self.assertFalse(consumer.inspect()["work_connected"])
        replay = consumer.accept(owners.reader, ref, evidence_state="AVAILABLE",
                                 payload_bytes=v.payload_bytes)
        self.assertEqual(replay["status"], "DUPLICATE")
        self.assertIsNone(replay["notice"])
        print("COG existing reference projection inert; A04B native interface not adopted")


class EVOLReview(ReviewFixture):
    def engine(self):
        from evidence_review import EvidenceReview
        return EvidenceReview(OWNERS / "history", OWNERS / "association",
                              ROOT, OWNERS / "cal-position")

    def packets(self, engine, payload, report):
        from evidence_review import ArtifactPacket, sha as owner_sha
        # Actual fresh A04 read, not construction/casting of AccessResult.
        f = self.f
        ch = f.grant(purpose="diagnostics", max_reads=1)
        access = f.reader.read(ch, f.obs, purpose="diagnostics", include_payload=True)
        self.assertEqual(access.status, "PAYLOAD_RESOLVED")
        self.assertEqual(access.reference_json, payload.reference_json)
        self.assertEqual(access.payload_bytes, payload.payload_bytes)
        p = ArtifactPacket(("fixture-ri-ref", owner_sha(access.reference_json)),
                           "RI_REFERENCE", access=access)
        row, value = engine.inspect_reference(p)
        self.assertEqual(row["status"], "EXACT_RI_VIEW_REFERENCE_MATCH")
        self.assertFalse(row["original_receipt_qualified"])
        self.assertFalse(row["availability_verified"])
        self.assertTrue(row["supplied_original_sample_locally_correlated"])
        cp = ArtifactPacket(("fixture-checkpoint", owner_sha(payload.checkpoint_json)),
                            "RI_CHECKPOINT", raw=payload.checkpoint_json, ri_link=p.key)
        time = ArtifactPacket(("fixture-temporal", owner_sha(report)),
                              "RI_TEMPORAL", raw=report, ri_link=p.key)
        return p, value, cp, time

    def test_actual_evol_sidecar_links_accept_exact_bytes_only_not_a04b_type(self):
        from evidence_review import ArtifactPacket, sha as owner_sha
        from foundation_resolver import ResolverError
        v = self.supply("diagnostics")
        engine = self.engine()
        direct = ArtifactPacket(("fixture-direct", owner_sha(v.reference_json)),
                                "RI_REFERENCE", access=v)
        with self.assertRaisesRegex(ResolverError, "RI_VIEW_REQUIRED"):
            engine.inspect_reference(direct)
        p, value, cp, time = self.packets(engine, v, v.assessment_json)
        for packet in (cp, time):
            with self.subTest(kind=packet.kind):
                row, obj = engine.inspect_raw(packet)
                engine.crosslink(packet, row, {p.key: value, packet.key: obj})
                self.assertIn(row["sidecar_link_status"], ("CHECKPOINT_LABELS_MATCH_ONLY",
                                                          "ORIGINAL_RECEIPT_LABELS_MATCH_ONLY"))
        print("EVOL exact sidecar links pass via actual legacy A04; direct A04B type refused")

    def test_actual_evol_rejects_metadata_assessment_transplant(self):
        from foundation_resolver import ResolverError
        meta, payload = self.metadata_and_payload("diagnostics")
        changed = replace(payload, assessment_json=meta.assessment_json,
                          assessment_sha256=meta.assessment_sha256)
        local = self.recheck("diagnostics", changed, assessment=meta.assessment_sha256)
        self.assertEqual(local.status, "MATCHED_LOCAL_CONTENT")
        self.no_view(local)
        engine = self.engine()
        p, value, _, time = self.packets(engine, payload, meta.assessment_json)
        row, obj = engine.inspect_raw(time)
        with self.assertRaisesRegex(ResolverError, "RI_SESSION_LINK_MISMATCH"):
            engine.crosslink(time, row, {p.key: value, time.key: obj})
        print("CHANGE actual EVOL rejects transplanted metadata report that frozen A04B recheck matches")


if __name__ == "__main__":
    # Explicit class names per subprocess avoid CAL/EVOL import collisions.
    unittest.main()
