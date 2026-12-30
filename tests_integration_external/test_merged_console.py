"""Cross-owner stack rehearsal against actual merged Console helper."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

from reality_ingress.bounded_intake import SourceScope
from reality_ingress import boundary_artifact, sealed_batch
from reality_ingress.evidence import EvidenceStore
from reality_ingress.evidence_access import LocalEvidenceReader
from reality_ingress.consumer_ref import verified_ref_from_store
from reality_ingress.generic import canonical_json
from reality_ingress.temporal_review import HostClock,TemporalReview
from scripts.pilot_review import review_expected_batch_record

CONSOLE=Path(os.environ["CONSOLE_OWNER_CHECKOUT"])
sys.path.insert(0,str(CONSOLE/"scripts/tests"))
import test_ri_periph_compat as console_owner

class MergedConsoleRehearsal(unittest.TestCase):
    def test_publisher_shape_to_merged_console_and_a06(self):
        console,row=console_owner.fixtures()
        row["producer_str"]="paky-01/imu_publish.py:IMU-RI-01-candidate"
        row["temporal_binding"]["receive_timestamp_method"]="userspace_after_existing_WIT_serial_read"
        s=row["payload"]["console_ingest_sample"]
        scope=SourceScope(row["producer_str"],s["robot_id"],s["sensor_id"],s["source_id"],
            s["sensor_frame_id"],s["session_id"],row["temporal_binding"]["clock_domain_ref"]["boot_id_str"])
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);folder=root/"spool";folder.mkdir(mode=0o700)
            raw=canonical_json(row);path=folder/scope.filename
            path.write_bytes(raw+b"\n");path.chmod(0o600)
            report={"state":"COMPLETED","filename":scope.filename,"written":1,"enqueued":1,
                "history_committed":False,"actuation_enabled":False}
            p=sealed_batch.prepare_expected_batch(folder,scope,report,context="physical_claimed")
            self.assertEqual(p.status,"EXPECTED_BATCH_PREPARED")
            custody=root/"owner-receipts";custody.mkdir(mode=0o700)
            receipt_path=custody/"expected.json"
            with os.fdopen(os.open(receipt_path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"wb") as f:
                f.write(p.receipt);f.flush();os.fsync(f.fileno())
            store=EvidenceStore(root/"store")
            self.assertEqual(boundary_artifact.apply_boundary_spool(store,folder,scope,report,
                context="physical_claimed",retain_original=True,
                expected_spool_sha256=p.spool_sha256,
                expected_association_sha256=p.association_sha256).status,"IMPORTED")
            obs,=(p.stem for p in store.observations.glob("obs_*.json"))
            owner=object();reader=LocalEvidenceReader(store.root,owner=owner)
            reader.register_evidence(owner,canonical_json(verified_ref_from_store(store,obs)),
                 purposes=frozenset({"diagnostics"}),retention_seconds=60,
                 metadata_consent=True,payload_consent=True)
            ch=reader.grant(owner,obs,purpose="diagnostics",payload=True,ttl_seconds=30,max_reads=3)
            review=TemporalReview(owner=owner,clock=HostClock("synthetic-host","synthetic-domain","synthetic-boot"))
            result=review_expected_batch_record(store,reader,review,owner,ch,obs,
                expected_receipt=receipt_path.read_bytes(),
                expected_receipt_sha256=p.receipt_sha256,
                owner_batch_inspection_approved=True)
            self.assertEqual(result.status,"REVIEWED",result)
            self.assertFalse(result.live_delivery)
            self.assertEqual(result.receipt_age_state,"UNKNOWN")
            # The actual merged helper consumes one further authorized read.
            view=reader.read(ch,obs,purpose="diagnostics",include_payload=True)
            self.assertEqual(view.status,"PAYLOAD_RESOLVED")
            self.assertEqual(view.payload_bytes,raw)
            correlation=console_owner.correlate(console,json.loads(view.reference_json),view.payload_bytes)
            self.assertTrue(correlation["matched"]);self.assertFalse(correlation["console_boot_verified"])
            self.assertFalse(correlation["source_verified"])

if __name__=="__main__":
    unittest.main()
