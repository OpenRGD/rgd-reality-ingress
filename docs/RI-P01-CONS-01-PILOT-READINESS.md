# RI-P01-CONS-01 — Remediation Integration & Pilot Readiness

30 December 2026 · candidate source-only integration · physical HOLD. Exact 01D parent b1f88d14303082980afffa72a0dfef3dc031e91e; includes the reviewed #34 → #35 → #36 → #37 descendant chain. Do not separately merge ancestors or squash away reviewed pins. Preserve the old RI stack, A04B drafts and research evidence. This change only composes owner-side review and extends existing tests; all application modules, producer/consumer wire schemas, package and owner source pins unchanged. No runtime, service, launcher, installer, hardware, permission or deployment change.

## One finite vertical slice

1. Source owner retains the original completed a5 JSONL and its actual completion report. Do not reconstruct producer counts/digest or infer a verified source identity. The operator supplies independent expected source/frame/session/boot labels. No automatic import.
2. On the authorized offline host, call existing sealed_batch.prepare_expected_batch on the completed spool and report, physical_claimed only if this is the independently approved physical export. Retain the exact receipt bytes and expected SHA-256 independently of the inspected store, before apply. The actual pilot uses separate operator-controlled custody, not the inspected store, and records the explicit retention/access decision. Test directories on one CI host simulate separation, do not prove independent durable custody. No external receipt service or signature is introduced.
3. Only after explicit retention approval, call existing boundary_artifact.apply_boundary_spool with the receipt's spool and association digests and retain_original=True. Require IMPORTED and nonzero confirmed projections for this pilot. Preserve original/association; verify_expected_batch with the retained expected receipt and digest. Require MATCHED_EXPECTED_BATCH; unavailable, withheld, missing or mismatched members do not pass.
4. Existing scripts/pilot_review.py adds review_expected_batch_record: trusted owner-side diagnostic, not a consumer or grant. Requires independently approved inspection of all expected members and current quiescent store/serialized policy context; confirms selected membership, selects an exact projected observation from the receipt, derives the existing A05 checkpoint from its committed envelope/payload size and hash (not from the store under review), then invokes unchanged review_record. A04 independently authorizes and charges both reads around A05. Wrong owner, wrong store, nonprojected receipt, absent selected observation or incomplete batch blocks; replay remains inert and freshness UNKNOWN. No new access/identity/time authority, no atomic transaction or assertion of historical insertion. A04's diagnostic purpose is not authorization to deliver to a different actual consumer.
5. The existing public merged Console helper correlation is rerun with the 01D batch and selected A04/A05/A06 path, not a running Console or physical verification. The existing private owner-local rehearsal is extended for the exact a5 exporter, including a real exporter rate-selection branch under synthetic input and the actual completion report; verify exact batch, replay and conservative coverage. No private source or capture is copied to this public repository; actual producer execution evidence must come from the owner-local environment or private owner CI.

## Pilot sequence and decisions

Retain the existing instance protocol IMU-P01-030B.3, the RI A07 tracker and existing owner review requests. This is a successor to the offline review part, not a replacement for the instance protocol.

| Gate | Required outcome | Disposition before actual execution |
| --- | --- | --- |
| Source integration | Exact combined candidate, full CI, maintainer merge decision and post-merge CI | Separate admission; no implicit approval |
| G0/G1 | Existing owner dispositions on finite reference/parity/stop plan; exact a5 synthetic owner-local rehearsal with this RI head | Historical owner evidence is not current authorization |
| G2 | Refresh actual installed wheel/interpreter/Console health, stable endpoint/physical association, one owner, holder checks, actual prior state | Operator-local read-only checks, no device open |
| G3 | Owner approvals, finite diagnostics purpose, legitimate retention/access, external receipt custody, safe physical support/motor isolation, stop/rollback | Explicit independent decision required |
| 030B.3 | Existing finite a5 export-off protocol first; preserve comparable reference requirement, Console GET/WS and agreed Pulse regression | HOLD physical |
| 030B.4 | Separate finite approved export-on procedure, complete report and independent selected-batch receipt, offline A03/A04/A05/A06 + 01B–D | HOLD physical |
| RI-P01-ACCEPT | Actual evidence and one independently accepted consumer use/replay, conservative time/coverage, owner disposition | Not established |

Do not bypass the export-off baseline, change sensor settings, open a second reader, automate retries, launch a physical invocation, or change the prior-state restoration plan. The owner must decide if a comparable historical reference is sufficient under G0. Preserve actual time/identity uncertainty: no Chronograf anchor, no qualified measurement or current authority claim unless independently returned. Actual physical qualification, consumer admission, host/retention/access readiness, release, managed migration and live delivery remain distinct.

## Owner-local software rehearsal

Use existing exact clean approved source checkouts in an isolated environment, not the installed robot runtime. The actual private IMU a5 source pin remains 50f2337c6514c3dff925bf67c3c51f4ebc7addfc; existing pinned fixture imports only synthetic data. From the reviewed RI checkout, use:

```sh
PILOT_PRODUCER_KIND=imu-a5 \
PILOT_PRODUCER_CHECKOUT="$VERIFIED_PRIVATE_IMU_CHECKOUT" \
PYTHONPATH=src python -B -m unittest discover -s tests_integration_owner -v
```

This checks source, report, rate skip, selected membership and replay; no hardware/network access or actual physical data. Public CI uses its existing synthetic stack and actual merged public Console/CAL source tests; it does not fetch private producers or mint real grants. Return sanitized pass/fail/counts/revisions only, no raw source/session IDs/paths, tokens, private source, receipt or data. No production service modification.

## Acceptance and scope

Existing source/CI history preserved. Reuse existing public workflow; added integrated test detects a missing *other* expected record even when the selected record and legacy census remain valid, and verifies review and replay only after explicit synthetic retry. Actual private owner rehearsal is separate from public CI; neither proves physical readiness. R011 public numerical transport, global membership, retention authority, current clock/source attestation, native joints, A04B/live and operational authority remain outside RI-P01 source integration.
