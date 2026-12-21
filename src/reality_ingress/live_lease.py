"""Independent, synthetic-only lease inputs and current-state comparison.

The RI release owner consumes an independently configured fixture binding and
a cooperating local owner's current projection. No issuer, credentials,
signature verifier, network lookup, qualified clock or actual authority.
"""
from __future__ import annotations

from dataclasses import dataclass, fields
import re
from threading import current_thread

from .live_pairing import MAX_COUNTER, PairScope

FIXTURE_AUDIENCE = "ri-cognition-fixture"
MAX_PROJECTION_NS = 2_000_000_000  # fixture observation bound, not an SLA
_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/@+\-]{0,127}\Z")


def _uint(value, minimum=0):
    return type(value) is int and minimum <= value <= MAX_COUNTER


def _label(value):
    return type(value) is str and _TOKEN.fullmatch(value) is not None


@dataclass(frozen=True)
class FixtureLeaseBinding:
    """Independent expected resource, recipient, policy and consent lane.

    All identifiers are synthetic labels. A match never authenticates the
    principal, source, holder or audience outside this fixture.
    """
    scope: PairScope
    runtime_id: str
    recipient_session_id: str
    audience: str
    purpose: str
    authority_id: str
    principal_issuer: str
    principal_subject: str
    policy_revision: str
    lease_id: str
    fence_id: str
    consent_id: str
    not_before_ns: int
    expires_ns: int
    consent_from_ns: int
    consent_until_ns: int


@dataclass(frozen=True)
class FixtureCurrentProjection:
    binding: FixtureLeaseBinding
    sequence: int
    observed_ns: int
    valid_until_ns: int
    state: str
    metadata_allowed: bool
    payload_allowed: bool


def _binding_valid(value):
    if type(value) is not FixtureLeaseBinding or type(value.scope) is not PairScope:
        return False
    if not all(_label(getattr(value.scope, f.name)) for f in fields(PairScope)):
        return False
    labels = ("runtime_id", "recipient_session_id", "audience", "purpose",
              "authority_id", "principal_issuer", "principal_subject",
              "policy_revision", "lease_id", "fence_id", "consent_id")
    if not all(_label(getattr(value, name)) for name in labels):
        return False
    if value.audience != FIXTURE_AUDIENCE or value.purpose != "cognition":
        return False
    return (all(_uint(t, 1) for t in (value.not_before_ns, value.expires_ns,
                                    value.consent_from_ns, value.consent_until_ns))
            and value.not_before_ns < value.expires_ns
            and value.consent_from_ns < value.consent_until_ns)


class FixtureLeaseGate:
    """Single-use comparison gate; its reader is an independently owned fixture.

    A bounded number of synchronous reads per RI operation, no query arguments,
    caching as permission, issue/renew operation or autonomous timer. A callback
    may block; this is not a real-time or hostile-process security boundary.
    """
    def __init__(self, expected, read_current):
        if not _binding_valid(expected) or not callable(read_current):
            raise ValueError("invalid independent fixture lease inputs")
        self._expected = expected
        self._reader = read_current
        self._thread = current_thread()
        self._attached = False
        self._start = None
        self._last = None

    def __copy__(self):
        raise TypeError("fixture lease gate cannot be copied")

    def __deepcopy__(self, memo):
        raise TypeError("fixture lease gate cannot be copied")

    def __reduce_ex__(self, protocol):
        raise TypeError("fixture lease gate cannot be serialized")

    def _attach(self, scope, runtime_id, session_id, purpose, start_ns, end_ns):
        if self._attached or current_thread() is not self._thread:
            raise ValueError("fixture lease gate already bound or foreign thread")
        b = self._expected
        if (b.scope != scope or b.runtime_id != runtime_id
                or b.recipient_session_id != session_id or b.purpose != purpose
                or not b.not_before_ns <= start_ns < b.expires_ns <= end_ns
                or not b.consent_from_ns <= start_ns < b.consent_until_ns <= end_ns):
            raise ValueError("fixture lease does not cover exact port scope")
        self._start = start_ns
        self._attached = True

    def _covers_window(self, receipt_ns, age_ns):
        b = self._expected
        return (self._attached and _uint(receipt_ns, 1) and _uint(age_ns, 1)
                and receipt_ns >= max(self._start, b.not_before_ns, b.consent_from_ns)
                and receipt_ns <= MAX_COUNTER - age_ns
                and receipt_ns + age_ns <= min(b.expires_ns, b.consent_until_ns))

    def _covers_interval(self, lower_ns, upper_ns, age_ns):
        """R06 full possible original window, synthetic port domain only."""
        b = self._expected
        return (self._attached and _uint(lower_ns, 1) and _uint(upper_ns, 1)
                and _uint(age_ns, 1) and lower_ns <= upper_ns
                and lower_ns >= max(self._start, b.not_before_ns, b.consent_from_ns)
                and upper_ns <= MAX_COUNTER - age_ns
                and upper_ns + age_ns <= min(b.expires_ns, b.consent_until_ns))

    def _check(self, now_ns):
        """Return None only for a valid synthetic projection; otherwise fixed reason."""
        if (not self._attached or current_thread() is not self._thread
                or not _uint(now_ns, 1) or now_ns < self._start):
            return "AUTHORITY_FIXTURE_CONTEXT"
        b = self._expected
        if now_ns >= b.expires_ns:
            return "LEASE_EXPIRED"
        if now_ns >= b.consent_until_ns:
            return "CONSENT_EXPIRED"
        try:
            p = self._reader()
        except TimeoutError:
            return "AUTHORITY_TIMEOUT"
        except Exception:
            return "AUTHORITY_UNAVAILABLE"
        if p is None:
            return "AUTHORITY_UNKNOWN"
        if (type(p) is not FixtureCurrentProjection or not _binding_valid(p.binding)
                or not _uint(p.sequence, 1) or not _uint(p.observed_ns, 1)
                or not _uint(p.valid_until_ns, 1)
                or type(p.state) is not str
                or p.state not in ("ALLOW_FIXTURE", "DENIED", "REVOKED", "UNKNOWN")
                or type(p.metadata_allowed) is not bool
                or type(p.payload_allowed) is not bool):
            return "AUTHORITY_INVALID_PROJECTION"
        if p.binding != b:
            return "AUTHORITY_SCOPE_CHANGED"
        if (p.observed_ns < self._start or p.observed_ns > now_ns
                or p.valid_until_ns <= p.observed_ns
                or p.valid_until_ns - p.observed_ns > MAX_PROJECTION_NS):
            return "AUTHORITY_INVALID_TIME"
        if now_ns >= p.valid_until_ns:
            return "AUTHORITY_STALE"
        last = self._last
        if last is not None:
            if p.sequence < last.sequence or p.observed_ns < last.observed_ns:
                return "AUTHORITY_REGRESSION"
            if p.sequence == last.sequence and p != last:
                return "AUTHORITY_EQUIVOCATION"
        self._last = p
        if p.state == "UNKNOWN":
            return "AUTHORITY_UNKNOWN"
        if p.state == "REVOKED":
            return "AUTHORITY_REVOKED"
        if p.state == "DENIED":
            return "AUTHORITY_DENIED"
        if not p.metadata_allowed or not p.payload_allowed:
            return "CONSENT_WITHHELD"
        return None
