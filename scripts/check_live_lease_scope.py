"""Exact historical A/B deltas and reviewed C successor scope; no silent repin."""
import subprocess

BASE = "d1295346378d15ea4a2f8bdc71870179bbc227c7"
PAIR = "fa5a48b5bad41041ccb110a55b990ea9a46d9650"
PORT = "3430f4c8267fb0879c4f69692479325d869b3741"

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


def main():
    for ref in (BASE, PAIR, PORT):
        subprocess.run(["git","merge-base","--is-ancestor",ref,"HEAD"],check=True)
    for old,new,expected in ((BASE,PAIR,PAIR_PATHS),(PAIR,PORT,PORT_PATHS),
                             (PORT,"HEAD",LEASE_PATHS)):
        actual=set(subprocess.check_output(
            ["git","diff","--name-status","--no-renames",old,new],text=True).splitlines())
        if actual != expected:
            raise SystemExit("unexpected scope delta "+old+" -> "+new+
                             ": missing="+str(sorted(expected-actual))+
                             " unexpected="+str(sorted(actual-expected)))
    print("PASS exact historical B.2A/B and reviewed B.2C successor deltas")


if __name__ == "__main__":
    main()
