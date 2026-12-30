"""RI-RESEARCH-02A: characterize known failure modes on the frozen baseline.
Green means the expected counterexample/control was observed, NOT remediation.
No private inputs, hardware, network calls, real authority, or production stores.
"""
from dataclasses import asdict, replace
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from reality_ingress import bounded_intake as intake
from reality_ingress.evidence import EvidenceStore
from reality_ingress.generic import canonical_json, ingest_jsonl
from reality_ingress.integrity_inspection import audit_inventory
import test_bounded_intake as fixture


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def emit(name, **values):
    print("RI02A " + json.dumps({"probe": name, **values}, sort_keys=True), flush=True)


class Characterization(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.spool = self.root / "spool"
        self.spool.mkdir(mode=0o700)
        self.scope = fixture.scope_fixture()

    def row(self, seq=1, **kw):
        return fixture.row_fixture(self.scope, seq, 123456789 + seq, **kw)

    def write(self, rows, raw=None):
        self.raw = raw if raw is not None else b"".join(canonical_json(r)+b"\n" for r in rows)
        self.path = self.spool / self.scope.filename
        self.path.write_bytes(self.raw)
        self.path.chmod(0o600)
        self.report = {"state": "COMPLETED", "filename": self.scope.filename,
            "written": len(rows), "enqueued": len(rows), "error_class": None,
            "history_committed": False, "actuation_enabled": False,
            "written_bytes": len(self.raw), "sha256": sha(self.raw)}

    def preview(self):
        return intake.preview_spool(self.spool, self.scope, self.report)

    def apply(self, store):
        return intake.apply_spool(store, self.spool, self.scope, self.report,
                                  expected_spool_sha256=sha(self.raw))

    def store(self, name):
        return EvidenceStore(self.root / name)

    def test_control_reimport(self):
        self.write([self.row()])
        store = self.store("clean")
        a, b = self.apply(store), self.apply(store)
        self.assertEqual((a.status, a.created, b.status, b.already_present),
                         ("IMPORTED", 1, "IMPORTED", 1))
        self.assertEqual(store.verify()["status"], "PASS")
        emit("control_clean", first=a.status, retry=b.status, duplicate=b.already_present)

    def crash_probe(self, suffix):
        self.write([self.row()])
        store = self.store("crash-"+suffix[1:])
        pid = os.fork()
        if pid == 0:
            try:
                original = os.link
                def link_then_exit(src, dst, *a, **kw):
                    original(src, dst, *a, **kw)
                    if str(dst).endswith(suffix):
                        os._exit(79)
                os.link = link_then_exit
                self.apply(store)
                os._exit(80)
            except BaseException:
                os._exit(81)
        _, status = os.waitpid(pid, 0)
        self.assertEqual(os.waitstatus_to_exitcode(status), 79)
        final = list(store.root.rglob("*"+suffix))
        self.assertEqual(len(final), 1)
        temps = list(final[0].parent.glob(".incoming-*"))
        self.assertEqual(len(temps), 1)
        self.assertEqual(final[0].stat().st_nlink, 2)
        self.assertEqual(final[0].stat().st_ino, temps[0].stat().st_ino)
        retries = [self.apply(store) for _ in range(3)]
        self.assertEqual([(x.status,x.reason) for x in retries],
                         [("REJECTED","PRIVATE_REGULAR_FILE_REQUIRED")]*3)
        inv = audit_inventory(store.root)
        self.assertEqual(inv.status, "INCOMPLETE")
        # Diagnosis-only control, in this synthetic temporary directory.
        temps[0].unlink()
        restored = self.apply(store)
        self.assertEqual(restored.status, "IMPORTED")
        self.assertEqual(store.verify()["status"], "PASS")
        emit("R001"+suffix, child_exit=79, links=2, retries=[x.reason for x in retries],
             inventory=inv.status, manual_cleanup_control=restored.status)

    def test_R001_payload(self):
        self.crash_probe(".bin")

    def test_R001_envelope(self):
        self.crash_probe(".json")

    def test_R002_original_spool_a5(self):
        # The historical fixture constructs the a4 shape; a5 uses the same
        # fields, with a producer label and exact completion digest.
        a4 = fixture.scope_fixture(intake.GENERALIZED)
        row = fixture.row_fixture(a4)
        self.scope = replace(a4, producer=intake.GENERALIZED_A5)
        row["producer_str"] = self.scope.producer
        a = canonical_json(row)+b"\n"
        b = a.replace(b"9.81", b"9.8100", 1).replace(b"{", b"{ ", 1)
        self.assertNotEqual(a,b)
        self.assertEqual(json.loads(a),json.loads(b))
        store = self.store("raw")
        self.write([row],a)
        x = self.apply(store)
        ids = sorted(p.name for p in store.observations.glob("*.json"))
        self.assertEqual((x.status,x.created),("IMPORTED",1))
        self.write([row],b)
        y = self.apply(store)
        self.assertEqual((y.status,y.already_present),("IMPORTED",1))
        self.assertEqual(ids,sorted(p.name for p in store.observations.glob("*.json")))
        self.assertNotEqual(x.spool_sha256,y.spool_sha256)
        blobs=[p.read_bytes() for p in store.root.rglob("*") if p.is_file()]
        self.assertNotIn(a,blobs)
        self.assertNotIn(b,blobs)
        self.assertIn(canonical_json(row),blobs)
        self.assertFalse(any(sha(a).encode() in z or sha(b).encode() in z for z in blobs))
        emit("R002", profile=self.scope.producer, raw_digests_differ=True,
             same_record=True, raw_spools_persisted=False, canonical_payload=True)

    def test_R003_origin_claim(self):
        row=self.row()
        store=self.store("origin")
        row["payload"]["source_kind_claim"]="synthetic"
        self.write([row])
        x=self.preview()
        self.assertEqual((x.status,x.reason),("REJECTED","UNSUPPORTED_IMU_QUALITY"))
        row["payload"]["source_kind_claim"]="physical"
        self.write([row])
        y=self.apply(store)
        self.assertEqual(y.status,"IMPORTED")
        self.assertFalse(y.source_verified)
        payload=json.loads(next(store.payloads.rglob("*.bin")).read_bytes())
        self.assertEqual(payload["payload"]["source_kind_claim"],"physical")
        self.assertFalse(payload["payload"]["source_verified"])
        emit("R003", synthetic_claim=x.reason, physical_claim=y.status,
             source_verified=y.source_verified, actual_fixture_origin="synthetic")

    def test_R004_removed_pairs_and_control(self):
        self.write([self.row(i) for i in range(1,11)])
        store=self.store("census")
        self.assertEqual(self.apply(store).created,10)
        before=audit_inventory(store.root)
        self.assertEqual(before.observation_manifests,10)
        self.assertEqual(before.status,"COMPLETE_CANDIDATE_CENSUS")
        by_seq={}
        for p in store.observations.glob("*.json"):
            env=json.loads(p.read_bytes())
            by_seq[env["source"]["sample_sequence_uint"]]=(p,store.root/env["evidence"]["payload_ref_str"])
        for i in (3,7,10):
            p,payload=by_seq[i]
            p.unlink()
            payload.unlink()
        after=audit_inventory(store.root)
        verification=store.verify()
        self.assertEqual(after.status,"COMPLETE_CANDIDATE_CENSUS")
        self.assertEqual((after.observation_manifests,after.missing_payload_count,
                          after.candidate_orphan_count),(7,0,0))
        self.assertEqual(verification["status"],"PASS")
        # Positive detection control: retain one manifest, delete its payload.
        by_seq[2][1].unlink()
        control=audit_inventory(store.root)
        self.assertEqual(control.missing_payload_count,1)
        self.assertEqual(store.verify()["status"],"FAIL")
        emit("R004", before=10, after=7, legacy_verify=verification["status"],
             census=after.status, missing=after.missing_payload_count,
             orphan=after.candidate_orphan_count, retained_manifest_control=control.missing_payload_count)

    def test_R005_gap(self):
        self.write([self.row(1),self.row(50)])
        store=self.store("gap")
        result=self.apply(store)
        self.assertEqual((result.status,result.created),("IMPORTED",2))
        fields=asdict(result)
        self.assertFalse(any("gap" in k or "coverage" in k or "loss" in k for k in fields))
        emit("R005", sequences=[1,50], imported=result.created,
             gap_or_coverage_field=False, physical_loss_claimed=False)

    def test_R011_native_u64_node(self):
        row=self.row()
        exact=(1<<53)+1
        row["temporal_binding"]["received_unix_estimate_ns"]=exact
        self.write([row])
        store=self.store("numeric")
        self.assertEqual(self.apply(store).status,"IMPORTED")
        stored=next(store.payloads.rglob("*.bin")).read_bytes()
        self.assertEqual(json.loads(stored)["temporal_binding"]["received_unix_estimate_ns"],exact)
        js=subprocess.run(["node","-e",
            "let s='';process.stdin.on('data',d=>s+=d);process.stdin.on('end',()=>process.stdout.write(JSON.stringify(JSON.parse(s))))"],
            input=stored,stdout=subprocess.PIPE,check=True,timeout=10).stdout
        new=json.loads(js)["temporal_binding"]["received_unix_estimate_ns"]
        self.assertEqual(new,exact-1)
        self.assertNotEqual(sha(stored),sha(canonical_json(json.loads(js))))
        emit("R011", native=str(exact), node_roundtrip=str(new), digest_matches=False,
             python_int_preserved=True)

    def test_R013_legacy_duplicate_key(self):
        row=self.row()
        raw=canonical_json(row).replace(b'"temperature_c":null',
                                        b'"temperature_c":20.0,"temperature_c":99.0',1)+b"\n"
        self.assertIn(b'"temperature_c":20.0,"temperature_c":99.0',raw)
        self.write([row],raw)
        strict=self.preview()
        self.assertEqual(strict.status,"REJECTED")
        store=self.store("legacy")
        legacy=ingest_jsonl(store,self.path)
        self.assertEqual(legacy["new_observations"],1)
        payload=json.loads(next(store.payloads.rglob("*.bin")).read_bytes())
        self.assertEqual(payload["payload"]["console_ingest_sample"]["temperature_c"],99.0)
        emit("R013", strict=strict.reason, legacy=legacy["status"], persisted_temperature=99.0)


if __name__=="__main__":
    unittest.main(verbosity=2)
