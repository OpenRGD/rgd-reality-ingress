"""RI-owned regression for CHR B.2C's three-ticket acceptance-order finding.

Public synthetic fixtures only. The optional historical probe is deliberately
run against the exact frozen #22 checkout, not against the corrected source.
"""
from dataclasses import replace
from itertools import product
import sys
import unittest

import test_live_continuity as base
from test_live_continuity import lab, reserve, halves, interval, refresh, START
from reality_ingress.live_continuity import DEFAULT_ASSOCIATION_NS
from reality_ingress.live_delivery import FIXTURE_AGE_NS
from reality_ingress.live_pairing import MAX_COUNTER
from test_live_pairing import SCOPE


CUT = START + DEFAULT_ASSOCIATION_NS


def three_ticket(first_source, third_source, third_marker, delta):
    """Same public owner reproduction and extra controls requested by CHR."""
    owner, reader, channel, _ = lab()
    t1 = reserve(owner, 1).ticket
    owner.advance(105)
    t2, t3 = reserve(owner, 2).ticket, reserve(owner, 3).ticket
    owner.advance(200)
    a1, b1 = halves(1)
    a2, b2 = halves(2)
    a3, b3 = halves(3)
    if first_source:
        owner.submit_source(t1, replace(a1, ack_status=0))
    if third_source:
        owner.submit_source(t3, a3)
    owner.submit_receiver(t1, b1, accepted_ns=150)
    if third_marker:
        owner.submit_receiver(t3, b3, accepted_ns=180)
    owner.submit_source(t2, a2)
    owner.advance(CUT + delta)
    return owner, reader, channel, t1, t2, t3, a2, b2, b1


def historical_probe():
    expected = (
        (-1, "STREAM_LOST", "STREAM_LOST", "RECEIVER_ORDER_REGRESSION"),
        (0, "ENQUEUED", "DELIVERED", "NONE"),
        (1, "ENQUEUED", "DELIVERED", "NONE"),
    )
    observed = []
    for delta in (-1, 0, 1):
        owner, reader, channel, _, t2, _, _, b2, _ = three_ticket(True, True, True, delta)
        reply = owner.submit_receiver(t2, b2, accepted_ns=140)
        result = reader.take(channel)
        row = (delta, reply, result.status, owner.stats().terminal_reason)
        observed.append(row)
        print("FROZEN #22:", *row)
        owner.close()
    if tuple(observed) != expected:
        raise SystemExit("frozen #22 counterexample did not reproduce")
    print("PASS exact historical counterexample reproduction (not historical acceptance)")


class ReceiverOrderTests(unittest.TestCase):
    def conservation(self, owner):
        base.ContinuityTests.conservation(self, owner)

    def no_bytes(self, result, status):
        base.ContinuityTests.no_bytes(self, result, status)

    def fenced(self, owner, reader, channel):
        self.no_bytes(reader.take(channel), "STREAM_LOST")
        s = owner.stats()
        self.assertEqual(s.terminal_reason, "RECEIVER_ORDER_REGRESSION")
        self.assertEqual((s.pending_slots, s.queued, s.in_flight_slots,
                          s.reserved_bytes, s.retained_bytes), (0, 0, 0, 0, 0))
        self.conservation(owner)
        return s

    def test_chr_exact_three_cut_reproduction_now_fences(self):
        for delta in (-1, 0, 1):
            with self.subTest(delta=delta):
                owner, reader, channel, _, t2, _, _, b2, _ = three_ticket(True, True, True, delta)
                self.assertEqual(owner.submit_receiver(t2, b2, accepted_ns=140), "STREAM_LOST")
                s = self.fenced(owner, reader, channel)
                self.assertEqual(s.association_expired, int(delta >= 0))
                self.assertEqual(s.terminal_discarded, 3 - int(delta >= 0))
                self.assertEqual((s.released, s.completed, s.delivery_uncertain), (0, 0, 0))
                self.assertEqual(s.notice.discarded_offers, 3)
                self.assertEqual(s.accepted_halves, 2)
                print("CORRECTED:", delta, "STREAM_LOST STREAM_LOST RECEIVER_ORDER_REGRESSION")

    def test_chr_72_requested_variants(self):
        regressions = controls = 0
        for delta, first_source, third_source, third_marker, tick in product(
                (-1, 0, 1), (False, True), (False, True), (False, True), (140, 150, 160)):
            with self.subTest(delta=delta, first_source=first_source, third_source=third_source,
                              third_marker=third_marker, tick=tick):
                owner, reader, channel, t1, t2, t3, a2, b2, b1 = three_ticket(
                    first_source, third_source, third_marker, delta)
                reply = owner.submit_receiver(t2, b2, accepted_ns=tick)
                if tick == 140:
                    self.assertEqual(reply, "STREAM_LOST")
                    s = self.fenced(owner, reader, channel)
                    self.assertEqual(s.association_expired, int(delta >= 0))
                    self.assertEqual(s.terminal_discarded, 3 - int(delta >= 0))
                    self.assertEqual((s.released, s.completed, s.delivery_uncertain), (0, 0, 0))
                    self.assertEqual(s.notice.discarded_offers, 3)
                    self.assertEqual(s.accepted_halves, 1 + int(third_marker))
                    regressions += 1
                else:
                    if delta < 0:
                        self.assertEqual(reply, "PENDING")
                        self.no_bytes(reader.take(channel), "NO_SAMPLE")
                        self.assertTrue(owner.advance(CUT))
                    else:
                        self.assertEqual(reply, "ENQUEUED")
                    self.assertEqual(owner.stats().association_expired, 1)
                    self.assertEqual(owner.acknowledge(t1, b1.body_sha256), "STALE_TICKET")
                    r = reader.take(channel)
                    self.assertEqual(r.status, "DELIVERED")
                    self.assertEqual(r.pair.ordinal, 2)
                    self.assertEqual(r.pair.original, a2.body)
                    self.assertEqual(r.pair.normalized, b2.normalized)
                    self.assertEqual(r.transfer.receiver_acceptance_ns, tick)
                    self.assertEqual(r.pair.original_receipt_ns, START)
                    self.assertEqual(r.transfer.use_until_ns, START + FIXTURE_AGE_NS)
                    self.assertEqual(r.transfer.coverage_until_ns, START + FIXTURE_AGE_NS)
                    self.assertFalse(r.clock_qualified or r.grants_authority or r.decision_eligible)
                    now = CUT + max(delta, 0)
                    self.assertEqual(owner.complete_transfer(t2, arrival_ns=now).status,
                                     "CONSUMED_FIXTURE_ONLY")
                    r3 = reader.take(channel)
                    if third_source and third_marker:
                        self.assertEqual(r3.status, "DELIVERED")
                        self.assertEqual(r3.pair.ordinal, 3)
                        self.assertEqual(r3.transfer.receiver_acceptance_ns, 180)
                        self.assertEqual(owner.complete_transfer(t3, arrival_ns=now).status,
                                         "CONSUMED_FIXTURE_ONLY")
                    else:
                        self.no_bytes(r3, "NO_SAMPLE")
                    self.assertFalse(owner.stats().terminal)
                    self.assertEqual(owner.stats().delivery_uncertain, 0)
                    self.conservation(owner)
                    owner.close()
                    self.conservation(owner)
                    controls += 1
        self.assertEqual((regressions, controls), (24, 48))
        print("B2D.1R CHR matrix: 72 cases (24 regressions fenced, 48 valid controls)")

    def test_upper_bound_survives_successor_expiry_nine_variants(self):
        # The later reservation has an earlier observed acceptance-based join
        # deadline than the first reservation, so its slot can disappear first.
        cases = 0
        for delta, tick in product((-1, 0, 1), (100, 101, 102)):
            with self.subTest(delta=delta, tick=tick):
                owner, reader, channel, _ = lab()
                owner.advance(105)
                t1 = reserve(owner, 1).ticket
                owner.advance(106)
                t2, t3 = reserve(owner, 2).ticket, reserve(owner, 3).ticket
                owner.advance(200)
                a1, b1 = halves(1)
                _, b2 = halves(2)
                _, b3 = halves(3)
                # Third marker becomes the highest ordinal; only the second
                # marker is the tight upper bound for the first reservation.
                self.assertEqual(owner.submit_receiver(t2, b2, accepted_ns=101), "PENDING")
                self.assertEqual(owner.submit_receiver(t3, b3, accepted_ns=180), "PENDING")
                owner.submit_source(t1, a1)
                now = 101 + DEFAULT_ASSOCIATION_NS + delta
                self.assertTrue(owner.advance(now))
                reply = owner.submit_receiver(t1, b1, accepted_ns=tick)
                if tick == 102:
                    self.assertEqual(reply, "STREAM_LOST")
                    s = self.fenced(owner, reader, channel)
                    self.assertEqual(s.association_expired, int(delta >= 0))
                    self.assertEqual(s.terminal_discarded, 3 - int(delta >= 0))
                    self.assertEqual(s.released, 0)
                else:
                    # Valid order does not renew an already expired join.
                    # The earlier/equal marker can itself be too old now.
                    expired = now >= tick + DEFAULT_ASSOCIATION_NS
                    self.assertEqual(reply, "ASSOCIATION_EXPIRED" if expired else "ENQUEUED")
                    if not expired:
                        r = reader.take(channel)
                        self.assertEqual(r.status, "DELIVERED")
                        self.assertEqual(r.transfer.receiver_acceptance_ns, tick)
                        self.assertEqual(owner.complete_transfer(t1, arrival_ns=now).status,
                                         "CONSUMED_FIXTURE_ONLY")
                    self.no_bytes(reader.take(channel), "NO_SAMPLE")
                    self.assertFalse(owner.stats().terminal)
                    self.conservation(owner)
                    owner.close()
                    self.conservation(owner)
                cases += 1
        self.assertEqual(cases, 9)
        print("B2D.1R successor-expiry upper bound: 9 cases")

    def test_both_bounds_survive_pair_refusal(self):
        for ordinal, invalid_tick in ((1, 140), (3, 190)):
            with self.subTest(ordinal=ordinal):
                owner, reader, channel, _ = lab()
                tickets = [reserve(owner, n).ticket for n in (1, 2, 3)]
                owner.advance(200)
                t = tickets[ordinal - 1]
                _, b = halves(ordinal)
                marker = 150 if ordinal == 1 else 180
                owner.submit_receiver(t, b, accepted_ns=marker)
                self.assertEqual(owner.acknowledge(t, "0"*64), "PAIR_REFUSED")
                a2, b2 = halves(2)
                owner.submit_source(tickets[1], a2)
                self.assertEqual(owner.submit_receiver(tickets[1], b2, accepted_ns=invalid_tick),
                                 "STREAM_LOST")
                s = self.fenced(owner, reader, channel)
                self.assertEqual(s.pair_refused, 1)
                self.assertEqual(s.terminal_discarded, 2)
                self.assertEqual(s.accepted_halves, 1)

    def test_tightest_lower_and_upper_bounds_retained(self):
        # Interior ticket must remember all observed markers, not merely the
        # most recent marker, the highest ordinal, or still-retained payloads.
        for tick in (159, 160, 170, 180, 181):
            with self.subTest(tick=tick):
                owner, reader, channel, _ = lab()
                tickets = [reserve(owner, n).ticket for n in range(1, 6)]
                owner.advance(200)
                for n, marker in ((5, 190), (2, 160), (1, 150), (4, 180)):
                    _, b = halves(n)
                    self.assertEqual(owner.submit_receiver(tickets[n-1], b, accepted_ns=marker),
                                     "PENDING")
                    self.assertEqual(owner.acknowledge(tickets[n-1], "0"*64), "PAIR_REFUSED")
                a3, b3 = halves(3)
                owner.submit_source(tickets[2], a3)
                reply = owner.submit_receiver(tickets[2], b3, accepted_ns=tick)
                if not 160 <= tick <= 180:
                    self.assertEqual(reply, "STREAM_LOST")
                    self.fenced(owner, reader, channel)
                else:
                    self.assertEqual(reply, "ENQUEUED")
                    self.assertEqual(reader.take(channel).transfer.receiver_acceptance_ns, tick)
                    self.conservation(owner)
                    owner.close()
                self.assertEqual(owner.stats().pair_refused, 4)
                self.conservation(owner)

    def test_marker_seen_at_immediate_association_expiry_still_constrains(self):
        owner, reader, channel, _ = lab(timeout=10)
        owner.advance(120)
        t1, t2 = reserve(owner, 1).ticket, reserve(owner, 2).ticket
        owner.advance(125)
        _, b1 = halves(1)
        self.assertEqual(owner.submit_receiver(t1, b1, accepted_ns=105), "ASSOCIATION_EXPIRED")
        a2, b2 = halves(2)
        owner.submit_source(t2, a2)
        self.assertEqual(owner.submit_receiver(t2, b2, accepted_ns=104), "STREAM_LOST")
        self.assertEqual(self.fenced(owner, reader, channel).association_expired, 1)

    def test_original_sample_expiry_retains_bound(self):
        owner, reader, channel, authority = lab(timeout=FIXTURE_AGE_NS)
        t1 = reserve(owner, 1).ticket
        owner.advance(110)
        t2 = reserve(owner, 2, window=interval(110, 110, 110)).ticket
        owner.advance(200)
        _, b1 = halves(1)
        owner.submit_receiver(t1, b1, accepted_ns=150)
        a2, b2 = halves(2, native=110)
        owner.submit_source(t2, a2)
        self.assertTrue(refresh(owner, authority, START + FIXTURE_AGE_NS))
        self.assertEqual(owner.stats().sample_expired, 1)
        self.assertEqual(owner.submit_receiver(t2, b2, accepted_ns=140), "STREAM_LOST")
        self.fenced(owner, reader, channel)

    def test_new_reservation_inherits_frontier_after_all_slots_removed(self):
        owner, reader, channel, _ = lab()
        owner.advance(200)
        t1 = reserve(owner, 1).ticket
        _, b1 = halves(1)
        owner.submit_receiver(t1, b1, accepted_ns=150)
        self.assertEqual(owner.acknowledge(t1, "0"*64), "PAIR_REFUSED")
        self.assertEqual(owner.stats().reserved_bytes, 0)
        t2 = reserve(owner, 2).ticket
        self.assertEqual(owner.submit_receiver(t2, halves(2)[1], accepted_ns=149), "STREAM_LOST")
        self.fenced(owner, reader, channel)

    def test_invalid_or_foreign_marker_does_not_create_bound(self):
        for invalid in ("digest", "status", "foreign", "future"):
            with self.subTest(invalid=invalid):
                owner, reader, channel, _ = lab()
                t1, t2 = reserve(owner, 1).ticket, reserve(owner, 2).ticket
                owner.advance(200)
                _, b1 = halves(1)
                bad = {"digest":replace(b1, normalized_sha256="0"*64),
                       "status":replace(b1, status=409),
                       "foreign":replace(b1, scope=replace(SCOPE,generation="other")),
                       "future":b1}[invalid]
                self.assertEqual(owner.submit_receiver(t1,bad,accepted_ns=201 if invalid=="future" else 180),
                                 "FOREIGN_SCOPE" if invalid=="foreign" else "PAIR_REFUSED")
                a2,b2=halves(2)
                owner.submit_source(t2,a2)
                self.assertEqual(owner.submit_receiver(t2,b2,accepted_ns=140),
                                 "PENDING" if invalid=="foreign" else "ENQUEUED")
                if invalid=="foreign":
                    # Original reservation expires first, with t2 already complete.
                    owner.advance(CUT)
                self.assertEqual(reader.take(channel).pair.ordinal, 2)
                self.conservation(owner)
                owner.close()
                self.conservation(owner)

    def test_regression_purges_queued_and_counts_already_released_uncertain(self):
        owner, reader, channel, _ = lab()
        base.offer(owner, 1)
        released = reader.take(channel)
        self.assertEqual(released.status, "DELIVERED")
        self.assertEqual(base.offer(owner, 2), "ENQUEUED")
        t3 = reserve(owner, 3).ticket
        owner.advance(105)
        t4, t5 = reserve(owner, 4).ticket, reserve(owner, 5).ticket
        owner.advance(200)
        _, b3 = halves(3)
        owner.submit_receiver(t3,b3,accepted_ns=150)
        a5,b5=halves(5)
        owner.submit_source(t5,a5)
        owner.submit_receiver(t5,b5,accepted_ns=180)
        a4,b4=halves(4)
        owner.submit_source(t4,a4)
        owner.advance(CUT)
        self.assertEqual(owner.stats().queued, 1)
        self.assertEqual(owner.submit_receiver(t4,b4,accepted_ns=140),"STREAM_LOST")
        s = self.fenced(owner,reader,channel)
        self.assertEqual((s.association_expired,s.terminal_discarded,s.delivery_uncertain),(1,3,1))
        self.assertEqual(s.notice.discarded_offers,5)
        self.assertEqual(s.released,1)
        self.assertIsNotNone(released.pair)  # cannot recall already returned copy
        self.assertEqual(owner.complete_transfer(released.transfer.ticket,arrival_ns=START).status,
                         "STREAM_LOST")

    def test_bound_metadata_stays_inside_eight_slot_budget(self):
        owner, reader, channel, _ = lab()
        tickets = [reserve(owner,n).ticket for n in range(1,9)]
        owner.advance(200)
        # Reversed markers that agree in ordinal order are still admissible.
        for n in reversed(range(1,9)):
            _,b=halves(n,wide=True)
            self.assertEqual(owner.submit_receiver(tickets[n-1],b,accepted_ns=100+n),"PENDING")
        self.assertEqual(owner.stats().reserved_bytes,65536)
        self.assertEqual(owner.stats().retained_bytes,32768)
        self.assertEqual(reserve(owner,9).status,"OVERFLOW_DROPPED")
        for n in range(1,9):
            self.assertEqual(owner.stats().pending_slots,8)
            # White-box size inspection is limited to this trusted owner lab.
            slot = owner._continuity.slots[tickets[n-1]]
            self.assertLessEqual(slot.acceptance_lower_ns,slot.accepted_ns)
            self.assertLessEqual(slot.accepted_ns,slot.acceptance_upper_ns)
            self.assertTrue(0 <= slot.acceptance_lower_ns <= MAX_COUNTER)
            self.assertTrue(0 <= slot.acceptance_upper_ns <= MAX_COUNTER)
        self.conservation(owner)
        owner.close()
        self.assertEqual(owner.stats().reserved_bytes,0)
        self.conservation(owner)


if __name__ == "__main__":
    if sys.argv[1:] == ["--historical-probe"]:
        historical_probe()
    else:
        unittest.main()
