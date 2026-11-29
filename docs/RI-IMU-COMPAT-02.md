# RI–IMU-COMPAT-02 — Producer Profile Reconciliation

**29 November 2026 · candidate offline successor of RI #14 · no deployment.**

## Ownership / reviewed source

[IMU #5](https://github.com/OpenRGD/rgd-imu/pull/5) merged at `50f2337c6514c3dff925bf67c3c51f4ebc7addfc` (private owner source). Exporter derives its producer label from package version 0.1.0a5. The reviewed source exporter, test and package blobs are pinned in the existing owner-local rehearsal. The original row shape and native receipt semantics remain compatible with a4; a5 additionally reports SHA-256 of the finalized original JSONL bytes. Owner merge CI is evidence against the historical RI #4 pin, not this successor. COG #17/#18 characterize rejection of a5 at historical RI #14. That remains correct at those pins.

This change deliberately modifies the **shared existing** A03 allowlist, row validator and completion checks. A04 and A06 already use them, so no new copies/adapters, schema, store, registry, source owner, runtime dependency or monkeypatch. No change to A02, A04, A05, A06, canonical payload/ID construction, ObservationRef, old snapshots, Console/COG owner code, or RI-LIVE-01 proposal. Only exact label a5 is admitted in the candidate implementation; no wildcard/version range, no rewriting a5 as a4, no actual producer acceptance or installation inferred from the label.

| Producer | Completion contract |
| --- | --- |
| Original Paky #8 | Existing COMPLETED name/counts, optional byte count; unchanged |
| Generalized a4 | Same historical policy, unchanged |
| Generalized a5 | Exact COMPLETED name/counts, mandatory positive bounded written_bytes, mandatory lowercase 64-hex sha256 matching the exact bounded raw spool, including LF |

Preserve existing private-file, scope, shape, count, row/order/sequence, no .part, error, native u64, budget and preflight checks. The producer's reported hash is a **transfer consistency check** against the independently supplied completion report, not authenticated issuer, physical provenance, signature or durable checkpoint. It must not be replaced with a newly computed local preview hash. Apply re-reads and validates both report and previous preview digest before entering write loop. Missing/wrong digest or byte count, unconfirmed/failure/timeout, altered content, unsupported label or incompatible shape blocks writes. Existing record and spool limits unchanged; raw transfer hash is distinct from canonical per-row payload digest. A04/A06 check stored content independently; they do not prove that every a5 record in an existing legacy store was imported through this successor, and the completion report is not automatically persisted as a provenance record.

## Explicit successor scope

Base RI #14 `30a10bd123e4b8d88a5faae26a5254b4d16cdf4e` remains unchanged, with #15 live review as independent sibling. The only three previously existing paths intentionally changed in this successor are:
- src/reality_ingress/bounded_intake.py (one shared profile and completion extension).
- tests_integration_owner/test_private_producer.py (extend existing private fixture rehearsal with exact `imu-a5` pin and real-report negative checks).
- scripts/check_integration_stack.py (strict successor-only exception for those two exact blobs plus reviewed guard path; verify all other parent files and original schema/registry unchanged).

Run the original #14 stack guard unmodified in a detached historical worktree and the new exact successor guard on this checkout. Historical A01 registry, A02–A06 tests, older PRs and owner pins remain unchanged. Original a5 rejection cases in COG #17/#18 stay on #14; do not repin them and expect the negative to pass. Owner-approved successor tests must be separate. No public workflow checks out private producer source, uploads recordings or requires secrets. The opt-in existing owner-local test uses the actual pinned synthetic exporter without a device, network or physical sample; its result is a distinct gate from public synthetic fixture CI.

## Owner verification

From a clean isolated RI successor checkout and the exact clean private IMU checkout, install reviewed test dependencies into an isolated venv, not a robot service. Run:

```sh
PILOT_PRODUCER_KIND=imu-a5 \
PILOT_PRODUCER_CHECKOUT="$VERIFIED_PRIVATE_IMU_CHECKOUT" \
PYTHONPATH=src python -m unittest discover -s tests_integration_owner -v
```

Reuses the existing source-owner fixture helper, actual exporter finalization and original completion report, not a reconstructed report. Compare raw digest/size, exercise missing/wrong report hashes, original stored rows, reimport idempotency, A04 and A05/A06 diagnostics review with replay inert. Existing owner-local `paky` and `imu` (a4) test modes remain. Private test evidence must be recorded at the exact source and RI successor heads; no private source or raw evidence published.

## Adoption boundaries

RI native u64 unchanged. COG C1 signed-63 intersection remains a separate consumer gate; existing Console matcher is Paky-specific and not universal identity validation. After actual owner test and review, ask COG to adopt a5 explicitly in its own successor tests/allowlist; do not modify its existing reference fingerprint protection, Work, freshness or transport. No live port in this wave. RI-LIVE-01 #15 L0–L5 remain joint review; A07 physical original Paky baseline, Pulse mux, generalized migration and COG soak independent. No merge, deployment, installation, second reader, automatic live feed, consent expansion, clock/identity/History authority or calibration.

[Master #6](https://github.com/OpenRGD/rgd-reality-ingress/issues/6) · [RI #15 live proposal](https://github.com/OpenRGD/rgd-reality-ingress/pull/15) · [COG #18](https://github.com/OpenRGD/rgd-cognition/pull/18).
