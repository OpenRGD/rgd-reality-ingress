"""Independent merge-admission characterization at exact #32.
Green confirms expected observations, including limits; not product acceptance.
Disposable private Linux stores only; no hardware, external authority or data.
"""
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch

from reality_ingress import bounded_intake as ri
from reality_ingress.evidence import EvidenceStore
from reality_ingress.generic import canonical_json, record_sample
from reality_ingress.integrity_inspection import audit_inventory
from test_bounded_intake import scope_fixture, row_fixture


def digest(b):
    return hashlib.sha256(b).hexdigest()


def emit(name, **kw):
    print("RI01A1 " + json.dumps({"probe": name, **kw}, sort_keys=True), flush=True)


class Review(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.root = Path(self.t.name).resolve()
        self.folder = self.root / "spool"
        self.folder.mkdir(mode=0o700)
        self.scope = scope_fixture()
        self.rows = [row_fixture(self.scope)]
        self.write()
        self.store = EvidenceStore(self.root / "store")
        self.ref = EvidenceStore(self.root / "expected")

    def write(self, raw=None):
        self.raw = raw if raw is not None else b"".join(canonical_json(x)+b"\n" for x in self.rows)
        self.path = self.folder/self.scope.filename
        self.path.write_bytes(self.raw)
        self.path.chmod(0o600)
        self.report = {"state":"COMPLETED", "filename":self.scope.filename,
                       "written":len(self.rows),"enqueued":len(self.rows),
                       "error_class":None,"history_committed":False,
                       "actuation_enabled":False,"written_bytes":len(self.raw),
                       "sha256":digest(self.raw)}
        self.sha = self.report["sha256"]

    def apply(self, expected=None):
        return ri.apply_spool(self.store,self.folder,self.scope,self.report,
                              expected_spool_sha256=self.sha if expected is None else expected)

    def targets(self, row):
        env,_ = record_sample(self.ref,row)
        return (self.store.root/env["evidence"]["payload_ref_str"],
                self.store.observations/(env["observation_id_str"]+".json"))

    def stage(self, target):
        return target.with_name(ri._STAGE_PREFIX+target.name)

    def exit_after(self, fn):
        pid = os.fork()
        if pid == 0:
            try:
                fn()
                os._exit(80)
            except BaseException:
                os._exit(81)
        _, status = os.waitpid(pid,0)
        self.assertEqual(os.waitstatus_to_exitcode(status),79)

    def exit_on_link(self, target):
        def run():
            old = os.link
            def wrapped(src,dst,*a,**kw):
                result = old(src,dst,*a,**kw)
                if Path(dst).name == target.name:
                    os._exit(79)
                return result
            os.link = wrapped
            self.apply()
        self.exit_after(run)

    def check_bytes(self, targets):
        for p in targets:
            self.assertEqual(p.read_bytes(),(self.ref.root/p.relative_to(self.store.root)).read_bytes())
            self.assertEqual(p.stat().st_nlink,1)
        self.assertEqual(self.store.verify()["status"],"PASS")

    def test_batch_prefix_and_second_envelope(self):
        self.rows.append(row_fixture(self.scope,2,123456790))
        self.write()
        first=self.targets(self.rows[0])
        second=self.targets(self.rows[1])
        self.exit_on_link(second[1])
        self.assertTrue(all(x.exists() for x in first+second))
        self.assertEqual(first[1].stat().st_nlink,1)
        self.assertEqual(second[1].stat().st_nlink,2)
        old={p:p.stat().st_ino for p in first+second}
        r=self.apply()
        self.assertEqual((r.status,r.created,r.already_present,r.completed),("IMPORTED",0,2,2))
        self.check_bytes(first+second)
        self.assertEqual(old,{p:p.stat().st_ino for p in first+second})
        self.assertEqual(list(self.store.root.rglob(".incoming-*")),[])
        emit("A01", result=r.status, recovered_records=r.completed, preserved_inodes=4)

    def test_sync_failure_after_unlink(self):
        payload,envelope=self.targets(self.rows[0])
        removed=False
        real_unlink,real_sync=os.unlink,os.fsync
        def unlink(name,*a,**kw):
            nonlocal removed
            r=real_unlink(name,*a,**kw)
            if name==self.stage(payload).name:
                removed=True
            return r
        def sync(fd):
            if removed:
                raise OSError("injected post-unlink fsync failure")
            return real_sync(fd)
        with patch.object(os,"unlink",side_effect=unlink),patch.object(os,"fsync",side_effect=sync):
            result=self.apply()
        self.assertTrue(removed)
        self.assertEqual(result.status,"PARTIAL_OR_UNCERTAIN")
        self.assertEqual(payload.stat().st_nlink,1)
        self.assertFalse(self.stage(payload).exists())
        self.assertFalse(envelope.exists())
        inode=payload.stat().st_ino
        retry=self.apply()
        self.assertEqual((retry.status,retry.created),("IMPORTED",1))
        self.check_bytes((payload,envelope))
        self.assertEqual(payload.stat().st_ino,inode)
        emit("A02", first=result.status,retry=retry.status,payload_inode_preserved=True)

    def test_observed_write_progress_with_wrong_bytes(self):
        payload,envelope=self.targets(self.rows[0])
        original=os.write
        def wrong(fd,data):
            return original(fd,b"\x00"+data[1:])
        with patch.object(os,"write",side_effect=wrong):
            result=self.apply()
        stage=self.stage(payload)
        self.assertEqual(result.status,"PARTIAL_OR_UNCERTAIN")
        self.assertFalse(payload.exists())
        self.assertFalse(envelope.exists())
        before=stage.read_bytes()
        retry=self.apply()
        self.assertEqual((retry.status,retry.reason),("REJECTED","RECOVERY_STAGE_CONTENT_MISMATCH"))
        self.assertEqual(stage.read_bytes(),before)
        emit("A03", initial=result.status,retry=retry.reason,invalid_stage_preserved=True)

    def test_existing_bucket_restrictive_umask_poison(self):
        # Private store and source were created with ordinary permissions.
        # Only the process mode mask at publication changes.
        payload,envelope=self.targets(self.rows[0])
        payload.parent.mkdir(mode=0o700)
        old=os.umask(0o200)
        try:
            result=self.apply()
        finally:
            os.umask(old)
        stage=self.stage(payload)
        self.assertEqual(result.status,"PARTIAL_OR_UNCERTAIN")
        self.assertFalse(payload.exists())
        self.assertFalse(envelope.exists())
        self.assertEqual(stat.S_IMODE(stage.stat().st_mode),0o400)
        retry=self.apply()
        self.assertEqual((retry.status,retry.reason),("REJECTED","PRIVATE_REGULAR_FILE_REQUIRED"))
        self.assertTrue(stage.exists())
        emit("F01.stage", first=result.status, retry=retry.reason, stage_mode="0400",
             ordinary_mask_restored=True,final_created=False)

    def test_new_bucket_restrictive_umask_poison(self):
        payload,envelope=self.targets(self.rows[0])
        old=os.umask(0o200)
        try:
            result=self.apply()
        finally:
            os.umask(old)
        self.assertEqual(result.status,"PARTIAL_OR_UNCERTAIN")
        self.assertEqual(stat.S_IMODE(payload.parent.stat().st_mode),0o500)
        self.assertFalse(payload.exists())
        try:
            retry=self.apply()
            self.assertEqual((retry.status,retry.reason),("REJECTED","PRIVATE_DIRECTORY_REQUIRED"))
        finally:
            # Cleanup of test-owned directory only, after characterization.
            payload.parent.chmod(0o700)
        emit("F01.bucket",first=result.status,retry=retry.reason,bucket_mode="0500",
             ordinary_mask_restored=True,final_created=False)

    def test_canonical_equivalent_spool_can_recover(self):
        a4=scope_fixture(ri.GENERALIZED)
        row=row_fixture(a4)
        self.scope=replace(a4,producer=ri.GENERALIZED_A5)
        row["producer_str"]=self.scope.producer
        self.rows=[row]
        a=canonical_json(row)+b"\n"
        b=a.replace(b"9.81",b"9.8100",1).replace(b"{",b"{ ",1)
        self.assertNotEqual(digest(a),digest(b))
        self.assertEqual(json.loads(a),json.loads(b))
        self.write(a)
        payload,envelope=self.targets(row)
        self.exit_on_link(payload)
        self.write(b)
        wrong=self.apply(digest(a))
        self.assertEqual(wrong.reason,"PREVIEW_HASH_MISMATCH")
        self.assertTrue(self.stage(payload).exists())
        actual=self.apply()
        self.assertEqual(actual.status,"IMPORTED")
        self.check_bytes((payload,envelope))
        self.assertFalse(self.stage(payload).exists())
        emit("F02",different_spool_hash=True,old_hash_refused=wrong.reason,
             current_preview_hash_accepted=actual.status,canonical_bytes_identical=True)

    def test_new_stage_conflict_legacy_inode(self):
        payload,envelope=self.targets(self.rows[0])
        record_sample(self.store,self.rows[0])
        legacy=payload.with_name(".incoming-abcdefgh")
        os.link(payload,legacy)
        named=self.stage(payload)
        named.write_bytes(payload.read_bytes())
        named.chmod(0o600)
        r=self.apply()
        self.assertEqual(r.status,"REJECTED")
        self.assertEqual(payload.stat().st_nlink,2)
        self.assertTrue(legacy.exists() and named.exists())
        self.assertNotEqual(payload.stat().st_ino,named.stat().st_ino)
        emit("A04",result=r.status,legacy_alias_preserved=True,distinct_stage_preserved=True)

    def test_unrelated_legacy_stage_remains_visible_to_census(self):
        payload,envelope=self.targets(self.rows[0])
        payload.parent.mkdir(mode=0o700)
        unrelated=payload.with_name(".incoming-abcdefgh")
        unrelated.write_bytes(b"legacy unknown")
        unrelated.chmod(0o600)
        r=self.apply()
        self.assertEqual(r.status,"IMPORTED")
        self.check_bytes((payload,envelope))
        self.assertEqual(unrelated.read_bytes(),b"legacy unknown")
        census=audit_inventory(self.store.root)
        self.assertEqual(census.status,"INCOMPLETE")
        emit("A05",result=r.status,unrelated_preserved=True,census=census.status)


if __name__=="__main__":
    unittest.main(verbosity=2)
