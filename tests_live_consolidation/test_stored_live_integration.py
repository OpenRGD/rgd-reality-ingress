"""Integrated source-only regression: both existing RI lanes in one process.

No new producer, archive format, reader, grant, clock, transport or adapter.
All data is supplied synthetic fixture data in a disposable local directory.
"""
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
import tempfile
import unittest

from reality_ingress import bounded_intake as intake
from reality_ingress.consumer_ref import verified_ref_from_store
from reality_ingress.evidence import EvidenceStore
from reality_ingress.evidence_access import LocalEvidenceReader
from reality_ingress.generic import canonical_json, record_sample
from reality_ingress.integrity_inspection import verify_selected
from reality_ingress.temporal_review import HostClock, TemporalReview
from scripts.pilot_review import review_record
from scripts import check_live_consolidation as guard
from test_bounded_intake import scope_fixture, row_fixture
import test_live_continuity as live


class StoredLiveIntegrationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        spool = root / "spool"
        spool.mkdir(mode=0o700)
        legacy_scope = scope_fixture(intake.GENERALIZED)
        scope = replace(legacy_scope, producer=intake.GENERALIZED_A5)
        row = row_fixture(legacy_scope, 1, 1_000_000_000)
        row["producer_str"] = scope.producer
        self.payload = canonical_json(row)
        raw = self.payload + b"\n"
        path = spool / scope.filename
        path.write_bytes(raw)
        path.chmod(0o600)
        report = {"state": "COMPLETED", "filename": scope.filename,
                  "sha256": sha256(raw).hexdigest(), "written_bytes": len(raw),
                  "written": 1, "enqueued": 1, "error_code": None,
                  "history_committed": False, "actuation_enabled": False}
        self.store = EvidenceStore(root / "store")
        preview = intake.preview_spool(spool, scope, report)
        self.assertEqual(preview.status, "PREVIEW")
        result = intake.apply_spool(self.store, spool, scope, report,
                                    expected_spool_sha256=preview.spool_sha256)
        self.assertEqual((result.status, result.created), ("IMPORTED", 1))
        expected, _ = record_sample(EvidenceStore(root / "expected"), row)
        self.obs = expected["observation_id_str"]
        self.assertEqual(self.store.get_observation(self.obs), expected)
        self.ref = verified_ref_from_store(self.store, self.obs)
        self.archive_owner = object()
        self.archive = LocalEvidenceReader(self.store.root, owner=self.archive_owner)
        self.addCleanup(self.archive.close, self.archive_owner)
        self.archive.register_evidence(self.archive_owner, canonical_json(self.ref),
             purposes=frozenset({"diagnostics"}), retention_seconds=60,
             metadata_consent=True, payload_consent=True)
        self.archive_channel = self.archive.grant(
            self.archive_owner, self.obs, purpose="diagnostics",
            ttl_seconds=30, payload=True, max_reads=5)
        proof = verify_selected(self.store.root, self.obs)
        self.assertEqual(proof.status, "CHECKED")
        self.checkpoint = proof.checkpoint.sha256
        self.temporal = TemporalReview(owner=self.archive_owner,
            clock=HostClock("synthetic-host", "synthetic-domain", "synthetic-boot"))

    def snapshot(self):
        return {p.relative_to(self.store.root): p.read_bytes()
                for p in self.store.root.rglob("*") if p.is_file()}

    def archive_read(self, channel):
        return self.archive.read(channel, self.obs, purpose="diagnostics",
                                 include_payload=True)

    def test_exact_a5_archive_and_live_delivery_stay_distinct(self):
        before = self.snapshot()
        assessment = review_record(self.archive, self.temporal, self.archive_owner,
            self.archive_channel, self.obs, expected_checkpoint_sha256=self.checkpoint)
        self.assertEqual(assessment.status, "REVIEWED")
        self.assertEqual(assessment.receipt_age_state, "UNKNOWN")
        self.assertFalse(assessment.live_delivery or assessment.physical_authorized)
        owner, endpoint, channel, authority = live.lab()
        self.addCleanup(owner.close)
        # An authorized stored lease is not a live channel or positive gate.
        wrong = endpoint.take(self.archive_channel)
        self.assertEqual(wrong.status, "BLOCKED")
        self.assertIsNone(wrong.pair)
        wrong = self.archive_read(channel)
        self.assertEqual(wrong.status, "BLOCKED")
        self.assertIsNone(wrong.payload_bytes)
        a, b = live.halves()
        self.assertEqual(owner.offer(a, b, interval=live.interval(),
                         accepted_ns=live.START, sequence=1), "ENQUEUED")
        delivered = endpoint.take(channel)
        self.assertEqual(delivered.status, "DELIVERED")
        self.assertEqual((delivered.pair.original, delivered.pair.normalized),
                         (a.body, b.normalized))
        self.assertFalse(delivered.clock_qualified or delivered.grants_authority
                         or delivered.decision_eligible or delivered.actuation_enabled)
        self.assertEqual(owner.complete_transfer(delivered.transfer.ticket,
                         arrival_ns=live.START).status, "CONSUMED_FIXTURE_ONLY")
        owner.disconnect()
        self.assertEqual(endpoint.take(channel).status, "STREAM_LOST")
        self.assertEqual(owner.stats().reserved_bytes, 0)
        # Independent archive fixture remains authorized only on its own lane.
        resolved = self.archive_read(self.archive_channel)
        self.assertEqual(resolved.status, "PAYLOAD_RESOLVED")
        self.assertEqual(resolved.payload_bytes, self.payload)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(verify_selected(self.store.root, self.obs).checkpoint.sha256,
                         self.checkpoint)

    def test_independent_revocations_never_fall_back_to_other_lane(self):
        before = self.snapshot()
        owner, endpoint, channel, authority = live.lab()
        self.addCleanup(owner.close)
        self.assertEqual(live.offer(owner), "ENQUEUED")
        self.archive.revoke(self.archive_owner, self.archive_channel)
        blocked = self.archive_read(self.archive_channel)
        self.assertEqual(blocked.status, "BLOCKED")
        self.assertIsNone(blocked.payload_bytes)
        authority.current = replace(authority.current, sequence=2, state="REVOKED")
        # No fallback to a stored lease, regardless of earlier archive access.
        wrong = endpoint.take(self.archive_channel)
        self.assertEqual(wrong.status, "BLOCKED")
        self.assertIsNone(wrong.pair)
        fenced = endpoint.take(channel)
        self.assertEqual(fenced.status, "STREAM_LOST")
        self.assertIsNone(fenced.pair)
        self.assertEqual(owner.stats().terminal_reason, "AUTHORITY_REVOKED")
        self.assertEqual(owner.stats().reserved_bytes, 0)
        self.assertEqual(owner.stats().retained_bytes, 0)
        blocked = self.archive_read(channel)
        self.assertEqual(blocked.status, "BLOCKED")
        self.assertIsNone(blocked.payload_bytes)
        self.assertEqual(self.snapshot(), before)


class IntegratedScopeTests(unittest.TestCase):
    def test_exact_union_and_explicit_review_scope(self):
        expected = guard.frozen_union()
        current = guard.tree(guard.DOC_MAIN)
        guard.verify_scope(expected, current)
        self.assertEqual((len(expected), len(current)), (127, 131))

    def test_scope_guard_rejects_source_mode_removal_and_unexpected_additions(self):
        expected = guard.frozen_union()
        current = guard.tree(guard.DOC_MAIN)
        guard.verify_scope(expected, current)
        source = b"src/reality_ingress/live_continuity.py"
        stored = b"src/reality_ingress/bounded_intake.py"
        changes = (
            dict(current, **{}),
            dict(current),
            dict(current),
            dict(current),
            dict(current),
        )
        changes[0][source] = b"100644 blob " + b"0" * 40
        changes[1][stored] = b"100755 " + current[stored].split(b" ", 1)[1]
        del changes[2][source]
        changes[3][b"unexpected.txt"] = b"100644 blob " + b"1" * 40
        changes[4][b"scripts/check_live_lease_scope.py"] = expected[b"scripts/check_live_lease_scope.py"]
        for index, tampered in enumerate(changes):
            with self.subTest(case=index), self.assertRaises(guard.ScopeError):
                guard.verify_scope(expected, tampered)


class DocumentaryScopeTests(unittest.TestCase):
    def test_exact_documentary_union_and_scope(self):
        expected = guard.frozen_document_union()
        current = guard.tree(guard.A04B_BASE)
        guard.verify_documentation_scope(expected, current)
        self.assertEqual((len(expected), len(current)), (132, 134))
        self.assertEqual(current[guard.DOC_ORIGINAL], guard.DOC_ORIGINAL_ENTRY)

    def test_documentary_scope_refuses_source_history_and_review_drift(self):
        expected = guard.frozen_document_union()
        current = guard.tree(guard.A04B_BASE)
        guard.verify_documentation_scope(expected, current)
        source = b"src/reality_ingress/live_continuity.py"
        stored = b"src/reality_ingress/bounded_intake.py"
        historical = guard.DOC_ORIGINAL
        changes = [dict(current) for _ in range(7)]
        changes[0][source] = b"100644 blob " + b"0" * 40
        changes[1][stored] = b"100755 " + current[stored].split(b" ", 1)[1]
        changes[2][historical] = b"100644 blob " + b"1" * 40
        del changes[3][historical]
        changes[4][b"unexpected.txt"] = b"100644 blob " + b"2" * 40
        changes[5][b"scripts/check_live_consolidation.py"] = expected[b"scripts/check_live_consolidation.py"]
        del changes[6][b"docs/RI-CONS-01B-CROSS-OWNER-DOCUMENTATION.md"]
        for index, tampered in enumerate(changes):
            with self.subTest(case=index), self.assertRaises(guard.ScopeError):
                guard.verify_documentation_scope(expected, tampered)
