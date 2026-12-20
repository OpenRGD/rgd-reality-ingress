"""Public synthetic successor fixtures, not a private exporter execution."""
from copy import deepcopy
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

from reality_ingress import bounded_intake as intake
from reality_ingress.evidence import EvidenceStore
from reality_ingress.consumer_ref import verified_ref_from_store
from reality_ingress.evidence_access import LocalEvidenceReader
from reality_ingress.integrity_inspection import verify_selected
from reality_ingress.generic import canonical_json, record_sample
from reality_ingress.temporal_review import HostClock, TemporalReview
from scripts.pilot_review import review_record

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tests_intake"))
from test_bounded_intake import scope_fixture,row_fixture

class CompatTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.spool=self.root/"spool";self.spool.mkdir(mode=0o700)
        self.oldscope=scope_fixture(intake.GENERALIZED)
        self.scope=replace(self.oldscope,producer=intake.GENERALIZED_A5)
        # Synthetic fixture, explicitly built for a5; never relabel owner data.
        self.row=row_fixture(self.oldscope,1,1_000_000_000)
        self.row["producer_str"]=self.scope.producer
        self.path=self.spool/self.scope.filename
        self.write([self.row])
    def write(self,rows):
        return self.write_raw(b"".join(canonical_json(r)+b"\n" for r in rows),len(rows))
    def write_raw(self,raw,n):
        self.path.write_bytes(raw);self.path.chmod(0o600)
        self.report={"state":"COMPLETED","filename":self.scope.filename,
                     "sha256":hashlib.sha256(raw).hexdigest(),"written_bytes":len(raw),
                     "written":n,"enqueued":n,"error_code":None,
                     "history_committed":False,"actuation_enabled":False}
        return raw
    def preview(self,report=None,scope=None,**kw):
        return intake.preview_spool(self.spool,scope or self.scope,self.report if report is None else report,**kw)
    def apply(self,store,report=None,sha=None,scope=None):
        return intake.apply_spool(store,self.spool,scope or self.scope,
            self.report if report is None else report,
            expected_spool_sha256=sha or hashlib.sha256(self.path.read_bytes()).hexdigest())
    def no_writes(self,store):
        self.assertEqual(list(store.observations.iterdir()),[])
        self.assertEqual(list(store.payloads.rglob("*.bin")),[])

    def test_exact_a5_full_chain_and_legacy_identity(self):
        p=self.preview();self.assertEqual(p.status,"PREVIEW",p)
        self.assertEqual(p.spool_sha256,self.report["sha256"])
        store=EvidenceStore(self.root/"store")
        legacy=EvidenceStore(self.root/"legacy")
        applied=self.apply(store,sha=p.spool_sha256)
        self.assertEqual((applied.status,applied.created),("IMPORTED",1))
        env,_=record_sample(legacy,self.row);obs=env["observation_id_str"]
        self.assertEqual(store.get_observation(obs),env)
        path=store.root/env["evidence"]["payload_ref_str"]
        self.assertEqual(path.read_bytes(),canonical_json(self.row))
        ref=verified_ref_from_store(store,obs)
        owner=object();reader=LocalEvidenceReader(store.root,owner=owner)
        reader.register_evidence(owner,canonical_json(ref),purposes=frozenset({"diagnostics"}),
             retention_seconds=60,metadata_consent=True,payload_consent=True)
        ch=reader.grant(owner,obs,purpose="diagnostics",ttl_seconds=30,payload=True,max_reads=5)
        view=reader.read(ch,obs,purpose="diagnostics",include_payload=True)
        self.assertEqual(view.status,"PAYLOAD_RESOLVED")
        self.assertEqual(view.payload_bytes,canonical_json(self.row))
        self.assertEqual(json.loads(view.payload_bytes)["producer_str"],intake.GENERALIZED_A5)
        proof=verify_selected(store.root,obs);self.assertEqual(proof.status,"CHECKED")
        temporal=TemporalReview(owner=owner,clock=HostClock("synthetic-host","synthetic-domain","synthetic-boot"))
        first=review_record(reader,temporal,owner,ch,obs,expected_checkpoint_sha256=proof.checkpoint.sha256)
        self.assertEqual(first.status,"REVIEWED",first)
        self.assertEqual(first.receipt_age_state,"UNKNOWN");self.assertFalse(first.live_delivery)
        self.assertFalse(first.physical_authorized)
        again=self.apply(store,sha=p.spool_sha256)
        self.assertEqual((again.created,again.already_present),(0,1))
        duplicate=review_record(reader,temporal,owner,ch,obs,presentation="REPLAY",
                                expected_checkpoint_sha256=proof.checkpoint.sha256)
        self.assertEqual(duplicate.status,"DUPLICATE")
        self.assertEqual(temporal.stats(owner)["records"],1)

    def test_required_digest_and_size(self):
        store=EvidenceStore(self.root/"store")
        for key,reason in (("sha256","COMPLETION_DIGEST_REQUIRED"),
                           ("written_bytes","COMPLETION_BYTES_REQUIRED")):
            bad={k:v for k,v in self.report.items() if k!=key}
            with self.subTest(key=key):
                self.assertEqual(self.preview(bad).reason,reason)
                self.assertEqual(self.apply(store,bad).reason,reason)
                self.no_writes(store)

    def test_invalid_digest_representation(self):
        for digest in (None,True,123,"","F"*64,"f"*63,"g"*64,"f"*64+"\n"):
            self.assertEqual(self.preview(dict(self.report,sha256=digest)).reason,
                             "COMPLETION_DIGEST_REQUIRED")

    def test_mismatch_despite_correct_preview_hash(self):
        p=self.preview();self.assertEqual(p.status,"PREVIEW")
        store=EvidenceStore(self.root/"store")
        bad=dict(self.report,sha256="0"*64)
        self.assertEqual(self.preview(bad).reason,"COMPLETION_DIGEST_MISMATCH")
        self.assertEqual(self.apply(store,bad,sha=p.spool_sha256).reason,"COMPLETION_DIGEST_MISMATCH")
        self.no_writes(store)

    def test_raw_spool_hash_not_canonical_payload_hash(self):
        # Permitted formatting change is part of transfer bytes, not the
        # legacy canonical stored payload. The producer report must match raw.
        raw=self.write_raw(json.dumps(self.row,ensure_ascii=True,sort_keys=False).encode()+b"\n",1)
        self.assertNotEqual(raw,canonical_json(self.row)+b"\n")
        self.assertEqual(self.preview().status,"PREVIEW")
        wrong=hashlib.sha256(canonical_json(self.row)+b"\n").hexdigest()
        self.assertEqual(self.preview(dict(self.report,sha256=wrong)).reason,"COMPLETION_DIGEST_MISMATCH")

    def test_same_size_content_change_after_report(self):
        raw=self.path.read_bytes()
        changed=raw.replace(b'21.0',b'22.0',1)
        if changed==raw:
            changed=raw.replace(b'"sequence":1',b'"sequence":2',1)
        self.assertNotEqual(raw,changed)
        self.assertEqual(len(raw),len(changed))
        self.path.write_bytes(changed)
        store=EvidenceStore(self.root/"store")
        self.assertEqual(self.apply(store).reason,"COMPLETION_DIGEST_MISMATCH")
        self.no_writes(store)

    def test_updated_report_still_requires_original_preview(self):
        original=self.preview().spool_sha256
        row=deepcopy(self.row);row["payload"]["console_ingest_sample"]["temperature_c"]=23.0
        self.write([row])
        store=EvidenceStore(self.root/"store")
        self.assertEqual(self.apply(store,sha=original).reason,"PREVIEW_HASH_MISMATCH")
        self.no_writes(store)

    def test_completion_and_budgets_still_fail_closed(self):
        for changes in ({"state":"FAILED"},{"state":"EMPTY"},{"state":"WRITER_TIMEOUT"},
                        {"filename":"other.jsonl"},{"written":2,"enqueued":2},
                        {"written_bytes":True},{"written_bytes":0},{"written_bytes":999},
                        {"error_code":"EXPORT_FAILED"},{"actuation_enabled":True}):
            self.assertEqual(self.preview(dict(self.report,**changes)).status,"REJECTED")
        self.assertEqual(self.preview(limits=intake.IntakeLimits(max_spool_bytes=10)).status,"REJECTED")
        self.assertEqual(self.preview(limits=intake.IntakeLimits(max_planned_write_bytes=1)).status,"REJECTED")
        (self.spool/(self.scope.filename+".part")).write_bytes(b"partial")
        self.assertEqual(self.preview().reason,"PART_FILE_PRESENT")

    def test_old_versions_no_digest_required(self):
        for scope in (self.oldscope,scope_fixture()):
            with self.subTest(scope=scope):
                self.scope=scope
                self.path=self.spool/scope.filename
                self.write([row_fixture(scope)])
                old={k:v for k,v in self.report.items() if k not in ("sha256","written_bytes")}
                self.assertEqual(self.preview(old,scope).status,"PREVIEW")

    def test_explicit_allowlist_no_version_range_or_relabel(self):
        for label in (intake.GENERALIZED_A5.replace("a5","a6"),
                      intake.GENERALIZED_A5+"-other","rgd-imu/0.1.0a5"):
            with self.assertRaises(intake.IntakeError):
                replace(self.scope,producer=label)
        self.assertEqual(self.preview(scope=self.oldscope).reason,"SOURCE_SCOPE_MISMATCH")
        # Legacy shape without the generalized metadata must not be accepted.
        row=row_fixture(scope_fixture());row["producer_str"]=self.scope.producer
        self.write([row])
        self.assertEqual(self.preview().reason,"UNSUPPORTED_IMU_REPRESENTATION")

    def test_a5_authority_and_native_numeric_checks_not_relaxed(self):
        for field,value in (("synchronized",True),("decision_eligible",True),
                            ("host_receipt_span_ns",2**64)):
            row=deepcopy(self.row);row["payload"][field]=value;self.write([row])
            self.assertEqual(self.preview().status,"REJECTED")

if __name__=="__main__":
    unittest.main()
