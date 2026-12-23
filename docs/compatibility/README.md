# Compatibility Registry — dated engineering snapshots

**RI-A01B · 23 December 2026 · not a runtime registry or normative contract.**

## Current review snapshot

[registry.snapshot-2026-12-23.json](registry.snapshot-2026-12-23.json) uses the new
[v0.2 engineering schema](registry.v0.2.schema.json). It records a fixed
review date, the exact source baseline and local artifact pins, historical
test and owner-review checkpoints, and open gates. It does not update
runtime consumer pins or authorize installation, acquisition or use.

- Consolidated main at `53330fec13fea6e53dd5d15cf86e4a7d8d981bd7`;
  exact tree `53021ca1f48b94b66e9c9a7a12c12e9577c323f1`, 134 tracked blobs.
- 34 exact local pins covering source, contracts, package metadata and
  the two earlier registry snapshots plus their original schema.
- Ten original handoff routes, eight with recorded returns/review evidence
  (not eight operationally accepted modules). Camera and Perception remain
  pending/unavailable. Two supplementary routes PROP and EVOL are separate
  and do not inflate the original denominator.
- 19 exact checkpoints distinguish source regression, synthetic conformance,
  independent synthetic revalidation, RI-led preflight, owner-private
  historical rehearsal, metadata fixture, contract boundary, documentary
  review and newly observed source without test promotion.
- A04B corrected candidate #29 is still draft. Independent CAL/PROP/COG/EVOL
  acceptance is 0/4 in inspected threads. Dedicated PROP/EVOL purposes HOLD.
  The v0.2 registry version does not imply the A04B view is merged or that
  package version 0.4.0 changed.

The checkpoint CI counts refer to the returned event-scoped workflow list
for the exact tested commit, not all workflow events, independent cases or
a new execution. Documentary reviews and newly observed source deliberately
have no CI promotion. Historical CHANGE verdicts #22 and #27/#28 remain
visible even where their original CI passed. Chronograf ACCEPT is limited
to synthetic #24. RI preflight is not an independent owner return.

Console's observed main `b2dcd5eaa0355b8bfc3696b02d09e6b1c734a581`
is 18 commits ahead of the previously reviewed merge
`3bf52597667787c6eaca660c0df6b99c1b8a9ca8`. The actual four reviewed
files below remain byte-identical; this does not establish a fresh owner
integration at the newer head.

| File | Git blob |
| --- | --- |
| contracts/console/v1/physical-observation.v0.1-candidate.schema.json | 85f451e83999db3e8bed52d565863357cb7791d5 |
| docs/PHYSICAL-OBSERVATION-CONTRACT.md | cc27d03b6f4be4320a0f4836e36487f314409e1a |
| services/api/src/adapters.rs | d2c630be76f328df329d920a2ca5d950f9ad8b62 |
| apps/web/src/lib/body-encoder-diagnostics.ts | 6e5ba390af3b0c3af73284bcc63b39f99b795c66 |

Offline validation, from a full-history checkout in a development environment:

```sh
python -m pip install jsonschema==4.23.0
python scripts/check_compat_registry_v02.py
python -m unittest discover -s tests_registry -v
```

The successor reuses the original registry validator and verifies both
historical manifests; it compares the new local pin inventory to the exact
consolidated Git tree. Offline validation cannot attest remote source
identity, owner approval, installed configuration or actual time/authority.
Future snapshots append dated facts, retain old evidence, and require
explicit review of changed pins; do not overwrite this review as a live
status dashboard.

## Historical RI-A01 description (25 November 2026)

**Candidate engineering inventory; snapshot 2026-11-25. Not a canonical contract or an authorization service.**

The [master issue #6](https://github.com/OpenRGD/rgd-reality-ingress/issues/6) is the mutable coordination checklist. This directory holds a versioned, reviewable **snapshot** of the exact tested revisions and their evidence scopes. It is not a device registry, module installer, service discovery, identity/ACL resolver, evidence store or History writer. Never consume the registry as runtime authorization, consent, source attestation or a declaration of installed/live hardware.

## Files and semantics

- `registry.v0.1.json`: ten original handoff targets, returned owner PRs and commit pins, selected artifact Git blob SHA-1s, linked return comments and CI runs at the exact tested head. Open gates refer to the master issue.
- `registry.v0.1.schema.json`: strictly bounded local engineering manifest schema; does NOT replace the RI consumer schema.
- `scripts/check_compat_registry.py` (repository root): validates the manifest and local frozen files. In CI the immutable Git baseline is checked too. No HTTP requests or external repository credentials are needed.

At this snapshot **7/10 targets have returned**: IMU/PERIPH/Console, Voice, Calibration, Cognition, Visual, Pulse and Core. Three await action/return: cameras, Perception (repository pending), Chronograf. The nine integration entries include three records for RI-H02, not three separate targets. All PRs listed remain draft as reviewed. No RI physical commissioning is certified.

Evidence classes deliberately differ:

| Kind | Meaning |
|---|---|
| pinned_ri_implementation | Owner CI exercised actual RI implementation at the frozen PR #4 revision. Still synthetic/offline. |
| pinned_contract_fixture | Owner tested its adapter/fixtures against the candidate contract; does not imply the RI store ran in that CI. |
| pinned_contract_boundary | Owner tested that its report is NOT a RI observation or authority. |
| metadata_only | Voice-local report/schema tests; no RI audio ingest or RI store. |
| documentary_review | Owner boundary review only; no new implementation or conformance test. |

Each linked run is a historical result observed for that exact commit, not a live status indicator. A later green run cannot overwrite an earlier failed run. Console #21's Foundation failure and #22's candidate repair are separate evidence records. Counts and detailed negatives remain in the linked owner handoffs. Core's 22 characterization cases establish a legacy camera envelope integrity gap to address in RI-A05; they do not imply that the gap is fixed. A local hash does not verify source identity, consent, freshness, history or physical truth.

## Frozen baseline and change policy

RI PR #4 head `5372f758df79c93fc887f3858d878635447f4a4d`, exact consumer schema Git blob `3d92e074e71593bf6db0a735394c628ea131668d`. The manifest inventories the original Python modules, tests, package metadata and consumer schema from that commit; all existing bytes are protected in this wave. Git blob SHA-1 here is a repository identity/drift check, not a security attestation. The legacy archive remains untouched. New additive files are permitted; modifying frozen files requires an explicit new reviewed compatibility baseline, not quietly repinning v0.1.

For changes: record the return comment and exact owner PR/commit, verify actual artifact blob and CI run head/result, classify the test scope honestly, record open gates and re-run affected owner conformance suites against the proposed new RI revision before changing a consumer pin. Keep prior snapshot/evidence auditable. A CI pass for this registry validates shape, references, coherence and local pins, not remote tests; no private Paky repository is checked out by public RI CI. Obtain owner-side rerun evidence separately. A schema/reference change needs a new explicit version and owner review. Never auto-merge, activate hardware, grant permissions or create Chronons based on this manifest.

## Offline validation

From repository root, in an isolated Python environment:

```sh
python -m pip install jsonschema==4.23.0
python scripts/check_compat_registry.py --git-baseline
python -m unittest discover -s tests_registry -v
```

The Git baseline check needs the frozen commit available locally (CI fetches full history); the normal checker without that flag still compares the local frozen file bytes against manifest pins. External tests remain in their owners' repositories. No audio, camera, sensor, device credentials or private payloads are stored here.
