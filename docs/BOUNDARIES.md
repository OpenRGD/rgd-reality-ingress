# Reality Ingress — architectural and evidence boundaries

**RI-A01B · 23 December 2026 · engineering design, non-normative.**

The consolidated source is reviewed in [CONS-01B.1](https://github.com/OpenRGD/rgd-reality-ingress/pull/26#issuecomment-7953463560).
See the [dated registry](compatibility/README.md) for precise revisions,
evidence classes and remaining gates. Source readiness is not deployment.
The A04B.2.1 v0.2 view remains a separate draft, not part of merged main.

## Responsibility split

| Domain | Responsible owner | RI boundary |
| --- | --- | --- |
| Physical acquisition / device lifecycle | Source driver, host owner, PERIPH | Consume selected owner-supplied records; never open a second reader |
| Receiver normalization | Actual receiver, e.g. Console | Preserve separate original and accepted normalized bytes/commitments |
| Selected evidence custody | RI | Bounded intake, immutable observations, explicit access and integrity |
| Live selected delivery | RI | Synthetic logical port only; actual source and transport gated |
| Physical source / body identity | Source owner, Core / Evolution | Preserve claims, do not infer authenticity or AsBuilt applicability |
| Time qualification | Chronograf | Preserve original receipt/source labels, uncertainty and unresolved relations |
| Measurement and metrology | Calibration | Preserve original representation and calibration references; no conversion approval |
| Body inference | Proprioception | Supplied evidence is not current joint pose or accepted body state |
| Vision and speech interpretation | Perception / Voice | Derived records remain separate; no automatic interpretation or media release |
| Attention, reasoning, Work | Cognition / Core | Evidence is not a goal, current authority or admission |
| Status and feedback | Console / Pulse / Visual Feedback | Report is not observation; preserve independent owner paths |
| Canonical custody / History | Core / History | No automatic Chronons or history writes |
| Control and safety | Independent control/Somatic owner | RI never grants movement or gates real-time safety |

Legacy local capture and inference implementations exist for experimental
compatibility; they are not the target ownership architecture. Physical
source commissioning is separate. Perception repository availability remains
unresolved (404 in the dated review); no new interpretation stack in RI.

## Two evidence lanes

Stored evidence is selected, bounded, and historically assessed. A04 access,
A05 local snapshot/checkpoint, A06 historical temporal assessment remain
distinct. Metadata does not imply payload availability or integrity.
A04B draft v0.2 composes these under the existing owner and keeps exact
historical scope and current read separate. Its independent owner acceptance,
PROP/EVOL purposes and merge remain HOLD.

Live delivery is not a stored reader, and a stored reader is not a live
subscription. The B.2 laboratory uses explicitly supplied ticks, a single
logical consumer take, independent fixture lease and consent, bounded
pending/queued/in-flight records, conservative original deadlines, loss and
terminal fencing. Chronograf accepted the exact #24 receiver-order correction
for synthetic fixtures only. D01 actual capture/acceptance association, D03
qualified relation, D04 operational current authority and B.3B/B.4/B.5 remain
separately gated. Acquisition coverage UNKNOWN; laboratory limits are not SLAs.

## Invariants

1. **Deterministic evidence processing:** same reviewed code/configuration,
   supplied bytes, state, ordered events, time/access context and observed
   outcomes should give the same result and next state. Use exact byte
   comparisons, bounded arithmetic and reproducible positive/negative
   conformance. Do not assert end-to-end determinism from fixture tests.
2. **Explicit uncertainty:** record the distinction between declared,
   verified-local, synthetic, unresolved, unavailable, withheld, expired,
   corrupt and qualified evidence. Integrity is not physical truth, source
   authentication, freshness, independence or measurement accuracy.
3. **Independent authority:** no reference, digest, checkpoint, historical
   view, status or ACK creates a grant, actual source binding or Work
   admission. Current access decisions do not prove earlier delivery scope.
4. Originals are not rewritten when interpretations change. Keep distinct
   reference, payload, envelope, checkpoint and temporal commitments.
   Derived results reference actual inputs, algorithm/version, parameters,
   calibration and quality; no automatic canonical promotion.
5. Source, robot, observer, and observed subject are distinct. Receipt time
   is not exposure, sensor time, global synchronization or a Chronograf
   anchor. Archive RECENT_RECEIPT is not FRESH.
6. No continuous persistence by default. Metadata/payload consent, purpose,
   budgets and retention remain explicit; withheld data cannot be recovered
   through a fallback. Already disclosed copies cannot be recalled.
7. No second hardware reader, RT-loop dependency, new safety authority or
   inferred actuation permission. Legacy camera, audio and IMU paths remain
   separate and require specific owner/host review.

## Camera example — proposed, not commissioned

One reviewed source owner may supply a stereo frame and its actual
representation (native bytes or explicitly decoded/re-encoded). A/B views
are derived records referencing the original, with precise crop metadata.
Do not assign physical left/right without evidence. Calibration owns
intrinsics/extrinsics/scale and uncertainty. Perception owns disparity or depth
inference; a candidate calibration or model output is not certified metric
depth. Console presents observations and derived results separately.
The original [camera pilot #5](https://github.com/OpenRGD/rgd-reality-ingress/issues/5)
remains a separate owner-approved gate. No capture is authorized by this page.

For humanoid proprioception, begin with a single admitted passive joint
observation, distinguish native encoder/motor-side quantities from joint
coordinates, preserve actual body/slot/frame/revision and calibration
context, and leave action/outcome and qualified time unresolved until owners
supply independent evidence. Do not treat CAD, simulation, diagnostic labels
or generic numeric JSON as native measurement. This is a staged design goal,
not an admission of a source or a physical trial.
