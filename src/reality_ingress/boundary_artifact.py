"""RI-REMEDIATION-01B: explicit finite boundary artifact custody.

Private quiescent Linux owner API only; no source acquisition, access grant,
attestation, automatic capture, new consumer reference, or global inventory.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
import fcntl
import hashlib
import json
import os
import re

from . import bounded_intake as ri
from .evidence import EvidenceStore, IntegrityError
from .generic import canonical_json
from .session_binding import _decode

LEGACY_PROFILE = "ri.imu-boundary-artifact.v0.1-candidate"
PROFILE = "ri.imu-boundary-artifact.v0.2-candidate"
COVERAGE_PROFILE = "ri.imu-admission-coverage.v0.1-candidate"
_EXPORT_COUNTERS = ("dropped", "skipped_rate", "skipped_limit")
DIRECTORY = "boundary-artifacts"
# Replay is a context, not a sensor origin. Preserve original source claims.
CONTEXT_CLAIMS = {
    "physical_claimed": ("physical",),
    "synthetic": ("synthetic",),
    "simulated": ("simulated",),
    "unknown": ("unknown",),
    "replay": ("physical", "synthetic", "simulated", "unknown"),
}
MAX_MANIFEST_BYTES = 64 * 1024
_SHA = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class SequenceGap:
    first_absent: int
    last_absent: int
    absent_labels: int
    classification: str = "ABSENT_FROM_SELECTED_SPOOL_CAUSE_UNKNOWN"


@dataclass(frozen=True)
class SelectedCoverage:
    """Counts of selected labels, NOT physical acquisition completeness."""
    profile: str
    input_rows: int
    unique_rows: int
    duplicate_rows: int
    first_sequence: int
    last_sequence: int
    internal_absent_labels: int
    gaps: tuple[SequenceGap, ...]
    exporter_dropped_claim: int | None
    exporter_skipped_rate_claim: int | None
    exporter_skipped_limit_claim: int | None
    exporter_counter_basis: str
    acquisition_coverage: str = "UNKNOWN"
    before_first: str = "UNKNOWN"
    after_last: str = "UNKNOWN"
    physically_not_observed_count: int | None = None
    physically_lost_count: int | None = None
    not_retained_count: int | None = None
    withheld_count: int | None = None
    archive_completeness_verified: bool = False


@dataclass(frozen=True)
class BoundaryResult:
    status: str
    reason: str
    spool_sha256: str | None = None
    association_sha256: str | None = None
    context: str | None = None
    input_rows: int = 0
    unique_rows: int = 0
    planned_write_bytes: int = 0
    created: int = 0
    already_present: int = 0
    projection_confirmed: int = 0
    boundary_confirmed: bool = False
    # Deliberately never promote content integrity to physical truth/authority.
    source_verified: bool = False
    robot_binding_verified: bool = False
    time_qualified: bool = False
    history_committed: bool = False
    actuation_enabled: bool = False
    association_profile: str | None = None
    coverage: SelectedCoverage | None = None
    admission_status: str = "NOT_ESTABLISHED"
    historical_admission_route: str = "UNKNOWN"


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _digest(value):
    ri._require(type(value) is str and _SHA.fullmatch(value) is not None,
                "EXPECTED_DIGEST_REQUIRED")


def _completion_projection(report, scope, profile):
    # Only the already validated producer-report fields used by A03.
    # This is NOT a byte-preserved original completion report or signature.
    keys = ("state", "filename", "written", "enqueued", "error_class",
            "error_code", "history_committed", "actuation_enabled")
    result = {k: report.get(k) for k in keys}
    if "written_bytes" in report:
        result["written_bytes"] = report["written_bytes"]
    if scope.producer == ri.GENERALIZED_A5:
        result["sha256"] = report["sha256"]
    if profile == PROFILE and scope.producer == ri.GENERALIZED_A5:
        for key in _EXPORT_COUNTERS:
            if key in report:
                # Missing is unknown; explicit null, bool, float, negative or
                # overflow is not a valid native counter.
                result[key] = ri._uint(report[key])
    return result


def _coverage(records, summary, claims, scope):
    # Records come from the strict, bounded plan and are unique by sequence.
    # Work scales with selected rows, never with the numeric span.
    sequences = [json.loads(r.payload)["source"]["sample_sequence_uint"]
                 for r in records]
    gaps = tuple(SequenceGap(a+1, b-1, b-a-1)
                 for a, b in zip(sequences, sequences[1:]) if b > a+1)
    return SelectedCoverage(COVERAGE_PROFILE, summary.input_rows,
        summary.unique_rows, summary.duplicate_rows, sequences[0], sequences[-1],
        sum(g.absent_labels for g in gaps), gaps,
        claims.get("dropped"), claims.get("skipped_rate"), claims.get("skipped_limit"),
        "SUPPLIED_A5_EXPORTER_COUNTERS_NOT_ATTESTED" if
            scope.producer == ri.GENERALIZED_A5 and any(k in claims for k in _EXPORT_COUNTERS)
            else "UNKNOWN")


def _plan(raw, scope, report, context, limits, profile=PROFILE):
    ri._require(type(profile) is str and profile in (PROFILE, LEGACY_PROFILE),
                "UNSUPPORTED_ASSOCIATION_PROFILE")
    ri._require(type(context) is str and context in CONTEXT_CLAIMS,
                "UNSUPPORTED_CAPTURE_CONTEXT")
    ri._require(type(scope) is ri.SourceScope and type(limits) is ri.IntakeLimits,
                "INVALID_CONFIGURATION")
    ri._completion(report, scope, limits)
    ri._require(type(raw) is bytes and 0 < len(raw) <= limits.max_spool_bytes
                and raw.endswith(b"\n"), "UNTERMINATED_OR_EMPTY_SPOOL")
    if "written_bytes" in report:
        ri._require(report["written_bytes"] == len(raw), "COMPLETION_BYTES_MISMATCH")
    if scope.producer == ri.GENERALIZED_A5:
        ri._require(report["sha256"] == _sha(raw), "COMPLETION_DIGEST_MISMATCH")
    associations = []
    records, summary = ri._prepare(raw, scope, report, limits,
        allowed_claims=CONTEXT_CLAIMS[context], associations=associations)
    project = context == "physical_claimed"
    claims = _completion_projection(report, scope, profile)
    manifest = {
        "profile": profile,
        "boundary": "source_owned_completed_imu_jsonl_including_lf",
        "raw_sha256": summary.spool_sha256,
        "raw_size_bytes": len(raw),
        "scope": asdict(scope),
        "completion_claims": claims,
        "capture_context_claim": context,
        "projection": "legacy_a03_planned" if project else "not_admitted",
        # All rows, including exact semantic duplicates, retain raw lineage.
        # A planned ID is not a consumer reference or proof of publication.
        "rows": associations,
        "source_verified": False, "robot_binding_verified": False,
        "time_qualified": False, "history_committed": False, "actuation_enabled": False,
    }
    coverage = None
    if profile == PROFILE:
        coverage = _coverage(records, summary, claims, scope)
        manifest["coverage"] = asdict(coverage)
        manifest["admission"] = {
            "profile": COVERAGE_PROFILE,
            "validation": "STRICT_BOUNDED_IMU_PLAN",
            "parser": "DUPLICATE_KEYS_NONFINITE_AND_INVALID_UTF8_REFUSED",
            "completion": "SUPPLIED_A5_DIGEST_MATCHED" if
                scope.producer == ri.GENERALIZED_A5 else "SUPPLIED_COUNT_MATCHED",
            "historical_admission_route": "UNKNOWN",
            "projection": "legacy_a03_planned" if project else "not_admitted",
        }
    encoded = canonical_json(manifest)
    ri._require(len(encoded) <= MAX_MANIFEST_BYTES, "ASSOCIATION_BYTE_LIMIT")
    planned = len(raw) + len(encoded) + (summary.planned_write_bytes if project else 0)
    ri._require(planned <= limits.max_planned_write_bytes, "PLANNED_WRITE_BYTE_LIMIT")
    result = BoundaryResult("PREVIEW", "VALIDATED_NOT_RETAINED",
        summary.spool_sha256, _sha(encoded), context,
        summary.input_rows, summary.unique_rows, planned,
        association_profile=profile, coverage=coverage,
        admission_status="PREVIEW_STRICT_VALIDATED" if coverage is not None
            else "LEGACY_ASSOCIATION_NO_01C_ASSESSMENT")
    return records, encoded, result


def _load(directory, scope, completion_report, context, limits, profile=PROFILE):
    ri._require(type(scope) is ri.SourceScope and type(limits) is ri.IntakeLimits,
                "INVALID_CONFIGURATION")
    ri._require(type(completion_report) is dict, "COMPLETION_REPORT_REQUIRED")
    report = dict(completion_report)
    raw = ri._read_spool(directory, scope, report, limits)
    return raw, *_plan(raw, scope, report, context, limits, profile)


def preview_boundary_spool(directory, scope, completion_report, *, context,
                           limits=ri.IntakeLimits(), profile=PROFILE):
    """No store access. Return both commitments for explicit owner approval."""
    try:
        return _load(directory, scope, completion_report, context, limits, profile)[3]
    except ri.IntakeError as exc:
        return BoundaryResult("REJECTED", str(exc))
    except (OSError, ValueError, TypeError, RuntimeError, KeyError, OverflowError):
        return BoundaryResult("REJECTED", "SPOOL_UNAVAILABLE_OR_INVALID")


def _paths(store, digest):
    _digest(digest)
    folder = store.root / DIRECTORY
    return folder, folder / (digest + ".jsonl"), folder / (digest + ".json")


def _check_store(store):
    ri._require(type(store) is EvidenceStore and
                store.payloads == store.root / "payloads" and
                store.observations == store.root / "observations",
                "EXPLICIT_LEGACY_STORE_REQUIRED")


def _preflight_boundary(root_fd, folder, artifact, raw, association, encoded):
    ri._check_creation_mask()
    ri._check_creation_parent(root_fd)
    try:
        fd = ri._owner_dir(folder)
    except FileNotFoundError:
        # A dangling symlink must not be interpreted as a missing directory.
        ri._require(ri._stat_optional(root_fd, DIRECTORY) is None,
                    "BOUNDARY_DIRECTORY_CONFLICT")
        return
    try:
        ri._check_creation_parent(fd)
        # One committed association per exact spool digest per store.
        # A different context/report for that digest cannot overwrite it.
        has_manifest = ri._publication_state(fd, association.name, encoded)[0] is not None
        has_raw = ri._publication_state(fd, artifact.name, raw)[0] is not None
        ri._require(not has_raw or has_manifest, "BOUNDARY_ASSOCIATION_MISSING")
    finally:
        os.close(fd)


def apply_boundary_spool(store, directory, scope, completion_report, *,
                         context, expected_spool_sha256, expected_association_sha256,
                         retain_original, limits=ri.IntakeLimits(), profile=PROFILE):
    """Explicit owner opt-in for finite selected original bytes.

    Original bytes and a *plan* association are retained before any physical-
    claim legacy projection. A receipt is not a completed projection or a
    signed source record. No writes on preview/preflight failure; interrupted
    commit may leave incomplete selected custody. Retry explicitly, never GC.
    """
    try:
        ri._require(retain_original is True, "EXPLICIT_ORIGINAL_RETENTION_REQUIRED")
        _digest(expected_spool_sha256)
        _digest(expected_association_sha256)
        raw, records, encoded, result = _load(directory, scope, completion_report, context, limits, profile)
        ri._require(result.spool_sha256 == expected_spool_sha256,
                    "PREVIEW_HASH_MISMATCH")
        ri._require(result.association_sha256 == expected_association_sha256,
                    "ASSOCIATION_HASH_MISMATCH")
        _check_store(store)
        root_fd = ri._owner_dir(store.root)
    except ri.IntakeError as exc:
        return BoundaryResult("REJECTED", str(exc))
    except (OSError, ValueError, TypeError, RuntimeError, KeyError, OverflowError):
        return BoundaryResult("REJECTED", "SPOOL_OR_STORE_UNAVAILABLE")
    try:
        try:
            fcntl.flock(root_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return replace(result, status="REJECTED", reason="INTAKE_BUSY")
        except OSError:
            return replace(result, status="REJECTED", reason="INTAKE_LOCK_UNAVAILABLE")
        folder, artifact, association = _paths(store, result.spool_sha256)
        project = context == "physical_claimed"
        try:
            _preflight_boundary(root_fd, folder, artifact, raw, association, encoded)
            if project:
                ri._preflight_store(store, records)
        except ri.IntakeError as exc:
            return replace(result, status="REJECTED", reason=str(exc))
        except (OSError, ValueError, TypeError, RuntimeError):
            return replace(result, status="REJECTED", reason="STORE_PREFLIGHT_FAILED")
        created = existing = 0
        confirmed = False
        try:
            try:
                os.mkdir(DIRECTORY, 0o700, dir_fd=root_fd)
            except FileExistsError:
                pass
            os.fsync(root_fd)
            # Publish the immutable association intent first. It does not
            # certify that raw or any projected record is already available.
            ri._publish_prepared(association, encoded)
            ri._publish_prepared(artifact, raw)
            confirmed = True
            if project:
                for record in records:
                    is_new = ri._commit_prepared(store, record)
                    created += int(is_new)
                    existing += int(not is_new)
        except (OSError, ValueError, IntegrityError, TypeError, KeyError, RuntimeError):
            return replace(result, status="PARTIAL_OR_UNCERTAIN",
                reason="BOUNDARY_OR_PROJECTION_NOT_CONFIRMED", boundary_confirmed=confirmed,
                created=created, already_present=existing, projection_confirmed=created+existing)
        return replace(result, status="IMPORTED" if project else "RETAINED_ONLY",
            reason="ORIGINAL_AND_PROJECTION_CONFIRMED_NOT_ATTESTED" if project
            else "ORIGINAL_RETAINED_NO_LEGACY_PROJECTION",
            boundary_confirmed=True, created=created, already_present=existing,
            projection_confirmed=created+existing,
            admission_status="SELECTED_CONTENT_COMMITTED" if result.coverage is not None
                else result.admission_status)
    finally:
        os.close(root_fd)


def _read_exact(path, expected):
    fd = ri._owner_dir(path.parent)
    try:
        ri._require(ri._read_private_file(fd, path.name, len(expected)) == expected,
                    "PROJECTION_CONTENT_MISMATCH")
    finally:
        os.close(fd)


def verify_boundary_artifact(store, *, expected_spool_sha256, expected_association_sha256,
                             require_coverage=False):
    """Owner-local read-only selected verification; no payload or access grant.

    Caller must supply the independently retained expected association digest.
    Rebuild the plan from retained raw bytes; if it plans a legacy projection,
    check every selected final payload and envelope. No global completeness,
    authenticated origin, current consent or retention assessment. Require
    coverage for RI-P01 acceptance; old v0.1 associations remain readable
    but cannot supply a v0.2 admission/coverage assessment.
    """
    try:
        ri._require(type(require_coverage) is bool, "INVALID_CONFIGURATION")
        _digest(expected_spool_sha256)
        _digest(expected_association_sha256)
        _check_store(store)
        root_fd = ri._owner_dir(store.root)
    except (OSError, ValueError, TypeError, RuntimeError) as exc:
        return BoundaryResult("REJECTED", str(exc) if isinstance(exc, ri.IntakeError)
                              else "STORE_UNAVAILABLE")
    try:
        try:
            fcntl.flock(root_fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return BoundaryResult("REJECTED", "INTAKE_BUSY")
        folder, artifact, association = _paths(store, expected_spool_sha256)
        fd = ri._owner_dir(folder)
        try:
            encoded = ri._read_private_file(fd, association.name, MAX_MANIFEST_BYTES)
            ri._require(_sha(encoded) == expected_association_sha256,
                        "ASSOCIATION_HASH_MISMATCH")
            manifest = _decode(encoded, MAX_MANIFEST_BYTES)
            profile = manifest.get("profile")
            ri._require(type(profile) is str and profile in (PROFILE, LEGACY_PROFILE),
                        "UNSUPPORTED_ASSOCIATION_PROFILE")
            ri._require(not require_coverage or profile == PROFILE,
                        "ADMISSION_COVERAGE_REQUIRED")
            raw = ri._read_private_file(fd, artifact.name, ri.MAX_SPOOL_BYTES)
            ri._require(_sha(raw) == expected_spool_sha256, "ORIGINAL_HASH_MISMATCH")
        finally:
            os.close(fd)
        scope = ri.SourceScope(**manifest["scope"])
        records, rebuilt, result = _plan(raw, scope, manifest["completion_claims"],
                                        manifest["capture_context_claim"], ri.IntakeLimits(), profile)
        ri._require(rebuilt == encoded, "ASSOCIATION_RECONSTRUCTION_MISMATCH")
        if result.context == "physical_claimed":
            for record in records:
                _read_exact(store.payloads / record.digest[:2] / (record.digest + ".bin"),
                            record.payload)
                _read_exact(store.observations / (record.observation_id + ".json"),
                            record.envelope)
        return replace(result, status="MATCHED_SELECTED_BOUNDARY",
            reason="SELECTED_ORIGINAL_AND_PLANNED_CONTENT_MATCH_NOT_ATTESTED",
            boundary_confirmed=True,
            projection_confirmed=len(records) if result.context == "physical_claimed" else 0,
            admission_status="SELECTED_CONTENT_REVALIDATED" if result.coverage is not None
                else result.admission_status)
    except ri.IntakeError as exc:
        return BoundaryResult("REJECTED", str(exc))
    except (OSError, ValueError, TypeError, RuntimeError, KeyError, OverflowError):
        return BoundaryResult("REJECTED", "BOUNDARY_OR_PROJECTION_UNAVAILABLE")
    finally:
        os.close(root_fd)
