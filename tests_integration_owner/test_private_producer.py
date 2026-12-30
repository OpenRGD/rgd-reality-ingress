"""Opt-in owner-local synthetic producer rehearsal, never public CI.

Requires an explicit clean pinned private producer checkout. Imports its
existing synthetic test helpers only. No serial/HTTP or actual robot data.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from reality_ingress.bounded_intake import (
    SourceScope, preview_spool, apply_spool, GENERALIZED, GENERALIZED_A5,
)
from reality_ingress.evidence import EvidenceStore
from reality_ingress.consumer_ref import verified_ref_from_store
from reality_ingress.evidence_access import LocalEvidenceReader
from reality_ingress.integrity_inspection import verify_selected
from reality_ingress.generic import canonical_json
from reality_ingress.temporal_review import HostClock,TemporalReview
from scripts.pilot_review import review_record, review_expected_batch_record
from reality_ingress import boundary_artifact, sealed_batch

PINS={
    "paky":("ca5fd652d43cdf5298ddf50470c98e0724ac5b5f",
            {"scripts/imu_ri_export.py":"495255dbd72de4cbb672f34568807a90a17b0153",
             "tests/test_imu_ri_export.py":"ff6604d75d3ac6bd76c7ce9164bfbebc3aff8e6e"}),
    "imu":("b8fd0b714098780792c9e16aa1b00ac3d583b037",
           {"src/rgd_imu/ri_export.py":"8d73c81bd11bcf19395f26ba15ec722f83337f63",
            "tests/test_ri_export.py":"218526fa77c08731e52b54b2204d7b97639afc96"}),
    "imu-a5":("50f2337c6514c3dff925bf67c3c51f4ebc7addfc",
              {"src/rgd_imu/ri_export.py":"8ae263d6b8a3c17da66b3e27a350426cd9bc10a3",
               "tests/test_ri_export.py":"218526fa77c08731e52b54b2204d7b97639afc96",
               "pyproject.toml":"23669976d125f1ea90d30c8ead931bd6f6e76bc1"}),
}

class PrivateOwnerRehearsal(unittest.TestCase):
    def test_actual_private_exporter_to_full_ri_review(self):
        kind=os.environ.get("PILOT_PRODUCER_KIND")
        self.assertIn(kind,PINS,"Select an explicit approved producer checkout")
        root=Path(os.environ["PILOT_PRODUCER_CHECKOUT"]).resolve(strict=True)
        commit,blobs=PINS[kind]
        def git(*args):
            return subprocess.check_output(["git","-C",str(root),*args],
                                           timeout=20).decode().strip()
        self.assertEqual(git("rev-parse","HEAD"),commit)
        self.assertEqual(git("status","--porcelain","--untracked-files=all"),"",
                         "Use a clean isolated source checkout")
        for path,sha in blobs.items():
            self.assertEqual(git("hash-object",path),sha)
        sys.path.insert(0,str(root/"tests"))
        with tempfile.TemporaryDirectory() as tmp:
            tmp=Path(tmp);folder=tmp/"spool";folder.mkdir(mode=0o700)
            if kind=="paky":
                import test_imu_ri_export as fixture
                boot="bc7e69f1-4482-4bfc-8bf9-615f56cf31b0"
                domain={"clock_domain_id_str":"chronos.monotonic.boot:"+boot,
                    "layer_enum_str":"CHRONOS","clock_kind_enum_str":"MONOTONIC",
                    "epoch_ref_str":"linux-boot:"+boot,"timescale_enum_str":"MONOTONIC",
                    "boot_id_str":boot}
                with patch.object(fixture.bridge,"clock_domain",return_value=domain):
                    ex=fixture.bridge.RiExport(folder,"a"*32)
                    for seq,mono in ((1,1_000_000_000),(2,2_000_000_000)):
                        ex.offer(fixture.sample(seq,mono),fixture.pair(mono))
                    report=ex.close()
            else:
                sys.path.insert(0,str(root/"src"))
                import test_ri_export as fixture
                ex=fixture.make_export(folder)
                ex.offer(*fixture.source_sample(1,1_000_000_000))
                if kind == "imu-a5":
                    # Actual existing rate selection branch; synthetic inputs.
                    ex.offer(*fixture.source_sample(2,1_100_000_000))
                    ex.offer(*fixture.source_sample(3,2_000_000_000))
                else:
                    ex.offer(*fixture.source_sample(2,2_000_000_000))
                report=ex.close()
            self.assertEqual(report["state"],"COMPLETED")
            self.assertEqual(report["written"],2)
            self.assertRegex(report["filename"],r"^imu-[0-9a-f]{32}\.jsonl$")
            raw=(folder/report["filename"]).read_bytes()
            row=json.loads(raw.splitlines()[0]);s=row["payload"]["console_ingest_sample"]
            expected_label = {"paky":"paky-01/imu_publish.py:IMU-RI-01-candidate",
                              "imu":GENERALIZED,"imu-a5":GENERALIZED_A5}[kind]
            self.assertEqual(row["producer_str"],expected_label)
            if kind == "imu-a5":
                self.assertEqual(report["sha256"],hashlib.sha256(raw).hexdigest())
                self.assertEqual(report["written_bytes"],len(raw))
            # Synthetic fixture labels only. The physical pilot must configure
            # scope independently from the spool under operator review.
            scope=SourceScope(row["producer_str"],s["robot_id"],s["sensor_id"],
                s["source_id"],s["sensor_frame_id"],s["session_id"],
                row["temporal_binding"]["clock_domain_ref"]["boot_id_str"])
            p=preview_spool(folder,scope,report)
            self.assertEqual(p.status,"PREVIEW",p)
            store=EvidenceStore(tmp/"store")
            if kind == "imu-a5":
                # Verify the real producer report, not a digest substituted by
                # this test. Reject absent/wrong hash even with good preview.
                for bad in ({k:v for k,v in report.items() if k!="sha256"},
                            dict(report,sha256="0"*64)):
                    self.assertEqual(preview_spool(folder,scope,bad).status,"REJECTED")
                    self.assertEqual(apply_spool(store,folder,scope,bad,
                        expected_spool_sha256=p.spool_sha256).status,"REJECTED")
                self.assertEqual(list(store.observations.iterdir()),[])
            applied=apply_spool(store,folder,scope,report,expected_spool_sha256=p.spool_sha256)
            self.assertEqual((applied.status,applied.created),("IMPORTED",2))
            repeat=apply_spool(store,folder,scope,report,expected_spool_sha256=p.spool_sha256)
            self.assertEqual((repeat.created,repeat.already_present),(0,2))
            self.assertEqual(store.verify()["status"],"PASS")
            owner=object();reader=LocalEvidenceReader(store.root,owner=owner)
            temporal=TemporalReview(owner=owner,clock=HostClock("synthetic-host","synthetic-domain","synthetic-boot"))
            obs=tuple(p.stem for p in store.observations.glob("obs_*.json"))
            self.assertEqual(len(obs),2)
            for item in obs:
                proof=verify_selected(store.root,item)
                self.assertEqual(proof.status,"CHECKED")
                reader.register_evidence(owner,canonical_json(verified_ref_from_store(store,item)),
                    purposes=frozenset({"diagnostics"}),retention_seconds=60,
                    metadata_consent=True,payload_consent=True)
                ch=reader.grant(owner,item,purpose="diagnostics",payload=True,ttl_seconds=30,max_reads=4)
                result=review_record(reader,temporal,owner,ch,item,
                                     expected_checkpoint_sha256=proof.checkpoint.sha256)
                self.assertEqual(result.status,"REVIEWED")
                self.assertEqual(result.receipt_age_state,"UNKNOWN")
                self.assertFalse(result.live_delivery)
                repeat=review_record(reader,temporal,owner,ch,item,presentation="REPLAY",
                                     expected_checkpoint_sha256=proof.checkpoint.sha256)
                self.assertEqual(repeat.status,"DUPLICATE")
            self.assertEqual(temporal.stats(owner)["records"],2)
            if kind == "imu-a5":
                # Same actual source export and completion report; no mocked
                # writer, no reconstructed digest, no physical origin claim
                # beyond the historical synthetic fixture's producer label.
                self.assertEqual(report["skipped_rate"],1)
                expected=sealed_batch.prepare_expected_batch(folder,scope,report,
                    context="physical_claimed")
                self.assertEqual((expected.status,expected.expected_members),
                                 ("EXPECTED_BATCH_PREPARED",6))
                custody=tmp/"owner-receipts";custody.mkdir(mode=0o700)
                path=custody/"expected.json"
                with os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"wb") as fd:
                    fd.write(expected.receipt);fd.flush();os.fsync(fd.fileno())
                selected=EvidenceStore(tmp/"sealed-store")
                applied=boundary_artifact.apply_boundary_spool(selected,folder,scope,report,
                    context="physical_claimed",retain_original=True,
                    expected_spool_sha256=expected.spool_sha256,
                    expected_association_sha256=expected.association_sha256)
                self.assertEqual((applied.status,applied.created),("IMPORTED",2))
                self.assertEqual(applied.coverage.exporter_skipped_rate_claim,1)
                self.assertEqual(applied.coverage.internal_absent_labels,1)
                self.assertEqual(applied.coverage.acquisition_coverage,"UNKNOWN")
                member=sealed_batch.verify_expected_batch(selected,
                    expected_receipt=path.read_bytes(),
                    expected_receipt_sha256=expected.receipt_sha256)
                self.assertEqual((member.status,member.matched_members),
                                 ("MATCHED_EXPECTED_BATCH",6))
                self.assertFalse(member.source_verified)
                reader=LocalEvidenceReader(selected.root,owner=owner)
                temporal=TemporalReview(owner=owner,
                    clock=HostClock("synthetic-host","synthetic-domain","synthetic-boot"))
                # Two observations; review one selected actual producer record.
                item=sorted(p.stem for p in selected.observations.glob("obs_*.json"))[0]
                reader.register_evidence(owner,canonical_json(verified_ref_from_store(selected,item)),
                    purposes=frozenset({"diagnostics"}),retention_seconds=60,
                    metadata_consent=True,payload_consent=True)
                ch=reader.grant(owner,item,purpose="diagnostics",payload=True,ttl_seconds=30,max_reads=4)
                args=dict(expected_receipt=path.read_bytes(),
                          expected_receipt_sha256=expected.receipt_sha256,
                          owner_batch_inspection_approved=True)
                reviewed=review_expected_batch_record(selected,reader,temporal,owner,ch,item,**args)
                self.assertEqual(reviewed.status,"REVIEWED")
                self.assertEqual(reviewed.receipt_age_state,"UNKNOWN")
                self.assertFalse(reviewed.physical_authorized)
                self.assertEqual(review_expected_batch_record(selected,reader,temporal,
                    owner,ch,item,presentation="REPLAY",**args).status,"DUPLICATE")
                self.assertEqual(temporal.stats(owner)["records"],1)
                print("RI-P01-G1 actual a5 exporter; selected membership 6/6; "
                      "skipped_rate 1; gap 1; A04-A06 reviewed; replay inert; "
                      "synthetic-only, physical=false",flush=True)

if __name__=="__main__":
    unittest.main()
