# RI-A04B.1 — Stable Supplied Evidence View

**22 December 2026 · local source candidate · non-normative.** Based on [RI-ROADMAP-01](https://github.com/OpenRGD/rgd-reality-ingress/issues/6#issuecomment-7953803216), merged baseline `53330fec13fea6e53dd5d15cf86e4a7d8d981bd7`, [RI-CONS-01B.1](https://github.com/OpenRGD/rgd-reality-ingress/pull/26#issuecomment-7953463560). Source-only. No operational authority, new producer, qualified time, new persistence, runtime transport, release or hardware commissioning.

## 1. Public local candidate surface

One new module [supplied_view.py](../src/reality_ingress/supplied_view.py), profile `ri.supplied-evidence-view.local.v0.1-candidate`:

- `supply_view(reader, temporal, owner, channel, observation_id, *, purpose, include_payload=False, expected_checkpoint_sha256=None, presentation="ARCHIVE_READ")` returns SUPPLIED (detached frozen value), DUPLICATE (no value), or BLOCKED (no value).
- `recheck_view(reader, owner, channel, observation_id, *, purpose, view, expected_assessment_sha256, include_payload=False, expected_checkpoint_sha256=None)` returns MATCHED_LOCAL_CONTENT or BLOCKED, never a new view or bytes. The expected checkpoint and historical assessment digest must be independently retained and supplied by the trusted host, not silently selected from the presented view.
- Exact existing LocalEvidenceReader and TemporalReview, same authorized host owner for composition, exact purpose, opaque existing channel, explicit observation and scope. No new reader/issuer, new grant, alternate root, arbitrary resolver, store/path/channel exported, global inventory scan, private source dependency, extra schema or mutation of the original evidence.

Frozen dataclass with immutable bytes, not a wire ABI, cryptographic receipt, capability or security isolation from malicious in-process Python. Values are detached; no retained A04B cache, refreshed authorization or new history. All positive source/robot-binding/history/actuation/current-authority/decision/live/erasure flags remain false. The underlying A04 owner is a cooperating trusted host, not an actual identity/consent service. Store must be quiescent and the host must serialize policy operations across composition. No cross-component atomicity, distributed revocation or guarantee of continuing authority.

## 2. Two distinct authorized paths

| Step | Metadata only | Payload |
| --- | --- | --- |
| A04 initial read | REFERENCE_ONLY / UNKNOWN, no payload probe | PAYLOAD_RESOLVED / AVAILABLE, approved bounded IMU only |
| A05 | Never invoked; expected checkpoint must be absent | Selected inspection of same private reader root, independently expected exact checkpoint required |
| A06 | Existing historical report, no publisher-clock claim | Existing historical report on exact supplied ref/payload, no publisher-clock claim |
| Final A04 read | Same metadata projection | Same ref, payload and integrity scope |
| Result | Detached declared payload commitment; no verified bytes or checkpoint | Exact local payload and separately compared checkpoint; historical receipt still UNKNOWN |

Both successful supply and successful recheck consume two ordinary A04 reads and the corresponding payload release budget for authorized in-process reads. A05 selected inspection is bounded owner-local work; it does not confer release authority or bypass final A04. A04B does not enlarge A04 limits; failures may consume authorized attempts/bytes and A06 ledger entries already used. No retry, rollback of accounting, fallback to metadata on denied payload, automatic ledger reset or lease renewal. An A06 DUPLICATE remains inert; metadata-first then payload assessment in the same existing ledger does not reissue a report. A04C must separately review any knowledge-state evolution. Separate purposes need independently authorized owner contexts, not a copied CAL or COG grant.

Recheck requires an explicit observation, purpose and payload scope, exact bytes and typed commitments, independent expected assessment hash and (payload only) checkpoint. It reuses A04 and A05 without mutating A06. A different valid channel is a separate access decision, never revival/continuity of the original lease or generation. Result is local comparison at the read boundary, not permission for subsequent Work or disclosure. Consumers still require independent current state and purpose/authority verification before each use/disclosure. Already returned copies cannot be recalled.

## 3. Distinct commitments and limits

- Exact returned reference JSON SHA-256, separate A06 normalized reference-content comparison fingerprint. Neither is source identity nor new observation ID.
- Payload SHA-256 and length: DECLARED_ONLY for metadata, MATCHED_LOCAL_BYTES for approved IMU payload. Preserve original bytes; no relabeling unsupported profiles.
- Exact envelope SHA-256 and length from the independently compared A05 checkpoint, and separate canonical checkpoint bytes/digest. No envelope bytes/path in the supplied view. The A04 final read compares ref/payload, not raw envelope serialization; checkpoint commits to A05's selected inspection under the quiescent-store assumption, not an atomic envelope snapshot at final release. A later exact recheck detects changed raw serialization even if semantic projection matches.
- Exact A06 historical assessment JSON and SHA-256, bound to the returned reference/content/payload domains and original receipt. No new publisher clock assertion. Source measurement freshness and receipt age UNKNOWN; no Chronograf anchor, current-time proof, live eligibility, backdating or restamp.
- No source authenticity, verified physical relationship, history commitment, actual authorization, generation proof, retention enforcement outside the local reader, or erasure assertion follows from any hash. Recheck of a caller-presented value requires independent expected hashes but does not authenticate the historical report's author.

## 4. Profile and owner acceptance

Only the existing A04 profile boundary: supported stored IMU payloads (legacy Paky, explicit generalized a4/a5) and IMU/RGB-JPEG metadata. RGB bytes, audio, joint/encoder, arbitrary generic numeric data, live pairs and any unadmitted profile remain HOLD. No copied A03/A04/A05/A06 validator, separate parser, owner schema, new state ledger or automatic consumer repin. Reuse A06 supplied-input validator to verify consistency, and the trusted owner selected-inspection pattern already reviewed in scripts/pilot_review.py. No change to those historical implementations.

For CAL, PROP, COG and EVOL: request independent owner review of this exact interface, not a universal numeric admission. Check explicit purpose, metadata-only/corrupt/held/revoked/expired negatives, typed digest domains, scope mismatch, stale cached results, same-ID/alias/duplicate handling and no native source promotion. Existing cross-owner workflows are historical regressions on their original pins, not proof of actual A04B consumer adoption. No direct joint/encoder producer identified by this work. A07/G0, UTC precision CHANGE, qualified D01/D03/D04, actual Work, B.4/B.5 and physical source admission remain separate. See [CONS-01B](RI-CONS-01B-CROSS-OWNER-DOCUMENTATION.md).

## 5. Acceptance plan

Exact parent 134 tracked blobs. Four new paths (module, local tests, this document and CI), two existing review-only modifications (integrated scope guard and two old documentary tests retargeted to the frozen accepted base). No historical source, schema, runtime tests or workflow definitions modified; all other 132 old blobs retained. Frozen CONS-01A/C/B checks preserved and original CONS-01B guard replayed on exact base. New guard rejects unexpected modification, addition, deletion and mode change. Dedicated Python 3.10/3.12 normal/-O actual synthetic A03/A04/A05/A06 composition, 24 new methods including two exact-scope checks; ordinary full integrated and owner regression workflows required at candidate head. No new dependencies, private producer or hardware execution. Final results and any limitations recorded in PR after CI; no main merge without separate operator approval.
