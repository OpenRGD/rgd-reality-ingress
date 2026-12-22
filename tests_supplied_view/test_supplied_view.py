"""A04B.1 actual local owner composition; synthetic stored evidence only."""
from dataclasses import FrozenInstanceError, replace
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from reality_ingress import bounded_intake as intake
from reality_ingress import evidence_access as a04
from reality_ingress import integrity_inspection as a05
from reality_ingress import temporal_review as a06
from reality_ingress import supplied_view as supplied
from reality_ingress.consumer_ref import verified_ref_from_store
from reality_ingress.evidence import EvidenceStore
from reality_ingress.generic import canonical_json, record_sample
from reality_ingress.timebase import receive_stamp
from test_bounded_intake import scope_fixture, row_fixture
from test_evidence_access import Clock
from scripts import check_live_consolidation as guard


def digest(raw):
    return sha256(raw).hexdigest()


class SuppliedViewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.owner = object()
        self.clock = Clock()
        self.store = EvidenceStore(self.root / "store")
        self.reader = a04.LocalEvidenceReader(self.store.root, owner=self.owner, clock_ns=self.clock)
        self.addCleanup(self.reader.close, self.owner)
        self.temporal = a06.TemporalReview(owner=self.owner,
            clock=a06.HostClock("synthetic-host", "synthetic-domain", "synthetic-boot"),
            clock_ns=self.clock)
        self.addCleanup(self.temporal.close, self.owner)
        self.scope = scope_fixture(intake.GENERALIZED_A5)
        self.row = self.make_row(self.scope)
        self.obs, self.ref, self.cp = self.import_row(self.row, self.scope)
        self.payload_path = self.store.root / self.store.get_observation(self.obs)["evidence"]["payload_ref_str"]
        self.purpose = "calibration"

    def make_row(self, scope, seq=1, mono=123456789):
        if scope.producer == intake.GENERALIZED_A5:
            row = row_fixture(replace(scope, producer=intake.GENERALIZED), seq, mono)
            row["producer_str"] = scope.producer
            return row
        return row_fixture(scope, seq, mono)

    def import_row(self, row, scope):
        spool = self.root / "spool"
        spool.mkdir(mode=0o700, exist_ok=True)
        raw = canonical_json(row) + b"\n"
        path = spool / scope.filename
        path.write_bytes(raw)
        path.chmod(0o600)
        report = {"state": "COMPLETED", "filename": scope.filename,
                  "written": 1, "enqueued": 1, "sha256": digest(raw),
                  "written_bytes": len(raw), "history_committed": False,
                  "actuation_enabled": False}
        preview = intake.preview_spool(spool, scope, report)
        self.assertEqual(preview.status, "PREVIEW")
        result = intake.apply_spool(self.store, spool, scope, report,
                                   expected_spool_sha256=preview.spool_sha256)
        self.assertEqual(result.status, "IMPORTED")
        env, _ = record_sample(self.store, row)
        obs = env["observation_id_str"]
        ref = verified_ref_from_store(self.store, obs)
        proof = a05.verify_selected(self.store.root, obs)
        self.assertEqual(proof.status, "CHECKED")
        return obs, ref, proof.checkpoint

    def register(self, *, payload=True, retention=60, ref=None):
        self.reader.register_evidence(self.owner, canonical_json(self.ref if ref is None else ref),
            purposes=frozenset({"calibration", "cognition", "diagnostics", "perception"}),
            retention_seconds=retention, metadata_consent=True, payload_consent=payload)

    def grant(self, *, payload=True, ttl=30, purpose=None, obs=None, **kw):
        return self.reader.grant(self.owner, self.obs if obs is None else obs,
            purpose=self.purpose if purpose is None else purpose,
            ttl_seconds=ttl, payload=payload, **kw)

    def supply(self, channel, *, payload=True, expected=None, **kw):
        args = dict(purpose=self.purpose, include_payload=payload,
                    expected_checkpoint_sha256=(self.cp.sha256 if payload else None)
                    if expected is None else expected)
        args.update(kw)
        return supplied.supply_view(self.reader, self.temporal, self.owner, channel,
                                    self.obs, **args)

    def recheck(self, channel, view, *, payload=True, **kw):
        args = dict(purpose=self.purpose, include_payload=payload, view=view,
                    expected_checkpoint_sha256=self.cp.sha256 if payload else None,
                    expected_assessment_sha256=view.assessment_sha256,
                    expected_view_sha256=view.historical_commitment_sha256)
        args.update(kw)
        return supplied.recheck_view(self.reader, self.owner, channel, self.obs, **args)

    def blocked(self, result, stage=None):
        self.assertEqual(result.status, "BLOCKED")
        if stage is not None:
            self.assertEqual(result.stage, stage)
        self.assertIsNone(result.view)
        self.assertFalse(result.current_authority_verified)
        self.assertNotIn(self.obs, repr(result))
        self.assertNotIn(str(self.root), repr(result))
        self.assertNotIn(self.cp.sha256, repr(result))

    def assert_historical(self, view):
        report = json.loads(view.assessment_json)
        self.assertEqual(view.profile, supplied.PROFILE)
        self.assertEqual((view.receipt_age_state, view.source_measurement_freshness),
                         ("UNKNOWN", "UNKNOWN"))
        self.assertEqual(report["receipt_age_state"], "UNKNOWN")
        self.assertIsNone(report["receipt_age_ns"])
        self.assertEqual(report["receipt_clock_relation"], "NOT_ESTABLISHED")
        self.assertIsNone(report["chronograf_anchor_ref"])
        for name in ("live_delivery", "source_verified", "robot_binding_verified",
                     "history_committed", "actuation_enabled", "decision_eligible",
                     "current_authority_verified", "erasure_verified"):
            self.assertIs(getattr(view, name), False)
        self.assertEqual(digest(view.reference_json), view.reference_sha256)
        self.assertEqual(digest(view.assessment_json), view.assessment_sha256)
        self.assertEqual(report["reference_content_sha256"], view.reference_content_sha256)
        self.assertEqual(report["payload_sha256_hex"], view.payload_sha256)
        self.assertNotIn(self.obs, repr(view))
        self.assertNotIn(str(self.root), repr(view))
        self.assertNotIn(view.payload_sha256, repr(view))

    def test_exact_a5_payload_view_and_independent_digest_domains(self):
        self.register()
        result = self.supply(self.grant(max_reads=2))
        self.assertEqual(result.status, "SUPPLIED")
        v = result.view
        self.assert_historical(v)
        self.assertEqual(v.payload_bytes, canonical_json(self.row))
        self.assertEqual(v.reference_json, canonical_json(self.ref))
        self.assertEqual(v.checkpoint_json, self.cp.canonical_bytes())
        self.assertEqual(v.envelope_sha256, self.cp.envelope_sha256)
        self.assertEqual(v.envelope_size_bytes, self.cp.envelope_size_bytes)
        self.assertEqual(v.checkpoint_sha256, self.cp.sha256)
        self.assertEqual(v.checkpoint_status, "MATCHED_SUPPLIED_CHECKPOINT")
        self.assertEqual(v.payload_commitment_status, "MATCHED_LOCAL_BYTES")
        self.assertEqual(v.payload_size_bytes, len(v.payload_bytes))
        self.assertEqual(digest(v.payload_bytes), v.payload_sha256)
        self.assertNotEqual(v.reference_sha256, v.reference_content_sha256)
        self.assertEqual(len({v.reference_sha256, v.reference_content_sha256,
                             v.payload_sha256, v.envelope_sha256,
                             v.checkpoint_sha256, v.assessment_sha256}), 6)
        self.assertEqual(self.reader.stats(self.owner)["payload_releases"], 2)
        self.assertEqual(self.reader.stats(self.owner)["payload_bytes_released"],
                         2 * len(v.payload_bytes))
        with self.assertRaises(FrozenInstanceError):
            v.purpose = "cognition"

    def test_paky_and_a4_existing_profiles_use_same_composition(self):
        for producer in (scope_fixture().producer, intake.GENERALIZED):
            with self.subTest(producer=producer):
                scope = scope_fixture(producer)
                scope = replace(scope, session_id=("b" if producer == intake.GENERALIZED else "c")*32)
                row = self.make_row(scope)
                obs, ref, cp = self.import_row(row, scope)
                self.register(ref=ref)
                ch = self.grant(obs=obs, max_reads=2)
                result = supplied.supply_view(self.reader, self.temporal, self.owner, ch, obs,
                    purpose=self.purpose, include_payload=True, expected_checkpoint_sha256=cp.sha256)
                self.assertEqual(result.status, "SUPPLIED")
                self.assertEqual(result.view.payload_bytes, canonical_json(row))
                self.assertEqual(result.view.checkpoint_sha256, cp.sha256)
                self.assert_historical(result.view)

    def test_metadata_imu_does_not_probe_missing_payload_or_inherit_verification(self):
        self.register(payload=False)
        ch = self.grant(payload=False, max_reads=2)
        self.payload_path.unlink()
        with patch.object(a05, "verify_selected", side_effect=AssertionError("metadata A05")), \
                patch.object(self.reader, "_read_at", wraps=self.reader._read_at) as io:
            result = self.supply(ch, payload=False)
        self.assertEqual(result.status, "SUPPLIED")
        self.assertEqual(io.call_count, 2)
        self.assertTrue(all(call.args[0] == self.store.observations for call in io.call_args_list))
        v = result.view
        self.assert_historical(v)
        self.assertEqual((v.access_status, v.availability, v.integrity_scope),
                         ("REFERENCE_ONLY", "UNKNOWN", "NOT_CHECKED"))
        self.assertEqual(v.payload_commitment_status, "DECLARED_ONLY")
        self.assertIsNone(v.payload_bytes)
        self.assertIsNone(v.checkpoint_json)
        self.assertIsNone(v.checkpoint_sha256)
        self.assertIsNone(v.envelope_sha256)
        self.assertEqual(json.loads(v.reference_json)["integrity_status"], "not_verified")

    def test_rgb_jpeg_metadata_only_existing_profile(self):
        env = self.store.record(data=b"synthetic image", source_id="camera", modality="rgb",
            reference_frame_id="frame.camera", sequence=1, timestamp=receive_stamp(),
            media_type="image/jpeg", representation={"kind_str": "synthetic"})
        ref = verified_ref_from_store(self.store, env["observation_id_str"])
        obs = ref["observation_id"]
        self.register(ref=ref, payload=False)
        ch = self.grant(obs=obs, payload=False, max_reads=2)
        with patch.object(a05, "verify_selected", side_effect=AssertionError("media probe")):
            result = supplied.supply_view(self.reader,self.temporal,self.owner,ch,obs,purpose=self.purpose)
        self.assertEqual(result.status, "SUPPLIED")
        self.assertIsNone(result.view.payload_bytes)
        self.assertEqual(result.view.checkpoint_status, "NOT_CHECKED")
        self.assert_historical(result.view)
        with self.assertRaises(a04.AccessError):
            self.grant(obs=obs, payload=True)

    def test_denial_uniform_before_selected_io(self):
        self.register()
        ch = self.grant(max_reads=2)
        with patch.object(self.reader, "_read_at", side_effect=AssertionError("denied IO")), \
                patch.object(a05, "verify_selected", side_effect=AssertionError("denied A05")):
            results = [self.supply(object()), self.supply(ch, purpose="cognition"),
                       supplied.supply_view(self.reader,self.temporal,self.owner,object(),
                         "obs_"+"0"*32,purpose=self.purpose,include_payload=True,
                         expected_checkpoint_sha256=self.cp.sha256)]
        self.assertTrue(all(r == results[0] for r in results))
        self.blocked(results[0], "A04")

    def test_explicit_scope_checkpoint_and_owner_required_before_io(self):
        self.register()
        ch = self.grant()
        with patch.object(self.reader, "_read_at", side_effect=AssertionError("invalid scope IO")):
            for kw in (dict(expected_checkpoint_sha256=None), dict(expected_checkpoint_sha256="X"*64),
                       dict(include_payload=1), dict(presentation="LIVE"), dict(purpose="unknown"),
                       dict(include_payload=False,expected_checkpoint_sha256=self.cp.sha256)):
                with self.subTest(kw=kw):
                    self.blocked(self.supply(ch, **kw), "CONFIGURATION")
            result = supplied.supply_view(self.reader,self.temporal,object(),ch,self.obs,
                purpose=self.purpose,include_payload=True,expected_checkpoint_sha256=self.cp.sha256)
            self.blocked(result, "COMPOSITION")
        self.assertEqual(self.reader.stats(self.owner)["payload_releases"], 0)

    def test_checkpoint_mismatch_and_no_assessment(self):
        self.register()
        result = self.supply(self.grant(max_reads=2), expected="0"*64)
        self.blocked(result, "A05")
        self.assertEqual(self.temporal.stats(self.owner)["records"], 0)

    def test_expiry_or_revocation_during_assessment_no_view(self):
        for mode in ("expiry", "revoke", "withhold"):
            with self.subTest(mode=mode):
                owner, clock = object(), Clock()
                reader = a04.LocalEvidenceReader(self.store.root, owner=owner, clock_ns=clock)
                temporal = a06.TemporalReview(owner=owner,
                    clock=a06.HostClock("synthetic-host","synthetic-domain","synthetic-boot"),clock_ns=clock)
                reader.register_evidence(owner, canonical_json(self.ref), purposes=frozenset({self.purpose}),
                    retention_seconds=60, metadata_consent=True, payload_consent=True)
                ch = reader.grant(owner,self.obs,purpose=self.purpose,ttl_seconds=1,payload=True,max_reads=2)
                assess = temporal.assess
                def intervene(*args, **kwargs):
                    result = assess(*args, **kwargs)
                    if mode == "expiry": clock.advance(1)
                    elif mode == "revoke": reader.revoke(owner,ch)
                    else: reader.withhold(owner,self.obs,scope="payload",state="REDACTED")
                    return result
                with patch.object(temporal,"assess",side_effect=intervene):
                    result = supplied.supply_view(reader,temporal,owner,ch,self.obs,purpose=self.purpose,
                        include_payload=True,expected_checkpoint_sha256=self.cp.sha256)
                self.blocked(result,"A04_RECHECK")
                self.assertEqual(reader.stats(owner)["payload_releases"],1)
                self.assertEqual(temporal.stats(owner)["records"],1)
                reader.close(owner)
                temporal.close(owner)

    def test_one_read_or_one_payload_budget_cannot_release_view(self):
        for budget in (dict(max_reads=1),dict(max_reads=2,max_total_payload_bytes=self.cp.payload_size_bytes)):
            with self.subTest(budget=budget):
                # Separate temporal ledger; a failed last read remains inert.
                temporal = a06.TemporalReview(owner=self.owner,
                    clock=a06.HostClock("synthetic-host","synthetic-domain","synthetic-boot"),clock_ns=self.clock)
                if self.reader.stats(self.owner)["policy_records"] == 0:
                    self.register()
                ch=self.grant(**budget)
                result=supplied.supply_view(self.reader,temporal,self.owner,ch,self.obs,
                    purpose=self.purpose,include_payload=True,expected_checkpoint_sha256=self.cp.sha256)
                self.blocked(result,"A04_RECHECK")
                self.assertEqual(temporal.stats(self.owner)["records"],1)
                temporal.close(self.owner)

    def test_duplicate_and_metadata_to_payload_do_not_reissue_or_refresh(self):
        self.register()
        ch=self.grant(max_reads=6)
        first=self.supply(ch,payload=False)
        self.assertEqual(first.status,"SUPPLIED")
        original=first.view.assessment_json
        self.clock.advance(1)
        for payload in (False,True):
            result=self.supply(ch,payload=payload,presentation="REPLAY")
            self.assertEqual(result.status,"DUPLICATE")
            self.assertIsNone(result.view)
        self.assertEqual(first.view.assessment_json,original)
        self.assertEqual(self.temporal.stats(self.owner)["records"],1)

    def test_recheck_independent_local_access_and_no_report_refresh(self):
        self.register()
        ch=self.grant(max_reads=4)
        v=self.supply(ch).view
        before=v.assessment_json
        records=self.temporal.stats(self.owner)
        self.clock.advance(1)
        result=self.recheck(ch,v)
        self.assertEqual(result.status,"MATCHED_LOCAL_CONTENT")
        self.assertIsNone(result.view)
        self.assertFalse(result.current_authority_verified)
        self.assertEqual(self.temporal.stats(self.owner),records)
        self.assertEqual(v.assessment_json,before)
        self.assertEqual(self.reader.stats(self.owner)["payload_releases"],4)

    def test_revoked_old_channel_never_authorized_by_detached_view(self):
        self.register()
        ch=self.grant(max_reads=4)
        v=self.supply(ch).view
        self.reader.revoke(self.owner,ch)
        with patch.object(self.reader,"_read_at",side_effect=AssertionError("revoked IO")):
            self.blocked(self.recheck(ch,v),"A04")
        # A fresh explicit grant is independent, not revival of old lease.
        new=self.grant(max_reads=2)
        result=self.recheck(new,v)
        self.assertEqual(result.status,"MATCHED_LOCAL_CONTENT")
        self.assertFalse(result.current_authority_verified)
        self.blocked(self.recheck(ch,v),"A04")

    def test_cross_purpose_and_payload_scope_cannot_reuse_view(self):
        self.register()
        v=self.supply(self.grant(max_reads=2)).view
        other=self.grant(purpose="cognition",max_reads=2)
        with patch.object(a05,"verify_selected",side_effect=AssertionError("mismatch A05")):
            self.blocked(self.recheck(other,v,purpose="cognition"),"COMPARISON")
            metadata=self.grant(payload=False,max_reads=2)
            self.blocked(self.recheck(metadata,v,payload=False),"COMPARISON")

    def test_independent_assessment_pin_and_typed_fields_required(self):
        self.register()
        v=self.supply(self.grant(max_reads=2)).view
        report=json.loads(v.assessment_json)
        report["assessment_monotonic_ns"]+=1
        changed=canonical_json(report)
        forged=replace(v,assessment_json=changed,assessment_sha256=digest(changed))
        self.blocked(self.recheck(self.grant(max_reads=2),forged,
                                  expected_assessment_sha256=v.assessment_sha256),"COMPARISON")
        for forged in (replace(v,reference_sha256="0"*64),replace(v,source_verified=0),
                       replace(v,current_authority_verified=True),replace(v,checkpoint_sha256="1"*64)):
            with self.subTest(field=repr(forged)):
                self.blocked(self.recheck(self.grant(max_reads=2),forged),"COMPARISON")

    def test_corrupt_missing_and_changed_content_never_release(self):
        self.register()
        raw=self.payload_path.read_bytes()
        v=self.supply(self.grant(max_reads=2)).view
        self.payload_path.write_bytes(b"x"*len(raw))
        self.blocked(self.recheck(self.grant(max_reads=2),v),"A04")
        self.payload_path.unlink()
        self.blocked(self.recheck(self.grant(max_reads=2),v),"A04")
        self.assertEqual(v.payload_bytes,raw)

    def test_metadata_recheck_uses_no_payload_or_checkpoint(self):
        self.register(payload=False)
        ch=self.grant(payload=False,max_reads=4)
        v=self.supply(ch,payload=False).view
        self.payload_path.unlink()
        with patch.object(a05,"verify_selected",side_effect=AssertionError("metadata A05")), \
                patch.object(self.reader,"_read_at",wraps=self.reader._read_at) as io:
            result=self.recheck(ch,v,payload=False)
        self.assertEqual(result.status,"MATCHED_LOCAL_CONTENT")
        self.assertEqual(io.call_count,2)
        self.assertTrue(all(call.args[0]==self.store.observations for call in io.call_args_list))

    def test_sequence_alias_remains_blocked(self):
        self.register()
        self.assertEqual(self.supply(self.grant(max_reads=2)).status,"SUPPLIED")
        row=self.make_row(self.scope)
        row["payload"]["console_ingest_sample"]["temperature_c"]=24.0
        env,_=record_sample(self.store,row)
        obs=env["observation_id_str"]
        self.assertNotEqual(obs,self.obs)
        ref=verified_ref_from_store(self.store,obs)
        cp=a05.verify_selected(self.store.root,obs).checkpoint
        self.register(ref=ref)
        ch=self.grant(obs=obs,max_reads=2)
        result=supplied.supply_view(self.reader,self.temporal,self.owner,ch,obs,
            purpose=self.purpose,include_payload=True,expected_checkpoint_sha256=cp.sha256)
        self.blocked(result,"A06")

    def test_raw_envelope_commitment_distinct_from_semantic_reference(self):
        self.register()
        v=self.supply(self.grant(max_reads=2)).view
        path=self.store.observations/(self.obs+".json")
        # A04 sees the same semantic envelope/ref; A05 exact raw checkpoint
        # must nevertheless reject different serialization at a later check.
        path.write_text(json.dumps(json.loads(path.read_bytes()), indent=2))
        first=self.reader.read(self.grant(max_reads=1), self.obs,
            purpose=self.purpose,include_payload=True)
        self.assertEqual(first.reference_json,v.reference_json)
        self.assertEqual(first.payload_bytes,v.payload_bytes)
        self.blocked(self.recheck(self.grant(max_reads=2),v),"A05")
        self.assertEqual(v.checkpoint_sha256,self.cp.sha256)

    def test_recheck_expiry_during_inspection_returns_no_match(self):
        self.register()
        v=self.supply(self.grant(max_reads=2)).view
        ch=self.grant(ttl=1,max_reads=2)
        verify=a05.verify_selected
        def expire(*args, **kw):
            result=verify(*args,**kw)
            self.clock.advance(1)
            return result
        with patch.object(a05,"verify_selected",side_effect=expire):
            self.blocked(self.recheck(ch,v),"A04_RECHECK")
        self.assertEqual(self.temporal.stats(self.owner)["records"],1)

    def test_retention_and_reader_replacement_do_not_revive_old_channel(self):
        self.register(retention=1)
        ch=self.grant(max_reads=4)
        v=self.supply(ch).view
        self.clock.advance(1)
        self.blocked(self.recheck(ch,v),"A04")
        self.reader.close(self.owner)
        fresh=a04.LocalEvidenceReader(self.store.root,owner=self.owner,clock_ns=self.clock)
        self.addCleanup(fresh.close,self.owner)
        fresh.register_evidence(self.owner,canonical_json(self.ref),
             purposes=frozenset({self.purpose}),retention_seconds=60,
             metadata_consent=True,payload_consent=True)
        def check(channel):
            return supplied.recheck_view(fresh,self.owner,channel,self.obs,
                purpose=self.purpose,view=v,include_payload=True,
                expected_checkpoint_sha256=self.cp.sha256,
                expected_assessment_sha256=v.assessment_sha256,
                expected_view_sha256=v.historical_commitment_sha256)
        self.blocked(check(ch),"A04")
        new=fresh.grant(self.owner,self.obs,purpose=self.purpose,
                         ttl_seconds=1,payload=True,max_reads=2)
        self.assertEqual(check(new).status,"MATCHED_LOCAL_CONTENT")
        self.assertFalse(check(ch).current_authority_verified)

    def test_unknown_profile_cannot_be_promoted_by_composition(self):
        for ref in (dict(self.ref,modality="joint"),dict(self.ref,modality="encoder"),
                    dict(self.ref,modality="audio",payload_media_type="audio/wav")):
            with self.subTest(modality=ref["modality"]),self.assertRaises(a04.AccessError):
                self.register(ref=ref)
        self.blocked(self.supply(object()),"A04")

    def test_no_store_mutation_no_legacy_scan_and_no_extra_authority(self):
        self.register()
        before={p.relative_to(self.store.root):p.read_bytes()
                for p in self.store.root.rglob("*") if p.is_file()}
        ch=self.grant(max_reads=4)
        with patch.object(EvidenceStore,"verify",side_effect=AssertionError("global scan")), \
                patch.object(self.reader,"grant",side_effect=AssertionError("new grant")):
            result=self.supply(ch)
            self.assertEqual(result.status,"SUPPLIED")
            self.assertEqual(self.recheck(ch,result.view).status,"MATCHED_LOCAL_CONTENT")
        self.assertEqual(before,{p.relative_to(self.store.root):p.read_bytes()
                                 for p in self.store.root.rglob("*") if p.is_file()})
        self.assert_historical(result.view)


class SuppliedScopeTests(unittest.TestCase):
    def test_exact_additive_scope(self):
        baseline=guard.tree(guard.A04B_BASE)
        current=guard.tree(guard.A04B1)
        guard.verify_a04b_scope(baseline,current)
        self.assertEqual((len(baseline),len(current)),(134,138))

    def test_historical_source_schema_and_test_drift_rejected(self):
        baseline=guard.tree(guard.A04B_BASE)
        current=guard.tree(guard.A04B1)
        guard.verify_a04b_scope(baseline,current)
        for path in (b"src/reality_ingress/evidence_access.py",
                     b"src/reality_ingress/integrity_inspection.py",
                     b"src/reality_ingress/temporal_review.py",
                     b"contracts/consumer-observation-ref.v0.1-candidate.schema.json",
                     b"tests_live_order/test_receiver_order.py"):
            with self.subTest(path=path):
                changed=dict(current)
                changed[path]=b"100644 blob "+b"0"*40
                with self.assertRaises(guard.ScopeError):
                    guard.verify_a04b_scope(baseline,changed)
        changed=dict(current)
        del changed[b"src/reality_ingress/supplied_view.py"]
        with self.assertRaises(guard.ScopeError):
            guard.verify_a04b_scope(baseline,changed)
