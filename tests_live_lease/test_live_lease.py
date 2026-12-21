"""Independent synthetic fixture authority tests at the actual B.2B port."""
from dataclasses import replace
import copy
import pickle
from threading import Thread
import unittest

from reality_ingress.live_delivery import (
    BoundedDeliveryLab, FixtureRecipient, FIXTURE_AGE_NS, SESSION_NS,
)
from reality_ingress.live_lease import (
    FixtureLeaseBinding, FixtureCurrentProjection, FixtureLeaseGate,
    FIXTURE_AUDIENCE, MAX_PROJECTION_NS,
)
from reality_ingress.live_pairing import MAX_COUNTER
from test_live_pairing import SCOPE, fixture

START = 100
RECIPIENT = FixtureRecipient("runtime-lease-fixture", "consumer-lease-fixture")
END = START + SESSION_NS


def binding(**changes):
    b = FixtureLeaseBinding(
        SCOPE, RECIPIENT.runtime_id, RECIPIENT.session_id, FIXTURE_AUDIENCE,
        "cognition", "fixture-authority", "fixture-issuer", "fixture-subject",
        "policy-v1", "fixture-lease", "fixture-fence", "fixture-consent",
        START, END, START, END,
    )
    return replace(b, **changes)


def projection(b, **changes):
    return replace(FixtureCurrentProjection(b, 1, START, START+MAX_PROJECTION_NS,
                                            "ALLOW_FIXTURE", True, True), **changes)


class IndependentFixtureOwner:
    """Test driver, not an issuer or production provider."""
    def __init__(self, b):
        self.current = projection(b)
        self.calls = 0
        self.script = []

    def read(self):
        self.calls += 1
        value = self.script.pop(0) if self.script else self.current
        if isinstance(value, BaseException):
            raise value
        return value() if callable(value) else value


def guarded(b=None, source=None):
    b = binding() if b is None else b
    source = IndependentFixtureOwner(b) if source is None else source
    gate = FixtureLeaseGate(b, source.read)
    owner = BoundedDeliveryLab(SCOPE, RECIPIENT, start_ns=START, fixture_only=True,
                               authority_mode="B2C_FIXTURE", lease_gate=gate)
    reader, channel = owner.endpoint()
    return owner, reader, channel, source


class LeaseTests(unittest.TestCase):
    def assert_lost(self, owner, reader, channel, reason):
        result = reader.take(channel)
        self.assertEqual(result.status, "STREAM_LOST")
        self.assertIsNone(result.pair)
        self.assertFalse(result.lease_checked_fixture)
        self.assertEqual(owner.stats().terminal_reason, reason)
        self.assertEqual(owner.stats().queued, 0)
        self.assertEqual(owner.stats().retained_bytes, 0)

    def test_explicit_mode_no_silent_fallback(self):
        for mode, gate in (("B2C_FIXTURE", None), ("B2B_FIXTURE", object()),
                           ("OPERATIONAL", None), (True,None)):
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                BoundedDeliveryLab(SCOPE, RECIPIENT, start_ns=START, fixture_only=True,
                                   authority_mode=mode, lease_gate=gate)
        b = binding()
        with self.assertRaises(ValueError):
            BoundedDeliveryLab(SCOPE, RECIPIENT, start_ns=START, fixture_only=True,
                               lease_gate=FixtureLeaseGate(b,lambda:projection(b)))
        historical=BoundedDeliveryLab(SCOPE,RECIPIENT,start_ns=START,fixture_only=True)
        reader,channel=historical.endpoint()
        historical.offer(*fixture())
        self.assertFalse(reader.take(channel).lease_checked_fixture)

    def test_exact_independent_binding_on_attach(self):
        for b in (binding(runtime_id="foreign-runtime"),
                  binding(recipient_session_id="foreign-session"),
                  binding(scope=replace(SCOPE,generation="other-generation")),
                  binding(scope=replace(SCOPE,source_id="other-source")),
                  binding(not_before_ns=START+1), binding(expires_ns=END+1),
                  binding(consent_from_ns=START+1), binding(consent_until_ns=END+1)):
            with self.subTest(b=b), self.assertRaises(ValueError):
                guarded(b)

    def test_binding_types_and_wrong_audience(self):
        for changes in (dict(audience="status.read"),dict(purpose="telemetry"),
                        dict(principal_issuer=""),dict(lease_id="x"*129),
                        dict(expires_ns=True),dict(consent_until_ns=MAX_COUNTER+1)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                FixtureLeaseGate(binding(**changes),lambda:None)

    def test_gate_single_attachment_and_no_copy(self):
        b=binding()
        gate=FixtureLeaseGate(b,lambda:projection(b))
        for op in (copy.copy,copy.deepcopy,pickle.dumps):
            with self.subTest(op=op),self.assertRaises(TypeError):
                op(gate)
        BoundedDeliveryLab(SCOPE, RECIPIENT,start_ns=START,fixture_only=True,
                           authority_mode="B2C_FIXTURE",lease_gate=gate)
        with self.assertRaises(ValueError):
            BoundedDeliveryLab(SCOPE, RECIPIENT,start_ns=START,fixture_only=True,
                               authority_mode="B2C_FIXTURE",lease_gate=gate)

    def test_success_preserves_bytes_and_checks_twice(self):
        owner,reader,channel,source=guarded()
        a,b=fixture()
        self.assertEqual(owner.offer(a,b),"ENQUEUED")
        before=source.calls
        r=reader.take(channel)
        self.assertEqual(source.calls-before,2)
        self.assertEqual(r.status,"DELIVERED")
        self.assertEqual(r.pair.original,a.body)
        self.assertEqual(r.pair.normalized,b.normalized)
        self.assertEqual(r.pair.original_receipt_ns,START)
        self.assertTrue(r.lease_checked_fixture)
        self.assertFalse(r.identity_verified or r.clock_qualified or
                         r.decision_eligible or r.grants_authority or r.actuation_enabled)
        self.assertEqual(owner.stats().delivered,1)

    def test_unknown_channel_no_callback_or_oracle(self):
        owner,reader,channel,source=guarded()
        initial=reader.take(object())
        self.assertEqual(initial.status,"BLOCKED")
        self.assertEqual(source.calls,0)
        owner.offer(*fixture())
        calls=source.calls
        self.assertEqual(reader.take(object()),initial)
        self.assertEqual(source.calls,calls)
        owner.close()
        self.assertEqual(reader.take(object()),initial)
        self.assertEqual(source.calls,calls)

    def test_missing_current_is_unknown_not_revocation(self):
        owner,reader,channel,source=guarded()
        source.current=None
        self.assertEqual(owner.offer(*fixture()),"STREAM_LOST")
        self.assert_lost(owner,reader,channel,"AUTHORITY_UNKNOWN")
        source.current=projection(binding())
        self.assertEqual(owner.offer(*fixture()),"STREAM_LOST")

    def test_distinct_negative_states(self):
        for state,reason in (("UNKNOWN","AUTHORITY_UNKNOWN"),("DENIED","AUTHORITY_DENIED"),
                             ("REVOKED","AUTHORITY_REVOKED")):
            with self.subTest(state=state):
                owner,reader,channel,source=guarded()
                owner.offer(*fixture())
                source.current=replace(source.current,sequence=2,state=state)
                self.assert_lost(owner,reader,channel,reason)
                self.assertEqual(owner.stats().terminal_discarded,1)
                self.assertEqual(owner.stats().delivered,0)

    def test_nonprojection_or_ready_cannot_grant(self):
        for value in (True,{"state":"READY"}, {"grants_authority":True},object(),
                      "SIGNED_BINDING_EVIDENCE_MATCH_ONLY"):
            with self.subTest(value=value):
                owner,reader,channel,source=guarded()
                source.current=value
                self.assert_lost(owner,reader,channel,"AUTHORITY_INVALID_PROJECTION")

    def test_metadata_and_payload_consent_independent(self):
        for flags in ((True,False),(False,True),(False,False)):
            with self.subTest(flags=flags):
                owner,reader,channel,source=guarded()
                source.current=replace(source.current,metadata_allowed=flags[0],
                                       payload_allowed=flags[1])
                self.assert_lost(owner,reader,channel,"CONSENT_WITHHELD")

    def test_non_boolean_consent_rejected(self):
        for flags in ((1,True),(True,1),("true",True)):
            with self.subTest(flags=flags):
                owner,reader,channel,source=guarded()
                source.current=replace(source.current,metadata_allowed=flags[0],
                                       payload_allowed=flags[1])
                self.assert_lost(owner,reader,channel,"AUTHORITY_INVALID_PROJECTION")

    def test_all_scope_and_policy_changes_terminal(self):
        for key in ("runtime_id","recipient_session_id","authority_id","principal_issuer",
                    "principal_subject","policy_revision","lease_id","fence_id","consent_id"):
            with self.subTest(key=key):
                owner,reader,channel,source=guarded()
                owner.offer(*fixture())
                source.current=replace(source.current,sequence=2,
                                       binding=replace(binding(),**{key:"other"}))
                self.assert_lost(owner,reader,channel,"AUTHORITY_SCOPE_CHANGED")

    def test_source_boot_generation_change_terminal(self):
        for key in ("source_id","boot_id","clock_domain_id","generation","session_id"):
            with self.subTest(key=key):
                owner,reader,channel,source=guarded()
                owner.offer(*fixture())
                source.current=replace(source.current,sequence=2,
                                       binding=binding(scope=replace(SCOPE,**{key:"other"})))
                self.assert_lost(owner,reader,channel,"AUTHORITY_SCOPE_CHANGED")

    def test_invalid_projection_counters_and_status(self):
        for changes in (dict(sequence=True),dict(sequence=0),dict(sequence=MAX_COUNTER+1),
                        dict(observed_ns=100.0),dict(valid_until_ns=True),dict(state="READY")):
            with self.subTest(changes=changes):
                owner,reader,channel,source=guarded()
                source.current=replace(source.current,**changes)
                self.assert_lost(owner,reader,channel,"AUTHORITY_INVALID_PROJECTION")

    def test_invalid_projection_time(self):
        for changes in (dict(observed_ns=START+1),dict(observed_ns=START-1),
                        dict(valid_until_ns=START),dict(valid_until_ns=START+MAX_PROJECTION_NS+1)):
            with self.subTest(changes=changes):
                owner,reader,channel,source=guarded()
                source.current=replace(source.current,**changes)
                self.assert_lost(owner,reader,channel,"AUTHORITY_INVALID_TIME")

    def test_current_expiry_during_silence_exclusive(self):
        owner,reader,channel,source=guarded()
        self.assertTrue(owner.advance(START+MAX_PROJECTION_NS-1))
        self.assertEqual(reader.take(channel).status,"NO_SAMPLE")
        self.assertFalse(owner.advance(START+MAX_PROJECTION_NS))
        self.assert_lost(owner,reader,channel,"AUTHORITY_STALE")

    def test_sequence_rollback_and_equivocation(self):
        for mode,reason in (("rollback","AUTHORITY_REGRESSION"),
                            ("equivocation","AUTHORITY_EQUIVOCATION")):
            with self.subTest(mode=mode):
                owner,reader,channel,source=guarded()
                source.current=replace(source.current,sequence=2)
                self.assertEqual(reader.take(channel).status,"NO_SAMPLE")
                if mode=="rollback":
                    source.current=replace(source.current,sequence=1)
                else:
                    source.current=replace(source.current,valid_until_ns=START+1)
                self.assert_lost(owner,reader,channel,reason)

    def test_newer_sequence_cannot_regress_observed_tick(self):
        owner,reader,channel,source=guarded()
        source.current=replace(source.current,sequence=2,observed_ns=START+1)
        self.assertTrue(owner.advance(START+1))
        source.current=replace(source.current,sequence=3,observed_ns=START)
        self.assert_lost(owner,reader,channel,"AUTHORITY_REGRESSION")

    def test_fresh_projection_does_not_extend_original_age(self):
        owner,reader,channel,source=guarded()
        owner.offer(*fixture())
        tick=START+FIXTURE_AGE_NS
        source.current=projection(binding(),sequence=2,observed_ns=tick,
                                  valid_until_ns=tick+MAX_PROJECTION_NS)
        self.assertTrue(owner.advance(tick))
        self.assertEqual(reader.take(channel).status,"NO_SAMPLE")
        self.assertEqual(owner.stats().expired,1)

    def test_lease_and_consent_cover_full_original_window(self):
        for key in ("expires_ns","consent_until_ns"):
            with self.subTest(key=key):
                b=binding(**{key:START+FIXTURE_AGE_NS-1})
                owner,reader,channel,source=guarded(b)
                self.assertEqual(owner.offer(*fixture()),"LEASE_WINDOW_REFUSED")
                s=owner.stats()
                self.assertEqual(s.lease_window_refused,1)
                self.assertEqual(s.paired,s.enqueued+s.overflow+s.age_refused+s.lease_window_refused)
                self.assertEqual(reader.take(channel).status,"NO_SAMPLE")
                b=binding(**{key:START+FIXTURE_AGE_NS})
                owner,reader,channel,source=guarded(b)
                self.assertEqual(owner.offer(*fixture()),"ENQUEUED")
                self.assertEqual(reader.take(channel).status,"DELIVERED")

    def test_lease_and_consent_expiry_during_silence(self):
        for key,reason in (("expires_ns","LEASE_EXPIRED"),("consent_until_ns","CONSENT_EXPIRED")):
            with self.subTest(key=key):
                owner,reader,channel,source=guarded(binding(**{key:START+1}))
                self.assertEqual(reader.take(channel).status,"NO_SAMPLE")
                calls=source.calls
                self.assertFalse(owner.advance(START+1))
                self.assertEqual(source.calls,calls)
                self.assert_lost(owner,reader,channel,reason)

    def test_renewal_or_extension_is_not_same_binding(self):
        owner,reader,channel,source=guarded(binding(expires_ns=START+FIXTURE_AGE_NS))
        owner.offer(*fixture())
        source.current=replace(source.current,sequence=2,
                               binding=replace(source.current.binding,expires_ns=END))
        self.assert_lost(owner,reader,channel,"AUTHORITY_SCOPE_CHANGED")

    def test_postcheck_revocation_never_discloses_or_counts_delivery(self):
        owner,reader,channel,source=guarded()
        owner.offer(*fixture())
        owner.offer(*fixture(2,2))
        source.script=[source.current,replace(source.current,sequence=2,state="REVOKED")]
        self.assert_lost(owner,reader,channel,"AUTHORITY_REVOKED")
        self.assertEqual(owner.stats().delivered,0)
        self.assertEqual(owner.stats().terminal_discarded,2)

    def test_postcheck_consent_loss_and_unknown(self):
        for value,reason in (("withheld","CONSENT_WITHHELD"),(None,"AUTHORITY_UNKNOWN")):
            with self.subTest(value=value):
                owner,reader,channel,source=guarded()
                owner.offer(*fixture())
                post=replace(source.current,sequence=2,payload_allowed=False) if value else None
                source.script=[source.current,post]
                self.assert_lost(owner,reader,channel,reason)
                self.assertEqual(owner.stats().delivered,0)

    def test_provider_failure_and_reported_timeout_redacted(self):
        for exc,reason in ((RuntimeError("private secret"),"AUTHORITY_UNAVAILABLE"),
                           (TimeoutError("private endpoint"),"AUTHORITY_TIMEOUT")):
            with self.subTest(reason=reason):
                owner,reader,channel,source=guarded()
                owner.offer(*fixture())
                source.script=[source.current,exc]
                self.assert_lost(owner,reader,channel,reason)
                self.assertNotIn("private",repr(owner.stats()))
                self.assertEqual(owner.stats().delivered,0)

    def test_interruption_latches_without_suppressing_interrupt(self):
        owner,reader,channel,source=guarded()
        owner.offer(*fixture())
        source.script=[source.current,KeyboardInterrupt()]
        with self.assertRaises(KeyboardInterrupt):
            reader.take(channel)
        self.assert_lost(owner,reader,channel,"AUTHORITY_CHECK_INTERRUPTED")

    def test_same_thread_reentry_is_terminal_even_if_callback_returns_allow(self):
        owner,reader,channel,source=guarded()
        owner.offer(*fixture())
        def reenter():
            self.assertEqual(reader.take(channel).status,"STREAM_LOST")
            return source.current
        source.script=[source.current,reenter]
        self.assert_lost(owner,reader,channel,"AUTHORITY_REENTRY")
        self.assertEqual(owner.stats().delivered,0)

    def test_owner_reentry_is_terminal_even_if_exception_caught(self):
        owner,reader,channel,source=guarded()
        owner.offer(*fixture())
        def reenter():
            try:
                owner.advance(START+1)
            except RuntimeError:
                pass
            return source.current
        source.script=[source.current,reenter]
        self.assert_lost(owner,reader,channel,"AUTHORITY_REENTRY")

    def test_foreign_thread_cannot_invoke_projection(self):
        owner,reader,channel,source=guarded()
        owner.offer(*fixture())
        before=source.calls
        results=[]
        t=Thread(target=lambda:results.append(reader.take(channel)))
        t.start()
        t.join()
        self.assertEqual(results[0].status,"BLOCKED")
        self.assertEqual(source.calls,before)
        self.assertEqual(owner.stats().queued,1)

    def test_terminal_does_not_resume_or_call_owner_again(self):
        owner,reader,channel,source=guarded()
        source.current=None
        self.assert_lost(owner,reader,channel,"AUTHORITY_UNKNOWN")
        before=source.calls
        source.current=projection(binding(),sequence=2)
        self.assertFalse(owner.advance(START+1))
        self.assertEqual(owner.offer(*fixture()),"STREAM_LOST")
        self.assert_lost(owner,reader,channel,"AUTHORITY_UNKNOWN")
        self.assertEqual(source.calls,before)
