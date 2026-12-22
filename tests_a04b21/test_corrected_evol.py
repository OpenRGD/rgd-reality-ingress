"""Corrected A04B.2.1 compared with the same actual EVOL consumer.

Reuses the #28 owner fixture and separate actual A04 access, without
casting the new view to an AccessResult or changing EVOL.
"""
from dataclasses import replace
import unittest

import test_consumer_preflight as prior
from reality_ingress import supplied_view as ri


class CorrectedEvolutionTests(prior.ReviewFixture):
    engine = prior.EVOLReview.engine
    packets = prior.EVOLReview.packets

    def current_check(self, v, *, payload=True, original=None):
        f = self.f
        original = v if original is None else original
        ch = f.grant(purpose="diagnostics", payload=payload, max_reads=2)
        return ri.recheck_view(f.reader, f.owner, ch, f.obs,
            purpose="diagnostics", view=v, include_payload=payload,
            expected_checkpoint_sha256=f.cp.sha256 if payload else None,
            expected_assessment_sha256=original.assessment_sha256,
            expected_view_sha256=original.historical_commitment_sha256)

    def test_corrected_report_matches_actual_evol_exact_sidecar_links(self):
        from evidence_review import ArtifactPacket, sha as owner_sha
        from foundation_resolver import ResolverError
        v = self.supply("diagnostics")
        engine = self.engine()
        direct = ArtifactPacket(("fixture-direct", owner_sha(v.reference_json)),
                                "RI_REFERENCE", access=v)
        with self.assertRaisesRegex(ResolverError, "RI_VIEW_REQUIRED"):
            engine.inspect_reference(direct)
        p, value, cp, time = self.packets(engine, v, v.assessment_json)
        for packet in (cp, time):
            with self.subTest(kind=packet.kind):
                row, obj = engine.inspect_raw(packet)
                engine.crosslink(packet, row, {p.key: value, packet.key: obj})
                self.assertIn(row["sidecar_link_status"], ("CHECKPOINT_LABELS_MATCH_ONLY",
                                                          "ORIGINAL_RECEIPT_LABELS_MATCH_ONLY"))
        result = self.current_check(v)
        self.assertEqual(result.status, "MATCHED_LOCAL_CONTENT")
        self.no_view(result)
        print("CORRECTED EVOL legitimate exact sidecars and RI local recheck agree; no adoption")

    def test_corrected_ri_and_actual_evol_both_refuse_metadata_report_transplant(self):
        from foundation_resolver import ResolverError
        meta, payload = self.metadata_and_payload("diagnostics")
        changed = replace(payload, assessment_json=meta.assessment_json,
                          assessment_sha256=meta.assessment_sha256)
        local = self.current_check(changed)
        self.assertEqual((local.status, local.reason),
                         ("BLOCKED", "ASSESSMENT_VIEW_INCOHERENT"))
        self.no_view(local)
        engine = self.engine()
        p, value, _, time = self.packets(engine, payload, meta.assessment_json)
        row, obj = engine.inspect_raw(time)
        with self.assertRaisesRegex(ResolverError, "RI_SESSION_LINK_MISMATCH"):
            engine.crosslink(time, row, {p.key: value, time.key: obj})
        self.assertEqual(self.current_check(payload).status, "MATCHED_LOCAL_CONTENT")
        self.assertEqual(self.current_check(meta, payload=False).status, "MATCHED_LOCAL_CONTENT")
        print("CORRECTED F01 RI refuses same transplant as actual EVOL; valid controls pass")


if __name__ == "__main__":
    unittest.main()
