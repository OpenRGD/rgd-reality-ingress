# Reality Ingress

**OpenRGD — the evidence boundary between a robot and its environment.**

**Deterministic Evidence Processing · Explicit Uncertainty · Independent Authority.**

Reality Ingress (RI) preserves what was received, under which declared source and
context, with which integrity and access conditions, separately from later
interpretation. It does not decide physical truth, own the robot's control loop,
or grant authority to act.

## Status — 23 December 2026

The recovered experimental v0.4 source has been on main since PR #2. The
package remains `openrgd-reality-ingress-experimental` version **0.4.0**,
Python >=3.10; this documentation does not create a release. The consolidated
source baseline is [53330fec](https://github.com/OpenRGD/rgd-reality-ingress/tree/53330fec13fea6e53dd5d15cf86e4a7d8d981bd7)
([source acceptance](https://github.com/OpenRGD/rgd-reality-ingress/pull/26#issuecomment-7953463560)).
Stored Evidence and the synthetic Live Delivery laboratory are merged.
357 distinct local test methods / 1428 executions and 15/15 triggered push
workflows passed at that baseline. This is source conformance, not deployment,
qualified physical observations, or production/operational acceptance.

| Lane | Current maturity | Scope |
| --- | --- | --- |
| Stored Evidence A01–A06, IMU a5 | SOURCE READY | Bounded local/offline candidate; selected references, completed spool intake, access, integrity, historical receipt/replay |
| Live Delivery M2.1B.2A–D.1R | LAB | Synthetic original/normalized pairing, bounded port, independent fixture lease, continuity and terminal fencing |
| A04B supplied view | DRAFT | Corrected v0.2-candidate [#29](https://github.com/OpenRGD/rgd-reality-ingress/pull/29), not on main; independent CAL/PROP/COG/EVOL acceptance pending |
| Native joint/encoder evidence | HOLD | Actual producer, association, body binding, metrology, qualified time and access not admitted |
| Physical and multimodal pilots | HOLD | A07/G0 and separate camera/audio/source owner gates; no live commissioning from source tests |
| Actual paired Cognition / transport | HOLD | UTC precision, real source association, independent authority, qualified time and Work gates |

SOURCE READY means a tested merged software candidate within its stated
environment, not a normative interface or certified production service.
LAB means explicitly synthetic or experimental. HOLD means required evidence
or approval is missing. Green CI never promotes one category into another.

## Architectural identity

RI is a bounded evidence-processing layer downstream of source owners.
Its two lanes share provenance principles but are not interchangeable:

- **Stored Evidence:** immutable observation IDs and payload commitments,
  explicit completed-spool intake; selected local read with purpose,
  availability, integrity and historical temporal assessment.
- **Live Delivery:** temporary, bounded delivery of supplied original and
  normalized records, with explicit order, loss, expiration and terminal
  fencing. Current implementation is a caller-pumped synthetic fixture.
  No second source reader, wire ABI or actual transport is implied.

One physical acquisition owner per device. PERIPH coordinates lifecycle and
resource ownership; Console owns its receiver/normalized observation and
presentation where applicable. Existing Voice, IMU, Pulse and control paths
do not depend on RI. Do not persist every volatile sample by default.

### Conditional determinism

For an explicitly selected software revision and configuration, identical
input bytes, prior state, ordered events, supplied time/authority decisions
and observed external outcomes should produce identical evidence-processing
results. Formally, `(result, next_state) = F(input, prior_state, context, events)`.
This is an architectural objective tested in bounded fixtures, not a proof of
global deterministic execution or physical reality.

SHA-256 and exact representation checks are reproducible; observation
identifiers, clocks, scheduling, acquisition and optional legacy inference
may depend on external inputs or randomness. A change in lease, time, order,
availability or prior replay state can legitimately change a result. The
actual end-to-end live robot has not been demonstrated deterministic.
Original evidence must remain distinguishable from derived interpretations.
Unknown, unavailable, withheld, stale, unqualified and conflicting are explicit
states; do not turn missing knowledge into zero, false physical certainty,
or authorization.

### Independent owner boundaries

- Source identity, body/AsBuilt binding, calibration and source time are
  distinct from local content integrity.
- Chronograf qualifies temporal relations; Core/PERIPH own actual authority;
  Core/History own canonical custody and history.
- Calibration owns measurement conversions and uncertainty; Evolution owns
  body/revision applicability; Proprioception and Cognition own interpretation,
  attention and reasoning. Perception/Voice own derived interpretation and
  their respective capture/processing boundaries.
- No RI observation/reference, checkpoint, local channel or synthetic lease
  grants Work, actuation, motion, verified identity, consent or Chronon creation.

See [architectural boundaries](docs/BOUNDARIES.md), [dated engineering registry](docs/compatibility/README.md),
[owner handoffs](docs/handoffs/README.md) and [master roadmap #6](https://github.com/OpenRGD/rgd-reality-ingress/issues/6).
The original [consumer reference candidate](contracts/consumer-observation-ref.v0.1-candidate.schema.json)
remains unchanged.

## Experimental legacy functionality

Legacy camera capture, generic JSONL, YOLO, ArUco, calibration and temporal
probe examples remain in the recovered v0.4 for compatibility. Direct camera
capture is a local experimental path, not authorization to open a device
already owned elsewhere. Decoded/re-encoded image evidence is not necessarily
the original transport bytes. Never assert metric depth, physical left/right,
SELF, source identity or synchronization from those examples alone.

A separate Perception module is planned; its repository was not accessible
in this review (404). Extraction and dependency/license review are separate.
Do not grow a parallel interpretation stack in RI.

## Local engineering checks

The compatibility registry is a dated engineering inventory, not runtime
service discovery or an authority source. Both historical snapshots remain
available byte-for-byte; the v0.2 snapshot adds current scoped review records.

From an isolated development environment at the reviewed source:

```sh
python -m pip install -e ".[fiducials]" "jsonschema==4.23.0"
python scripts/check_compat_registry.py --git-baseline
python scripts/check_compat_registry_v02.py
python -m unittest discover -s tests_registry -v
```

These are offline software checks; they do not activate any physical source.

## License and publication

OpenRGD open-source project under the [MIT License](LICENSE), copyright © 2026
OpenRGD contributors. Preserve third-party notices and review the licensing
of optional algorithms, weights and recovered dependencies separately.
Recorded media, credentials, private hardware evidence and runtime state are
not part of the public engineering inventory. Source publication does not
constitute physical or normative acceptance.

**RI is not an actuating runtime.**
