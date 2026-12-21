from dataclasses import replace
from hashlib import sha256
import copy
import pickle
from threading import Thread
import unittest

from reality_ingress.live_delivery import (
    BoundedDeliveryLab, FixtureRecipient, MAX_SLOTS, MAX_RETAINED_BYTES,
    MAX_OFFERS, FIXTURE_AGE_NS, SESSION_NS,
)
from reality_ingress.live_pairing import MAX_COUNTER
from test_live_pairing import SCOPE, fixture, change_view

RECIPIENT = FixtureRecipient("runtime-fixture", "consumer-fixture")


def lab(scope=SCOPE, start=100):
    owner = BoundedDeliveryLab(scope, RECIPIENT, start_ns=start, fixture_only=True)
    reader, channel = owner.endpoint()
    return owner, reader, channel


def wide_pair(seq, ordinal=None, receipt=100):
    a,b = fixture(seq, seq if ordinal is None else ordinal, receipt)
    body = a.body + b" " * (4096-len(a.body))
    view = b.normalized + b" " * (4096-len(b.normalized))
    return (replace(a,body=body),
            replace(b,body_size=len(body),body_sha256=sha256(body).hexdigest(),
                    normalized=view,normalized_sha256=sha256(view).hexdigest()))


class DeliveryTests(unittest.TestCase):
    def assert_no_payload(self,result,status):
        self.assertEqual(result.status,status)
        self.assertIsNone(result.pair)
        self.assertFalse(result.grants_authority or result.clock_qualified
                         or result.decision_eligible or result.actuation_enabled)

    def conservation(self, owner):
        s=owner.stats()
        self.assertEqual(s.attempted,s.refused+s.paired)
        self.assertEqual(s.paired,s.enqueued+s.overflow+s.age_refused)
        self.assertEqual(s.enqueued,s.queued+s.delivered+s.expired+s.terminal_discarded)
        self.assertLessEqual(s.queued+s.pending_slots+s.in_flight_slots,MAX_SLOTS)
        self.assertLessEqual(s.retained_bytes,MAX_RETAINED_BYTES)
        self.assertLessEqual(s.accepted_offers,s.attempted)

    def test_explicit_synthetic_mode_and_recipient(self):
        for value in (False, None, 1, "true"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                BoundedDeliveryLab(SCOPE,RECIPIENT,start_ns=100,fixture_only=value)
        for recipient in (None, FixtureRecipient("x","y","status.read"),
                          FixtureRecipient("","y"), FixtureRecipient("x","z"*129)):
            with self.subTest(recipient=recipient), self.assertRaises(ValueError):
                BoundedDeliveryLab(SCOPE,recipient,start_ns=100,fixture_only=True)

    def test_empty_and_exact_delivery(self):
        owner,reader,channel=lab()
        self.assert_no_payload(reader.take(channel),"NO_SAMPLE")
        a,b=fixture()
        self.assertEqual(owner.offer(a,b),"ENQUEUED")
        result=reader.take(channel)
        self.assertEqual(result.status,"DELIVERED")
        self.assertEqual(result.presentation,"SYNTHETIC_LAB")
        self.assertFalse(result.identity_verified or result.clock_qualified
                         or result.grants_authority or result.decision_eligible)
        self.assertEqual(result.pair.original,a.body)
        self.assertEqual(result.pair.normalized,b.normalized)
        self.assertEqual(result.pair.body_sha256,b.body_sha256)
        self.assertEqual(result.pair.normalized_sha256,b.normalized_sha256)
        self.assertEqual((result.pair.scope,result.pair.sequence,result.pair.ordinal,
                          result.pair.original_receipt_ns),(SCOPE,1,1,100))
        self.assert_no_payload(reader.take(channel),"NO_SAMPLE")
        self.conservation(owner)

    def test_foreign_channel_does_not_observe_state(self):
        owner,reader,channel=lab()
        other,_,foreign=lab()
        initial=reader.take(foreign)
        self.assert_no_payload(initial,"BLOCKED")
        owner.offer(*fixture())
        self.assertEqual(reader.take(foreign),initial)
        self.assertEqual(reader.take(object()),initial)
        self.assertEqual(reader.take(None),initial)
        self.assertEqual(reader.take("channel"),initial)
        self.assertEqual(owner.stats().queued,1)
        owner.close()
        self.assertEqual(reader.take(foreign),initial)
        self.assert_no_payload(reader.take(channel),"STREAM_LOST")
        self.conservation(owner)

    def test_endpoint_and_channel_not_copyable_or_serializable(self):
        owner,reader,channel=lab()
        for value in (owner,reader,channel):
            for op in (copy.copy,copy.deepcopy,pickle.dumps):
                with self.subTest(op=op),self.assertRaises(TypeError):
                    op(value)
        self.assertIs(owner.endpoint()[0],reader)
        self.assertIs(owner.endpoint()[1],channel)

    def test_no_consumer_scope_or_clock_arguments(self):
        owner,reader,channel=lab()
        for kwargs in ({"source":"x"},{"purpose":"cognition"},{"now_ns":100},
                       {"grant":True},{"path":"/tmp/x"}):
            with self.subTest(kwargs=kwargs),self.assertRaises(TypeError):
                reader.take(channel,**kwargs)
        self.assertFalse(hasattr(reader,"offer"))
        self.assertFalse(hasattr(reader,"stats"))
        self.assertFalse(hasattr(reader,"advance"))

    def test_partial_not_retained_and_lost_ack_consumes_ordinal(self):
        owner,reader,channel=lab()
        a,b=fixture()
        self.assertEqual(owner.offer(None,b),"PAIR_REFUSED")
        self.assertEqual(owner.offer(a,b),"PAIR_REFUSED")
        self.assertEqual(owner.offer(a,None),"PAIR_REFUSED")
        self.assertEqual(owner.stats().accepted_offers,2)
        self.assertEqual(owner.stats().pending_slots,0)
        self.assert_no_payload(reader.take(channel),"NO_SAMPLE")
        a,b=fixture(2,2)
        self.assertEqual(owner.offer(replace(a,ack_status=0),b),"PAIR_REFUSED")
        self.assertEqual(owner.offer(a,b),"PAIR_REFUSED")
        self.assertEqual(owner.offer(*fixture(3,3)),"ENQUEUED")
        self.assertEqual(reader.take(channel).pair.sequence,3)
        self.conservation(owner)

    def test_reuse_actual_pairing_gate(self):
        owner,reader,channel=lab()
        a,b=fixture()
        self.assertEqual(owner.offer(a,replace(b,body_sha256="0"*64)),"PAIR_REFUSED")
        a,b=fixture(2,2)
        self.assertEqual(owner.offer(a,change_view(b,decision_eligible=True)),"PAIR_REFUSED")
        a,b=fixture(3,3)
        self.assertEqual(owner.offer(replace(a,body=a.body+b" "),b),"PAIR_REFUSED")
        self.assert_no_payload(reader.take(channel),"NO_SAMPLE")
        self.conservation(owner)

    def test_foreign_generation_does_not_consume_current_ordinal(self):
        owner,reader,channel=lab()
        a,b=fixture(1,1)
        foreign=replace(SCOPE,generation="other")
        self.assertEqual(owner.offer(replace(a,scope=foreign),replace(b,scope=foreign,ordinal=900)),
                         "PAIR_REFUSED")
        self.assertEqual(owner.offer(a,b),"ENQUEUED")
        self.assertEqual(reader.take(channel).pair.ordinal,1)

    def test_order_and_duplicate(self):
        owner,reader,channel=lab()
        self.assertEqual(owner.offer(*fixture(2,2)),"ENQUEUED")
        self.assertEqual(owner.offer(*fixture(1,1)),"PAIR_REFUSED")
        self.assertEqual(owner.offer(*fixture(2,3)),"PAIR_REFUSED")
        self.assertEqual(owner.offer(*fixture(3,4)),"ENQUEUED")
        self.assertEqual([reader.take(channel).pair.sequence for _ in range(2)],[2,3])
        self.assert_no_payload(reader.take(channel),"NO_SAMPLE")
        self.conservation(owner)

    def test_eight_slots_exact_byte_budget_and_ninth_drops(self):
        owner,reader,channel=lab()
        for seq in range(1,9):
            self.assertEqual(owner.offer(*wide_pair(seq)),"ENQUEUED")
        s=owner.stats()
        self.assertEqual((s.queued,s.retained_bytes),(8,65536))
        self.assertEqual((s.high_water_slots,s.high_water_bytes),(8,65536))
        self.assertEqual(owner.offer(*wide_pair(9)),"OVERFLOW_DROPPED")
        self.assertEqual(owner.stats().accepted_offers,9)
        self.assertEqual(owner.stats().overflow,1)
        self.assertEqual(reader.take(channel).pair.sequence,1)
        self.assertEqual(owner.offer(*wide_pair(9)),"PAIR_REFUSED")
        self.assertEqual(owner.offer(*wide_pair(10)),"ENQUEUED")
        self.assertEqual([reader.take(channel).pair.sequence for _ in range(8)],
                         [2,3,4,5,6,7,8,10])
        self.assertEqual(owner.stats().retained_bytes,0)
        self.conservation(owner)

    def test_record_limit_before_retention(self):
        owner,reader,channel=lab()
        a,b=wide_pair(1)
        self.assertEqual(owner.offer(replace(a,body=a.body+b" "),b),"PAIR_REFUSED")
        a,b=wide_pair(2)
        self.assertEqual(owner.offer(a,replace(b,normalized=b.normalized+b" ")),"PAIR_REFUSED")
        self.assertEqual(owner.stats().retained_bytes,0)
        self.assert_no_payload(reader.take(channel),"NO_SAMPLE")
        self.conservation(owner)

    def test_future_and_pre_session_refused(self):
        owner,reader,channel=lab()
        self.assertEqual(owner.offer(*fixture(1,1,99)),"FIXTURE_AGE_REFUSED")
        self.assertEqual(owner.offer(*fixture(2,2,101)),"FIXTURE_AGE_REFUSED")
        self.assert_no_payload(reader.take(channel),"NO_SAMPLE")
        owner.advance(101)
        self.assertEqual(owner.offer(*fixture(3,3,101)),"ENQUEUED")
        self.assertEqual(reader.take(channel).pair.sequence,3)
        self.conservation(owner)

    def test_exclusive_age_and_no_restamping(self):
        owner,reader,channel=lab()
        owner.advance(100+FIXTURE_AGE_NS-1)
        self.assertEqual(owner.offer(*fixture(1,1)),"ENQUEUED")
        self.assertEqual(reader.take(channel).pair.original_receipt_ns,100)
        self.assertEqual(owner.offer(*fixture(2,2)),"ENQUEUED")
        owner.advance(100+FIXTURE_AGE_NS)
        self.assert_no_payload(reader.take(channel),"NO_SAMPLE")
        self.assertEqual(owner.stats().expired,1)
        self.assertEqual(owner.offer(*fixture(3,3)),"FIXTURE_AGE_REFUSED")
        self.assertEqual(owner.stats().age_refused,1)
        self.conservation(owner)

    def test_expiry_frees_capacity(self):
        owner,reader,channel=lab()
        for seq in range(1,9):
            owner.offer(*wide_pair(seq))
        owner.advance(100+FIXTURE_AGE_NS)
        self.assertEqual(owner.stats().expired,8)
        self.assertEqual(owner.stats().retained_bytes,0)
        self.assertEqual(owner.offer(*fixture(9,9,100+FIXTURE_AGE_NS)),"ENQUEUED")
        self.assertEqual(reader.take(channel).pair.sequence,9)
        self.conservation(owner)

    def test_session_deadline_even_during_silence(self):
        owner,reader,channel=lab()
        owner.advance(100+SESSION_NS-1)
        self.assertEqual(owner.offer(*fixture(1,1,100+SESSION_NS-1)),"ENQUEUED")
        self.assertFalse(owner.advance(100+SESSION_NS))
        self.assertEqual(owner.stats().terminal_reason,"FIXTURE_SESSION_EXPIRED")
        self.assertEqual(owner.stats().terminal_discarded,1)
        self.assert_no_payload(reader.take(channel),"STREAM_LOST")
        self.assertFalse(owner.advance(100+SESSION_NS+1))
        self.assertEqual(owner.offer(*fixture(2,2)),"STREAM_LOST")
        self.conservation(owner)

    def test_owner_close_is_terminal_and_idempotent(self):
        owner,reader,channel=lab()
        owner.offer(*fixture())
        owner.close()
        owner.close()
        self.assertEqual(owner.stats().terminal_discarded,1)
        self.assertEqual(owner.stats().retained_bytes,0)
        self.assert_no_payload(reader.take(channel),"STREAM_LOST")
        fresh,new_reader,new_channel=lab()
        self.assert_no_payload(new_reader.take(channel),"BLOCKED")
        self.assert_no_payload(reader.take(new_channel),"BLOCKED")
        self.conservation(owner)

    def test_regression_and_invalid_clock_fail_closed(self):
        for tick in (99, True, None, MAX_COUNTER+1, 100.0):
            with self.subTest(tick=tick):
                owner,reader,channel=lab()
                owner.offer(*fixture())
                self.assertFalse(owner.advance(tick))
                self.assertEqual(owner.stats().terminal_reason,"INVALID_FIXTURE_CLOCK")
                self.assert_no_payload(reader.take(channel),"STREAM_LOST")
                self.conservation(owner)

    def test_checked_native_u64_session_arithmetic(self):
        with self.assertRaises(ValueError):
            lab(start=MAX_COUNTER-SESSION_NS+1)
        owner,reader,channel=lab(start=MAX_COUNTER-SESSION_NS)
        owner.advance(MAX_COUNTER-1)
        self.assertEqual(owner.offer(*fixture(1,1,MAX_COUNTER-1)),"ENQUEUED")
        self.assertEqual(reader.take(channel).pair.original_receipt_ns,MAX_COUNTER-1)
        self.assertFalse(owner.advance(MAX_COUNTER))
        self.assert_no_payload(reader.take(channel),"STREAM_LOST")
        self.conservation(owner)

    def test_six_hundred_then_601_fences_and_purges(self):
        owner,reader,channel=lab()
        for seq in range(1,MAX_OFFERS+1):
            self.assertEqual(owner.offer(*fixture(seq,seq)),"ENQUEUED")
            if seq<MAX_OFFERS:
                self.assertEqual(reader.take(channel).pair.sequence,seq)
        self.assertEqual(owner.stats().attempted,600)
        self.assertEqual(owner.stats().accepted_offers,600)
        self.assertEqual(owner.offer(*fixture(601,601)),"STREAM_LOST")
        self.assertEqual(owner.stats().terminal_reason,"OFFER_BUDGET_EXHAUSTED")
        self.assertEqual(owner.stats().terminal_discarded,1)
        self.assert_no_payload(reader.take(channel),"STREAM_LOST")
        self.assertEqual(owner.stats().attempted,600)
        self.conservation(owner)

    def test_invalid_attempts_have_same_finite_budget(self):
        owner,reader,channel=lab()
        for _ in range(MAX_OFFERS):
            self.assertEqual(owner.offer(None,None),"PAIR_REFUSED")
        self.assertEqual(owner.stats().accepted_offers,0)
        self.assertEqual(owner.offer(None,None),"STREAM_LOST")
        self.assert_no_payload(reader.take(channel),"STREAM_LOST")
        self.conservation(owner)

    def test_foreign_thread_cannot_read_or_change_owner(self):
        owner,reader,channel=lab()
        owner.offer(*fixture())
        results=[]
        errors=[]
        def foreign():
            results.append(reader.take(channel))
            for fn in (owner.close,owner.stats,owner.endpoint,lambda:owner.advance(101),
                       lambda:owner.offer(*fixture(2,2))):
                try:
                    fn()
                except RuntimeError as err:
                    errors.append(str(err))
        t=Thread(target=foreign)
        t.start()
        t.join()
        self.assert_no_payload(results[0],"BLOCKED")
        self.assertEqual(len(errors),5)
        self.assertEqual(owner.stats().queued,1)
        self.assertEqual(reader.take(channel).pair.sequence,1)
        self.conservation(owner)

    def test_diagnostics_and_repr_do_not_print_raw_data(self):
        owner,reader,channel=lab()
        a,b=fixture()
        owner.offer(a,b)
        result=reader.take(channel)
        for value in (repr(result),repr(result.pair),repr(owner.stats()),repr(channel)):
            self.assertNotIn(a.body.decode(),value)
            self.assertNotIn(b.normalized.decode(),value)
            self.assertNotIn(b.body_sha256,value)
