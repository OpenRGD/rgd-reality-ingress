"""Pinned actual Console route rehearsal; optional private actual IMU encoder.
No network, serial, production data or source export. Source ACK is a lab
observation of the synchronous fixture response.
"""
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from reality_ingress.live_pairing import (
    SourceOffer, ReceiverAcceptance, review_pair, OrderedPairReview, MAX_COUNTER,
)
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tests_live_pairing"))
from test_live_pairing import SCOPE, upload, raw

PROBE = os.environ.get("RI_CONSOLE_PAIR_PROBE")
PRIVATE_IMU = os.environ.get("RI_PAIR_ACTUAL_IMU") == "1"
if PRIVATE_IMU:
    from rgd_imu.console import encode_upload
else:
    encode_upload = raw


def case(body, *, authorized=True, content_type="application/json"):
    return dict(body=body.decode(), authorized=authorized, content_type=content_type)


def execute(cases):
    if not PROBE:
        raise RuntimeError("RI_CONSOLE_PAIR_PROBE must identify built actual Console fixture")
    with tempfile.TemporaryDirectory(prefix="ri-pair-fixture-") as directory:
        run = subprocess.run([PROBE], input=json.dumps(cases).encode(), check=True,
                             capture_output=True, timeout=30,
                             env={**os.environ,"RI_PAIR_TEMP":directory})
        return json.loads(run.stdout)


def halves(body, result, ack=202, scope=SCOPE):
    return SourceOffer(scope,json.loads(body)["host_monotonic_ns"],ack,body), ReceiverAcceptance(
        scope,result["status"],result["ordinal"],result["body_size"],result["body_sha256"],
        result["normalized_sha256"],result["normalized"].encode())


class OwnerRouteTests(unittest.TestCase):
    def test_exact_accepted_owner_record(self):
        body=encode_upload(upload())
        result=execute([case(body)])[0]
        self.assertEqual(result["status"],202)
        self.assertEqual(result["body_sha256"],sha256(body).hexdigest())
        a,b=halves(body,result)
        review=review_pair(SCOPE,a,b)
        self.assertEqual(review.status,"PAIR_MATCH_ONLY")
        self.assertFalse(review.grants_authority or review.clock_qualified or review.decision_eligible)
        self.assertEqual(json.loads(b.normalized)["host_receive_utc"],json.loads(body)["host_receive_utc"])

    def test_actual_route_reject_and_replay(self):
        body=encode_upload(upload())
        next_body=encode_upload(upload(2,101))
        wrong=upload(3,102)
        wrong["source_id"]="different-source"
        results=execute([case(body,authorized=False),case(body),case(body),
                         case(encode_upload(wrong)),case(next_body)])
        self.assertEqual([x["status"] for x in results],[401,202,409,409,202])
        self.assertEqual(set(results[0]),{"status"})
        cursor=OrderedPairReview(SCOPE)
        self.assertEqual(cursor.review(*halves(body,results[1])).status,"PAIR_MATCH_ONLY")
        self.assertEqual(cursor.review(*halves(next_body,results[4])).status,"PAIR_MATCH_ONLY")
        self.assertEqual(cursor.review(*halves(body,results[1])).reason,"REPLAY_OR_REGRESSION")

    def test_actual_parser_and_limits(self):
        body=encode_upload(upload())
        duplicate=body[:-1]+b',"sequence":1}'
        over=body+b" "*(4097-len(body))
        exact=body+b" "*(4096-len(body))
        results=execute([case(body,content_type="text/plain"),case(duplicate),case(over),case(exact)])
        self.assertEqual([x["status"] for x in results],[415,422,413,202])
        self.assertEqual(review_pair(SCOPE,*halves(exact,results[-1])).status,"PAIR_MATCH_ONLY")

    def test_actual_native_u64_and_missing_ack(self):
        body=encode_upload(upload(MAX_COUNTER,MAX_COUNTER))
        result=execute([case(body)])[0]
        self.assertEqual(result["status"],202)
        self.assertEqual(review_pair(SCOPE,*halves(body,result)).sequence,MAX_COUNTER)
        self.assertEqual(review_pair(SCOPE,*halves(body,result,ack=0)).reason,"SOURCE_ACK_MISSING")

    def test_no_reserialized_body_substitution(self):
        body=encode_upload(upload())
        padded=b" "+body+b" "
        result=execute([case(padded)])[0]
        self.assertEqual(result["status"],202)
        a,b=halves(padded,result)
        self.assertEqual(review_pair(SCOPE,a,b).status,"PAIR_MATCH_ONLY")
        self.assertEqual(review_pair(SCOPE,replace(a,body=body),b).reason,"BODY_MISMATCH")

    def test_actual_source_and_receiver_sessions(self):
        body=encode_upload(upload())
        later=upload()
        later["session_id"]="b"*32
        other=encode_upload(later)
        results=execute([case(body),case(other)])
        self.assertEqual([r["status"] for r in results],[202,202])
        self.assertEqual(review_pair(SCOPE,*halves(other,results[1])).reason,"IDENTITY_LABEL_MISMATCH")
        new_scope=replace(SCOPE,session_id="b"*32,generation="gen-fixture-2")
        a,b=halves(other,results[1],scope=new_scope)
        self.assertEqual(review_pair(SCOPE,a,b).reason,"SCOPE_MISMATCH")
        self.assertEqual(review_pair(new_scope,a,b).status,"PAIR_MATCH_ONLY")

    @unittest.skipUnless(PRIVATE_IMU,"private encoder owner-local only")
    def test_private_encoder_is_actual_owner(self):
        from rgd_imu import console
        self.assertIs(encode_upload,console.encode_upload)
        payload=upload()
        self.assertEqual(encode_upload(payload),console.encode_upload(payload))
        self.assertEqual(json.loads(encode_upload(payload)),payload)

    @unittest.skipUnless(PRIVATE_IMU,"private client owner-local only")
    def test_actual_client_send_success_and_lost_ack(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from rgd_imu import console
        token = "synthetic-client-token-not-a-real-secret"
        payload = upload()
        for lost in (False, True):
            with self.subTest(lost_ack=lost):
                captured = {}
                owner = self
                class LocalFixtureConnection:
                    def __init__(self, host, port, timeout):
                        owner.assertEqual((host, port), ("127.0.0.1", 8088))
                        owner.assertEqual(timeout, console.HTTP_TIMEOUT_SECONDS)

                    def request(self, method, path, *, body, headers):
                        owner.assertEqual((method, path), ("POST", console.REQUEST_PATH))
                        owner.assertEqual(headers["X-OpenRGD-IMU-Token"], token)
                        owner.assertEqual(headers["Content-Type"], "application/json")
                        owner.assertNotIn("body", captured)
                        captured["body"] = body
                        captured["acceptance"] = execute([case(body)])[0]

                    def getresponse(self):
                        if lost:
                            raise OSError("synthetic lost acknowledgement")
                        return SimpleNamespace(status=captured["acceptance"]["status"],
                                               close=lambda: None)

                    def close(self):
                        pass

                with patch.object(console.http.client, "HTTPConnection", LocalFixtureConnection):
                    client = console.ConsoleClient(console.ENDPOINT, token)
                    if lost:
                        with self.assertRaises(console.DeliveryError):
                            client.send(payload)
                        ack = 0
                    else:
                        client.send(payload)
                        ack = 202
                self.assertEqual(captured["body"], console.encode_upload(payload))
                self.assertEqual(captured["acceptance"]["status"], 202)
                result = review_pair(SCOPE, *halves(captured["body"], captured["acceptance"], ack))
                self.assertEqual(result.status, "REFUSED" if lost else "PAIR_MATCH_ONLY")
                if lost:
                    self.assertEqual(result.reason, "SOURCE_ACK_MISSING")
