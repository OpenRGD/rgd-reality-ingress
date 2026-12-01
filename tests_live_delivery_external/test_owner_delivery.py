"""B.2B delivery on the exact existing B.2A actual-Console probe.
Public synthetic fixture only; no private encoder/source or operational hook.
"""
import json
import unittest

from reality_ingress.live_delivery import BoundedDeliveryLab, FixtureRecipient
from test_live_pairing import SCOPE, upload, raw
from test_owner_pairing import case, execute, halves

RECIPIENT = FixtureRecipient("runtime-route-fixture", "consumer-route-fixture")


def lab():
    owner = BoundedDeliveryLab(SCOPE, RECIPIENT, start_ns=100, fixture_only=True)
    reader, channel = owner.endpoint()
    return owner, reader, channel


class ActualRouteDeliveryTests(unittest.TestCase):
    def test_exact_owner_view_not_reserialized(self):
        owner, reader, channel = lab()
        body = b" " + raw(upload()) + b" "
        acceptance = execute([case(body)])[0]
        self.assertEqual(acceptance["status"], 202)
        self.assertEqual(owner.offer(*halves(body, acceptance)), "ENQUEUED")
        result = reader.take(channel)
        self.assertEqual(result.status, "DELIVERED")
        self.assertEqual(result.pair.original, body)
        self.assertEqual(result.pair.normalized, acceptance["normalized"].encode())
        self.assertEqual(result.pair.original_receipt_ns, 100)
        self.assertEqual(json.loads(result.pair.normalized)["console_received_at"],
                         json.loads(acceptance["normalized"])["console_received_at"])
        self.assertFalse(result.clock_qualified or result.grants_authority
                         or result.decision_eligible)
        self.assertEqual(reader.take(channel).status, "NO_SAMPLE")

    def test_lost_ack_and_next_accepted_pair(self):
        owner, reader, channel = lab()
        body1,body2 = raw(upload(1,100)),raw(upload(2,101))
        results = execute([case(body1),case(body2)])
        self.assertEqual([x["status"] for x in results],[202,202])
        self.assertEqual(owner.offer(*halves(body1,results[0],ack=0)), "PAIR_REFUSED")
        self.assertEqual(reader.take(channel).status, "NO_SAMPLE")
        self.assertEqual(owner.offer(*halves(body1,results[0])), "PAIR_REFUSED")
        owner.advance(101)
        self.assertEqual(owner.offer(*halves(body2,results[1])), "ENQUEUED")
        self.assertEqual(reader.take(channel).pair.sequence,2)
        self.assertEqual(owner.stats().accepted_offers,3)
        self.assertEqual(owner.stats().refused,2)

    def test_actual_accepted_overflow_is_not_receiver_backpressure(self):
        owner, reader, channel = lab()
        bodies = [raw(upload(seq,100)) for seq in range(1,11)]
        results = execute([case(body) for body in bodies])
        self.assertEqual([x["status"] for x in results], [202]*10)
        for body,result in zip(bodies[:8],results[:8]):
            self.assertEqual(owner.offer(*halves(body,result)), "ENQUEUED")
        self.assertEqual(owner.offer(*halves(bodies[8],results[8])), "OVERFLOW_DROPPED")
        self.assertEqual(reader.take(channel).pair.sequence,1)
        self.assertEqual(owner.offer(*halves(bodies[9],results[9])), "ENQUEUED")
        self.assertEqual([reader.take(channel).pair.sequence for _ in range(8)],
                         [2,3,4,5,6,7,8,10])
        self.assertEqual(owner.stats().accepted_offers,10)
        self.assertEqual(owner.stats().overflow,1)
        self.assertEqual(owner.stats().retained_bytes,0)
