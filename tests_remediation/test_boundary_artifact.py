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
from reality_ingress.evidence import EvidenceStore
from reality_ingress.generic import canonical_json, record_sample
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

    def verify(self, receipt):
        return ba.verify_boundary_artifact(self.store,
            expected_spool_sha256=receipt.spool_sha256,
            expected_association_sha256=receipt.association_sha256)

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


if __name__ == "__main__":
    unittest.main(verbosity=2)
