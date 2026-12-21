"""M2.1B.2B/C/D — caller-pumped, synthetic-only bounded logical delivery.

The trusted fixture owner supplies complete pairs, an explicit fixture recipient
and monotonic test ticks. This is not a wire ABI, real clock qualification,
resource grant, sandbox, device hook, worker admission or live transport.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field, fields
import re
from threading import current_thread

from .live_pairing import (
    MAX_COUNTER, MAX_RECORD_BYTES, OrderedPairReview, PairScope,
    ReceiverAcceptance, SourceOffer,
)

from .live_lease import FixtureLeaseGate

MAX_SLOTS = 8
MAX_RETAINED_BYTES = MAX_SLOTS * 2 * MAX_RECORD_BYTES
MAX_OFFERS = 600
SESSION_NS = 60_000_000_000
FIXTURE_AGE_NS = 3_000_000_000
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/@+\-]{0,127}\Z")


def _uint(value, minimum=0):
    return type(value) is int and minimum <= value <= MAX_COUNTER


def _label(value):
    return type(value) is str and TOKEN.fullmatch(value) is not None


def _same_scope(value, expected):
    return type(value) is PairScope and all(
        type(getattr(value, f.name)) is str
        and getattr(value, f.name) == getattr(expected, f.name)
        for f in fields(PairScope)
    )


class _LocalOnly:
    __slots__ = ()

    def __copy__(self):
        raise TypeError("local fixture endpoint cannot be copied")

    def __deepcopy__(self, memo):
        raise TypeError("local fixture endpoint cannot be copied")

    def __reduce_ex__(self, protocol):
        raise TypeError("local fixture endpoint cannot be serialized")


class _Channel(_LocalOnly):
    __slots__ = ()

    def __repr__(self):
        return "<opaque synthetic channel>"


@dataclass(frozen=True)
class FixtureRecipient:
    runtime_id: str
    session_id: str
    purpose: str = "cognition"


@dataclass(frozen=True)
class DeliveredPair:
    # Preserve the exact supplied, checked bytes; never re-normalize or stamp.
    scope: PairScope
    ordinal: int
    sequence: int
    original_receipt_ns: int
    body_sha256: str = field(repr=False)
    normalized_sha256: str = field(repr=False)
    original: bytes = field(repr=False)
    normalized: bytes = field(repr=False)

    @property
    def byte_count(self):
        return len(self.original) + len(self.normalized)


@dataclass(frozen=True)
class TakeResult:
    status: str
    pair: DeliveredPair | None = field(default=None, repr=False)
    presentation: str = "SYNTHETIC_LAB"
    identity_verified: bool = False
    clock_qualified: bool = False
    decision_eligible: bool = False
    grants_authority: bool = False
    actuation_enabled: bool = False
    lease_checked_fixture: bool = False
    continuity: object | None = None  # authorized B.2D fixture notice only
    transfer: object | None = field(default=None, repr=False)


@dataclass(frozen=True)
class PortStats:
    attempted: int
    accepted_offers: int
    paired: int
    enqueued: int
    refused: int
    overflow: int
    age_refused: int
    delivered: int
    expired: int
    terminal_discarded: int
    queued: int
    retained_bytes: int
    high_water_slots: int
    high_water_bytes: int
    terminal: bool
    terminal_reason: str
    # In this increment there is no split join or asynchronous transfer.
    pending_slots: int = 0
    in_flight_slots: int = 0
    lease_window_refused: int = 0


class ConsumerEndpoint(_LocalOnly):
    """Only take(channel); no source, path, purpose, clock, grant or cursor input.

    The host and consumer are cooperating same-thread fixture code, not
    mutually hostile Python code. Object privacy is not a sandbox.
    """
    __slots__ = ("_owner",)

    def __init__(self, owner):
        self._owner = owner

    def take(self, channel):
        return self._owner._take(channel)


class BoundedDeliveryLab(_LocalOnly):
    """One finite synthetic stream, one independently configured fixture recipient.

    At most eight complete pairs are retained; incomplete pairs are refused,
    not staged. A synchronous take relinquishes ownership of the returned copy.
    No queued pending halves, in-flight reservations or automatic clock polling.
    B.2C adds an opt-in independent fixture lease gate. B.2D uses one internal
    slot table for pending, queued and in-flight. B.2B/C remain historical
    synthetic profiles. No actual authority or automatic clock polling.
    """
    def __init__(self, scope, recipient, *, start_ns, fixture_only,
                 authority_mode="B2B_FIXTURE", lease_gate=None, association_timeout_ns=None):
        if fixture_only is not True:
            raise ValueError("explicit synthetic fixture mode required")
        if (type(recipient) is not FixtureRecipient
                or not _label(recipient.runtime_id) or not _label(recipient.session_id)
                or type(recipient.purpose) is not str or recipient.purpose != "cognition"):
            raise ValueError("invalid fixture recipient")
        if not _uint(start_ns, 1) or start_ns > MAX_COUNTER - SESSION_NS:
            raise ValueError("invalid fixture start")
        if type(authority_mode) is not str or not (
                (authority_mode == "B2B_FIXTURE" and lease_gate is None)
                or (authority_mode in ("B2C_FIXTURE", "B2D_FIXTURE")
                    and type(lease_gate) is FixtureLeaseGate)):
            raise ValueError("explicit matching fixture authority mode required")
        if authority_mode == "B2D_FIXTURE":
            from .live_continuity import DEFAULT_ASSOCIATION_NS, _Continuity
            if association_timeout_ns is None:
                association_timeout_ns = DEFAULT_ASSOCIATION_NS
            if not _uint(association_timeout_ns,1) or association_timeout_ns > FIXTURE_AGE_NS:
                raise ValueError("invalid association timeout")
        elif association_timeout_ns is not None:
            raise ValueError("association timeout requires B2D fixture")
        self._review = OrderedPairReview(scope)  # actual B.2A scope + order gate
        if lease_gate is not None:
            lease_gate._attach(scope, recipient.runtime_id, recipient.session_id,
                               recipient.purpose, start_ns, start_ns + SESSION_NS)
        self._lease_gate = lease_gate
        self._authority_checking = False
        self._scope = scope
        self._recipient = recipient
        self._thread = current_thread()
        self._start = self._now = start_ns
        self._deadline = start_ns + SESSION_NS
        self._channel = _Channel()
        self._endpoint = ConsumerEndpoint(self)
        self._queue = deque()
        self._bytes = 0
        self._last_accepted_ordinal = 0
        self._terminal = False
        self._terminal_reason = "NONE"
        self._counts = dict(attempted=0, accepted_offers=0, paired=0, enqueued=0,
                            refused=0, overflow=0, age_refused=0, delivered=0,
                            expired=0, terminal_discarded=0, high_water_slots=0,
                            high_water_bytes=0, lease_window_refused=0)
        self._continuity = (_Continuity(self, association_timeout_ns)
                            if authority_mode == "B2D_FIXTURE" else None)

    def _owner_thread(self):
        return current_thread() is self._thread

    def _require_owner(self):
        if not self._owner_thread():
            raise RuntimeError("foreign fixture thread")
        if self._authority_checking:
            self._terminate("AUTHORITY_REENTRY")
            raise RuntimeError("reentrant authority callback")

    def _check_authority(self):
        if self._terminal:
            return False
        if self._lease_gate is None:
            return True  # historical B.2B synthetic only, never actual authorization
        self._authority_checking = True
        try:
            reason = self._lease_gate._check(self._now)
        except BaseException:
            self._terminate("AUTHORITY_CHECK_INTERRUPTED")
            raise
        finally:
            self._authority_checking = False
        if self._terminal:  # a callback may have attempted reentry
            return False
        if reason is not None:
            self._terminate(reason)
            return False
        return True

    def _covers_window(self, receipt_ns):
        return (self._lease_gate is None
                or self._lease_gate._covers_window(receipt_ns, FIXTURE_AGE_NS))

    def endpoint(self):
        """Owner-only handoff of the existing endpoint and opaque identity."""
        self._require_owner()
        return self._endpoint, self._channel

    def stats(self):
        self._require_owner()
        if self._continuity is not None:
            return self._continuity.stats()
        return PortStats(**self._counts, queued=len(self._queue),
                         retained_bytes=self._bytes, terminal=self._terminal,
                         terminal_reason=self._terminal_reason)

    def _pop(self):
        pair = self._queue.popleft()
        self._bytes -= pair.byte_count
        return pair

    def _terminate(self, reason):
        if not self._terminal:
            self._terminal = True
            self._terminal_reason = reason
            if self._continuity is not None:
                self._continuity.terminate()
            self._counts["terminal_discarded"] += len(self._queue)
            self._queue.clear()
            self._bytes = 0

    def close(self):
        """Explicit lab teardown, not an external revocation protocol."""
        self._require_owner()
        self._terminate("OWNER_CLOSED")

    def _purge_expired(self):
        if self._continuity is not None:
            self._continuity.purge()
            return
        # B.2A enforces nondecreasing original receipt on accepted matches.
        while self._queue and self._now - self._queue[0].original_receipt_ns >= FIXTURE_AGE_NS:
            self._pop()
            self._counts["expired"] += 1

    def advance(self, now_ns):
        """Owner-supplied synthetic monotonic tick, never a qualified clock."""
        self._require_owner()
        if self._terminal:
            return False
        if not _uint(now_ns, 1) or now_ns < self._now:
            self._terminate("INVALID_FIXTURE_CLOCK")
            return False
        self._now = now_ns
        if now_ns >= self._deadline:
            self._terminate("FIXTURE_SESSION_EXPIRED")
            return False
        if not self._check_authority():
            return False
        self._purge_expired()
        return not self._terminal

    def _split(self):
        self._require_owner()
        if self._continuity is None:
            raise RuntimeError("explicit B2D fixture mode required")
        return self._continuity

    def reserve(self, ordinal, sequence, interval):
        """Owner supplies the independent synthetic association before halves."""
        return self._split().reserve(ordinal, sequence, interval)

    def submit_source(self, ticket, source):
        return self._split().source(ticket, source)

    def submit_receiver(self, ticket, receiver, *, accepted_ns):
        return self._split().receiver(ticket, receiver, accepted_ns)

    def acknowledge(self, ticket, body_sha256):
        """Independent source-side success ACK, not receiver acceptance."""
        return self._split().acknowledge(ticket, body_sha256)

    def prepare_transfer(self):
        """Move one queued reservation to in-flight without disclosure."""
        return self._split().stage()

    def complete_transfer(self, ticket, *, arrival_ns):
        """Owner-observed synthetic consumption; no payload or Work authority."""
        return self._split().complete(ticket, arrival_ns)

    def report_source_loss(self, count):
        return self._split().reported_loss(count)

    def disconnect(self):
        self._split()
        self._terminate("TRANSPORT_DISCONNECTED_FIXTURE")

    def report_stream_loss(self):
        self._split()
        self._terminate("CONTINUITY_LOST_FIXTURE")

    def offer(self, source, receiver, *, interval=None, accepted_ns=None, sequence=None):
        """Owner-only synchronous fixture offer; no production acquisition path.

        Guarded mode calls the cooperating fixture projection reader.

        Count every admitted attempt (even invalid) within the finite budget.
        Count scoped receiver-202 assertions before validation or queue drop.
        A scoped ordinal is consumed even if the source half/ACK is missing.
        The ordinal is trusted fixture input, not a production ordering proof.
        """
        self._require_owner()
        if self._continuity is not None:
            # Complete-pair shorthand uses the same slot and explicit R06 input.
            # Missing inputs never fall back to B.2C's same-tick semantics.
            valid_receiver = (type(receiver) is ReceiverAcceptance
                              and _same_scope(receiver.scope,self._scope)
                              and type(receiver.status) is int and receiver.status==202)
            ordinal = receiver.ordinal if valid_receiver else None
            if type(source) is SourceOffer and not _same_scope(source.scope,self._scope):
                ordinal = None
            result = self.reserve(ordinal,sequence,interval)
            if result.status!="RESERVED":
                return result.status
            ticket=result.ticket
            status=self.submit_source(ticket,source)
            if status not in ("PENDING","ENQUEUED","DUPLICATE"):
                return status
            status=self.submit_receiver(ticket,receiver,accepted_ns=accepted_ns)
            return status
        if interval is not None or accepted_ns is not None or sequence is not None:
            raise ValueError("split association requires B2D fixture")
        if self._terminal:
            return "STREAM_LOST"
        if self._counts["attempted"] >= MAX_OFFERS:
            self._terminate("OFFER_BUDGET_EXHAUSTED")
            return "STREAM_LOST"
        if not self._check_authority():
            return "STREAM_LOST"
        self._counts["attempted"] += 1
        self._purge_expired()
        # Do not let malformed/foreign scope consume this scope's high water.
        if (type(receiver) is not ReceiverAcceptance
                or not _same_scope(receiver.scope, self._scope)
                or type(receiver.status) is not int or receiver.status != 202
                or not _uint(receiver.ordinal, 1)):
            self._counts["refused"] += 1
            return "PAIR_REFUSED"
        self._counts["accepted_offers"] += 1
        if receiver.ordinal <= self._last_accepted_ordinal:
            self._counts["refused"] += 1
            return "PAIR_REFUSED"
        self._last_accepted_ordinal = receiver.ordinal
        result = self._review.review(source, receiver)
        if result.status != "PAIR_MATCH_ONLY":
            self._counts["refused"] += 1
            return "PAIR_REFUSED"
        self._counts["paired"] += 1
        # Same-domain synthetic relation only, not physical freshness.
        if (result.receipt_ns < self._start or result.receipt_ns > self._now
                or self._now - result.receipt_ns >= FIXTURE_AGE_NS):
            self._counts["age_refused"] += 1
            return "FIXTURE_AGE_REFUSED"
        if not self._covers_window(result.receipt_ns):
            self._counts["lease_window_refused"] += 1
            return "LEASE_WINDOW_REFUSED"
        size = len(source.body) + len(receiver.normalized)
        if len(self._queue) >= MAX_SLOTS or self._bytes + size > MAX_RETAINED_BYTES:
            self._counts["overflow"] += 1
            return "OVERFLOW_DROPPED"
        pair = DeliveredPair(self._scope, result.ordinal, result.sequence,
                             result.receipt_ns, receiver.body_sha256,
                             receiver.normalized_sha256, source.body, receiver.normalized)
        self._queue.append(pair)
        self._bytes += size
        self._counts["enqueued"] += 1
        self._counts["high_water_slots"] = max(self._counts["high_water_slots"], len(self._queue))
        self._counts["high_water_bytes"] = max(self._counts["high_water_bytes"], self._bytes)
        return "ENQUEUED"

    def _take(self, channel):
        # Deny before reading any stream state; invalid channel has no oracle.
        if not self._owner_thread() or channel is not self._channel:
            return TakeResult("BLOCKED")
        if self._authority_checking:
            self._terminate("AUTHORITY_REENTRY")
            return TakeResult("STREAM_LOST")
        if self._continuity is not None:
            return self._continuity.take()
        if not self._check_authority():
            return TakeResult("STREAM_LOST")
        self._purge_expired()
        if not self._queue:
            return TakeResult("NO_SAMPLE")
        # No removal, accounting as delivered or disclosure before the second
        # independent check. A failing check purges the still-owned queue.
        if self._lease_gate is not None:
            if not self._covers_window(self._queue[0].original_receipt_ns):
                self._terminate("LEASE_WINDOW_MISMATCH")
                return TakeResult("STREAM_LOST")
            if not self._check_authority():
                return TakeResult("STREAM_LOST")
        pair = self._pop()
        self._counts["delivered"] += 1
        return TakeResult("DELIVERED", pair, lease_checked_fixture=self._lease_gate is not None)
