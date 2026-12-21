# RI-LIVE-01 / COG-M2.1B — Authorized Live Attention Handoff

29 November 2026 · **joint review proposal from Cognition, RI owner disposition
required** · non-normative · no deployment or physical authorization.

Based on [RI-INTEGRATION-02 #14](https://github.com/OpenRGD/rgd-reality-ingress/pull/14)
at `30a10bd123e4b8d88a5faae26a5254b4d16cdf4e` and [COG-M2.1A #18](https://github.com/OpenRGD/rgd-cognition/pull/18)
at `95595a1786b451d94c86d9f453aadb238ec33833` (all 14 workflow families green).
This is the proposed **single RI-owned home** for live delivery semantics, not
a second producer, policy issuer, implementation, normative schema or grant.

## 1. Distinguish volatile delivery from stored evidence

The existing sole IMU reader remains sole owner of acquisition, source
session, sequence, original native receipt and source profile. No additional
serial reader, physical publisher, device permission or Console POST token.
Reuse the owner-approved fan-out at the existing accepted sample boundary;
Console/Pulse remain independent, with no new required dependency on RI.
The exact owner-side hook is to be chosen by IMU/Console and RI together.
A subscriber to Console GET/latest-state or WS alone cannot assert a qualified
live delivery (boot/domain, original source content and authorization are missing).
Do not make Cognition a Console polling client to fill this gap.

Two paths:
- **Volatile**: bounded, authorized release of a current accepted source
  observation, with an exact normalized owner view suitable for the existing
  C1 input. No mandatory disk write, archive dependency, or fabricated
  ObservationRef. A source-side original receipt is not physical measurement time.
- **Stored**: existing A03 completed spool, A04 reader and scoped purpose,
  A05 checkpoint, A06 temporal review. A stored reference is issued only
  under existing RI rules. Keep that reference and all historic fields
  unchanged; A06 never emits LIVE, even if RECENT_RECEIPT.

The existing source-owned export (up to 1 Hz, 60 rows, 8 queue slots, 256 KiB,
finite explicit acquisition) remains separate from this proposal. It may skip
sequences and cannot supply C1's consecutive 10 Hz pilot window. No relabeling,
interpolation, reindexing or restamping. Current generalized IMU a5 vs RI a4
profile mismatch remains a separate producer/RI owner adoption gate.

## 2. Proposed logical port (not a wire ABI)

A single trusted RI delivery owner resolves a host-provisioned, opaque,
purpose-scoped channel at **each** release. No public bearer/JSON token is
derived from a reference, model output or sample. The port is conceptual:
`take(current_channel) -> DELIVERED | NO_SAMPLE | BLOCKED | STREAM_LOST`.
The concrete local API and transport require owner review. Consumer cannot
provide a source, path, callable, arbitrary purpose or grant to `take`.
No payload on non-DELIVERED results. Unknown/foreign channel returns a generic
denial without revealing source existence; scoped callers can receive bounded
reasons (revoked, expired, stale, unavailable, wrong scope, backpressure).
Timeout is no data, never zero IMU values. An event that has expired is
discarded, not left queued for later consumption.

For DELIVERED, the owner must provide exactly these logical components
(reuse existing schemas/types; no duplicate definitions of vectors or clocks):

| Component | Required meaning / origin |
|---|---|
| Source | Exact reviewed producer profile/revision, modality IMU, robot routing alias, source, sensor, native frame, publisher session and original sequence; host policy independently pins scope. Routing alias is not enrolled identity. |
| Original evidence | Immutable original source bytes in the adopted source profile, checked digest/length; unchanged original monotonic receipt and clock domain/boot, wall estimate and bracket if provided; measurement time remains UNKNOWN. |
| Consumer view | Actual existing owner-normalized `console.imu.v0.1-candidate` record for the same sample, unchanged including server receipt; correlation established by owner using its existing normalization/checks. Never recreate a Console record by inventing server timestamps; do not reuse the offline matcher by fabricating an ObservationRef. |
| Delivery context | RI owner release identity/generation and exact source scope, bound to intended COG runtime/session and purpose cognition, current authorization/consent/payload decision, bounded validity and revocation fence. These are trusted host controls, not truth fields from the sample. |
| Time | Original receipt mapped conservatively into the consumer's monotonic domain by reviewed host/clock owner; actual arrival separately recorded; effective evidence deadline and authorization bound, never renewed on read, retry or replay. |
| Provenance | Physical source CLAIM / UNKNOWN identity, unverified calibration/frame, source measurement freshness UNKNOWN, null Life/Chronon; no actuation, decision eligibility, History write or EffectGrant. |
| Optional archive association | Absent by default; only later, if stored and separately authorized, associate original content with existing ObservationRef using RI03 and exact matching C1 digest/scope. No implicit promise that every live sample will be archived or later resolvable. |

An in-process object/callback is not authenticated transport. A future
serialized envelope must specify exact integer encoding (RI native u64,
existing C1 signed-63 intersection), bounds, schema IDs, canonical digest
and independent authority; no conversion through JS binary64. RI owns the
eventual versioned wire contract. This document does not define another
canonical record type or implement a second policy evaluator.

## 3. Purpose, freshness and expiration

Use existing A04 authority concepts (default deny, scoped purpose, distinct
metadata/payload consent, retention, bounded lifetime, revocation), not the
stored per-observation reader as a live subscription service. A04's 64 policy/
channel ceiling and 60 attempts per grant are not appropriate for 600 samples
in a 60-second 10 Hz session. Owner must explicitly review a bounded stream
scope, byte/rate/session budget and revocation semantics before implementation.
Reuse the approved external host authority rather than creating one in RI/COG.
PERIPH #3 at `4581d2e2e5812a53d2ea6b25920571403daee861` supplies
status.read-only synthetic authorization/transport candidates; no raw sample
or cognition grant follows. Ask that owner to review reusable primitives,
not broaden status authority or bypass its pending gates.

Pilot target: same host, same independently confirmed boot and compatible
MONOTONIC domain; no remote/multi-host qualification. Matching text labels
alone do not establish that relation. Chronograf owns cross-domain time
qualification; no fabricated anchor. Keep actual delivery residence and
original producer receipt separate. For initial C1 reuse, request owner
agreement that the trusted adapter may provide the **conservative original
local receipt bound** in the existing `received_ns` argument only when the
relation is established and that receipt is in the host's C1 clock domain.
It must never move the effective expiry later than original receipt + existing
C1 max_age (3 s default); floor/uncertainty only shorten. If this cannot be
represented without changing C1 receipt semantics, block and review a separate
explicit companion with Core; do not reinterpret the old contract silently.

FRESH in existing C1 means eligible current delivery/receipt under trusted
adapter policy, not measured physical freshness or calibrated state. Before
calling `CoreBAttentionHost.ingest`, require current authorization, bounded
original age and no future/regressed clock, and live presentation, else
withhold or invalidate with UNKNOWN/STALE. Existing C1 accepts a trusted
freshness argument: it does not implement external source authentication.
A source receipt from archive/import/replay can never enter that live branch.
Never use arrival time to renew original evidence age. Do not use A06's
RECENT_RECEIPT to populate FRESH.

Work's current goal lifetime derives from the earliest contributing C1
receipt and existing TTL, not a RI lease. **Do not assume lease expiry is
automatically enforced by Work.** For first pilot, host must either prove
current lease validity covers the whole eligible window/goal lifetime or
provide a separately reviewed earlier expiry/fence mechanism; no new goal
may outlive authorization. Recheck authorization at release, before COG
consumption/admission, before result acceptance/disclosure; on revoke,
lease expiry, source session loss/change, clock invalid or context loss,
withhold pending data and close/fence the cognitive session via the existing
Work owner. Revocation cannot recall returned copies. Define the local
serialized linearization boundary and deadline of owner calls; no claim
of preemption between callbacks or a distributed atomic transaction. No
reopening/resuming or replay of the old stream on reconnect. New session
requires explicit owner authorization and a new binding; no automatic
rollover to evade quotas. A consumer-only PAUSE or consent=false input is
not proof that previous Work has been cancelled.

## 4. Sampling and ownership

Proposed finite pilot: 60 s maximum, nominal 10 Hz, at most 600 source
samples; negotiate source rate and delivery capacity with owner. Initial
volatile handoff budget proposal: 8 records and <=4 KiB source bytes per
record (bounded normalized view separately <=4 KiB), no unbounded queue.
Choose final byte/rate limits after owner measurement. Never block acquisition,
Console/Pulse or their lifecycle on COG. On overflow drop explicitly, preserve
original sequence/high-water, expose bounded counts and clear C1 window on
gap; no burst catchup or receipt renewal. Current C1 requires 3 consecutive
samples, max_gap 1 s and max_age 3 s; reuses existing uncertainty/rotation
detector, cooldown 30 s, maximum 8 proposals. No separate threshold engine
in RI, no new planner in COG. First source receipt-to-COG processing budget
proposal: p95 <=100 ms after COG offer (measured synthetic 11.169 ms);
measure transport/owner release lag separately, end-to-end original receipt
to processing and p99/drop rate under nominal and burst load. No physical
deadline or safety claim.

Only the existing CoreBAttentionHost / KernelSession may create/admit Work;
RGD current context must be supplied via existing RGDContextResolver, not
synthetic context or enrolled identity inferred from profile hash. The
authorized local binding mode is a configuration, not evidence of authentic
physical origin. Current WorkerLab accepts only SYNTHETIC tasks; do not route
DERIVED goals into it or reinterpret fixture completion as inference. M3
provides a separately reviewed bounded provider. M2.1B may prove live
epistemic admission with no worker, non-actuating and session-scoped.

The 01C systemd unit currently denies all new sockets, including Unix socketpair,
protects home and cannot access RI store. No direct network, device, store
mount, Docker socket, shared user privilege or sandbox relaxation by this
proposal. Transport owner to propose one narrow direction/purpose and
authenticated/authorized boundary with no arbitrary request execution.
Consider inherited bounded read-only pipe for a future host-mediated lab,
or reviewed local IPC in a new service candidate, but choose neither
as adopted until independent transport and sandbox review. Test actual
isolation again before any deployment. The 01D.7B soak candidate is unchanged.

## 5. Acceptance and owner dispositions

| Gate | Owner | Evidence required |
|---|---|---|
| L0 | RI + IMU + Console | Adopt source profile and exact existing fan-out hook; unchanged Console/Pulse and sole reader; exact matching source/consumer view, source boot/domain. |
| L1 | RI + Core/PERIPH authority | Agree purpose-bound live release, consent, rate/bytes/lifetime, revocation and fail-closed state; no authority from reference or status grant. |
| L2 | RI + Chronograf + COG | Confirm local clock relation and conservative original receipt/deadline mapping; stale/unknown/future, foreign boot/session, replay/import rejected; no invented anchor. |
| L3 | COG + Core | Actual C1 and single Work admission; context current, source gaps preserved, quota/TTL/fence unchanged; prove lease expiry/revoke/loss stops admissions and rejects late result, not just new sample rejection. |
| L4 | RI + COG + host owner | Bounded transport with independent authorization, immutable view/digest, timeout/backpressure and actual sandbox/revocation tests. |
| L5 | IMU/RI owner + operator | Existing RI A07 G0–G5 finite stored-pilot gates and independent explicit live-pilot authorization; no competing reader, measure baseline and restore exact configuration. |

Review requests: RI owns proposed live port and may change/reject this proposal;
IMU/Console own normalization/fan-out; Chronograf/Core own clock/identity
and Work decisions; PERIPH owns lifecycle and its existing authorization
boundary; COG owns Attention/Work consumer requirements. Reply in the PR
with dispositions before implementation. No new reader, data capture,
retention policy, transport, credential, schema, merge, installation or
permission is authorized here. RC03B/main and host acceptance remain separate.
