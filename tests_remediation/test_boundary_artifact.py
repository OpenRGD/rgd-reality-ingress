"""01B selected original bytes / origin, owner-local synthetic fixtures only."""
from dataclasses import replace
import fcntl
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from reality_ingress import bounded_intake as ri
from reality_ingress import boundary_artifact as ba
from reality_ingress import sealed_batch as sb
from reality_ingress.integrity_inspection import audit_inventory
from reality_ingress.evidence import EvidenceStore
from reality_ingress.generic import canonical_json, record_sample, ingest_jsonl
from reality_ingress.interop_numeric import MAX_U64
from reality_ingress.consumer_ref import verified_ref_from_store
from test_bounded_intake import scope_fixture, row_fixture as historical_row_fixture


def row_fixture(scope, seq=1, mono=123456789):
    # Reuse the frozen a4 shape; a5 adds its completion digest at spool level.
    row = historical_row_fixture(replace(scope, producer=ri.GENERALIZED),seq,mono)
    row["producer_str"] = scope.producer
    return row


def sha(data):
    return hashlib.sha256(data).hexdigest()


class BoundaryArtifactTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.spool = self.root / "source"
        self.spool.mkdir(mode=0o700)
        self.scope = scope_fixture(ri.GENERALIZED_A5)
        self.store = EvidenceStore(self.root / "store")
        self.reference = EvidenceStore(self.root / "legacy-reference")
        self.row = row_fixture(self.scope, 1)
        self.write([self.row])

    def write(self, rows, raw=None):
        self.raw = raw if raw is not None else b"".join(canonical_json(r)+b"\n" for r in rows)
        self.path = self.spool/self.scope.filename
        self.path.write_bytes(self.raw)
        self.path.chmod(0o600)
        self.completion = {"state":"COMPLETED","filename":self.scope.filename,
            "written":len(rows),"enqueued":len(rows),"written_bytes":len(self.raw),
            "sha256":sha(self.raw),"error_class":None,"history_committed":False,
            "actuation_enabled":False}

    def preview(self, context="physical_claimed", **kw):
        return ba.preview_boundary_spool(self.spool,self.scope,self.completion,
                                         context=context,**kw)

    def apply(self, context="physical_claimed", preview=None, **kw):
        p = self.preview(context) if preview is None else preview
        args = dict(context=context, expected_spool_sha256=p.spool_sha256,
                    expected_association_sha256=p.association_sha256, retain_original=True)
        args.update(kw)
        return ba.apply_boundary_spool(self.store,self.spool,self.scope,self.completion,**args)

    def paths(self, receipt):
        folder = self.store.root/ba.DIRECTORY
        return folder/(receipt.spool_sha256+".jsonl"),folder/(receipt.spool_sha256+".json")

    def verify(self, receipt, **kw):
        return ba.verify_boundary_artifact(self.store,
            expected_spool_sha256=receipt.spool_sha256,
            expected_association_sha256=receipt.association_sha256, **kw)

    def no_projection(self):
        self.assertEqual(list(self.store.observations.iterdir()),[])
        self.assertEqual(list(self.store.payloads.rglob("*.bin")),[])

    def no_custody(self):
        self.assertFalse((self.store.root/ba.DIRECTORY).exists())
        self.no_projection()

    def assert_no_authority(self, receipt):
        for k in ("source_verified","robot_binding_verified","time_qualified",
                  "history_committed","actuation_enabled"):
            self.assertIs(getattr(receipt,k),False)

    def test_exact_bytes_and_legacy_id_with_independent_verification(self):
        raw = (canonical_json(self.row)+b"\n").replace(b"9.81",b"9.8100",1).replace(b"{",b"{ ",1)
        self.write([self.row],raw)
        p = self.preview()
        self.assertEqual(p.status,"PREVIEW")
        self.no_custody()
        result = self.apply(preview=p)
        self.assertEqual((result.status,result.created,result.projection_confirmed),
                         ("IMPORTED",1,1))
        self.assertTrue(result.boundary_confirmed)
        artifact, association = self.paths(p)
        self.assertEqual(artifact.read_bytes(),raw)
        self.assertEqual(sha(artifact.read_bytes()),p.spool_sha256)
        self.assertEqual(sha(association.read_bytes()),p.association_sha256)
        manifest=json.loads(association.read_bytes())
        env,_=record_sample(self.reference,self.row)
        obs=env["observation_id_str"]
        row=manifest["rows"][0]
        self.assertEqual(row["planned_observation_id"],obs)
        self.assertEqual(row["line_sha256"],sha(raw))
        self.assertEqual(row["canonical_sha256"],sha(canonical_json(self.row)))
        payload=self.store.root/env["evidence"]["payload_ref_str"]
        self.assertEqual(payload.read_bytes(),canonical_json(self.row))
        self.assertEqual(self.store.get_observation(obs),env)
        self.assertEqual(verified_ref_from_store(self.store,obs)["observation_id"],obs)
        self.assertEqual(self.store.verify()["status"],"PASS")
        self.path.unlink() # prove selected verification doesn't require source path
        verified=self.verify(p)
        self.assertEqual((verified.status,verified.projection_confirmed),
                         ("MATCHED_SELECTED_BOUNDARY",1))
        self.assert_no_authority(verified)

    def test_semantically_equal_distinct_originals_remain_distinct(self):
        a=canonical_json(self.row)+b"\n"
        b=a.replace(b"9.81",b"9.8100",1).replace(b"{",b"{ ",1)
        self.write([self.row],a)
        x=self.apply()
        self.write([self.row],b)
        y=self.apply()
        self.assertEqual((x.created,y.created,y.already_present),(1,0,1))
        self.assertNotEqual(x.spool_sha256,y.spool_sha256)
        self.assertNotEqual(x.association_sha256,y.association_sha256)
        self.assertEqual(self.paths(x)[0].read_bytes(),a)
        self.assertEqual(self.paths(y)[0].read_bytes(),b)
        self.assertEqual(len(list(self.store.observations.glob("*.json"))),1)
        self.assertEqual(self.verify(x).status,"MATCHED_SELECTED_BOUNDARY")
        self.assertEqual(self.verify(y).status,"MATCHED_SELECTED_BOUNDARY")

    def test_duplicate_rows_preserve_exact_line_map(self):
        a=canonical_json(self.row)+b"\n"
        b=a.replace(b"{",b"{ ",1)
        self.write([self.row,self.row],a+b)
        result=self.apply()
        self.assertEqual((result.status,result.input_rows,result.unique_rows,result.created),
                         ("IMPORTED",2,1,1))
        manifest=json.loads(self.paths(result)[1].read_bytes())
        rows=manifest["rows"]
        self.assertEqual(len(rows),2)
        self.assertEqual([x["offset_bytes"] for x in rows],[0,len(a)])
        for row in rows:
            start=row["offset_bytes"]
            exact=(a+b)[start:start+row["length_bytes"]]
            self.assertEqual(sha(exact),row["line_sha256"])
        self.assertEqual(rows[0]["planned_observation_id"],rows[1]["planned_observation_id"])
        self.assertEqual(self.verify(result).status,"MATCHED_SELECTED_BOUNDARY")

    def test_nonphysical_contexts_retained_without_projection(self):
        for context,claim in (("synthetic","synthetic"),("simulated","simulated"),
                              ("unknown","unknown"),("replay","physical")):
            with self.subTest(context=context):
                self.store=EvidenceStore(self.root/("store-"+context))
                row=json.loads(canonical_json(self.row))
                row["payload"]["source_kind_claim"]=claim
                self.write([row])
                result=self.apply(context)
                self.assertEqual((result.status,result.projection_confirmed),
                                 ("RETAINED_ONLY",0))
                self.assertTrue(result.boundary_confirmed)
                self.assertEqual(self.paths(result)[0].read_bytes(),self.raw)
                manifest=json.loads(self.paths(result)[1].read_bytes())
                self.assertEqual(manifest["projection"],"not_admitted")
                self.assertEqual(manifest["capture_context_claim"],context)
                self.assertEqual(manifest["rows"][0]["source_kind_claim"],claim)
                self.no_projection()
                self.assertEqual(self.verify(result).status,"MATCHED_SELECTED_BOUNDARY")
                self.assert_no_authority(result)
                if claim!="physical":
                    self.assertEqual(ri.preview_spool(self.spool,self.scope,self.completion).status,
                                     "REJECTED")

    def test_context_mismatch_false_authority_and_mixed_claim_rejected(self):
        row=json.loads(canonical_json(self.row))
        row["payload"]["source_kind_claim"]="synthetic"
        self.write([row])
        self.assertEqual(self.preview().status,"REJECTED")
        self.assertEqual(self.preview("simulated").status,"REJECTED")
        row["payload"]["source_verified"]=True
        self.write([row])
        self.assertEqual(self.preview("synthetic").status,"REJECTED")
        second=row_fixture(self.scope,2,123456790)
        row["payload"]["source_verified"]=False
        self.write([row,second])
        self.assertEqual(self.preview("synthetic").status,"REJECTED")
        self.no_custody()

    def test_explicit_retention_and_both_preview_hashes_required(self):
        p=self.preview()
        for kw,reason in (
            ({"retain_original":False},"EXPLICIT_ORIGINAL_RETENTION_REQUIRED"),
            ({"expected_spool_sha256":"0"*64},"PREVIEW_HASH_MISMATCH"),
            ({"expected_association_sha256":"0"*64},"ASSOCIATION_HASH_MISMATCH")):
            r=self.apply(preview=p,**kw)
            self.assertEqual((r.status,r.reason),("REJECTED",reason))
            self.no_custody()
        # Changing context while presenting the former receipt cannot authorize it.
        self.assertEqual(self.apply("replay",preview=p).reason,"ASSOCIATION_HASH_MISMATCH")
        self.no_custody()
        small=ri.IntakeLimits(max_planned_write_bytes=p.planned_write_bytes-1)
        self.assertEqual(self.preview(limits=small).reason,"PLANNED_WRITE_BYTE_LIMIT")

    def test_same_raw_context_conflict_is_immutable(self):
        retained=self.apply("replay")
        self.assertEqual(retained.status,"RETAINED_ONLY")
        a,m=self.paths(retained)
        before=(a.read_bytes(),m.read_bytes(),m.stat().st_ino)
        r=self.apply()
        self.assertEqual(r.status,"REJECTED")
        self.assertEqual(before,(a.read_bytes(),m.read_bytes(),m.stat().st_ino))
        self.no_projection()
        again=self.apply("replay")
        self.assertEqual(again.status,"RETAINED_ONLY")
        self.assertEqual(before,(a.read_bytes(),m.read_bytes(),m.stat().st_ino))

    def test_interrupted_projection_does_not_claim_completed_batch(self):
        p=self.preview()
        with patch.object(ri,"_commit_prepared",side_effect=OSError("fault")):
            result=self.apply(preview=p)
        self.assertEqual((result.status,result.boundary_confirmed,result.projection_confirmed),
                         ("PARTIAL_OR_UNCERTAIN",True,0))
        self.assertEqual(self.paths(p)[0].read_bytes(),self.raw)
        self.assertEqual(self.verify(p).status,"REJECTED")
        self.assertEqual(self.apply(preview=p).status,"IMPORTED")
        self.assertEqual(self.verify(p).status,"MATCHED_SELECTED_BOUNDARY")

    def test_process_exit_after_original_or_association_link(self):
        for part in (0,1):
            with self.subTest(part=part):
                self.store=EvidenceStore(self.root/("crash-"+str(part)))
                p=self.preview()
                target=self.paths(p)[part]
                pid=os.fork()
                if pid==0:
                    try:
                        real=os.link
                        def link(src,dst,*a,**kw):
                            result=real(src,dst,*a,**kw)
                            if Path(dst).name==target.name:
                                os._exit(79)
                            return result
                        os.link=link
                        self.apply(preview=p)
                        os._exit(80)
                    except BaseException:
                        os._exit(81)
                _,status=os.waitpid(pid,0)
                self.assertEqual(os.waitstatus_to_exitcode(status),79)
                self.assertEqual(target.stat().st_nlink,2)
                self.assertEqual(self.verify(p).status,"REJECTED")
                inode=target.stat().st_ino
                self.assertEqual(self.apply(preview=p).status,"IMPORTED")
                self.assertEqual(target.stat().st_ino,inode)
                self.assertEqual(target.stat().st_nlink,1)
                self.assertEqual(self.verify(p).status,"MATCHED_SELECTED_BOUNDARY")
                self.assertEqual(list(self.store.root.rglob(".incoming-*")),[])

    def test_tampering_and_missing_original_or_projection_refused(self):
        for what in ("raw","manifest","projection"):
            with self.subTest(what=what):
                self.store=EvidenceStore(self.root/("tamper-"+what))
                p=self.apply()
                self.assertEqual(p.status,"IMPORTED")
                a,m=self.paths(p)
                if what=="raw":
                    a.write_bytes(b"wrong")
                elif what=="manifest":
                    m.write_bytes(b"{}")
                else:
                    next(self.store.observations.glob("*.json")).unlink()
                self.assertEqual(self.verify(p).status,"REJECTED")
                if what!="projection":
                    self.assertEqual(self.apply().status,"REJECTED")

    def test_legacy_path_unchanged_and_boundary_preflight_read_only(self):
        self.assertEqual(ri.preview_spool(self.spool,self.scope,self.completion).status,"PREVIEW")
        result=ri.apply_spool(self.store,self.spool,self.scope,self.completion,
                              expected_spool_sha256=sha(self.raw))
        self.assertEqual(result.status,"IMPORTED")
        self.assertFalse((self.store.root/ba.DIRECTORY).exists())
        p=self.preview()
        fd=os.open(self.store.root,os.O_RDONLY|os.O_DIRECTORY)
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            self.assertEqual(self.apply(preview=p).reason,"INTAKE_BUSY")
            self.assertEqual(self.verify(p).reason,"INTAKE_BUSY")
        finally:
            os.close(fd)
        old=os.umask(0o200)
        try:
            self.assertEqual(self.apply(preview=p).reason,"CREATION_MODE_MASK_UNSUPPORTED")
        finally:
            os.umask(old)
        self.assertFalse((self.store.root/ba.DIRECTORY).exists())
        result=self.apply(preview=p)
        self.assertEqual((result.status,result.created,result.already_present),("IMPORTED",0,1))

    def test_missing_or_changed_association_never_self_certifies(self):
        p=self.apply()
        a,m=self.paths(p)
        self.assertEqual(ba.verify_boundary_artifact(self.store,
            expected_spool_sha256=p.spool_sha256,
            expected_association_sha256="0"*64).reason,"ASSOCIATION_HASH_MISMATCH")
        m.unlink()
        self.assertEqual(self.verify(p).status,"REJECTED")
        self.assertEqual(self.apply().reason,"BOUNDARY_ASSOCIATION_MISSING")
        self.assertEqual(a.read_bytes(),self.raw)

    def test_coverage_counts_unique_labels_and_declared_exporter_counters(self):
        rows = [row_fixture(self.scope,n,123456789+n) for n in (1,2,5,6,10)]
        self.write(rows[:3]+[rows[0]]+rows[3:])
        self.completion.update(dropped=2,skipped_rate=3,skipped_limit=0)
        p = self.preview()
        c = p.coverage
        self.assertEqual(p.admission_status,"PREVIEW_STRICT_VALIDATED")
        self.assertFalse(p.boundary_confirmed)
        self.assertEqual((c.input_rows,c.unique_rows,c.duplicate_rows),(6,5,1))
        self.assertEqual((c.first_sequence,c.last_sequence,c.internal_absent_labels),(1,10,5))
        self.assertEqual([(g.first_absent,g.last_absent,g.absent_labels) for g in c.gaps],
                         [(3,4,2),(7,9,3)])
        self.assertTrue(all(g.classification=="ABSENT_FROM_SELECTED_SPOOL_CAUSE_UNKNOWN"
                            for g in c.gaps))
        self.assertEqual((c.exporter_dropped_claim,c.exporter_skipped_rate_claim,
                          c.exporter_skipped_limit_claim),(2,3,0))
        self.assertEqual(c.exporter_counter_basis,"SUPPLIED_A5_EXPORTER_COUNTERS_NOT_ATTESTED")
        self.assertEqual(c.acquisition_coverage,"UNKNOWN")
        self.assertIsNone(c.physically_not_observed_count)
        self.assertIsNone(c.physically_lost_count)
        self.assertIsNone(c.not_retained_count)
        self.assertIsNone(c.withheld_count)
        self.assertFalse(c.archive_completeness_verified)
        self.no_custody()
        result=self.apply(preview=p)
        self.assertEqual((result.status,result.created,result.admission_status),
                         ("IMPORTED",5,"SELECTED_CONTENT_COMMITTED"))
        verified=self.verify(p,require_coverage=True)
        self.assertEqual(verified.admission_status,"SELECTED_CONTENT_REVALIDATED")
        self.assertEqual(verified.coverage,c)
        self.assertEqual(verified.historical_admission_route,"UNKNOWN")
        manifest=json.loads(self.paths(p)[1].read_bytes())
        self.assertEqual(manifest["coverage"]["internal_absent_labels"],5)
        self.assertEqual(manifest["completion_claims"]["dropped"],2)
        self.assertEqual(manifest["admission"]["completion"],"SUPPLIED_A5_DIGEST_MATCHED")
        self.assert_no_authority(verified)

    def test_contiguous_selection_does_not_imply_acquisition_completeness(self):
        self.write([row_fixture(self.scope,7,10),row_fixture(self.scope,8,11)])
        p=self.preview()
        c=p.coverage
        self.assertEqual((c.first_sequence,c.last_sequence,c.internal_absent_labels),(7,8,0))
        self.assertEqual(c.gaps,())
        self.assertEqual((c.before_first,c.after_last,c.acquisition_coverage),
                         ("UNKNOWN","UNKNOWN","UNKNOWN"))
        self.assertIsNone(c.exporter_dropped_claim)
        self.assertEqual(c.exporter_counter_basis,"UNKNOWN")
        self.completion.update(dropped=0,skipped_rate=0,skipped_limit=0)
        q=self.preview()
        self.assertNotEqual(p.association_sha256,q.association_sha256)
        self.assertEqual(q.coverage.exporter_dropped_claim,0)
        self.assertEqual(q.coverage.acquisition_coverage,"UNKNOWN")
        self.assertEqual(self.apply(preview=p).reason,"ASSOCIATION_HASH_MISMATCH")
        self.no_custody()
        self.assertEqual(self.apply(preview=q).status,"IMPORTED")
        self.assertEqual(self.verify(q,require_coverage=True).coverage,q.coverage)

    def test_native_u64_gap_is_one_bounded_interval(self):
        self.write([row_fixture(self.scope,1,1),row_fixture(self.scope,MAX_U64,2)])
        p=self.preview()
        self.assertEqual(p.status,"PREVIEW")
        self.assertEqual(p.coverage.gaps,(ba.SequenceGap(2,MAX_U64-1,MAX_U64-2),))
        self.assertEqual(p.coverage.internal_absent_labels,MAX_U64-2)
        self.assertEqual(self.apply(preview=p).status,"IMPORTED")
        self.assertEqual(self.verify(p,require_coverage=True).coverage,p.coverage)

    def test_invalid_exporter_counters_fail_preflight_and_missing_remains_unknown(self):
        for key in ("dropped","skipped_rate","skipped_limit"):
            for value in (True,None,-1,0.5,"3",MAX_U64+1):
                with self.subTest(key=key,value=value):
                    self.completion[key]=value
                    self.assertEqual(self.preview().reason,"OUTSIDE_NATIVE_U64_DOMAIN")
                    self.no_custody()
                    del self.completion[key]
        self.completion["dropped"]=MAX_U64
        p=self.preview()
        self.assertEqual(p.coverage.exporter_dropped_claim,MAX_U64)
        self.assertIsNone(p.coverage.exporter_skipped_rate_claim)
        self.assertIsNone(p.coverage.exporter_skipped_limit_claim)

    def test_legacy_duplicate_key_import_cannot_supply_strict_admission(self):
        bad=canonical_json(self.row).replace(b'"temperature_c":null',
            b'"temperature_c":20.0,"temperature_c":99.0',1)+b"\n"
        self.assertIn(b'"temperature_c":20.0,"temperature_c":99.0',bad)
        self.write([self.row],bad)
        self.assertEqual(self.preview().reason,"INVALID_SOURCE_RECORD")
        legacy=ingest_jsonl(self.store,self.path)
        self.assertEqual(legacy["new_observations"],1)
        obs=next(self.store.observations.glob("*.json")).stem
        ref=verified_ref_from_store(self.store,obs)
        self.assertEqual(ref["integrity_status"],"verified_local_hash")
        self.assertNotIn("admission_status",ref)
        self.assertFalse((self.store.root/ba.DIRECTORY).exists())
        rejected=ba.verify_boundary_artifact(self.store,
            expected_spool_sha256=sha(bad), expected_association_sha256="0"*64,
            require_coverage=True)
        self.assertEqual(rejected.status,"REJECTED")
        self.assertIsNone(rejected.coverage)
        self.assertEqual(rejected.admission_status,"NOT_ESTABLISHED")
        # A separate valid strict artifact can establish present content
        # correspondence, never a historical import route for the old ID.
        good=json.loads(bad)
        self.write([good])
        p=self.apply()
        self.assertEqual((p.status,p.created,p.already_present),("IMPORTED",0,1))
        v=self.verify(p,require_coverage=True)
        self.assertEqual(v.admission_status,"SELECTED_CONTENT_REVALIDATED")
        self.assertEqual(v.historical_admission_route,"UNKNOWN")
        self.assertEqual(list(self.store.observations.glob("*.json"))[0].stem,obs)

    def test_01b_legacy_manifest_stays_immutable_and_does_not_supply_01c(self):
        self.completion.update(dropped=2,skipped_rate=3,skipped_limit=0)
        old=self.preview(profile=ba.LEGACY_PROFILE)
        self.assertEqual(self.apply(preview=old,profile=ba.LEGACY_PROFILE).status,"IMPORTED")
        a,m=self.paths(old)
        original=m.read_bytes()
        manifest=json.loads(original)
        self.assertEqual(manifest["profile"],ba.LEGACY_PROFILE)
        self.assertNotIn("coverage",manifest)
        self.assertNotIn("admission",manifest)
        self.assertNotIn("dropped",manifest["completion_claims"])
        verified=self.verify(old)
        self.assertEqual(verified.status,"MATCHED_SELECTED_BOUNDARY")
        self.assertIsNone(verified.coverage)
        self.assertEqual(verified.admission_status,"LEGACY_ASSOCIATION_NO_01C_ASSESSMENT")
        self.assertEqual(self.verify(old,require_coverage=True).reason,
                         "ADMISSION_COVERAGE_REQUIRED")
        self.assertEqual(self.apply().status,"REJECTED")
        self.assertEqual(m.read_bytes(),original)
        self.assertEqual(a.read_bytes(),self.raw)
        self.assertEqual(self.apply(preview=old,profile=ba.LEGACY_PROFILE).already_present,1)

    def test_derived_coverage_and_admission_tampering_even_with_new_digest_refused(self):
        self.write([row_fixture(self.scope,1,1),row_fixture(self.scope,50,2)])
        p=self.apply()
        _,m=self.paths(p)
        original=m.read_bytes()
        for section,key,value in (
            ("coverage","internal_absent_labels",0),
            ("coverage","acquisition_coverage","COMPLETE"),
            ("admission","historical_admission_route","STRICT_IMPORT_PROVEN")):
            with self.subTest(section=section,key=key):
                manifest=json.loads(original)
                manifest[section][key]=value
                altered=canonical_json(manifest)
                m.write_bytes(altered)
                self.assertEqual(self.verify(p,require_coverage=True).reason,
                                 "ASSOCIATION_HASH_MISMATCH")
                r=ba.verify_boundary_artifact(self.store,
                    expected_spool_sha256=p.spool_sha256,
                    expected_association_sha256=sha(altered), require_coverage=True)
                self.assertEqual(r.reason,"ASSOCIATION_RECONSTRUCTION_MISMATCH")
                self.assertIsNone(r.coverage)
                m.write_bytes(original)
        self.assertEqual(self.verify(p,require_coverage=True).status,"MATCHED_SELECTED_BOUNDARY")

    def test_partial_or_replay_does_not_certify_legacy_projection(self):
        self.write([row_fixture(self.scope,1,1),row_fixture(self.scope,50,2)])
        p=self.preview()
        with patch.object(ri,"_commit_prepared",side_effect=OSError("fault")):
            r=self.apply(preview=p)
        self.assertEqual((r.status,r.admission_status,r.projection_confirmed),
                         ("PARTIAL_OR_UNCERTAIN","PREVIEW_STRICT_VALIDATED",0))
        self.assertEqual(self.verify(p,require_coverage=True).status,"REJECTED")
        self.store=EvidenceStore(self.root/"replay-store")
        replay=self.apply("replay")
        self.assertEqual((replay.status,replay.projection_confirmed),("RETAINED_ONLY",0))
        v=self.verify(replay,require_coverage=True)
        self.assertEqual((v.admission_status,v.projection_confirmed),
                         ("SELECTED_CONTENT_REVALIDATED",0))
        self.assertEqual(v.coverage.acquisition_coverage,"UNKNOWN")
        self.no_projection()
        self.assert_no_authority(v)

    def prepare_batch(self, context="physical_claimed"):
        return sb.prepare_expected_batch(self.spool,self.scope,self.completion,
                                         context=context)

    def verify_batch(self, expected, **kw):
        args=dict(expected_receipt=expected.receipt,
                  expected_receipt_sha256=expected.receipt_sha256)
        args.update(kw)
        return sb.verify_expected_batch(self.store,**args)

    def apply_batch(self, expected, context="physical_claimed"):
        return ba.apply_boundary_spool(self.store,self.spool,self.scope,self.completion,
            context=context,expected_spool_sha256=expected.spool_sha256,
            expected_association_sha256=expected.association_sha256,retain_original=True)

    def expected_paths(self, expected):
        return [sb._path(self.store,m) for m in json.loads(expected.receipt)["members"]]

    def test_batch_preview_outside_store_and_independent_complete_check(self):
        rows=[row_fixture(self.scope,n,123456789+n) for n in (1,2,5)]
        self.write(rows+[rows[0]])
        expected=self.prepare_batch()
        self.assertEqual((expected.status,expected.expected_members),
                         ("EXPECTED_BATCH_PREPARED",8))
        self.assertEqual(expected,self.prepare_batch())
        self.no_custody()
        empty=self.verify_batch(expected)
        self.assertEqual((empty.status,empty.not_found_members,empty.matched_members),
                         ("INCOMPLETE_EXPECTED_BATCH",8,0))
        self.assertFalse(empty.membership_verified)
        self.assertFalse(empty.historical_presence_verified)
        result=self.apply_batch(expected)
        self.assertEqual((result.status,result.created),("IMPORTED",3))
        self.path.unlink()
        r=self.verify_batch(expected)
        self.assertEqual((r.status,r.expected_members,r.matched_members),
                         ("MATCHED_EXPECTED_BATCH",8,8))
        self.assertTrue(r.membership_verified)
        self.assertTrue(r.association_reconstructed)
        for k in ("archive_completeness_verified","historical_presence_verified",
                  "source_verified","time_qualified","retention_authority_verified",
                  "access_verified","history_committed","actuation_enabled"):
            self.assertIs(getattr(r,k),False)
        self.assertEqual(r.acquisition_coverage,"UNKNOWN")

    def test_R004_complete_pairs_and_tail_deletion_detected(self):
        self.write([row_fixture(self.scope,n,123456789+n) for n in range(1,11)])
        expected=self.prepare_batch()
        self.assertEqual(expected.expected_members,22)
        self.assertEqual(self.apply_batch(expected).created,10)
        before=self.verify_batch(expected)
        self.assertEqual((before.status,before.matched_members),
                         ("MATCHED_EXPECTED_BATCH",22))
        paths=self.expected_paths(expected)
        for index in (2,6,9):
            paths[2+2*index].unlink()
            paths[3+2*index].unlink()
        # Historical inventory still sees a self-consistent set of 7 pairs.
        census=audit_inventory(self.store.root)
        self.assertEqual((census.status,census.observation_manifests,
                          census.missing_payload_count,census.candidate_orphan_count),
                         ("COMPLETE_CANDIDATE_CENSUS",7,0,0))
        self.assertEqual(self.store.verify()["status"],"PASS")
        r=self.verify_batch(expected)
        self.assertEqual((r.status,r.expected_members,r.matched_members,r.not_found_members),
                         ("INCOMPLETE_EXPECTED_BATCH",22,16,6))
        self.assertTrue(r.association_reconstructed)
        self.assertFalse(r.membership_verified)
        self.assertFalse(r.historical_presence_verified)

    def test_missing_original_association_and_entire_batch(self):
        self.write([self.row,row_fixture(self.scope,2,123456790)])
        expected=self.prepare_batch()
        self.assertEqual(self.apply_batch(expected).status,"IMPORTED")
        paths=self.expected_paths(expected)
        paths[1].unlink()
        r=self.verify_batch(expected)
        self.assertEqual((r.status,r.matched_members,r.not_found_members),
                         ("INCOMPLETE_EXPECTED_BATCH",5,1))
        self.assertFalse(r.association_reconstructed)
        paths[0].unlink()
        r=self.verify_batch(expected)
        self.assertEqual((r.status,r.matched_members,r.not_found_members),
                         ("INCOMPLETE_EXPECTED_BATCH",4,2))
        for path in paths[2:]:
            path.unlink()
        r=self.verify_batch(expected)
        self.assertEqual((r.status,r.matched_members,r.not_found_members),
                         ("INCOMPLETE_EXPECTED_BATCH",0,6))
        self.assertFalse(r.membership_verified)

    def test_truncated_reordered_or_altered_expected_membership_refused(self):
        self.write([self.row,row_fixture(self.scope,2,123456790)])
        expected=self.prepare_batch()
        self.assertEqual(self.apply_batch(expected).status,"IMPORTED")
        doc=json.loads(expected.receipt)
        doc["members"]=doc["members"][:-2]
        truncated=canonical_json(doc)
        self.assertEqual(self.verify_batch(expected,expected_receipt=truncated).reason,
                         "BATCH_RECEIPT_HASH_MISMATCH")
        r=self.verify_batch(expected,expected_receipt=truncated,
                            expected_receipt_sha256=sha(truncated))
        self.assertEqual((r.status,r.reason),
                         ("REJECTED","BATCH_MEMBERSHIP_RECONSTRUCTION_MISMATCH"))
        doc=json.loads(expected.receipt)
        doc["members"][2:]=doc["members"][4:]+doc["members"][2:4]
        reordered=canonical_json(doc)
        self.assertEqual(self.verify_batch(expected,expected_receipt=reordered,
            expected_receipt_sha256=sha(reordered)).reason,
            "BATCH_MEMBERSHIP_RECONSTRUCTION_MISMATCH")
        self.assertEqual(self.verify_batch(expected).status,"MATCHED_EXPECTED_BATCH")

    def test_member_content_and_unsafe_path_fail_closed(self):
        expected=self.prepare_batch()
        self.assertEqual(self.apply_batch(expected).status,"IMPORTED")
        paths=self.expected_paths(expected)
        payload,env=paths[2:]
        original=payload.read_bytes()
        payload.write_bytes(b"x"*len(original))
        r=self.verify_batch(expected)
        self.assertEqual((r.status,r.mismatched_members,r.matched_members),
                         ("INCOMPLETE_EXPECTED_BATCH",1,3))
        payload.write_bytes(original)
        before=env.read_bytes()
        env.unlink()
        env.symlink_to(payload)
        r=self.verify_batch(expected)
        self.assertEqual((r.status,r.unavailable_members,r.matched_members),
                         ("INCOMPLETE_EXPECTED_BATCH",1,3))
        self.assertTrue(env.is_symlink())
        env.unlink()
        env.write_bytes(before)
        env.chmod(0o600)
        self.assertEqual(self.verify_batch(expected).status,"MATCHED_EXPECTED_BATCH")

    def test_disposition_claims_are_not_probed_and_never_complete(self):
        expected=self.prepare_batch()
        self.assertEqual(self.apply_batch(expected).status,"IMPORTED")
        members=json.loads(expected.receipt)["members"]
        excluded=[sb._token(members[0]),sb._token(members[3])]
        real=sb._inspect
        def deny_probe(store,member):
            if sb._token(member) in excluded:
                raise AssertionError("excluded member inspected")
            return real(store,member)
        with patch.object(sb,"_inspect",side_effect=deny_probe):
            r=self.verify_batch(expected,withheld=(excluded[0],),
                                not_retained=(excluded[1],))
        self.assertEqual((r.status,r.matched_members,r.withheld_claim_members,
                          r.not_retained_claim_members),
                         ("INCOMPLETE_EXPECTED_BATCH",2,1,1))
        self.assertFalse(r.membership_verified)
        self.assertFalse(r.association_reconstructed)
        self.assertFalse(r.retention_authority_verified)
        self.assertEqual(self.verify_batch(expected,withheld=(excluded[0],),
            not_retained=(excluded[0],)).reason,"CONFLICTING_MEMBER_DISPOSITION")
        self.assertEqual(self.verify_batch(expected,withheld=("payload:unknown",)).reason,
                         "INVALID_MEMBER_DISPOSITION")
        self.assertEqual(self.verify_batch(expected).status,"MATCHED_EXPECTED_BATCH")

    def test_malformed_receipt_rejected_before_store_inspection(self):
        expected=self.prepare_batch()
        self.no_custody()
        for change in (
            lambda d:d["members"][2].update(key="../outside"),
            lambda d:d["members"][2].update(size_bytes=True),
            lambda d:d["members"][2].update(size_bytes=ri.MAX_PLANNED_WRITE_BYTES+1),
            lambda d:d["members"].extend(d["members"][2:4]),
            lambda d:d.update(association_profile=ba.LEGACY_PROFILE),
            lambda d:d.update(context="replay"),
            lambda d:d["members"][2].update(path="/tmp/outside"),
        ):
            doc=json.loads(expected.receipt)
            change(doc)
            data=canonical_json(doc)
            with patch.object(sb,"_inspect",side_effect=AssertionError("unexpected read")):
                r=self.verify_batch(expected,expected_receipt=data,
                                    expected_receipt_sha256=sha(data))
            self.assertEqual(r.status,"REJECTED")
            self.assertFalse(r.membership_verified)
        self.no_custody()

    def test_retain_only_batch_is_not_a_physical_projection(self):
        expected=self.prepare_batch("replay")
        self.assertEqual(expected.expected_members,2)
        self.assertEqual(self.apply_batch(expected,"replay").status,"RETAINED_ONLY")
        r=self.verify_batch(expected)
        self.assertEqual((r.status,r.matched_members),
                         ("MATCHED_EXPECTED_BATCH",2))
        self.assertFalse(r.source_verified)
        self.assertEqual(r.acquisition_coverage,"UNKNOWN")
        self.no_projection()

    def test_partial_apply_retry_and_lock(self):
        expected=self.prepare_batch()
        with patch.object(ri,"_commit_prepared",side_effect=OSError("interruption")):
            r=self.apply_batch(expected)
        self.assertEqual(r.status,"PARTIAL_OR_UNCERTAIN")
        before=self.verify_batch(expected)
        self.assertEqual((before.status,before.matched_members,before.not_found_members),
                         ("INCOMPLETE_EXPECTED_BATCH",2,2))
        fd=os.open(self.store.root,os.O_RDONLY|os.O_DIRECTORY)
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            self.assertEqual(self.verify_batch(expected).reason,"INTAKE_BUSY")
        finally:
            os.close(fd)
        self.assertEqual(self.apply_batch(expected).status,"IMPORTED")
        self.assertEqual(self.verify_batch(expected).status,"MATCHED_EXPECTED_BATCH")

    def test_unrelated_records_do_not_turn_selected_check_into_inventory(self):
        expected=self.prepare_batch()
        self.assertEqual(self.apply_batch(expected).status,"IMPORTED")
        extra=row_fixture(self.scope,2,123456790)
        record_sample(self.store,extra)
        self.assertEqual(len(list(self.store.observations.glob("*.json"))),2)
        r=self.verify_batch(expected)
        self.assertEqual((r.status,r.expected_members,r.matched_members),
                         ("MATCHED_EXPECTED_BATCH",4,4))
        self.assertFalse(r.archive_completeness_verified)


if __name__ == "__main__":
    unittest.main(verbosity=2)
