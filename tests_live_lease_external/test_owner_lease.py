"""B.2C fixture enforcement over actual pinned B.2A Console router pairs."""
from dataclasses import replace
import unittest

from test_live_pairing import upload, raw
from test_owner_pairing import case, execute, halves
from test_live_lease import guarded, START


class ActualRouteLeaseTests(unittest.TestCase):
    def test_exact_accepted_pair_released_only_after_independent_checks(self):
        owner,reader,channel,authority=guarded()
        body=b" "+raw(upload())+b" "
        accepted=execute([case(body)])[0]
        self.assertEqual(accepted["status"],202)
        self.assertEqual(owner.offer(*halves(body,accepted)),"ENQUEUED")
        before=authority.calls
        result=reader.take(channel)
        self.assertEqual(authority.calls-before,2)
        self.assertEqual(result.status,"DELIVERED")
        self.assertTrue(result.lease_checked_fixture)
        self.assertFalse(result.grants_authority or result.clock_qualified or result.decision_eligible)
        self.assertEqual(result.pair.original,body)
        self.assertEqual(result.pair.normalized,accepted["normalized"].encode())
        self.assertEqual(result.pair.original_receipt_ns,START)

    def test_accepted_console_pair_does_not_override_denial(self):
        owner,reader,channel,authority=guarded()
        body=raw(upload())
        accepted=execute([case(body)])[0]
        self.assertEqual(accepted["status"],202)
        authority.current=replace(authority.current,state="DENIED")
        self.assertEqual(owner.offer(*halves(body,accepted)),"STREAM_LOST")
        result=reader.take(channel)
        self.assertEqual(result.status,"STREAM_LOST")
        self.assertIsNone(result.pair)
        self.assertEqual(owner.stats().delivered,0)

    def test_revocation_after_precheck_purges_actual_queued_pair(self):
        owner,reader,channel,authority=guarded()
        body=raw(upload())
        accepted=execute([case(body)])[0]
        self.assertEqual(accepted["status"],202)
        self.assertEqual(owner.offer(*halves(body,accepted)),"ENQUEUED")
        authority.script=[authority.current,replace(authority.current,sequence=2,state="REVOKED")]
        result=reader.take(channel)
        self.assertEqual(result.status,"STREAM_LOST")
        self.assertIsNone(result.pair)
        self.assertEqual(owner.stats().terminal_discarded,1)
        self.assertEqual(owner.stats().delivered,0)
        self.assertEqual(owner.stats().retained_bytes,0)
