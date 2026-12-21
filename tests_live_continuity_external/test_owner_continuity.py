"""Actual pinned sequential Console receiver + RI split transfer; synthetic."""
from dataclasses import replace
import unittest

from test_live_pairing import upload, raw
from test_owner_pairing import case, execute, halves
from test_live_continuity import lab, interval, reserve, START


class ActualRouteContinuityTests(unittest.TestCase):
    def test_owner_pair_split_and_exact_original_window(self):
        owner,reader,channel,_=lab()
        body=b" "+raw(upload())+b" "
        accepted=execute([case(body)])[0]
        self.assertEqual(accepted["status"],202)
        a,b=halves(body,accepted,ack=0)
        owner.advance(START+10)
        t=reserve(owner).ticket
        self.assertEqual(owner.submit_receiver(t,b,accepted_ns=START+5),"PENDING")
        self.assertEqual(owner.submit_source(t,a),"PENDING")
        self.assertEqual(reader.take(channel).status,"NO_SAMPLE")
        self.assertEqual(owner.acknowledge(t,b.body_sha256),"ENQUEUED")
        self.assertEqual(owner.prepare_transfer(),"STAGED")
        r=reader.take(channel)
        self.assertEqual(r.status,"DELIVERED")
        self.assertEqual(r.pair.original,body)
        self.assertEqual(r.pair.normalized,accepted["normalized"].encode())
        self.assertEqual(r.transfer.receiver_acceptance_ns,START+5)
        self.assertEqual(r.transfer.release_ns,START+10)
        self.assertEqual(r.pair.original_receipt_ns,START)
        owner.advance(START+12)
        self.assertEqual(owner.complete_transfer(t,arrival_ns=START+11).status,"CONSUMED_FIXTURE_ONLY")
        self.assertEqual(owner.stats().retained_bytes,0)

    def test_accepted_missing_ack_late_and_next_record(self):
        owner,reader,channel,_=lab(timeout=10)
        bodies=[raw(upload(1,START)),raw(upload(2,START))]
        records=execute([case(body) for body in bodies])
        self.assertEqual([x["status"] for x in records],[202,202])
        a,b=halves(bodies[0],records[0],ack=0)
        t=reserve(owner).ticket
        owner.submit_source(t,a)
        owner.submit_receiver(t,b,accepted_ns=START)
        owner.advance(START+10)
        self.assertEqual(owner.acknowledge(t,b.body_sha256),"STALE_TICKET")
        a,b=halves(bodies[1],records[1])
        self.assertEqual(owner.offer(a,b,interval=interval(),accepted_ns=START+10,sequence=2),"ENQUEUED")
        r=reader.take(channel)
        self.assertEqual(r.pair.sequence,2)
        self.assertEqual(r.continuity.discarded_offers,1)

    def test_revocation_after_staging_and_after_release(self):
        for release in (False,True):
            with self.subTest(release=release):
                owner,reader,channel,authority=lab()
                body=raw(upload())
                accepted=execute([case(body)])[0]
                self.assertEqual(accepted["status"],202)
                self.assertEqual(owner.offer(*halves(body,accepted),interval=interval(),
                                             accepted_ns=START,sequence=1),"ENQUEUED")
                owner.prepare_transfer()
                if release:
                    result=reader.take(channel)
                    self.assertEqual(result.status,"DELIVERED")
                authority.script=[authority.current,replace(authority.current,sequence=2,state="REVOKED")]
                if release:
                    self.assertEqual(owner.complete_transfer(result.transfer.ticket,arrival_ns=START).status,
                                     "STREAM_LOST")
                    self.assertEqual(owner.stats().delivery_uncertain,1)
                else:
                    r=reader.take(channel)
                    self.assertEqual(r.status,"STREAM_LOST")
                    self.assertIsNone(r.pair)
                    self.assertEqual(owner.stats().released,0)
                self.assertEqual(owner.stats().retained_bytes,0)
                self.assertEqual(owner.stats().terminal_reason,"AUTHORITY_REVOKED")

    def test_actual_acceptance_keeps_order_across_reversed_half_arrival(self):
        owner,reader,channel,_=lab()
        bodies=[raw(upload(1,START)),raw(upload(2,START))]
        records=execute([case(body) for body in bodies])
        t1,t2=reserve(owner).ticket,reserve(owner,2).ticket
        a1,b1=halves(bodies[0],records[0]);a2,b2=halves(bodies[1],records[1])
        owner.submit_receiver(t2,b2,accepted_ns=START)
        owner.submit_source(t2,a2)
        self.assertEqual(reader.take(channel).status,"NO_SAMPLE")
        owner.submit_source(t1,a1)
        owner.submit_receiver(t1,b1,accepted_ns=START)
        self.assertEqual([reader.take(channel).pair.sequence for _ in range(2)],[1,2])
        self.assertEqual(owner.stats().in_flight_slots,2)
        owner.disconnect()
        self.assertEqual(owner.stats().delivery_uncertain,2)
