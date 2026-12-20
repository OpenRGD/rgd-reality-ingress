"""RI-owned B.2D continuity state, internal to the existing logical port.

Cooperating, caller-pumped synthetic model. No real clock, source, transport,
consumer admission, grant, autonomous supervision or durable replay protection.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from hashlib import sha256
import re

from .live_delivery import (
    _LocalOnly, _uint, _same_scope, DeliveredPair, TakeResult,
    MAX_SLOTS, MAX_OFFERS, FIXTURE_AGE_NS,
)
from .live_pairing import MAX_COUNTER, MAX_RECORD_BYTES, PairScope, SourceOffer, ReceiverAcceptance, review_pair

DEFAULT_ASSOCIATION_NS = 100_000_000
MAX_DENOMINATOR = 1_000_000_000
_HEX = re.compile(r"[0-9a-f]{64}\Z")


@dataclass(frozen=True)
class ReceiptInterval:
    """Exact independently supplied synthetic relation in port ticks.

    Native receipt remains separate; endpoints are nonnegative rationals.
    A matching scope is not a qualified clock relation.
    """
    scope: PairScope
    native_receipt_ns: int
    lower_num: int
    lower_den: int
    upper_num: int
    upper_den: int
    relation: str = "SYNTHETIC_BOUND"


def _rational(n, d):
    return (type(n) is int and type(d) is int and
            1 <= d <= MAX_DENOMINATOR and 0 <= n <= MAX_COUNTER * d)


def _bounds(interval, expected):
    if (type(interval) is not ReceiptInterval or not _same_scope(interval.scope, expected)
            or type(interval.relation) is not str or interval.relation != "SYNTHETIC_BOUND"
            or not _uint(interval.native_receipt_ns, 1)
            or not _rational(interval.lower_num, interval.lower_den)
            or not _rational(interval.upper_num, interval.upper_den)
            or interval.lower_num * interval.upper_den > interval.upper_num * interval.lower_den):
        return None
    lower = interval.lower_num // interval.lower_den
    q, remainder = divmod(interval.upper_num, interval.upper_den)
    upper = q + bool(remainder)
    if not 1 <= lower <= upper <= MAX_COUNTER - FIXTURE_AGE_NS:
        return None
    return lower, upper


def _digest(value):
    return type(value) is str and _HEX.fullmatch(value) is not None


def _record(value):
    return type(value) is bytes and 0 < len(value) <= MAX_RECORD_BYTES


class _Ticket(_LocalOnly):
    __slots__ = ()

    def __repr__(self):
        return "<opaque local reservation>"


@dataclass(frozen=True)
class ReservationResult:
    status: str
    ticket: object | None = field(default=None, repr=False)


@dataclass(frozen=True)
class Transfer:
    ticket: object = field(repr=False)
    interval: ReceiptInterval
    lower_ns: int
    upper_ns: int
    use_until_ns: int
    coverage_until_ns: int
    receiver_acceptance_ns: int
    release_ns: int


@dataclass(frozen=True)
class CompletionResult:
    status: str
    arrival_ns: int | None = None


@dataclass(frozen=True)
class ContinuityNotice:
    loss_epoch: int
    discarded_offers: int
    reported_source_loss: int
    ordinal_gaps: int
    sequence_gaps: int
    acquisition_coverage: str = "UNKNOWN"
    counters_saturated: bool = False


@dataclass(frozen=True)
class ContinuityStats:
    attempted: int
    reserved: int
    reservation_refused: int
    overflow: int
    accepted_halves: int
    paired: int
    enqueued: int
    released: int
    completed: int
    association_expired: int
    sample_expired: int
    pair_refused: int
    terminal_discarded: int
    delivery_uncertain: int
    late_events: int
    duplicates: int
    pending_slots: int
    queued: int
    in_flight_slots: int
    released_in_flight: int
    reserved_bytes: int
    retained_bytes: int
    high_water_slots: int
    high_water_bytes: int
    terminal: bool
    terminal_reason: str
    notice: ContinuityNotice


@dataclass
class _Slot:
    ordinal: int
    sequence: int
    interval: ReceiptInterval
    lower: int
    upper: int
    join_until: int
    # Inclusive constraints from already observed receiver markers, independent
    # of whether those neighbors ever complete or remain in the table.
    acceptance_lower_ns: int = 0
    acceptance_upper_ns: int = MAX_COUNTER
    phase: str = "PENDING"
    source: SourceOffer | None = field(default=None, repr=False)
    receiver: ReceiverAcceptance | None = field(default=None, repr=False)
    ack: str | None = field(default=None, repr=False)
    accepted_ns: int | None = None
    pair: DeliveredPair | None = field(default=None, repr=False)
    release_ns: int | None = None

    @property
    def use_until(self):
        return self.lower + FIXTURE_AGE_NS

    @property
    def coverage_until(self):
        return self.upper + FIXTURE_AGE_NS

    @property
    def complete(self):
        return self.source is not None and self.receiver is not None and self.ack is not None

    @property
    def bytes(self):
        if self.pair is not None:
            return self.pair.byte_count
        return ((len(self.source.body) if self.source is not None else 0)
                + (len(self.receiver.normalized) if self.receiver is not None else 0))


class _Continuity:
    """Single bounded slot table, no second queue, no tombstone cache.

    Reservation ordinal is a fixture-owner association, not proof of actual
    receiver acceptance. Only an exact receiver half establishes that claim.
    Insertion order is the supplied acceptance order. Tickets never resurrect.
    """
    def __init__(self, owner, timeout_ns):
        self.owner = owner
        self.timeout_ns = timeout_ns
        self.slots = {}
        self.last_ordinal = self.last_sequence = self.last_native = 0
        self.last_interval = None
        self.last_acceptance = self.last_arrival = 0
        self.acceptance_frontier = (0,0)
        self.c = dict.fromkeys((
            "attempted", "reserved", "reservation_refused", "overflow",
            "accepted_halves", "paired", "enqueued", "released", "completed",
            "association_expired", "sample_expired", "pair_refused",
            "terminal_discarded", "delivery_uncertain", "late_events",
            "duplicates", "high_water_slots", "high_water_bytes",
            "loss_epoch", "discarded_offers", "reported_source_loss",
            "ordinal_gaps", "sequence_gaps"), 0)
        self.saturated = False

    def _inc(self, key, amount=1):
        value = self.c[key] + amount
        if value > MAX_COUNTER:
            self.saturated = True
            value = MAX_COUNTER
        self.c[key] = value

    def notice(self):
        return ContinuityNotice(*(self.c[k] for k in (
            "loss_epoch", "discarded_offers", "reported_source_loss",
            "ordinal_gaps", "sequence_gaps")), counters_saturated=self.saturated)

    def stats(self):
        phases = [s.phase for s in self.slots.values()]
        names = ("attempted", "reserved", "reservation_refused", "overflow",
                 "accepted_halves", "paired", "enqueued", "released", "completed",
                 "association_expired", "sample_expired", "pair_refused",
                 "terminal_discarded", "delivery_uncertain", "late_events",
                 "duplicates")
        return ContinuityStats(
            **{k: self.c[k] for k in names},
            pending_slots=phases.count("PENDING"), queued=phases.count("QUEUED"),
            in_flight_slots=phases.count("STAGED")+phases.count("RELEASED"),
            released_in_flight=phases.count("RELEASED"),
            reserved_bytes=len(self.slots)*2*MAX_RECORD_BYTES,
            retained_bytes=sum(s.bytes for s in self.slots.values()),
            high_water_slots=self.c["high_water_slots"],
            high_water_bytes=self.c["high_water_bytes"],
            terminal=self.owner._terminal, terminal_reason=self.owner._terminal_reason,
            notice=self.notice())

    def _water(self):
        self.c["high_water_slots"] = max(self.c["high_water_slots"],len(self.slots))
        self.c["high_water_bytes"] = max(self.c["high_water_bytes"],
                                         sum(s.bytes for s in self.slots.values()))

    def _loss(self):
        self._inc("discarded_offers")
        self._inc("loss_epoch")

    def _discard(self, ticket, reason):
        self.slots.pop(ticket)
        self._inc(reason)
        self._loss()

    def terminate(self):
        for ticket,s in tuple(self.slots.items()):
            self._discard(ticket, "delivery_uncertain" if s.phase=="RELEASED"
                          else "terminal_discarded")

    def _current(self):
        if not self.owner._check_authority():
            return False
        self.purge()
        return not self.owner._terminal

    def _slot(self, ticket):
        # Exact identity only, no untrusted hashing/equality or lookup oracle.
        if type(ticket) is _Ticket:
            for candidate,s in self.slots.items():
                if candidate is ticket:
                    return s
        return None

    def _event(self, ticket):
        if self.owner._terminal:
            return None, "STREAM_LOST"
        s = self._slot(ticket)
        if s is None:
            self._inc("late_events")
            return None, "STALE_TICKET"
        if not self._current():
            return None, "STREAM_LOST"
        s = self._slot(ticket)
        if s is None:
            self._inc("late_events")
            return None, "STALE_TICKET"
        return s, None

    def reserve(self, ordinal, sequence, interval):
        if self.owner._terminal:
            return ReservationResult("STREAM_LOST")
        if self.c["attempted"] >= MAX_OFFERS:
            self.owner._terminate("OFFER_BUDGET_EXHAUSTED")
            return ReservationResult("STREAM_LOST")
        if not self._current():
            return ReservationResult("STREAM_LOST")
        self._inc("attempted")
        if (type(interval) is not ReceiptInterval
                or not _same_scope(interval.scope,self.owner._scope)
                or not _uint(ordinal,1) or not _uint(sequence,1)
                or not _uint(interval.native_receipt_ns,1)):
            self._inc("reservation_refused")
            return ReservationResult("RESERVATION_REFUSED")
        if ordinal <= self.last_ordinal:
            self._inc("reservation_refused")
            self._inc("duplicates")
            return ReservationResult("ORDER_REFUSED")
        if sequence <= self.last_sequence or interval.native_receipt_ns < self.last_native:
            self._inc("reservation_refused")
            self._loss()
            self.owner._terminate("SOURCE_ORDER_REGRESSION")
            return ReservationResult("STREAM_LOST")
        self._inc("ordinal_gaps",ordinal-self.last_ordinal-1)
        if self.last_sequence:
            self._inc("sequence_gaps",sequence-self.last_sequence-1)
        if ordinal-self.last_ordinal>1 or (self.last_sequence and sequence-self.last_sequence>1):
            self._inc("loss_epoch")
        self.last_ordinal,self.last_sequence,self.last_native = (
            ordinal,sequence,interval.native_receipt_ns)
        bounds = _bounds(interval,self.owner._scope)
        if bounds is None:
            self._inc("reservation_refused")
            self._loss()
            return ReservationResult("TEMPORAL_REFUSED")
        lower,upper = bounds
        prev = self.last_interval
        if prev is not None and (
            interval.lower_num*prev.lower_den < prev.lower_num*interval.lower_den
            or interval.upper_num*prev.upper_den < prev.upper_num*interval.upper_den):
            self._inc("reservation_refused")
            self._loss()
            self.owner._terminate("TEMPORAL_REGRESSION")
            return ReservationResult("STREAM_LOST")
        if lower < self.owner._start or upper > self.owner._now or self.owner._now >= lower+FIXTURE_AGE_NS:
            self._inc("reservation_refused")
            self._loss()
            return ReservationResult("TEMPORAL_REFUSED")
        self.last_interval = interval
        if not self.owner._lease_gate._covers_interval(lower,upper,FIXTURE_AGE_NS):
            self._inc("reservation_refused")
            self._loss()
            return ReservationResult("LEASE_WINDOW_REFUSED")
        if len(self.slots) >= MAX_SLOTS:
            self._inc("overflow")
            self._loss()
            return ReservationResult("OVERFLOW_DROPPED")
        # Checked, exclusive minimum. Python integers never wrap; only retain
        # a representable deadline, capped by the original lifetime.
        join_until = min(self.owner._now+self.timeout_ns, lower+FIXTURE_AGE_NS,
                         self.owner._deadline)
        ticket = _Ticket()
        # Every new ordinal is above all previously reserved/observed ones.
        # The highest observed marker therefore supplies its lower bound.
        self.slots[ticket] = _Slot(ordinal,sequence,interval,lower,upper,join_until,
                                   acceptance_lower_ns=self.acceptance_frontier[1])
        self._inc("reserved")
        self._water()
        return ReservationResult("RESERVED",ticket)

    def _reject_pair(self,ticket):
        self._discard(ticket,"pair_refused")
        self._drain()
        return "PAIR_REFUSED"

    def _conflict(self):
        self.owner._terminate("ACTIVE_PAIR_CONFLICT")
        return "STREAM_LOST"

    def _duplicate(self):
        self._inc("duplicates")
        return "DUPLICATE"

    def _check_ack(self,s):
        return (s.ack is None or
                ((s.source is None or sha256(s.source.body).hexdigest()==s.ack)
                 and (s.receiver is None or s.receiver.body_sha256==s.ack)))

    def source(self,ticket,source):
        s,error=self._event(ticket)
        if error:
            return error
        if type(source) is SourceOffer and not _same_scope(source.scope,self.owner._scope):
            return "FOREIGN_SCOPE"
        if s.phase!="PENDING":
            if (type(source) is SourceOffer and _record(source.body)
                    and type(source.original_receipt_ns) is int
                    and source.original_receipt_ns==s.interval.native_receipt_ns
                    and type(source.ack_status) is int and source.ack_status in (0,202)
                    and source.body==s.pair.original):
                return self._duplicate()
            return self._conflict()
        if (type(source) is not SourceOffer or not _record(source.body)
                or not _uint(source.original_receipt_ns,1)
                or source.original_receipt_ns!=s.interval.native_receipt_ns
                or type(source.ack_status) is not int or source.ack_status not in (0,202)):
            return self._reject_pair(ticket)
        # Keep a canonical pending-half representation; ACK is a separate fact.
        half=replace(source,ack_status=0)
        duplicate=s.source is not None
        if duplicate and s.source!=half:
            return self._reject_pair(ticket)
        s.source=half
        if source.ack_status==202:
            digest=sha256(source.body).hexdigest()
            if s.ack is not None and s.ack!=digest:
                return self._reject_pair(ticket)
            s.ack=digest
        if not self._check_ack(s):
            return self._reject_pair(ticket)
        self._water()
        self._drain()
        if ticket not in self.slots:
            return "PAIR_REFUSED"
        if s.phase=="QUEUED":
            if duplicate:
                self._inc("duplicates")
            return "ENQUEUED"
        return self._duplicate() if duplicate else "PENDING"

    def _record_acceptance(self, s, accepted_ns):
        """Retain the monotone constraints of an admitted receiver marker.

        A receiver claim that passed the existing scope/shape/tick checks is
        an observed fixture marker, even if its independent ACK never arrives
        or the pair is refused later. For each outstanding ordinal retain the
        maximum observed predecessor tick and minimum observed successor tick.
        New reservations are strictly above the observed frontier. Removing a
        slot must never erase the constraints already propagated to its peers.
        At most two u64 scalars per existing slot; no retired-ticket history.
        """
        if not s.acceptance_lower_ns <= accepted_ns <= s.acceptance_upper_ns:
            self.owner._terminate("RECEIVER_ORDER_REGRESSION")
            return False
        for other in self.slots.values():
            if other.ordinal < s.ordinal:
                other.acceptance_upper_ns = min(other.acceptance_upper_ns, accepted_ns)
            elif other.ordinal > s.ordinal:
                other.acceptance_lower_ns = max(other.acceptance_lower_ns, accepted_ns)
        if s.ordinal > self.acceptance_frontier[0]:
            self.acceptance_frontier = (s.ordinal, accepted_ns)
        return True

    def receiver(self,ticket,receiver,accepted_ns):
        s,error=self._event(ticket)
        if error:
            return error
        if type(receiver) is ReceiverAcceptance and not _same_scope(receiver.scope,self.owner._scope):
            return "FOREIGN_SCOPE"
        if s.phase!="PENDING":
            if (type(receiver) is ReceiverAcceptance and type(receiver.ordinal) is int
                    and receiver.ordinal==s.ordinal and type(receiver.status) is int
                    and receiver.status==202 and type(receiver.body_size) is int
                    and receiver.body_size==len(s.pair.original)
                    and _digest(receiver.body_sha256) and receiver.body_sha256==s.pair.body_sha256
                    and _digest(receiver.normalized_sha256)
                    and receiver.normalized_sha256==s.pair.normalized_sha256
                    and _record(receiver.normalized) and receiver.normalized==s.pair.normalized
                    and type(accepted_ns) is int and accepted_ns==s.accepted_ns):
                return self._duplicate()
            return self._conflict()
        if (type(receiver) is not ReceiverAcceptance or not _record(receiver.normalized)
                or type(receiver.status) is not int or receiver.status!=202
                or not _uint(receiver.ordinal,1) or receiver.ordinal!=s.ordinal
                or not _uint(receiver.body_size,1) or receiver.body_size>MAX_RECORD_BYTES
                or not _digest(receiver.body_sha256) or not _digest(receiver.normalized_sha256)
                or sha256(receiver.normalized).hexdigest()!=receiver.normalized_sha256
                or not _uint(accepted_ns,1) or not s.upper<=accepted_ns<=self.owner._now):
            return self._reject_pair(ticket)
        if s.receiver is not None:
            if s.receiver!=receiver or s.accepted_ns!=accepted_ns:
                return self._reject_pair(ticket)
            return self._duplicate()
        # Propagate before any join deadline, ACK mismatch or pair review
        # can discard this slot. Expiry affects eligibility, not known order.
        if not self._record_acceptance(s, accepted_ns):
            return "STREAM_LOST"
        s.receiver,s.accepted_ns=receiver,accepted_ns
        self._inc("accepted_halves")
        # A delayed receiver half may tighten, never renew, the first observed
        # association deadline. No usable lifetime from a late acceptance.
        s.join_until=min(s.join_until,accepted_ns+self.timeout_ns)
        if self.owner._now>=s.join_until:
            self._discard(ticket,"association_expired")
            self._drain()
            return "ASSOCIATION_EXPIRED"
        if not self._check_ack(s):
            return self._reject_pair(ticket)
        self._water()
        self._drain()
        if ticket not in self.slots:
            return "PAIR_REFUSED"
        return "ENQUEUED" if s.phase=="QUEUED" else "PENDING"

    def acknowledge(self,ticket,digest):
        s,error=self._event(ticket)
        if error:
            return error
        if s.phase!="PENDING":
            return self._duplicate() if _digest(digest) and digest==s.pair.body_sha256 else self._conflict()
        if not _digest(digest) or (s.ack is not None and s.ack!=digest):
            return self._reject_pair(ticket)
        if s.ack is not None:
            return self._duplicate()
        s.ack=digest
        if not self._check_ack(s):
            return self._reject_pair(ticket)
        self._drain()
        if ticket not in self.slots:
            return "PAIR_REFUSED"
        return "ENQUEUED" if s.phase=="QUEUED" else "PENDING"

    def _drain(self):
        if self.owner._terminal:
            return
        for ticket,s in tuple(self.slots.items()):
            if s.phase!="PENDING":
                continue
            if not s.complete:
                break  # never pass an unresolved earlier reservation
            if self.owner._now>=s.use_until:
                self._discard(ticket,"sample_expired")
                continue
            # Actual B.2A exact verifier; B.2D already owns the reservation
            # order frontier, including refused/lost ordinals.
            result=review_pair(self.owner._scope,replace(s.source,ack_status=202),s.receiver)
            if (result.status!="PAIR_MATCH_ONLY" or result.sequence!=s.sequence
                    or s.accepted_ns<self.last_acceptance):
                self._discard(ticket,"pair_refused")
                continue
            self.last_acceptance=s.accepted_ns
            s.pair=DeliveredPair(self.owner._scope,s.ordinal,s.sequence,
                                 result.receipt_ns,s.receiver.body_sha256,
                                 s.receiver.normalized_sha256,s.source.body,s.receiver.normalized)
            s.source=s.receiver=s.ack=None
            s.phase="QUEUED"
            self._inc("paired")
            self._inc("enqueued")

    def purge(self):
        if self.owner._terminal:
            return
        now=self.owner._now
        for ticket,s in tuple(self.slots.items()):
            if now>=s.use_until:
                if s.phase=="RELEASED":
                    self.owner._terminate("IN_FLIGHT_EXPIRED")
                    return
                self._discard(ticket,"sample_expired")
            elif s.phase=="PENDING" and not s.complete and now>=s.join_until:
                self._discard(ticket,"association_expired")
        self._drain()

    def stage(self):
        if not self._current():
            return "STREAM_LOST"
        for s in self.slots.values():
            if s.phase=="QUEUED":
                s.phase="STAGED"
                return "STAGED"
        return "NO_SAMPLE"

    def take(self):
        if not self._current():
            return TakeResult("STREAM_LOST",continuity=self.notice())
        for ticket,s in self.slots.items():
            if s.phase in ("QUEUED","STAGED"):
                s.phase="STAGED"
                if (not self.owner._lease_gate._covers_interval(s.lower,s.upper,FIXTURE_AGE_NS)
                        or not self.owner._check_authority()):
                    self.owner._terminate("LEASE_WINDOW_MISMATCH")
                    return TakeResult("STREAM_LOST",continuity=self.notice())
                # No bytes disclosed or released count until final current check.
                s.phase="RELEASED"
                s.release_ns=self.owner._now
                self._inc("released")
                transfer=Transfer(ticket,s.interval,s.lower,s.upper,s.use_until,
                                  s.coverage_until,s.accepted_ns,s.release_ns)
                return TakeResult("DELIVERED",s.pair,lease_checked_fixture=True,
                                  continuity=self.notice(),transfer=transfer)
        return TakeResult("NO_SAMPLE",continuity=self.notice())

    def complete(self,ticket,arrival_ns):
        s,error=self._event(ticket)
        if error:
            return CompletionResult(error)
        if s.phase!="RELEASED":
            return CompletionResult("NOT_RELEASED")
        first=next((k for k,v in self.slots.items() if v.phase=="RELEASED"),None)
        if (first is not ticket or not _uint(arrival_ns,1)
                or not max(s.release_ns,self.last_arrival)<=arrival_ns<=self.owner._now
                or arrival_ns>=s.use_until):
            self.owner._terminate("INVALID_CONSUMPTION_ORDER_OR_TIME")
            return CompletionResult("STREAM_LOST")
        if not self.owner._check_authority():
            return CompletionResult("STREAM_LOST")
        self.slots.pop(ticket)
        self.last_arrival=arrival_ns
        self._inc("completed")
        return CompletionResult("CONSUMED_FIXTURE_ONLY",arrival_ns)

    def reported_loss(self,count):
        if not self._current():
            return "STREAM_LOST"
        if not _uint(count,1):
            return "LOSS_REFUSED"
        self._inc("reported_source_loss",count)
        self._inc("loss_epoch")
        return "LOSS_RECORDED"
