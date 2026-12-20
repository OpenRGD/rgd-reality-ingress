"""Independent B.2D fixture tests and bounded deterministic interleavings."""
from dataclasses import replace
from hashlib import sha256
from itertools import permutations
import copy
import pickle
from threading import Thread
import unittest

from reality_ingress.live_delivery import BoundedDeliveryLab, FIXTURE_AGE_NS, SESSION_NS
from reality_ingress.live_continuity import ReceiptInterval, DEFAULT_ASSOCIATION_NS
from reality_ingress.live_lease import FixtureLeaseGate, MAX_PROJECTION_NS
from reality_ingress.live_pairing import MAX_COUNTER
from test_live_pairing import SCOPE, fixture, change_view
from test_live_lease import START, END, RECIPIENT, binding, projection, IndependentFixtureOwner


def lab(*, b=None, timeout=None, scope=SCOPE):
    b = binding(scope=scope) if b is None else b
    authority = IndependentFixtureOwner(b)
    gate = FixtureLeaseGate(b, authority.read)
    owner = BoundedDeliveryLab(scope, RECIPIENT, start_ns=START, fixture_only=True,
                               authority_mode="B2D_FIXTURE", lease_gate=gate,
                               association_timeout_ns=timeout)
    reader,channel=owner.endpoint()
    return owner,reader,channel,authority


def interval(native=START, low=START, high=START, scope=SCOPE):
    return ReceiptInterval(scope,native,low,1,high,1)


def refresh(owner,authority,tick):
    authority.current=projection(authority.current.binding,
                                 sequence=authority.current.sequence+1,
                                 observed_ns=tick,valid_until_ns=tick+MAX_PROJECTION_NS)
    return owner.advance(tick)


def halves(seq=1,ordinal=None,native=START,scope=SCOPE,wide=False):
    a,b=fixture(seq,seq if ordinal is None else ordinal,native)
    a,b=replace(a,scope=scope),replace(b,scope=scope)
    if wide:
        body=a.body+b" "*(4096-len(a.body))
        view=b.normalized+b" "*(4096-len(b.normalized))
        a=replace(a,body=body)
        b=replace(b,body_size=len(body),body_sha256=sha256(body).hexdigest(),
                  normalized=view,normalized_sha256=sha256(view).hexdigest())
    return a,b


def reserve(owner,seq=1,ordinal=None,window=None):
    return owner.reserve(seq if ordinal is None else ordinal,seq,
                         interval() if window is None else window)


def offer(owner,seq=1,ordinal=None,window=None,accepted=START,wide=False):
    w=interval() if window is None else window
    a,b=halves(seq,ordinal,w.native_receipt_ns,w.scope,wide)
    return owner.offer(a,b,interval=w,accepted_ns=accepted,sequence=seq)


class ContinuityTests(unittest.TestCase):
    def conservation(self, owner):
        s=owner.stats()
        count=s.pending_slots+s.queued+s.in_flight_slots
        self.assertEqual(s.attempted,s.reserved+s.reservation_refused+s.overflow)
        self.assertEqual(s.reserved,count+s.completed+s.association_expired+
                         s.sample_expired+s.pair_refused+s.terminal_discarded+s.delivery_uncertain)
        self.assertEqual(s.released,s.released_in_flight+s.completed+s.delivery_uncertain)
        self.assertEqual(s.paired,s.enqueued)
        self.assertLessEqual(s.accepted_halves,s.reserved)
        self.assertLessEqual(count,8)
        self.assertEqual(s.reserved_bytes,count*8192)
        self.assertLessEqual(s.retained_bytes,s.reserved_bytes)
        self.assertLessEqual(s.reserved_bytes,65536)
        self.assertLessEqual(s.high_water_slots,8)
        self.assertLessEqual(s.high_water_bytes,65536)
        self.assertEqual(s.notice.acquisition_coverage,"UNKNOWN")

    def no_bytes(self,result,status):
        self.assertEqual(result.status,status)
        self.assertIsNone(result.pair)
        self.assertIsNone(result.transfer)
        self.assertFalse(result.grants_authority or result.clock_qualified
                         or result.decision_eligible or result.actuation_enabled)

    def test_explicit_mode_and_timeout(self):
        for timeout in (0,-1,True,1.0,FIXTURE_AGE_NS+1):
            with self.subTest(timeout=timeout),self.assertRaises(ValueError):
                lab(timeout=timeout)
        with self.assertRaises(ValueError):
            BoundedDeliveryLab(SCOPE,RECIPIENT,start_ns=START,fixture_only=True,
                               authority_mode="B2D_FIXTURE")
        with self.assertRaises(ValueError):
            BoundedDeliveryLab(SCOPE,RECIPIENT,start_ns=START,fixture_only=True,
                               association_timeout_ns=DEFAULT_ASSOCIATION_NS)
        owner,reader,channel,authority=lab()
        self.assertEqual(owner.offer(*halves()),"RESERVATION_REFUSED")
        self.no_bytes(reader.take(channel),"NO_SAMPLE")
        self.conservation(owner)

    def test_split_three_facts_and_exact_bytes(self):
        owner,reader,channel,_=lab()
        a,b=halves()
        ticket=reserve(owner).ticket
        self.assertEqual(owner.submit_receiver(ticket,b,accepted_ns=START),"PENDING")
        self.assertEqual(owner.submit_source(ticket,replace(a,ack_status=0)),"PENDING")
        self.no_bytes(reader.take(channel),"NO_SAMPLE")
        self.assertEqual(owner.acknowledge(ticket,b.body_sha256),"ENQUEUED")
        self.assertEqual(owner.prepare_transfer(),"STAGED")
        self.assertEqual(owner.stats().in_flight_slots,1)
        self.assertEqual(owner.stats().released,0)
        result=reader.take(channel)
        self.assertEqual(result.status,"DELIVERED")
        self.assertEqual(result.pair.original,a.body)
        self.assertEqual(result.pair.normalized,b.normalized)
        self.assertEqual(result.pair.original_receipt_ns,START)
        self.assertIs(result.transfer.ticket,ticket)
        self.assertEqual(result.transfer.receiver_acceptance_ns,START)
        self.assertEqual(result.transfer.release_ns,START)
        self.assertTrue(result.lease_checked_fixture)
        self.assertFalse(result.clock_qualified or result.grants_authority)
        self.assertEqual(owner.stats().in_flight_slots,1)
        self.no_bytes(reader.take(channel),"NO_SAMPLE")
        completed=owner.complete_transfer(ticket,arrival_ns=START)
        self.assertEqual((completed.status,completed.arrival_ns),("CONSUMED_FIXTURE_ONLY",START))
        self.assertEqual(owner.complete_transfer(ticket,arrival_ns=START).status,"STALE_TICKET")
        self.conservation(owner)

    def test_r06_fractional_interval_separate_native_and_arrival(self):
        owner,reader,channel,authority=lab()
        self.assertTrue(owner.advance(START+10))
        window=ReceiptInterval(SCOPE,9000000,1001,10,1011,10)
        self.assertEqual(offer(owner,window=window,accepted=START+5),"ENQUEUED")
        self.assertTrue(owner.advance(START+20))
        r=reader.take(channel)
        self.assertEqual(r.status,"DELIVERED")
        self.assertEqual(r.pair.original_receipt_ns,9000000)
        self.assertEqual((r.transfer.lower_ns,r.transfer.upper_ns),(100,102))
        self.assertEqual(r.transfer.use_until_ns,100+FIXTURE_AGE_NS)
        self.assertEqual(r.transfer.coverage_until_ns,102+FIXTURE_AGE_NS)
        self.assertEqual(r.transfer.receiver_acceptance_ns,START+5)
        self.assertEqual(r.transfer.release_ns,START+20)
        self.assertTrue(owner.advance(START+25))
        self.assertEqual(owner.complete_transfer(r.transfer.ticket,arrival_ns=START+24).arrival_ns,START+24)
        self.conservation(owner)

    def test_r06_full_possible_window_required_for_both_consents(self):
        for key in ("expires_ns","consent_until_ns"):
            for extra in (1,2):
                with self.subTest(key=key,extra=extra):
                    b=binding(**{key:START+FIXTURE_AGE_NS+extra})
                    owner,reader,channel,_=lab(b=b)
                    owner.advance(START+5)
                    window=ReceiptInterval(SCOPE,START,1001,10,1011,10)
                    status=offer(owner,window=window,accepted=START+3)
                    self.assertEqual(status,"LEASE_WINDOW_REFUSED" if extra==1 else "ENQUEUED")
                    self.assertEqual(reader.take(channel).status,"NO_SAMPLE" if extra==1 else "DELIVERED")
                    self.conservation(owner)

    def test_bad_relation_future_range_and_types(self):
        for window in (
            replace(interval(),relation="QUALIFIED"),replace(interval(),relation="UNKNOWN"),
            replace(interval(),lower_den=0),replace(interval(),upper_den=True),
            replace(interval(),lower_num=101),replace(interval(),upper_num=101),
            replace(interval(),upper_num=MAX_COUNTER),replace(interval(),lower_num=99),
            replace(interval(),lower_num=True),replace(interval(),upper_den=10**9+1),
        ):
            with self.subTest(window=window):
                owner,reader,channel,_=lab()
                self.assertEqual(reserve(owner,window=window).status,"TEMPORAL_REFUSED")
                self.assertEqual(reserve(owner).status,"ORDER_REFUSED")
                self.no_bytes(reader.take(channel),"NO_SAMPLE")
                self.conservation(owner)

    def test_foreign_relation_and_ticket_no_current_poison(self):
        owner,reader,channel,authority=lab()
        other=replace(SCOPE,generation="other-generation")
        self.assertEqual(reserve(owner,window=interval(scope=other)).status,"RESERVATION_REFUSED")
        ticket=reserve(owner).ticket
        a,b=halves(scope=other)
        self.assertEqual(owner.submit_source(ticket,a),"FOREIGN_SCOPE")
        self.assertEqual(owner.submit_receiver(ticket,b,accepted_ns=START),"FOREIGN_SCOPE")
        a,b=halves()
        self.assertEqual(owner.submit_source(ticket,a),"PENDING")
        self.assertEqual(owner.submit_receiver(ticket,b,accepted_ns=START),"ENQUEUED")
        self.assertEqual(reader.take(channel).status,"DELIVERED")
        self.conservation(owner)

    def test_missing_ack_exclusive_association_deadline_and_late(self):
        owner,reader,channel,_=lab(timeout=10)
        a,b=halves()
        ticket=reserve(owner).ticket
        owner.submit_source(ticket,replace(a,ack_status=0))
        owner.submit_receiver(ticket,b,accepted_ns=START)
        self.assertTrue(owner.advance(START+9))
        self.no_bytes(reader.take(channel),"NO_SAMPLE")
        self.assertTrue(owner.advance(START+10))
        self.assertEqual(owner.stats().association_expired,1)
        self.assertEqual(owner.acknowledge(ticket,b.body_sha256),"STALE_TICKET")
        self.assertEqual(reserve(owner).status,"ORDER_REFUSED")
        self.assertEqual(offer(owner,2,accepted=START+10),"ENQUEUED")
        r=reader.take(channel)
        self.assertEqual(r.pair.sequence,2)
        self.assertGreater(r.continuity.loss_epoch,0)
        self.assertEqual(r.continuity.acquisition_coverage,"UNKNOWN")
        self.conservation(owner)

    def test_delayed_receiver_acceptance_tightens_join_deadline(self):
        owner,reader,channel,_=lab(timeout=10)
        owner.advance(START+10)
        a,b=halves()
        t=reserve(owner).ticket
        owner.submit_source(t,a)
        self.assertEqual(owner.submit_receiver(t,b,accepted_ns=START),"ASSOCIATION_EXPIRED")
        self.assertEqual(owner.stats().association_expired,1)
        self.assertEqual(owner.stats().accepted_halves,1)
        self.assertEqual(owner.acknowledge(t,b.body_sha256),"STALE_TICKET")
        self.no_bytes(reader.take(channel),"NO_SAMPLE")
        self.conservation(owner)

    def test_ordered_promotion_after_earlier_missing_half(self):
        owner,reader,channel,_=lab(timeout=10)
        t1=reserve(owner).ticket
        t2=reserve(owner,2).ticket
        a,b=halves(2)
        owner.submit_source(t2,a)
        owner.submit_receiver(t2,b,accepted_ns=START)
        self.assertEqual(owner.stats().pending_slots,2)
        self.no_bytes(reader.take(channel),"NO_SAMPLE")
        owner.advance(START+10)
        self.assertEqual(owner.stats().association_expired,1)
        self.assertEqual(reader.take(channel).pair.sequence,2)
        self.assertEqual(owner.submit_source(t1,halves()[0]),"STALE_TICKET")
        self.conservation(owner)

    def test_expired_sample_not_stream_and_no_restatement(self):
        owner,reader,channel,authority=lab()
        self.assertEqual(offer(owner),"ENQUEUED")
        self.assertTrue(refresh(owner,authority,START+FIXTURE_AGE_NS))
        self.assertEqual(owner.stats().sample_expired,1)
        self.no_bytes(reader.take(channel),"NO_SAMPLE")
        self.assertEqual(reserve(owner).status,"ORDER_REFUSED")
        self.assertEqual(reserve(owner,2).status,"TEMPORAL_REFUSED")
        self.assertFalse(owner.stats().terminal)
        self.conservation(owner)

    def test_released_expiry_is_uncertain_not_recalled(self):
        owner,reader,channel,authority=lab()
        offer(owner)
        r=reader.take(channel)
        self.assertFalse(refresh(owner,authority,START+FIXTURE_AGE_NS))
        self.no_bytes(reader.take(channel),"STREAM_LOST")
        self.assertEqual(owner.stats().terminal_reason,"IN_FLIGHT_EXPIRED")
        self.assertEqual(owner.stats().delivery_uncertain,1)
        self.assertIsNotNone(r.pair)
        self.assertEqual(owner.complete_transfer(r.transfer.ticket,arrival_ns=START).status,"STREAM_LOST")
        self.conservation(owner)

    def test_pending_expiry_capped_by_original_deadline(self):
        owner,reader,channel,authority=lab(timeout=FIXTURE_AGE_NS)
        tick=START+FIXTURE_AGE_NS-1
        self.assertTrue(refresh(owner,authority,tick))
        t=reserve(owner).ticket
        self.assertIsNotNone(t)
        self.assertTrue(owner.advance(tick+1))
        self.assertEqual(owner.stats().sample_expired,1)
        self.assertEqual(owner.acknowledge(t,"0"*64),"STALE_TICKET")
        self.conservation(owner)

    def test_mismatch_and_component_limit(self):
        for kind in ("digest","source","view","ordinal","unsafe","oversource","overview","sequence"):
            with self.subTest(kind=kind):
                owner,reader,channel,_=lab()
                a,b=halves()
                ticket=reserve(owner).ticket
                if kind=="digest":
                    owner.acknowledge(ticket,"0"*64)
                    self.assertEqual(owner.submit_source(ticket,a),"PAIR_REFUSED")
                elif kind=="oversource":
                    self.assertEqual(owner.submit_source(ticket,replace(a,body=b"x"*4097)),"PAIR_REFUSED")
                elif kind=="overview":
                    self.assertEqual(owner.submit_receiver(ticket,replace(b,normalized=b"x"*4097),
                                                           accepted_ns=START),"PAIR_REFUSED")
                else:
                    if kind=="source":
                        a=replace(a,body=a.body+b" ")
                    if kind=="view":
                        b=replace(b,normalized=b.normalized+b" ")
                    if kind=="ordinal":
                        b=replace(b,ordinal=2)
                    if kind=="unsafe":
                        b=change_view(b,decision_eligible=True)
                    if kind=="sequence":
                        a,b=halves(2,1)
                    owner.submit_source(ticket,a)
                    self.assertEqual(owner.submit_receiver(ticket,b,accepted_ns=START),"PAIR_REFUSED")
                self.no_bytes(reader.take(channel),"NO_SAMPLE")
                self.assertEqual(owner.stats().pair_refused,1)
                self.conservation(owner)

    def test_exact_duplicate_and_active_conflict_fence(self):
        owner,reader,channel,_=lab()
        a,b=halves()
        t=reserve(owner).ticket
        self.assertEqual(owner.submit_source(t,a),"PENDING")
        self.assertEqual(owner.submit_source(t,a),"DUPLICATE")
        self.assertEqual(owner.submit_receiver(t,b,accepted_ns=START),"ENQUEUED")
        self.assertEqual(owner.acknowledge(t,b.body_sha256),"DUPLICATE")
        self.assertEqual(owner.submit_receiver(t,b,accepted_ns=START),"DUPLICATE")
        self.assertEqual(owner.submit_source(t,replace(a,body=a.body+b" ")),"STREAM_LOST")
        self.no_bytes(reader.take(channel),"STREAM_LOST")
        self.assertEqual(owner.stats().terminal_reason,"ACTIVE_PAIR_CONFLICT")
        self.conservation(owner)

    def test_source_and_receiver_regression_fence(self):
        owner,reader,channel,_=lab()
        self.assertEqual(reserve(owner,2).status,"RESERVED")
        self.assertEqual(reserve(owner,1).status,"ORDER_REFUSED")
        self.assertEqual(reserve(owner,1,3).status,"STREAM_LOST")
        self.assertEqual(owner.stats().terminal_reason,"SOURCE_ORDER_REGRESSION")
        self.conservation(owner)
        owner,reader,channel,_=lab()
        owner.advance(START+2)
        t1,t2=reserve(owner).ticket,reserve(owner,2).ticket
        owner.submit_receiver(t2,halves(2)[1],accepted_ns=START)
        self.assertEqual(owner.submit_receiver(t1,halves()[1],accepted_ns=START+1),"STREAM_LOST")
        self.assertEqual(owner.stats().terminal_reason,"RECEIVER_ORDER_REGRESSION")
        self.conservation(owner)

    def test_temporal_regression_fence(self):
        owner,reader,channel,_=lab()
        owner.advance(START+10)
        self.assertEqual(reserve(owner,window=interval(START,START+1,START+2)).status,"RESERVED")
        self.assertEqual(reserve(owner,2,window=interval(START+1,START,START+2)).status,"STREAM_LOST")
        self.assertEqual(owner.stats().terminal_reason,"TEMPORAL_REGRESSION")
        self.conservation(owner)

    def test_reported_loss_distinct_from_observed_gaps(self):
        owner,reader,channel,_=lab()
        self.assertEqual(offer(owner,1),"ENQUEUED")
        self.assertEqual(owner.report_source_loss(4),"LOSS_RECORDED")
        self.assertEqual(offer(owner,4,ordinal=3),"ENQUEUED")
        first=reader.take(channel)
        self.assertEqual(first.continuity.reported_source_loss,4)
        self.assertEqual(first.continuity.ordinal_gaps,1)
        self.assertEqual(first.continuity.sequence_gaps,2)
        self.assertEqual(first.continuity.discarded_offers,0)
        self.assertEqual(first.continuity.acquisition_coverage,"UNKNOWN")
        self.assertEqual(owner.report_source_loss(True),"LOSS_REFUSED")
        self.conservation(owner)

    def test_600_attempts_then_601_fence(self):
        owner,reader,channel,_=lab()
        for seq in range(1,601):
            self.assertEqual(offer(owner,seq),"ENQUEUED")
            r=reader.take(channel)
            self.assertEqual(owner.complete_transfer(r.transfer.ticket,arrival_ns=START).status,
                             "CONSUMED_FIXTURE_ONLY")
        self.assertEqual(reserve(owner,601).status,"STREAM_LOST")
        self.assertEqual(owner.stats().attempted,600)
        self.assertEqual(owner.stats().completed,600)
        self.assertEqual(owner.stats().terminal_reason,"OFFER_BUDGET_EXHAUSTED")
        self.conservation(owner)

    def test_invalid_attempts_budget(self):
        owner,reader,channel,_=lab()
        for _ in range(600):
            self.assertEqual(owner.reserve(None,None,None).status,"RESERVATION_REFUSED")
        self.assertEqual(owner.reserve(None,None,None).status,"STREAM_LOST")
        self.conservation(owner)

    def test_foreign_endpoint_no_oracle_or_authority_callback(self):
        owner,reader,channel,authority=lab()
        blocked=reader.take(object())
        self.no_bytes(blocked,"BLOCKED")
        self.assertIsNone(blocked.continuity)
        self.assertEqual(authority.calls,0)
        offer(owner)
        n=authority.calls
        self.assertEqual(reader.take(object()),blocked)
        self.assertEqual(authority.calls,n)
        result=[]
        t=Thread(target=lambda:result.append(reader.take(channel)))
        t.start();t.join()
        self.assertEqual(result[0],blocked)
        self.assertEqual(authority.calls,n)
        owner.close()
        self.assertEqual(reader.take(object()),blocked)
        self.conservation(owner)

    def test_revocation_between_pre_and_post_take(self):
        owner,reader,channel,authority=lab()
        offer(owner)
        authority.script=[authority.current,replace(authority.current,sequence=2,state="REVOKED")]
        self.no_bytes(reader.take(channel),"STREAM_LOST")
        self.assertEqual(owner.stats().released,0)
        self.assertEqual(owner.stats().terminal_discarded,1)
        self.assertEqual(owner.stats().terminal_reason,"AUTHORITY_REVOKED")
        self.conservation(owner)

    def test_revocation_between_pre_and_post_completion(self):
        owner,reader,channel,authority=lab()
        offer(owner)
        r=reader.take(channel)
        authority.script=[authority.current,replace(authority.current,sequence=2,state="REVOKED")]
        self.assertEqual(owner.complete_transfer(r.transfer.ticket,arrival_ns=START).status,"STREAM_LOST")
        self.assertEqual(owner.stats().completed,0)
        self.assertEqual(owner.stats().delivery_uncertain,1)
        self.conservation(owner)

    def test_disconnect_before_and_after_release(self):
        for released in (False,True):
            with self.subTest(released=released):
                owner,reader,channel,_=lab()
                offer(owner)
                owner.prepare_transfer()
                if released:
                    r=reader.take(channel)
                owner.disconnect()
                self.no_bytes(reader.take(channel),"STREAM_LOST")
                self.assertEqual(owner.stats().delivery_uncertain,int(released))
                self.assertEqual(owner.stats().terminal_discarded,int(not released))
                if released:
                    self.assertEqual(owner.complete_transfer(r.transfer.ticket,arrival_ns=START).status,
                                     "STREAM_LOST")
                    self.assertIsNotNone(r.pair)
                self.conservation(owner)

    def test_restart_rejects_old_channel_ticket_and_completion(self):
        owner,reader,channel,_=lab()
        offer(owner)
        r=reader.take(channel)
        old=r.transfer.ticket
        for op in (copy.copy,copy.deepcopy,pickle.dumps):
            with self.assertRaises(TypeError):
                op(old)
        owner.disconnect()
        scope=replace(SCOPE,generation="gen-next")
        new,new_reader,new_channel,_=lab(scope=scope)
        self.no_bytes(new_reader.take(channel),"BLOCKED")
        self.no_bytes(reader.take(new_channel),"BLOCKED")
        self.assertEqual(new.complete_transfer(old,arrival_ns=START).status,"STALE_TICKET")
        self.assertEqual(new.acknowledge(old,"0"*64),"STALE_TICKET")
        self.assertEqual(offer(new,window=interval(scope=scope)),"ENQUEUED")
        result=new_reader.take(new_channel)
        self.assertEqual(result.pair.scope.generation,"gen-next")
        self.assertIsNot(result.transfer.ticket,old)
        self.conservation(new)

    def test_out_of_order_or_invalid_arrival_completion_terminal(self):
        for kind in ("order","future","before_release","type"):
            with self.subTest(kind=kind):
                owner,reader,channel,_=lab()
                offer(owner,1);offer(owner,2)
                r1,r2=reader.take(channel),reader.take(channel)
                t=r2.transfer.ticket if kind=="order" else r1.transfer.ticket
                arrival={"order":START,"future":START+1,"before_release":START-1,"type":True}[kind]
                self.assertEqual(owner.complete_transfer(t,arrival_ns=arrival).status,"STREAM_LOST")
                self.assertEqual(owner.stats().delivery_uncertain,2)
                self.conservation(owner)

    def test_currentness_during_silence_and_reentry(self):
        owner,reader,channel,authority=lab()
        t=reserve(owner).ticket
        self.assertFalse(owner.advance(START+MAX_PROJECTION_NS))
        self.assertEqual(owner.stats().terminal_reason,"AUTHORITY_STALE")
        self.assertEqual(owner.acknowledge(t,"0"*64),"STREAM_LOST")
        self.conservation(owner)
        owner,reader,channel,authority=lab()
        offer(owner)
        def reenter():
            self.no_bytes(reader.take(channel),"STREAM_LOST")
            return authority.current
        authority.script=[authority.current,reenter]
        self.no_bytes(reader.take(channel),"STREAM_LOST")
        self.assertEqual(owner.stats().terminal_reason,"AUTHORITY_REENTRY")
        self.conservation(owner)

    def test_80_interruption_scenarios(self):
        phases=("EMPTY_PENDING","HALF","QUEUED","STAGED","RELEASED")
        faults=("close","disconnect","loss","revoked","unknown","consent","clock","session")
        cases=0
        for phase in phases:
            for fault in faults:
                for extra in (False,True):
                    with self.subTest(phase=phase,fault=fault,extra=extra):
                        owner,reader,channel,authority=lab()
                        a,b=halves()
                        if phase in ("EMPTY_PENDING","HALF"):
                            ticket=reserve(owner).ticket
                            if phase=="HALF":
                                owner.submit_receiver(ticket,b,accepted_ns=START)
                        else:
                            offer(owner)
                            if phase=="STAGED":
                                owner.prepare_transfer()
                            if phase=="RELEASED":
                                ticket=reader.take(channel).transfer.ticket
                        if extra:
                            self.assertEqual(reserve(owner,2).status,"RESERVED")
                        if fault=="close": owner.close()
                        elif fault=="disconnect": owner.disconnect()
                        elif fault=="loss": owner.report_stream_loss()
                        elif fault=="clock": owner.advance(START-1)
                        elif fault=="session": owner.advance(END)
                        else:
                            if fault=="revoked":
                                authority.current=replace(authority.current,sequence=2,state="REVOKED")
                            elif fault=="unknown":
                                authority.current=None
                            else:
                                authority.current=replace(authority.current,sequence=2,payload_allowed=False)
                            owner.advance(START)
                        self.no_bytes(reader.take(channel),"STREAM_LOST")
                        s=owner.stats()
                        self.assertEqual(s.reserved_bytes,0)
                        self.assertEqual(s.retained_bytes,0)
                        self.assertEqual(s.delivery_uncertain,int(phase=="RELEASED"))
                        self.assertEqual(s.terminal_discarded,1+int(extra)-int(phase=="RELEASED"))
                        self.assertEqual(reserve(owner,3).status,"STREAM_LOST")
                        self.conservation(owner)
                        cases+=1
        self.assertEqual(cases,80)
        print("B2D interruption scenarios: 80")

    def test_45_saturation_compositions(self):
        cases=0
        for pending in range(9):
            for queued in range(9-pending):
                flight=8-pending-queued
                with self.subTest(pending=pending,queued=queued,flight=flight):
                    owner,reader,channel,_=lab()
                    seq=1
                    tickets=[]
                    for _ in range(flight):
                        self.assertEqual(offer(owner,seq,wide=True),"ENQUEUED")
                        tickets.append(reader.take(channel).transfer.ticket)
                        seq+=1
                    for _ in range(queued):
                        self.assertEqual(offer(owner,seq,wide=True),"ENQUEUED")
                        seq+=1
                    for _ in range(pending):
                        t=reserve(owner,seq).ticket
                        a,_=halves(seq,wide=True)
                        owner.submit_source(t,replace(a,ack_status=0))
                        seq+=1
                    s=owner.stats()
                    self.assertEqual((s.pending_slots,s.queued,s.in_flight_slots),(pending,queued,flight))
                    self.assertEqual(s.reserved_bytes,65536)
                    self.assertEqual(s.retained_bytes,(queued+flight)*8192+pending*4096)
                    self.assertEqual(reserve(owner,9).status,"OVERFLOW_DROPPED")
                    self.assertEqual(owner.stats().overflow,1)
                    self.conservation(owner)
                    for t in tickets:
                        self.assertEqual(owner.complete_transfer(t,arrival_ns=START).status,
                                         "CONSUMED_FIXTURE_ONLY")
                    owner.close()
                    self.conservation(owner)
                    cases+=1
        self.assertEqual(cases,45)
        print("B2D saturation compositions: 45")

    def test_720_serialized_interleavings(self):
        cases=0
        a1,b1=halves(1);a2,b2=halves(2)
        inputs=((a1,b1),(a2,b2))
        for order in permutations(range(6)):
            with self.subTest(order=order):
                owner,reader,channel,_=lab()
                tickets=[reserve(owner,1).ticket,reserve(owner,2).ticket]
                seen=[]
                for event in order:
                    index,kind=divmod(event,3)
                    a,b=inputs[index]
                    t=tickets[index]
                    if kind==0: owner.submit_source(t,replace(a,ack_status=0))
                    elif kind==1: owner.submit_receiver(t,b,accepted_ns=START)
                    else: owner.acknowledge(t,b.body_sha256)
                    while True:
                        r=reader.take(channel)
                        if r.status=="NO_SAMPLE":
                            break
                        self.assertEqual(r.status,"DELIVERED")
                        seen.append(r.pair.sequence)
                        self.assertEqual(owner.complete_transfer(r.transfer.ticket,arrival_ns=START).status,
                                         "CONSUMED_FIXTURE_ONLY")
                    self.conservation(owner)
                self.assertEqual(seen,[1,2])
                self.assertEqual(owner.stats().completed,2)
                self.assertEqual(owner.stats().notice.loss_epoch,0)
                cases+=1
        self.assertEqual(cases,720)
        print("B2D serialized event permutations: 720")
