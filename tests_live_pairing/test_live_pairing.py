import dataclasses
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import unittest

from reality_ingress.live_pairing import (
    PairScope, SourceOffer, ReceiverAcceptance, review_pair, OrderedPairReview,
    SOURCE_SCHEMA, VIEW_SCHEMA, MAX_COUNTER,
)

SCOPE = PairScope("gen-fixture-1", "host-fixture", "boot-fixture", "clock-fixture",
                  "paky-01", "synthetic-imu", "synthetic-source", "fixture-frame", "a" * 32)


def raw(obj):
    return json.dumps(obj, separators=(",", ":"), allow_nan=False).encode()


def upload(sequence=1, receipt=100):
    return dict(schema_version=SOURCE_SCHEMA, robot_id=SCOPE.robot_id, sensor_id=SCOPE.sensor_id,
                source_id=SCOPE.source_id, sensor_frame_id=SCOPE.sensor_frame_id,
                session_id=SCOPE.session_id, sequence=sequence,
                host_receive_utc=datetime.now(timezone.utc).isoformat(),
                host_monotonic_ns=receipt, acceleration_m_s2=[0., -0., 9.75],
                angular_velocity_rad_s=[0.125, 0., 0.], orientation_euler_deg=[1., 2., -3.],
                temperature_c=23.5, calibration_revision=None)


def fixture(seq=1, ordinal=1, receipt=100):
    # Unit-test fixture only, NOT actual owner normalization.
    a = upload(seq, receipt)
    b = dict(a, schema_version=VIEW_SCHEMA, console_received_at="2026-01-01T00:00:00.123456789+00:00",
             source_kind="physical", reference_frame="imu_sensor_axes_unverified",
             time_quality="host_receive_only_not_chronograph", heading_calibrated=False,
             decision_eligible=False, observation_only=True, motion_hint="rotation_observed")
    source = SourceOffer(SCOPE, receipt, 202, raw(a))
    view = raw(b)
    receiver = ReceiverAcceptance(SCOPE, 202, ordinal, len(source.body),
                                  sha256(source.body).hexdigest(), sha256(view).hexdigest(), view)
    return source, receiver


def change_view(receiver, **changes):
    value = json.loads(receiver.normalized)
    value.update(changes)
    data = raw(value)
    return dataclasses.replace(receiver, normalized=data, normalized_sha256=sha256(data).hexdigest())


class PairingTests(unittest.TestCase):
    def reason(self, a, b, expected):
        value = review_pair(SCOPE, a, b)
        self.assertEqual(value.status, "REFUSED")
        self.assertEqual(value.reason, expected)
        self.assertIsNone(value.sequence)
        self.assertFalse(value.grants_authority or value.decision_eligible or value.clock_qualified)

    def test_exact_pair(self):
        a,b = fixture()
        r = review_pair(SCOPE,a,b)
        self.assertEqual(r.status,"PAIR_MATCH_ONLY")
        self.assertEqual((r.ordinal,r.sequence,r.receipt_ns),(1,1,100))
        self.assertFalse(r.identity_verified or r.clock_qualified or r.decision_eligible
                         or r.grants_authority or r.actuation_enabled)

    def test_missing_halves(self):
        a,b=fixture()
        self.reason(None,b,"MISSING_HALF")
        self.reason(a,None,"MISSING_HALF")

    def test_ack_and_receiver_accept_distinct(self):
        a,b=fixture()
        self.reason(dataclasses.replace(a,ack_status=0),b,"SOURCE_ACK_MISSING")
        self.reason(a,dataclasses.replace(b,status=409),"RECEIVER_REJECTED")

    def test_whitespace_is_not_original(self):
        a,b=fixture()
        self.reason(dataclasses.replace(a,body=b" "+a.body),b,"BODY_MISMATCH")

    def test_wrong_digest_and_size(self):
        a,b=fixture()
        self.reason(a,dataclasses.replace(b,body_sha256="0"*64),"BODY_MISMATCH")
        self.reason(a,dataclasses.replace(b,body_size=1),"BODY_MISMATCH")

    def test_receiver_commitment(self):
        a,b=fixture()
        self.reason(a,dataclasses.replace(b,normalized=b.normalized+b" "),"VIEW_COMMITMENT_MISMATCH")

    def test_independent_associations(self):
        a,b=fixture()
        for key in ("generation","boot_id","clock_domain_id","host_id","source_id","sensor_frame_id"):
            with self.subTest(key=key):
                altered=dataclasses.replace(SCOPE,**{key:"other"})
                self.reason(dataclasses.replace(a,scope=altered),b,"SCOPE_MISMATCH")
                self.reason(a,dataclasses.replace(b,scope=altered),"SCOPE_MISMATCH")

    def test_unknown_profile(self):
        a,b=fixture()
        self.reason(dataclasses.replace(a,scope=dataclasses.replace(SCOPE,imu_revision="other")),
                    b,"UNREVIEWED_PROFILE")

    def test_receipt_not_replaced_by_receiver_time(self):
        a,b=fixture()
        self.reason(dataclasses.replace(a,original_receipt_ns=101),b,"ORIGINAL_RECEIPT_MISMATCH")
        self.reason(a,change_view(b,host_receive_utc="2026-01-01T00:00:00+00:00"),
                    "SOURCE_RECEIPT_LABEL_MISMATCH")

    def test_label_mismatch(self):
        a,b=fixture()
        self.reason(a,change_view(b,session_id="b"*32),"IDENTITY_LABEL_MISMATCH")
        self.reason(a,change_view(b,source_id="other"),"IDENTITY_LABEL_MISMATCH")

    def test_native_u64(self):
        a,b=fixture(MAX_COUNTER,MAX_COUNTER,MAX_COUNTER)
        self.assertEqual(review_pair(SCOPE,a,b).sequence,MAX_COUNTER)
        self.reason(a,change_view(b,sequence=MAX_COUNTER+1),"COUNTER_MISMATCH")
        self.reason(a,change_view(b,sequence=float(MAX_COUNTER)),"COUNTER_MISMATCH")

    def test_bool_is_not_counter(self):
        a,b=fixture()
        self.reason(a,change_view(b,sequence=True),"COUNTER_MISMATCH")
        self.reason(a,dataclasses.replace(b,ordinal=True),"INVALID_COUNTER")

    def test_exact_numeric_match(self):
        a,b=fixture()
        self.reason(a,change_view(b,acceleration_m_s2=[0.,0.,9.75]),"NUMERIC_MISMATCH")
        self.reason(a,change_view(b,angular_velocity_rad_s=[math.nextafter(.125,1.),0.,0.]),
                    "NUMERIC_MISMATCH")
        self.reason(a,change_view(b,temperature_c=None),"NUMERIC_MISMATCH")
        self.reason(a,change_view(b,orientation_euler_deg=[True,2.,-3.]),"NUMERIC_MISMATCH")

    def test_view_safety_flags(self):
        a,b=fixture()
        for key,val in (("heading_calibrated",True),("decision_eligible",True),
                        ("observation_only",1),("reference_frame","verified")):
            with self.subTest(key=key):
                self.reason(a,change_view(b,**{key:val}),"UNSAFE_VIEW")
        self.reason(a,change_view(b,calibration_revision="fake"),"UNSUPPORTED_CALIBRATION")

    def test_wrong_schema_and_extra_fields(self):
        a,b=fixture()
        self.reason(a,change_view(b,schema_version="wrong"),"SCHEMA_MISMATCH")
        self.reason(a,change_view(b,extra=1),"UNEXPECTED_FIELDS")

    def test_duplicate_json_even_with_matching_digest(self):
        a,b=fixture()
        body=a.body[:-1]+b',"sequence":1}'
        self.reason(dataclasses.replace(a,body=body),
                    dataclasses.replace(b,body_size=len(body),body_sha256=sha256(body).hexdigest()),
                    "DUPLICATE_JSON_FIELD")

    def test_nonfinite_json(self):
        a,b=fixture()
        body=a.body.replace(b"9.75",b"NaN")
        self.reason(dataclasses.replace(a,body=body),
                    dataclasses.replace(b,body_size=len(body),body_sha256=sha256(body).hexdigest()),
                    "NONFINITE_JSON")

    def test_bounded_record(self):
        a,b=fixture()
        body=a.body+b" "*(4096-len(a.body))
        self.assertEqual(review_pair(SCOPE,dataclasses.replace(a,body=body),
                         dataclasses.replace(b,body_size=len(body),body_sha256=sha256(body).hexdigest())).status,
                         "PAIR_MATCH_ONLY")
        self.reason(dataclasses.replace(a,body=body+b" "),b,"RECORD_BUDGET")
        self.reason(a,dataclasses.replace(b,normalized=b" "*4097),"RECORD_BUDGET")

    def test_order_and_loss_are_only_local_observations(self):
        cursor=OrderedPairReview(SCOPE)
        a,b=fixture(1,1,100)
        self.assertEqual(cursor.review(a,b).status,"PAIR_MATCH_ONLY")
        self.assertEqual(cursor.review(a,b).reason,"REPLAY_OR_REGRESSION")
        a,b=fixture(3,3,200)
        result=cursor.review(a,b)
        self.assertEqual((result.skipped_ordinals,result.skipped_sequences),(1,1))
        self.assertEqual(cursor.review(*fixture(4,4,199)).reason,"REPLAY_OR_REGRESSION")
        self.assertEqual(cursor.review(*fixture(2,2,150)).reason,"REPLAY_OR_REGRESSION")
        self.assertEqual(cursor.review(*fixture(4,4,200)).status,"PAIR_MATCH_ONLY")

    def test_redacted_results(self):
        a,b=fixture()
        self.assertNotIn(a.body.decode(),repr(a))
        self.assertNotIn(b.normalized.decode(),repr(b))
        self.assertNotIn(b.normalized.decode(),repr(review_pair(SCOPE,a,b)))
