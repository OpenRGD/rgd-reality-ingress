"""R001 process-death and uncertainty lab, disposable private Linux stores only."""
import hashlib
import json
import os
import errno
import struct
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from reality_ingress import bounded_intake as intake
from reality_ingress.evidence import EvidenceStore
from reality_ingress.generic import canonical_json, record_sample
from reality_ingress.integrity_inspection import audit_inventory
from test_bounded_intake import scope_fixture, row_fixture


class Recovery(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.spool = self.root / "spool"
        self.spool.mkdir(mode=0o700)
        self.scope = scope_fixture()
        self.rows = [row_fixture(self.scope)]
        self.reference = EvidenceStore(self.root / "reference")
        self.env, _ = record_sample(self.reference, self.rows[0])
        self.payload_rel = self.env["evidence"]["payload_ref_str"]
        self.envelope_rel = "observations/" + self.env["observation_id_str"] + ".json"
        self.write_rows()

    def write_rows(self):
        raw = b"".join(canonical_json(row) + b"\n" for row in self.rows)
        self.source = self.spool / self.scope.filename
        self.source.write_bytes(raw)
        self.source.chmod(0o600)
        self.sha = hashlib.sha256(raw).hexdigest()
        self.report = {"state":"COMPLETED", "filename":self.scope.filename,
                       "written":len(self.rows), "enqueued":len(self.rows),
                       "error_class":None, "history_committed":False,
                       "actuation_enabled":False, "written_bytes":len(raw)}

    def store(self, name):
        return EvidenceStore(self.root / name)

    def apply(self, store, sha=None):
        return intake.apply_spool(store, self.spool, self.scope, self.report,
                                  expected_spool_sha256=sha or self.sha)

    def target(self, store, suffix):
        return store.root / (self.payload_rel if suffix == ".bin" else self.envelope_rel)

    def stage(self, store, suffix):
        path = self.target(store, suffix)
        return path.with_name(intake._STAGE_PREFIX + path.name)

    def expected(self, suffix):
        return self.target(self.reference, suffix).read_bytes()

    def check_recovered(self, store):
        result = self.apply(store)
        self.assertEqual(result.status, "IMPORTED", result)
        self.assertEqual(result.completed, 1)
        for suffix in (".bin", ".json"):
            path = self.target(store, suffix)
            self.assertEqual(path.read_bytes(), self.expected(suffix))
            self.assertEqual(path.stat().st_nlink, 1)
        self.assertEqual(list(store.root.rglob(".incoming-*")), [])
        self.assertEqual(store.verify()["status"], "PASS")
        self.assertEqual(audit_inventory(store.root).status, "COMPLETE_CANDIDATE_CENSUS")
        again = self.apply(store)
        self.assertEqual((again.status, again.created, again.already_present),
                         ("IMPORTED", 0, 1))
        return result

    def child_exit(self, work):
        pid = os.fork()
        if pid == 0:
            try:
                work()
                os._exit(80)
            except BaseException:
                os._exit(81)
        _, status = os.waitpid(pid, 0)
        self.assertEqual(os.waitstatus_to_exitcode(status), 79)

    def crash_new(self, store, phase, suffix):
        """Actual syscalls, exit immediately after the selected successful prefix."""
        def run():
            orig_open, orig_write, orig_sync = os.open, os.write, os.fsync
            orig_link, orig_unlink, orig_mkdir = os.link, os.unlink, os.mkdir
            stage = self.stage(store, suffix)
            target = self.target(store, suffix)
            def is_stage(fd):
                return os.readlink("/proc/self/fd/" + str(fd)) == str(stage)
            def op(path, flags, *args, **kwargs):
                fd = orig_open(path, flags, *args, **kwargs)
                if phase == "open" and path == stage.name and flags & os.O_CREAT:
                    os._exit(79)
                return fd
            def wr(fd, data):
                if phase == "prefix" and is_stage(fd):
                    orig_write(fd, data[:max(1, len(data)//2)])
                    os._exit(79)
                return orig_write(fd, data)
            def sync(fd):
                result = orig_sync(fd)
                if phase == "file_sync" and is_stage(fd):
                    os._exit(79)
                if phase == "link_dir_sync" and target.exists() and stage.exists():
                    if target.stat().st_ino == stage.stat().st_ino:
                        os._exit(79)
                if phase == "unlink_dir_sync" and target.exists() and not stage.exists():
                    if os.readlink("/proc/self/fd/" + str(fd)) == str(target.parent):
                        os._exit(79)
                return result
            def link(src, dst, *args, **kwargs):
                result = orig_link(src, dst, *args, **kwargs)
                if phase == "link" and dst == target.name:
                    os._exit(79)
                return result
            def unlink(path, *args, **kwargs):
                result = orig_unlink(path, *args, **kwargs)
                if phase == "unlink" and path == stage.name:
                    os._exit(79)
                return result
            def mkdir(path, *args, **kwargs):
                result = orig_mkdir(path, *args, **kwargs)
                if phase == "mkdir" and path == target.parent.name:
                    os._exit(79)
                return result
            os.open, os.write, os.fsync = op, wr, sync
            os.link, os.unlink, os.mkdir = link, unlink, mkdir
            self.apply(store)
        self.child_exit(run)

    def test_new_publication_process_exit_matrix(self):
        phases = ("open","prefix","file_sync","link","link_dir_sync","unlink","unlink_dir_sync")
        for suffix in (".bin",".json"):
            for phase in phases:
                with self.subTest(suffix=suffix, phase=phase):
                    store = self.store("new-"+suffix[1:]+"-"+phase)
                    self.crash_new(store, phase, suffix)
                    self.check_recovered(store)
        store = self.store("bucket")
        self.crash_new(store, "mkdir", ".bin")
        self.check_recovered(store)

    def test_lost_commit_receipt(self):
        store = self.store("lost-receipt")
        def run():
            real = intake._commit_prepared
            def lost(s, record):
                real(s, record)
                os._exit(79)
            intake._commit_prepared = lost
            self.apply(store)
        self.child_exit(run)
        self.assertEqual(self.check_recovered(store).already_present, 1)

    def test_historical_two_link_residue_both_targets(self):
        for suffix in (".bin", ".json"):
            with self.subTest(suffix=suffix):
                store = self.store("legacy-"+suffix[1:])
                def run():
                    real = os.link
                    def crash(src,dst,*a,**kw):
                        real(src,dst,*a,**kw)
                        if str(dst).endswith(suffix):
                            os._exit(79)
                    os.link = crash
                    record_sample(store, self.rows[0])
                self.child_exit(run)
                final = self.target(store,suffix)
                self.assertEqual(final.stat().st_nlink,2)
                ino = final.stat().st_ino
                self.check_recovered(store)
                self.assertEqual(final.stat().st_ino,ino)

    def test_recovery_itself_can_be_interrupted(self):
        store = self.store("recovery-exit")
        self.crash_new(store,"link",".bin")
        stage = self.stage(store,".bin")
        def run():
            real = os.unlink
            def crash(path,*a,**kw):
                result = real(path,*a,**kw)
                if path == stage.name:
                    os._exit(79)
                return result
            os.unlink = crash
            self.apply(store)
        self.child_exit(run)
        self.check_recovered(store)

    def test_short_write_and_zero_progress(self):
        store = self.store("short")
        real = os.write
        def short(fd,data):
            return real(fd,data[:max(1,len(data)//2)])
        with patch.object(os,"write",side_effect=short):
            self.assertEqual(self.apply(store).status,"IMPORTED")
        self.check_recovered(store)
        store = self.store("zero")
        with patch.object(os,"write",return_value=0):
            self.assertEqual(self.apply(store).status,"PARTIAL_OR_UNCERTAIN")
        self.assertFalse(self.target(store,".bin").exists())
        self.check_recovered(store)

    def test_directory_sync_error_after_link_is_uncertain(self):
        store = self.store("dir-sync-error")
        real = os.fsync
        target, stage = self.target(store,".bin"), self.stage(store,".bin")
        def fail(fd):
            if target.exists() and stage.exists() and target.stat().st_nlink == 2:
                raise OSError("injected sync failure")
            return real(fd)
        with patch.object(os,"fsync",side_effect=fail):
            self.assertEqual(self.apply(store).status,"PARTIAL_OR_UNCERTAIN")
        self.assertEqual(target.stat().st_nlink,2)
        self.check_recovered(store)

    def test_wrong_hash_and_later_invalid_record_do_not_clean_stage(self):
        store = self.store("preflight")
        self.crash_new(store,"link",".bin")
        stage = self.stage(store,".bin")
        self.assertEqual(self.apply(store,"0"*64).reason,"PREVIEW_HASH_MISMATCH")
        self.assertTrue(stage.exists())
        self.rows.append(row_fixture(self.scope,2,123456790))
        self.write_rows()
        env,_ = record_sample(store,self.rows[1])
        (store.root/env["evidence"]["payload_ref_str"]).write_bytes(b"bad")
        self.assertEqual(self.apply(store).status,"REJECTED")
        self.assertTrue(stage.exists())
        self.assertEqual(self.target(store,".bin").stat().st_nlink,2)

    def test_foreign_alias_and_three_links_refused(self):
        for extra in (False,True):
            with self.subTest(extra=extra):
                store = self.store("foreign-"+str(extra))
                record_sample(store,self.rows[0])
                target = self.target(store,".bin")
                alias = target.with_name(".incoming-abcdefgh" if extra else "foreign")
                os.link(target,alias)
                if extra:
                    os.link(target,target.with_name("another"))
                result = self.apply(store)
                self.assertEqual(result.status,"REJECTED")
                self.assertTrue(alias.exists())
                self.assertEqual(target.stat().st_nlink,3 if extra else 2)

    def test_unrelated_or_unattributed_legacy_stage_preserved(self):
        store = self.store("legacy-unknown")
        stage = self.target(store,".bin").with_name(".incoming-abcdefgh")
        stage.parent.mkdir(mode=0o700)
        stage.write_bytes(b"not attributable")
        stage.chmod(0o600)
        self.assertEqual(self.apply(store).status,"IMPORTED")
        self.assertEqual(stage.read_bytes(),b"not attributable")
        self.assertEqual(audit_inventory(store.root).status,"INCOMPLETE")

    def test_conflicting_prefix_symlink_mode_and_distinct_inode_refused(self):
        for case in ("prefix","symlink","mode","distinct"):
            with self.subTest(case=case):
                store = self.store("conflict-"+case)
                stage = self.stage(store,".bin")
                stage.parent.mkdir(mode=0o700)
                if case=="symlink":
                    stage.symlink_to(self.source)
                else:
                    stage.write_bytes(b"corrupt" if case=="prefix" else self.expected(".bin"))
                    stage.chmod(0o644 if case=="mode" else 0o600)
                if case=="distinct":
                    record_sample(store,self.rows[0])
                result = self.apply(store)
                self.assertEqual(result.status,"REJECTED")
                self.assertTrue(stage.is_symlink() or stage.exists())
                self.assertEqual(self.source.read_bytes(),canonical_json(self.rows[0])+b"\n")

    def test_corrupt_linked_target_refused_not_repaired(self):
        store = self.store("corrupt-linked")
        self.crash_new(store,"link",".bin")
        target,stage = self.target(store,".bin"),self.stage(store,".bin")
        target.write_bytes(b"corrupt")
        self.assertEqual(self.apply(store).status,"REJECTED")
        self.assertTrue(stage.exists())
        self.assertEqual(target.read_bytes(),b"corrupt")

    def test_legacy_alias_scan_is_bounded(self):
        store = self.store("bounded-scan")
        def run():
            real = os.link
            def crash(src,dst,*a,**kw):
                real(src,dst,*a,**kw)
                if str(dst).endswith(".bin"):
                    os._exit(79)
            os.link = crash
            record_sample(store,self.rows[0])
        self.child_exit(run)
        target = self.target(store,".bin")
        with patch.object(intake,"_MAX_LEGACY_ALIAS_ENTRIES",1):
            self.assertEqual(self.apply(store).reason,"RECOVERY_SCAN_LIMIT")
        self.assertEqual(target.stat().st_nlink,2)
        self.check_recovered(store)

    def store_snapshot(self, store):
        # Exclude atime: preflight is allowed to read immutable artifacts.
        return [(str(p.relative_to(store.root)), p.stat().st_ino,
                 p.stat().st_mode, p.stat().st_nlink,
                 p.read_bytes() if p.is_file() else None)
                for p in sorted(store.root.rglob("*"))]

    def test_creation_mask_rejects_before_any_mutation(self):
        for preexisting in (False, True):
            for mask in (0o200, 0o400, 0o100, 0o777):
                with self.subTest(preexisting=preexisting, mask=oct(mask)):
                    store = self.store("mask-%s-%o" % (preexisting, mask))
                    target = self.target(store, ".bin")
                    if preexisting:
                        target.parent.mkdir(mode=0o700)
                    before = self.store_snapshot(store)
                    old = os.umask(mask)
                    try:
                        result = self.apply(store)
                        # Probe the process mask only in the isolated test.
                        self.assertEqual(os.umask(mask), mask)
                    finally:
                        os.umask(old)
                    self.assertEqual((result.status, result.reason, result.created),
                                     ("REJECTED", "CREATION_MODE_MASK_UNSUPPORTED", 0))
                    self.assertEqual(before, self.store_snapshot(store))
                    self.check_recovered(store)

    def test_supported_masks_and_residue_not_cleaned_on_refusal(self):
        store = self.store("residue-mask")
        self.crash_new(store, "link", ".bin")
        before = self.store_snapshot(store)
        old = os.umask(0o200)
        try:
            self.assertEqual(self.apply(store).reason, "CREATION_MODE_MASK_UNSUPPORTED")
        finally:
            os.umask(old)
        self.assertEqual(before, self.store_snapshot(store))
        old = os.umask(0o077)
        try:
            self.check_recovered(store)
        finally:
            os.umask(old)
        store = self.store("supported-022")
        old = os.umask(0o022)
        try:
            self.check_recovered(store)
        finally:
            os.umask(old)

    def test_actual_default_acl_refused_before_any_mutation(self):
        # Linux POSIX default ACL: version 2, owner r-x, group/other none.
        # This is real filesystem state on test-owned dirs, not a mock.
        acl = struct.pack("<I", 2) + b"".join(
            struct.pack("<HHI", tag, perm, 0xffffffff)
            for tag, perm in ((1, 5), (4, 0), (32, 0)))
        for where in ("payloads", "observations", "bucket"):
            with self.subTest(where=where):
                store = self.store("acl-" + where)
                if where == "bucket":
                    parent = self.target(store, ".bin").parent
                    parent.mkdir(mode=0o700)
                else:
                    parent = getattr(store, where)
                try:
                    os.setxattr(parent, "system.posix_acl_default", acl)
                except OSError as exc:
                    if exc.errno in (errno.ENOTSUP, errno.EOPNOTSUPP):
                        self.skipTest("local filesystem lacks POSIX ACL support")
                    raise
                before = self.store_snapshot(store)
                result = self.apply(store)
                self.assertEqual((result.status, result.reason),
                                 ("REJECTED", "CREATION_DEFAULT_ACL_UNSUPPORTED"))
                self.assertEqual(before, self.store_snapshot(store))
                self.assertEqual(os.getxattr(parent, "system.posix_acl_default"), acl)
                os.removexattr(parent, "system.posix_acl_default")
                self.check_recovered(store)

    def test_unavailable_creation_policy_fails_closed(self):
        store = self.store("unknown-creation-policy")
        before = self.store_snapshot(store)
        with patch.object(intake, "open", create=True, side_effect=OSError("unavailable")):
            result = self.apply(store)
        self.assertEqual((result.status, result.reason),
                         ("REJECTED", "CREATION_MODE_UNAVAILABLE"))
        with patch.object(os, "getxattr", side_effect=OSError(errno.EACCES, "denied")):
            result = self.apply(store)
        self.assertEqual((result.status, result.reason),
                         ("REJECTED", "CREATION_ACL_UNAVAILABLE"))
        self.assertEqual(before, self.store_snapshot(store))
        self.check_recovered(store)


if __name__ == "__main__":
    unittest.main(verbosity=2)
