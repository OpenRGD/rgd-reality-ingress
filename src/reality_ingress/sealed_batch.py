"""RI-REMEDIATION-01D: externally retained expectation of one finite 01C batch.

Owner-local, private quiescent Linux. No ledger, signature, grant, retention
action, store scan, or assertion that a member ever existed. A seal is a digest
of a preview-derived membership expectation; its independent custody is the
caller's responsibility.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import fcntl
import os
import re

from . import boundary_artifact as ba
from . import bounded_intake as ri
from .generic import canonical_json
from .session_binding import _decode

PROFILE = "ri.imu-expected-batch.v0.1-candidate"
MAX_MEMBERS = 2 + 2 * ri.MAX_ROWS
MAX_RECEIPT_BYTES = 64 * 1024
_OBS = re.compile(r"obs_[0-9a-f]{32}")


@dataclass(frozen=True)
class ExpectedBatch:
    status: str
    reason: str
    receipt: bytes | None = field(default=None, repr=False)
    receipt_sha256: str | None = None
    spool_sha256: str | None = None
    association_sha256: str | None = None
    expected_members: int = 0


@dataclass(frozen=True)
class MemberCheck:
    kind: str
    key: str
    status: str


@dataclass(frozen=True)
class BatchVerification:
    status: str
    reason: str
    receipt_sha256: str | None = None
    expected_members: int = 0
    matched_members: int = 0
    not_found_members: int = 0
    mismatched_members: int = 0
    unavailable_members: int = 0
    withheld_claim_members: int = 0
    not_retained_claim_members: int = 0
    members: tuple[MemberCheck, ...] = ()
    association_reconstructed: bool = False
    membership_verified: bool = False
    # Membership of one selected batch never promotes these properties.
    archive_completeness_verified: bool = False
    acquisition_coverage: str = "UNKNOWN"
    historical_presence_verified: bool = False
    source_verified: bool = False
    time_qualified: bool = False
    retention_authority_verified: bool = False
    access_verified: bool = False
    history_committed: bool = False
    actuation_enabled: bool = False


def _member(kind, key, data):
    return {"kind": kind, "key": key, "sha256": ba._sha(data),
            "size_bytes": len(data)}


def _receipt(raw, records, encoded, result):
    members = [_member("original", result.spool_sha256, raw),
               _member("association", result.spool_sha256, encoded)]
    if result.context == "physical_claimed":
        for record in records:
            members.extend((_member("payload", record.digest, record.payload),
                            _member("envelope", record.observation_id, record.envelope)))
    data = canonical_json({"profile": PROFILE, "association_profile": ba.PROFILE,
        "spool_sha256": result.spool_sha256,
        "association_sha256": result.association_sha256,
        "context": result.context, "members": members})
    ri._require(len(data) <= MAX_RECEIPT_BYTES, "BATCH_RECEIPT_BYTE_LIMIT")
    return data


def prepare_expected_batch(directory, scope, completion_report, *, context,
                           limits=ri.IntakeLimits()):
    """Prepare a receipt from the original spool before committing to any store.

    Independently retain the exact receipt and its expected SHA-256 outside
    the inspected store. Use its two preview commitments for 01C apply. This
    prepares expected membership; it is NOT a successful-write receipt.
    """
    try:
        raw, records, encoded, result = ba._load(
            directory, scope, completion_report, context, limits, ba.PROFILE)
        receipt = _receipt(raw, records, encoded, result)
        return ExpectedBatch("EXPECTED_BATCH_PREPARED", "PREVIEW_NOT_COMMITTED",
            receipt, ba._sha(receipt), result.spool_sha256, result.association_sha256,
            2 + (2*len(records) if context == "physical_claimed" else 0))
    except ri.IntakeError as exc:
        return ExpectedBatch("REJECTED", str(exc))
    except (OSError, ValueError, TypeError, RuntimeError, KeyError, OverflowError):
        return ExpectedBatch("REJECTED", "SPOOL_UNAVAILABLE_OR_INVALID")


def _token(m):
    return m["kind"] + ":" + m["key"]


def _parse(receipt, expected_digest):
    ba._digest(expected_digest)
    ri._require(type(receipt) is bytes and 0 < len(receipt) <= MAX_RECEIPT_BYTES,
                "BATCH_RECEIPT_BYTE_LIMIT")
    ri._require(ba._sha(receipt) == expected_digest, "BATCH_RECEIPT_HASH_MISMATCH")
    doc = _decode(receipt, MAX_RECEIPT_BYTES)
    ri._require(set(doc) == {"profile","association_profile","spool_sha256",
                "association_sha256","context","members"}
                and doc["profile"] == PROFILE and doc["association_profile"] == ba.PROFILE,
                "UNSUPPORTED_BATCH_RECEIPT")
    ri._require(canonical_json(doc) == receipt, "NONCANONICAL_BATCH_RECEIPT")
    ba._digest(doc["spool_sha256"])
    ba._digest(doc["association_sha256"])
    context = doc["context"]
    ri._require(type(context) is str and context in ba.CONTEXT_CLAIMS,
                "INVALID_BATCH_CONTEXT")
    members = doc["members"]
    ri._require(type(members) is list and 2 <= len(members) <= MAX_MEMBERS,
                "BATCH_MEMBER_LIMIT")
    if context == "physical_claimed":
        ri._require(len(members) >= 4 and len(members) % 2 == 0,
                    "INVALID_BATCH_PROJECTION")
    else:
        ri._require(len(members) == 2, "INVALID_BATCH_PROJECTION")
    tokens = set()
    total = 0
    for i, member in enumerate(members):
        ri._require(type(member) is dict and set(member) ==
                    {"kind","key","sha256","size_bytes"}, "INVALID_BATCH_MEMBER")
        kind = ("original" if i == 0 else "association" if i == 1
                else "payload" if i % 2 == 0 else "envelope")
        ri._require(member["kind"] == kind, "INVALID_BATCH_MEMBER_ORDER")
        key = member["key"]
        ba._digest(member["sha256"])
        if kind == "envelope":
            ri._require(type(key) is str and _OBS.fullmatch(key) is not None,
                        "INVALID_BATCH_MEMBER_KEY")
        else:
            ba._digest(key)
        if kind in ("original","association"):
            ri._require(key == doc["spool_sha256"] and member["sha256"] ==
                        doc["spool_sha256" if kind == "original" else "association_sha256"],
                        "BOUNDARY_MEMBER_MISMATCH")
        if kind == "payload":
            ri._require(key == member["sha256"], "PAYLOAD_MEMBER_MISMATCH")
        ceiling = {"original":ri.MAX_SPOOL_BYTES, "association":ba.MAX_MANIFEST_BYTES,
                   "payload":ri.MAX_LINE_BYTES, "envelope":ri.MAX_PLANNED_WRITE_BYTES}[kind]
        size = member["size_bytes"]
        ri._require(type(size) is int and 0 < size <= ceiling, "BATCH_MEMBER_BYTE_LIMIT")
        total += size
        ri._require(total <= ri.MAX_PLANNED_WRITE_BYTES, "BATCH_BYTE_LIMIT")
        token = _token(member)
        ri._require(token not in tokens, "DUPLICATE_BATCH_MEMBER")
        tokens.add(token)
    return doc, tokens


def _exclusions(items, tokens):
    ri._require(type(items) is tuple and len(items) <= MAX_MEMBERS
                and all(type(x) is str and x in tokens for x in items),
                "INVALID_MEMBER_DISPOSITION")
    result = set(items)
    ri._require(len(result) == len(items), "DUPLICATE_MEMBER_DISPOSITION")
    return result


def _path(store, member):
    kind, key = member["kind"], member["key"]
    if kind == "original":
        return store.root / ba.DIRECTORY / (key+".jsonl")
    if kind == "association":
        return store.root / ba.DIRECTORY / (key+".json")
    if kind == "payload":
        return store.payloads / key[:2] / (key+".bin")
    return store.observations / (key+".json")


def _inspect(store, member):
    """No caller-provided paths; bounded no-follow read, never repair."""
    path = _path(store, member)
    try:
        fd = ri._owner_dir(path.parent)
        try:
            raw = ri._read_private_file(fd, path.name, member["size_bytes"])
        finally:
            os.close(fd)
    except FileNotFoundError:
        # A missing path is not a deletion event or its cause.
        return "NOT_FOUND_OR_UNRESOLVED", None
    except ri.IntakeError as exc:
        return ("MISMATCH" if str(exc) == "FILE_BYTE_LIMIT"
                else "UNAVAILABLE_OR_UNSAFE"), None
    except (OSError, ValueError, RuntimeError):
        return "UNAVAILABLE_OR_UNSAFE", None
    if len(raw) != member["size_bytes"] or ba._sha(raw) != member["sha256"]:
        return "MISMATCH", None
    return "MATCHED", raw


def _report(status, reason, seal, checks, reconstructed=False):
    counts = {name: sum(x.status == name for x in checks) for name in (
        "MATCHED","NOT_FOUND_OR_UNRESOLVED","MISMATCH","UNAVAILABLE_OR_UNSAFE",
        "WITHHELD_CLAIM_NOT_INSPECTED","NOT_RETAINED_CLAIM_NOT_INSPECTED")}
    return BatchVerification(status, reason, seal, len(checks), counts["MATCHED"],
        counts["NOT_FOUND_OR_UNRESOLVED"], counts["MISMATCH"],
        counts["UNAVAILABLE_OR_UNSAFE"], counts["WITHHELD_CLAIM_NOT_INSPECTED"],
        counts["NOT_RETAINED_CLAIM_NOT_INSPECTED"], tuple(checks), reconstructed,
        status == "MATCHED_EXPECTED_BATCH")


def verify_expected_batch(store, *, expected_receipt, expected_receipt_sha256,
                          withheld=(), not_retained=()):
    """Check selected expected members, even when the store's manifest is gone.

    Both receipt and expected digest must come from independent owner custody,
    not a fresh census of the inspected store. The caller must be separately
    authorized to inspect the selected artifacts. Optional dispositions are
    caller-supplied claims for member tokens 'kind:key', not access/erasure
    authority. Do not stat/open those members; no exclusion can yield PASS.
    Return diagnostics only, no evidence bytes. Quiescent owner namespace
    and shared A03 lock; no whole-archive or physical completeness claim.
    """
    try:
        doc, tokens = _parse(expected_receipt, expected_receipt_sha256)
        withheld = _exclusions(withheld, tokens)
        not_retained = _exclusions(not_retained, tokens)
        ri._require(not withheld & not_retained, "CONFLICTING_MEMBER_DISPOSITION")
        ba._check_store(store)
        root_fd = ri._owner_dir(store.root)
    except ri.IntakeError as exc:
        return BatchVerification("REJECTED", str(exc))
    except (OSError, ValueError, TypeError, RuntimeError, KeyError, OverflowError):
        return BatchVerification("REJECTED", "BATCH_RECEIPT_OR_STORE_INVALID")
    try:
        try:
            fcntl.flock(root_fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return BatchVerification("REJECTED", "INTAKE_BUSY")
        except OSError:
            return BatchVerification("REJECTED", "INTAKE_LOCK_UNAVAILABLE")
        checks, boundary = [], {}
        for member in doc["members"]:
            token = _token(member)
            if token in withheld:
                status, raw = "WITHHELD_CLAIM_NOT_INSPECTED", None
            elif token in not_retained:
                status, raw = "NOT_RETAINED_CLAIM_NOT_INSPECTED", None
            else:
                status, raw = _inspect(store, member)
            checks.append(MemberCheck(member["kind"], member["key"], status))
            if member["kind"] in ("original","association") and status == "MATCHED":
                boundary[member["kind"]] = raw
        reconstructed = False
        if set(boundary) == {"original","association"}:
            # Even a newly hashed truncated/forged member list cannot PASS
            # while the original and v0.2 association remain available.
            try:
                raw, encoded = boundary["original"], boundary["association"]
                manifest = _decode(encoded, ba.MAX_MANIFEST_BYTES)
                ri._require(manifest.get("profile") == ba.PROFILE,
                            "ADMISSION_COVERAGE_REQUIRED")
                scope = ri.SourceScope(**manifest["scope"])
                records, rebuilt, result = ba._plan(raw, scope, manifest["completion_claims"],
                    manifest["capture_context_claim"], ri.IntakeLimits(), ba.PROFILE)
                ri._require(rebuilt == encoded, "ASSOCIATION_RECONSTRUCTION_MISMATCH")
                ri._require(_receipt(raw, records, rebuilt, result) == expected_receipt,
                            "BATCH_MEMBERSHIP_RECONSTRUCTION_MISMATCH")
                reconstructed = True
            except ri.IntakeError as exc:
                return _report("REJECTED", str(exc), expected_receipt_sha256, checks)
            except (OSError, ValueError, TypeError, RuntimeError, KeyError, OverflowError):
                return _report("REJECTED", "BATCH_RECONSTRUCTION_INVALID",
                               expected_receipt_sha256, checks)
        if reconstructed and all(c.status == "MATCHED" for c in checks):
            return _report("MATCHED_EXPECTED_BATCH", "SELECTED_MEMBERSHIP_MATCH_ONLY",
                           expected_receipt_sha256, checks, True)
        return _report("INCOMPLETE_EXPECTED_BATCH", "SELECTED_MEMBERSHIP_NOT_CONFIRMED",
                       expected_receipt_sha256, checks, reconstructed)
    finally:
        os.close(root_fd)
