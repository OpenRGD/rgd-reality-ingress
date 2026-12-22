"""RI-A04B.2.1: owner-composed, detached stored-evidence views.

Local trusted-host candidate only. No new reader, grant, source profile,
transport, persistent cache, time authority, or consumer admission.
The store must be quiescent and policy operations host-serialized across
the composition; these independent checks are not a shared transaction.
"""
from __future__ import annotations

from dataclasses import dataclass, field, fields
from hashlib import sha256
import re

from . import evidence_access as a04
from . import integrity_inspection as a05
from . import temporal_review as a06
from .generic import SCHEMA_REF, canonical_json
from .session_binding import MAX_REF_BYTES, _decode

PROFILE = "ri.supplied-evidence-view.local.v0.2-candidate"
COMMITMENT_PROFILE = "ri.supplied-evidence-view.commitment.v0.1-candidate"
_SHA = re.compile(r"[0-9a-f]{64}\Z")
_ID = re.compile(r"obs_[0-9a-f]{32}\Z")


@dataclass(frozen=True, slots=True)
class SuppliedEvidenceView:
    """Detached historical copy, NOT a capability, signed receipt or live view.

    Digests identify exact bytes in distinct domains. For metadata, payload
    digest/length are declarations from the reference, not verification.
    The checkpoint is the independently compared A05 inspection, not proof
    of original capture or a raw-envelope hash taken during A04's read.
    No reader, channel, filesystem path or deadline-renewal token is retained.
    """
    observation_id: str = field(repr=False)
    purpose: str = field(repr=False)
    access_status: str
    availability: str
    integrity_scope: str
    reference_json: bytes = field(repr=False)
    reference_sha256: str = field(repr=False)
    reference_content_sha256: str = field(repr=False)
    payload_bytes: bytes | None = field(repr=False)
    payload_sha256: str = field(repr=False)
    payload_size_bytes: int = field(repr=False)
    payload_commitment_status: str
    checkpoint_json: bytes | None = field(repr=False)
    checkpoint_sha256: str | None = field(repr=False)
    envelope_sha256: str | None = field(repr=False)
    envelope_size_bytes: int | None = field(repr=False)
    checkpoint_status: str
    assessment_json: bytes = field(repr=False)
    assessment_sha256: str = field(repr=False)
    profile: str = PROFILE
    receipt_age_state: str = "UNKNOWN"
    source_measurement_freshness: str = "UNKNOWN"
    live_delivery: bool = False
    source_verified: bool = False
    robot_binding_verified: bool = False
    history_committed: bool = False
    actuation_enabled: bool = False
    decision_eligible: bool = False
    current_authority_verified: bool = False
    erasure_verified: bool = False

    @property
    def historical_commitment_json(self) -> bytes:
        """Domain-separated exact-view manifest; not an authority receipt.

        All scalar fields are included. Each bytes field is represented by
        its own exact byte SHA-256/length, or null when absent. No raw bytes,
        channel, credential or asserted delivery generation is serialized.
        The owner must retain the expected digest independently at supply;
        recomputing it from a later presented view is not verification.
        """
        raw_fields = {"reference_json", "payload_bytes", "checkpoint_json", "assessment_json"}
        manifest = {}
        for item in fields(self):
            value = getattr(self, item.name)
            if item.name in raw_fields:
                manifest[item.name] = (None if value is None else
                    {"sha256": _sha(value), "size_bytes": len(value)})
            else:
                manifest[item.name] = value
        return canonical_json({"commitment_profile": COMMITMENT_PROFILE, "view": manifest})

    @property
    def historical_commitment_sha256(self) -> str:
        return _sha(self.historical_commitment_json)


@dataclass(frozen=True, slots=True)
class SuppliedViewResult:
    status: str
    stage: str
    reason: str
    view: SuppliedEvidenceView | None = field(default=None, repr=False)
    current_authority_verified: bool = False


def _sha(raw):
    return sha256(raw).hexdigest()


def _blocked(stage, reason):
    return SuppliedViewResult("BLOCKED", stage, reason)


def _valid_request(observation_id, purpose, include_payload, expected):
    return (type(observation_id) is str and _ID.fullmatch(observation_id) is not None
            and type(purpose) is str and purpose in a04.PURPOSES
            and type(include_payload) is bool
            and ((include_payload and type(expected) is str and _SHA.fullmatch(expected) is not None)
                 or (not include_payload and expected is None)))


def _owner_reader(reader, owner):
    return type(reader) is a04.LocalEvidenceReader and not reader.stats(owner)["closed"]


def _read(reader, channel, observation_id, purpose, payload):
    """Existing A04 is the only access decision and release path."""
    access = reader.read(channel, observation_id, purpose=purpose, include_payload=payload)
    expected = ("PAYLOAD_RESOLVED", "AVAILABLE") if payload else ("REFERENCE_ONLY", "UNKNOWN")
    if (access.status, access.availability) != expected:
        # Keep denial uniform; do not emit record identities, hashes or data.
        # Authorized unavailable/withheld states remain distinguishable.
        return None, _blocked("A04", access.availability)
    return access, None


def _checkpoint(reader, observation_id, access, expected):
    """Existing A05 selected inspection after A04 admitted the payload.

    Only the same reader root, no alternate path, inventory scan or media
    probe. This is the existing trusted-owner composition pattern from
    scripts/pilot_review.py, with its quiescence assumption.
    """
    if expected is None:
        return None
    reader._root_check()
    proof = a05.verify_selected(reader._root, observation_id,
        expected_checkpoint_sha256=expected, max_payload_bytes=a04.MAX_PAYLOAD_BYTES)
    reader._root_check()
    if (proof.status != "CHECKED" or proof.checkpoint_status != "MATCHED_SUPPLIED_CHECKPOINT"
            or proof.envelope_integrity != "GENERIC_CONTENT_MATCHED"
            or proof.payload_integrity != "HASH_AND_SIZE_MATCHED"
            or type(proof.checkpoint) is not a05.IntegrityCheckpoint):
        return None
    cp = proof.checkpoint
    ref = _decode(access.reference_json, MAX_REF_BYTES)
    if (cp.sha256 != expected or cp.envelope_schema != SCHEMA_REF
            or cp.observation_id != observation_id or ref["observation_id"] != observation_id
            or cp.payload_sha256 != ref["payload_sha256_hex"]
            or cp.payload_size_bytes != ref["payload_size_bytes"]
            or cp.payload_size_bytes != len(access.payload_bytes)
            or cp.payload_sha256 != _sha(access.payload_bytes)):
        return None
    return cp


def _same_access(first, last):
    return (first.status, first.availability, first.integrity_scope,
            first.reference_json, first.payload_bytes) == (
            last.status, last.availability, last.integrity_scope,
            last.reference_json, last.payload_bytes)


class AssessmentCoherenceError(ValueError):
    """Fixed diagnostic for an inconsistent supplied historical report."""


def _historical_report(access, raw):
    """Check the exact no-clock-claim A06 output against its actual input.

    Reuse A06's input validator, clock declaration and integer domain.
    The existing historical sequence relation is not recomputed: its
    ledger-dependent value is retained in the independently committed
    report. This is a coherence check, not a second assessment or a time
    qualification engine. Canonical byte equality also rejects bool/int,
    missing/extra fields and alternative encodings.
    """
    try:
        ref, fingerprint, key, stamp = a06._input(access)
        report = _decode(raw, MAX_REF_BYTES)
        presentation = report["presentation"]
        relation = report["sequence_relation"]
        if (type(presentation) is not str or presentation not in a06.PRESENTATIONS
                or type(relation) is not str
                or relation not in (("NOT_RESOLVED",) if key is None else
                                    ("FIRST_IN_SCOPE", "IN_ORDER", "OUT_OF_ORDER"))):
            raise ValueError("ASSESSMENT_SCOPE")
        clock = a06.HostClock(**report["assessment_clock"]).record()
        assessed = a06._counter(report["assessment_monotonic_ns"])
        limit = a06._counter(report["receipt_age_limit_ns"])
        if not 0 < limit <= a06.MAX_RECEIPT_AGE_NS:
            raise ValueError("ASSESSMENT_LIMIT")
        original = ref["time"]
        expected = {
            "schema_version": a06.PROFILE,
            "observation_id": ref["observation_id"],
            "reference_content_sha256": fingerprint,
            "payload_sha256_hex": ref["payload_sha256_hex"],
            "presentation": presentation,
            "sequence_relation": relation,
            "source_session_id": key.session_id if key is not None else None,
            "original_receipt": {
                "clock_domain_id": original["clock_domain_id"],
                "boot_id": original["boot_id"],
                "received_monotonic_ns": original["received_monotonic_ns"],
                "received_unix_estimate_ns": stamp["received_unix_estimate_ns"] if stamp else None,
                "host_wall_pair_span_ns": stamp["host_wall_pair_span_ns"] if stamp else None,
                "receive_timestamp_method": stamp["receive_timestamp_method"] if stamp else None,
            },
            "publisher_host_label": None,
            "receipt_clock_relation": "NOT_ESTABLISHED",
            "receipt_age_ns": None,
            "receipt_age_state": "UNKNOWN",
            "receipt_age_limit_ns": limit,
            "assessment_clock": clock,
            "assessment_monotonic_ns": assessed,
            "import_mark": None,
            "verification_mark": None,
            "source_measurement_time": None,
            "source_time_status": "UNKNOWN",
            "source_measurement_freshness": "UNKNOWN",
            "source_time_uncertainty_ns": None,
            "chronograf_anchor_ref": None,
            "chronograf_status": "UNRESOLVED",
            "live_delivery": False,
            "source_verified": False,
            "robot_binding_verified": False,
            "history_committed": False,
            "actuation_enabled": False,
            "decision_eligible": False,
        }
        if canonical_json(expected) != raw:
            raise ValueError("ASSESSMENT_SCOPE")
        return ref, fingerprint
    except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
        raise AssessmentCoherenceError("ASSESSMENT_VIEW_INCOHERENT") from None


def _build(access, cp, report, purpose):
    ref, fingerprint = _historical_report(access, report)
    return SuppliedEvidenceView(
        observation_id=ref["observation_id"], purpose=purpose,
        access_status=access.status, availability=access.availability,
        integrity_scope=access.integrity_scope,
        reference_json=access.reference_json, reference_sha256=_sha(access.reference_json),
        reference_content_sha256=fingerprint,
        payload_bytes=access.payload_bytes, payload_sha256=ref["payload_sha256_hex"],
        payload_size_bytes=ref["payload_size_bytes"],
        payload_commitment_status="MATCHED_LOCAL_BYTES" if cp is not None else "DECLARED_ONLY",
        checkpoint_json=cp.canonical_bytes() if cp is not None else None,
        checkpoint_sha256=cp.sha256 if cp is not None else None,
        envelope_sha256=cp.envelope_sha256 if cp is not None else None,
        envelope_size_bytes=cp.envelope_size_bytes if cp is not None else None,
        checkpoint_status="MATCHED_SUPPLIED_CHECKPOINT" if cp is not None else "NOT_CHECKED",
        assessment_json=report, assessment_sha256=_sha(report))


def supply_view(reader, temporal, owner, channel, observation_id, *, purpose,
                include_payload=False, expected_checkpoint_sha256=None,
                presentation="ARCHIVE_READ"):
    """Compose the existing A04, A05 and A06; return a detached snapshot.

    Payload: independent trusted expected checkpoint required; two ordinary
    A04 reads charged, A05 in between. Metadata: no A05 or payload probe,
    still two ordinary A04 metadata reads. A06 report is historical only.
    A06 duplicate remains inert; a failed last read may consume A06's
    bounded replay entry and prior authorized read budgets, never roll them
    back or retry automatically. Recheck access after assessment and assembly.
    """
    try:
        if (not _owner_reader(reader, owner) or type(temporal) is not a06.TemporalReview
                or temporal.stats(owner)["closed"]
                or not _valid_request(observation_id, purpose, include_payload,
                                      expected_checkpoint_sha256)
                or type(presentation) is not str or presentation not in a06.PRESENTATIONS):
            return _blocked("CONFIGURATION", "EXPLICIT_OWNER_SCOPE_REQUIRED")
        first, failure = _read(reader, channel, observation_id, purpose, include_payload)
        if failure is not None:
            return failure
        cp = _checkpoint(reader, observation_id, first, expected_checkpoint_sha256)
        if include_payload and cp is None:
            return _blocked("A05", "SELECTED_CHECKPOINT_NOT_MATCHED")
        assessment = temporal.assess(owner, first, presentation=presentation)
        if assessment.status == "DUPLICATE":
            return SuppliedViewResult("DUPLICATE", "A06", "INERT_REPRESENTATION")
        if assessment.status != "ASSESSED":
            return _blocked("A06", "HISTORICAL_ASSESSMENT_REJECTED")
        candidate = _build(first, cp, assessment.assessment_json, purpose)
        # Last ordinary A04 read after all expensive review work. No cached
        # bytes on a denial, budget exhaustion or changed projection.
        last, failure = _read(reader, channel, observation_id, purpose, include_payload)
        if failure is not None:
            return _blocked("A04_RECHECK", failure.reason)
        if not _same_access(first, last):
            return _blocked("A04_RECHECK", "VIEW_CHANGED")
        return SuppliedViewResult("SUPPLIED", "A04B", "HISTORICAL_VIEW_ONLY", candidate)
    except AssessmentCoherenceError:
        return _blocked("A06", "ASSESSMENT_VIEW_INCOHERENT")
    except (ValueError, TypeError, KeyError, OSError, RuntimeError, OverflowError, RecursionError):
        return _blocked("COMPOSITION", "LOCAL_REVIEW_REJECTED")


def recheck_view(reader, owner, channel, observation_id, *, purpose, view,
                 expected_assessment_sha256, expected_view_sha256=None,
                 include_payload=False, expected_checkpoint_sha256=None):
    """Fresh local A04 read and exact-content comparison, no renewed report.

    Supply the intended observation, purpose, payload scope and independent
    expected checkpoint, assessment and whole-view commitment explicitly.
    The whole-view digest must be independently retained at original supply;
    it is not an issuer signature or proof of historical delivery generation.
    The detached view is untrusted input, not a grant. A different valid
    channel is a separate access decision,
    not proof that the original channel/generation survived. Success returns
    no data and cannot establish continuing authority or authenticate the
    historical temporal assessment. No A06 mutation or restamping.
    """
    try:
        if (not _owner_reader(reader, owner)
                or not _valid_request(observation_id, purpose, include_payload,
                                      expected_checkpoint_sha256)
                or type(view) is not SuppliedEvidenceView
                or type(expected_assessment_sha256) is not str
                or _SHA.fullmatch(expected_assessment_sha256) is None
                or type(expected_view_sha256) is not str
                or _SHA.fullmatch(expected_view_sha256) is None
                or type(view.profile) is not str or view.profile != PROFILE):
            return _blocked("CONFIGURATION", "EXPLICIT_OWNER_SCOPE_REQUIRED")
        first, failure = _read(reader, channel, observation_id, purpose, include_payload)
        if failure is not None:
            return failure
        # Compare scope after A04's access decision, and before any A05 IO.
        if (type(view.observation_id) is not str or view.observation_id != observation_id
                or type(view.purpose) is not str or view.purpose != purpose
                or (view.payload_bytes is not None) != include_payload
                or type(view.reference_json) is not bytes
                or view.reference_json != first.reference_json
                or (view.payload_bytes is not None and type(view.payload_bytes) is not bytes)
                or view.payload_bytes != first.payload_bytes):
            return _blocked("COMPARISON", "VIEW_SCOPE_OR_CONTENT_CHANGED")
        cp = _checkpoint(reader, observation_id, first, expected_checkpoint_sha256)
        if include_payload and cp is None:
            return _blocked("A05", "SELECTED_CHECKPOINT_NOT_MATCHED")
        # No new sidecar or time claim. Rebuild only the local value for exact
        # comparison; this does not authenticate caller-supplied historical data.
        if (type(view.assessment_json) is not bytes
                or not 0 < len(view.assessment_json) <= MAX_REF_BYTES
                or _sha(view.assessment_json) != expected_assessment_sha256):
            return _blocked("COMPARISON", "ASSESSMENT_COMMITMENT_MISMATCH")
        expected = _build(first, cp, view.assessment_json, purpose)
        if (any(type(getattr(view, item.name)) is not type(getattr(expected, item.name))
                for item in fields(expected)) or expected != view):
            return _blocked("COMPARISON", "VIEW_COMMITMENT_MISMATCH")
        if expected.historical_commitment_sha256 != expected_view_sha256:
            return _blocked("COMPARISON", "HISTORICAL_VIEW_COMMITMENT_MISMATCH")
        last, failure = _read(reader, channel, observation_id, purpose, include_payload)
        if failure is not None:
            return _blocked("A04_RECHECK", failure.reason)
        if not _same_access(first, last):
            return _blocked("A04_RECHECK", "VIEW_CHANGED")
        return SuppliedViewResult("MATCHED_LOCAL_CONTENT", "A04B", "FRESH_READ_NOT_CONTINUING_AUTHORITY")
    except AssessmentCoherenceError:
        return _blocked("A06", "ASSESSMENT_VIEW_INCOHERENT")
    except (ValueError, TypeError, KeyError, OSError, RuntimeError, OverflowError, RecursionError):
        return _blocked("COMPOSITION", "LOCAL_REVIEW_REJECTED")
