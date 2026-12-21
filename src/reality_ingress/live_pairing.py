"""M2.1B.2A: offline synthetic pair review, not a port or authority.
Both halves and independent scope are supplied by a trusted lab owner.
No I/O, source hook, store, clock reads, normalization or payload release.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from hashlib import sha256
import json
import math
import re
import struct

MAX_RECORD_BYTES = 4096
MAX_COUNTER = (1 << 64) - 1
IMU_PIN = "50f2337c6514c3dff925bf67c3c51f4ebc7addfc"
CONSOLE_PIN = "b331dd32415eeda0d107676920a6dea91170cc4f"
SOURCE_SCHEMA = "openrgd.imu-sample.v0.1-candidate"
VIEW_SCHEMA = "console.imu.v0.1-candidate"
IDENTITIES = ("robot_id", "sensor_id", "source_id", "sensor_frame_id", "session_id")
COUNTERS = ("sequence", "host_monotonic_ns")
VECTORS = ("acceleration_m_s2", "angular_velocity_rad_s", "orientation_euler_deg")
SOURCE_FIELDS = frozenset(("schema_version", *IDENTITIES, *COUNTERS, "host_receive_utc",
                           *VECTORS, "temperature_c", "calibration_revision"))
VIEW_FIELDS = SOURCE_FIELDS | frozenset((
    "console_received_at", "source_kind", "reference_frame", "time_quality",
    "heading_calibrated", "decision_eligible", "observation_only", "motion_hint",
))
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/@+\-]{0,127}\Z")
HEX = re.compile(r"[0-9a-f]{64}\Z")


@dataclass(frozen=True)
class PairScope:
    generation: str
    host_id: str
    boot_id: str
    clock_domain_id: str
    robot_id: str
    sensor_id: str
    source_id: str
    sensor_frame_id: str
    session_id: str
    imu_revision: str = IMU_PIN
    console_revision: str = CONSOLE_PIN


@dataclass(frozen=True)
class SourceOffer:
    scope: PairScope
    original_receipt_ns: int
    ack_status: int
    body: bytes = field(repr=False)


@dataclass(frozen=True)
class ReceiverAcceptance:
    # Scope is supplied independently, not inferred from Console upload/WS.
    scope: PairScope
    status: int
    ordinal: int
    body_size: int
    body_sha256: str = field(repr=False)
    normalized_sha256: str = field(repr=False)
    normalized: bytes = field(repr=False)


@dataclass(frozen=True)
class PairReview:
    status: str
    reason: str
    ordinal: int | None = None
    sequence: int | None = None
    receipt_ns: int | None = None
    skipped_ordinals: int = 0
    skipped_sequences: int = 0
    identity_verified: bool = False
    clock_qualified: bool = False
    decision_eligible: bool = False
    grants_authority: bool = False
    actuation_enabled: bool = False


class _Refuse(ValueError):
    pass


def _require(ok, reason):
    if not ok:
        raise _Refuse(reason)


def _token(value):
    return type(value) is str and TOKEN.fullmatch(value) is not None


def _uint(value):
    return type(value) is int and 1 <= value <= MAX_COUNTER


def _scope(value):
    _require(type(value) is PairScope, "INVALID_SCOPE")
    _require(all(_token(getattr(value, key)) for key in
                 ("generation", "host_id", "boot_id", "clock_domain_id", *IDENTITIES)),
             "INVALID_SCOPE")
    _require(re.fullmatch(r"[a-fA-F0-9]{32}", value.session_id) is not None,
             "INVALID_SCOPE")
    _require(type(value.imu_revision) is str and value.imu_revision == IMU_PIN
             and type(value.console_revision) is str and value.console_revision == CONSOLE_PIN,
             "UNREVIEWED_PROFILE")


def _bytes(value):
    _require(type(value) is bytes and 0 < len(value) <= MAX_RECORD_BYTES, "RECORD_BUDGET")


def _digest(value):
    _require(type(value) is str and HEX.fullmatch(value) is not None, "INVALID_COMMITMENT")


def _unique(items):
    result = {}
    for key, value in items:
        _require(key not in result, "DUPLICATE_JSON_FIELD")
        result[key] = value
    return result


def _constant(_):
    raise _Refuse("NONFINITE_JSON")


def _object(raw, fields):
    _bytes(raw)
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique,
                           parse_constant=_constant)
    except _Refuse:
        raise
    except (ValueError, UnicodeError, RecursionError, OverflowError):
        raise _Refuse("INVALID_JSON") from None
    _require(type(value) is dict and value.keys() == fields, "UNEXPECTED_FIELDS")
    return value


def _utc(value):
    # Validate labels only, not time relations. Preserve every original byte;
    # Python 3.10's parser supports only limited fractional precision.
    _require(type(value) is str and len(value) <= 64, "INVALID_RECEIPT_LABEL")
    match = re.fullmatch(r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.\d{1,9})?(?:Z|\+00:00)",
                         value, re.ASCII)
    _require(match is not None, "INVALID_RECEIPT_LABEL")
    try:
        datetime.fromisoformat(match.group(1) + "+00:00")
    except ValueError:
        raise _Refuse("INVALID_RECEIPT_LABEL") from None


def _f64(value):
    _require(type(value) in (int, float), "NUMERIC_MISMATCH")
    try:
        v = float(value)
        _require(math.isfinite(v) and (type(value) is float or int(v) == value),
                 "NUMERIC_MISMATCH")
        return struct.pack(">d", v)
    except (ValueError, OverflowError):
        raise _Refuse("NUMERIC_MISMATCH") from None


def _compare_vector(a, b):
    _require(type(a) is list and type(b) is list and len(a) == len(b) == 3,
             "NUMERIC_MISMATCH")
    _require(all(_f64(x) == _f64(y) for x, y in zip(a, b)), "NUMERIC_MISMATCH")


def review_pair(expected, source, receiver):
    """Review supplied fixture halves. Never authenticate or normalize.

    A digest binds application body bytes, not HTTP framing/TLS or provenance.
    Match does not prove a real owner hook, freshness, permission or delivery.
    """
    try:
        _scope(expected)
        _require(type(source) is SourceOffer and type(receiver) is ReceiverAcceptance,
                 "MISSING_HALF")
        _scope(source.scope)
        _scope(receiver.scope)
        _require(source.scope == expected and receiver.scope == expected, "SCOPE_MISMATCH")
        _require(type(source.ack_status) is int and source.ack_status == 202, "SOURCE_ACK_MISSING")
        _require(type(receiver.status) is int and receiver.status == 202, "RECEIVER_REJECTED")
        _require(_uint(receiver.ordinal) and _uint(source.original_receipt_ns), "INVALID_COUNTER")
        _bytes(source.body)
        _bytes(receiver.normalized)
        _digest(receiver.body_sha256)
        _digest(receiver.normalized_sha256)
        _require(type(receiver.body_size) is int and receiver.body_size == len(source.body)
                 and sha256(source.body).hexdigest() == receiver.body_sha256, "BODY_MISMATCH")
        _require(sha256(receiver.normalized).hexdigest() == receiver.normalized_sha256,
                 "VIEW_COMMITMENT_MISMATCH")
        a = _object(source.body, SOURCE_FIELDS)
        b = _object(receiver.normalized, VIEW_FIELDS)
        _require(a["schema_version"] == SOURCE_SCHEMA and b["schema_version"] == VIEW_SCHEMA,
                 "SCHEMA_MISMATCH")
        for key in IDENTITIES:
            _require(type(a[key]) is str and a[key] == b[key] == getattr(expected, key),
                     "IDENTITY_LABEL_MISMATCH")
        for key in COUNTERS:
            _require(_uint(a[key]) and _uint(b[key]) and a[key] == b[key], "COUNTER_MISMATCH")
        _require(a["host_monotonic_ns"] == source.original_receipt_ns, "ORIGINAL_RECEIPT_MISMATCH")
        _utc(a["host_receive_utc"])
        _utc(b["host_receive_utc"])
        _utc(b["console_received_at"])
        _require(a["host_receive_utc"] == b["host_receive_utc"], "SOURCE_RECEIPT_LABEL_MISMATCH")
        for key in VECTORS:
            _compare_vector(a[key], b[key])
        x, y = a["temperature_c"], b["temperature_c"]
        _require((x is None and y is None) or
                 (x is not None and y is not None and _f64(x) == _f64(y)), "NUMERIC_MISMATCH")
        _require(a["calibration_revision"] is None and b["calibration_revision"] is None,
                 "UNSUPPORTED_CALIBRATION")
        _require(b["source_kind"] == "physical" and
                 b["reference_frame"] == "imu_sensor_axes_unverified" and
                 b["time_quality"] == "host_receive_only_not_chronograph" and
                 b["heading_calibrated"] is False and b["decision_eligible"] is False and
                 b["observation_only"] is True and
                 b["motion_hint"] in ("rotation_observed", "low_angular_rate"), "UNSAFE_VIEW")
        return PairReview("PAIR_MATCH_ONLY", "EXACT_SUPPLIED_PAIR",
                          receiver.ordinal, a["sequence"], source.original_receipt_ns)
    except _Refuse as error:
        return PairReview("REFUSED", str(error))


class OrderedPairReview:
    """Caller-serialized synthetic characterization; no queue, clock or durable
    ordering/replay authority. Ordinal supplied by fixture, not WS/GET.
    """
    def __init__(self, scope):
        _scope(scope)
        self._scope = scope
        self._ordinal = self._sequence = self._receipt = 0

    def review(self, source, receiver):
        result = review_pair(self._scope, source, receiver)
        if result.status != "PAIR_MATCH_ONLY":
            return result
        if (result.ordinal <= self._ordinal or result.sequence <= self._sequence
                or result.receipt_ns < self._receipt):
            return PairReview("REFUSED", "REPLAY_OR_REGRESSION")
        skipped_ordinals = result.ordinal - self._ordinal - 1
        skipped_sequences = result.sequence - self._sequence - 1 if self._sequence else 0
        self._ordinal, self._sequence, self._receipt = (
            result.ordinal, result.sequence, result.receipt_ns)
        return PairReview(result.status, result.reason, result.ordinal, result.sequence,
                          result.receipt_ns, skipped_ordinals, skipped_sequences)
