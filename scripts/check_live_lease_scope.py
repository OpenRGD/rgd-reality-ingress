"""Exact historical A/B/C/D deltas and reviewed D.1R scope; no silent repin."""
from pathlib import Path
import subprocess
import sys

BASE = "d1295346378d15ea4a2f8bdc71870179bbc227c7"
PAIR = "fa5a48b5bad41041ccb110a55b990ea9a46d9650"
PORT = "3430f4c8267fb0879c4f69692479325d869b3741"
LEASE = "55fb244afa419436321582b0da5d56b3c5400e2c"
CONTINUITY = "0ac1502e805dbb060b5eab6bdda09e48a7d83161"
ORDER = "b99f6712e04ae43f2fd0d5d02e75c52353a7bc04"

PAIR_PATHS = {
    "A\tsrc/reality_ingress/live_pairing.py",
    "A\ttests_live_pairing/test_live_pairing.py",
    "A\ttests_live_pairing/console_route_probe.rs",
    "A\ttests_live_pairing_external/test_owner_pairing.py",
    "A\t.github/workflows/ri-live-m21b2a-pairing.yml",
    "A\tdocs/RI-LIVE-M21B2A-PAIRING.md",
}
PORT_PATHS = {
    "A\tsrc/reality_ingress/live_delivery.py",
    "A\ttests_live_delivery/test_live_delivery.py",
    "A\ttests_live_delivery_external/test_owner_delivery.py",
    "A\tdocs/RI-LIVE-M21B2B-DELIVERY.md",
    "A\t.github/workflows/ri-live-m21b2b-delivery.yml",
    "M\t.github/workflows/ri-live-m21b2a-pairing.yml",
}
LEASE_PATHS = {
    "A\tsrc/reality_ingress/live_lease.py",
    "A\ttests_live_lease/test_live_lease.py",
    "A\ttests_live_lease_external/test_owner_lease.py",
    "A\tdocs/RI-LIVE-M21B2C-LEASE.md",
    "A\tscripts/check_live_lease_scope.py",
    "A\t.github/workflows/ri-live-m21b2c-lease.yml",
    "M\tsrc/reality_ingress/live_delivery.py",
    "M\t.github/workflows/ri-live-m21b2a-pairing.yml",
    "M\t.github/workflows/ri-live-m21b2b-delivery.yml",
}


CONTINUITY_PATHS = {
    "A\tsrc/reality_ingress/live_continuity.py",
    "A\ttests_live_continuity/test_live_continuity.py",
    "A\ttests_live_continuity_external/test_owner_continuity.py",
    "A\tdocs/RI-LIVE-M21B2D-CONTINUITY.md",
    "A\t.github/workflows/ri-live-m21b2d-continuity.yml",
    "M\tsrc/reality_ingress/live_delivery.py",
    "M\tsrc/reality_ingress/live_lease.py",
    "M\tscripts/check_live_lease_scope.py",
    "M\t.github/workflows/ri-live-m21b2a-pairing.yml",
}


ORDER_PATHS = {
    "M\tsrc/reality_ingress/live_continuity.py",
    "M\tscripts/check_live_lease_scope.py",
    "M\t.github/workflows/ri-live-m21b2d-continuity.yml",
    "A\ttests_live_order/test_receiver_order.py",
    "A\tdocs/RI-LIVE-M21B2D1R-RECEIVER-ORDER.md",
}


def main():
    for ref in (BASE, PAIR, PORT, LEASE, CONTINUITY, ORDER):
        subprocess.run(["git","merge-base","--is-ancestor",ref,"HEAD"],check=True)
    for old,new,expected in ((BASE,PAIR,PAIR_PATHS),(PAIR,PORT,PORT_PATHS),
                             (PORT,LEASE,LEASE_PATHS),(LEASE,CONTINUITY,CONTINUITY_PATHS),
                             (CONTINUITY,ORDER,ORDER_PATHS)):
        actual=set(subprocess.check_output(
            ["git","diff","--name-status","--no-renames",old,new],text=True).splitlines())
        if actual != expected:
            raise SystemExit("unexpected scope delta "+old+" -> "+new+
                             ": missing="+str(sorted(expected-actual))+
                             " unexpected="+str(sorted(actual-expected)))
    print("PASS exact historical B.2A/B/C/D and reviewed B.2D.1R successor deltas")
    subprocess.run([sys.executable, str(Path(__file__).resolve().with_name("check_live_consolidation.py"))], check=True)


if __name__ == "__main__":
    main()
