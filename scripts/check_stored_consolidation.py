#!/usr/bin/env python3
"""Verify the exact source-only RI-CONS-01A candidate against frozen #16.

A Git tree/ancestry check, not an authority decision or remote CI verifier.
No network, source acquisition, device access or private owner checkout.
"""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
MAIN = "c5b65948414bdd650d4e5ac36b3a59106664a00e"
STACK = (
    (4, "5372f758df79c93fc887f3858d878635447f4a4d"),
    (7, "37e9ccc42cd6d26985116cb7d6682e9931041084"),
    (8, "161318d2897d07d5628ef502cafba1c7c489fff0"),
    (9, "563d923cd65805a2fc40b431635241871720932f"),
    (10, "3a2b827ab9a07d8b0d6670dff6840d3234895e13"),
    (11, "3b9a9c2e6d7f69aae3dde1e690fc3c90562a1f43"),
    (12, "1dda4356cc082d5c595a3da68b154426089264f2"),
    (13, "60c41b333527dfed6205d4bf0bae4926a6e3bae3"),
    (14, "30a10bd123e4b8d88a5faae26a5254b4d16cdf4e"),
    (16, "bb8a48037bd309d739b66ca36132bb2e6b288b38"),
)
STORED_CANDIDATE = "3f86d0e68f32e9f3f9455a5e6715e7bce9da200c"
TIP = STACK[-1][1]
TIP_TREE = "fbf8cc864e62b8540df7d60eee53b3aaa4cb19c8"
ADDITIONS = {
    b"docs/RI-CONS-01A-STORED-EVIDENCE.md",
    b"scripts/check_stored_consolidation.py",
    b".github/workflows/ri-cons-01a-stored-evidence.yml",
}
REF = b"contracts/consumer-observation-ref.v0.1-candidate.schema.json"
REF_ENTRY = b"100644 blob 3d92e074e71593bf6db0a735394c628ea131668d"


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, timeout=30)


def require(ok, message):
    if not ok:
        raise SystemExit("RI-CONS-01A HOLD: " + message)


def tree(commit):
    entries = {}
    for item in git("ls-tree", "-r", "-z", commit).split(b"\0"):
        if not item:
            continue
        meta, name = item.split(b"\t", 1)
        mode, kind, _ = meta.split(b" ")
        require(kind == b"blob" and mode in (b"100644", b"100755"),
                "unexpected Git entry type or mode")
        require(name not in entries, "duplicate Git path")
        entries[name] = meta
    return entries


def main():
    previous = MAIN
    for number, head in STACK:
        git("merge-base", "--is-ancestor", previous, head)
        git("merge-base", "--is-ancestor", head, "HEAD")
        print(f"PASS historical PR #{number} retained: {head}")
        previous = head
    require(git("rev-parse", TIP + "^{tree}").decode().strip() == TIP_TREE,
            "frozen #16 Git tree mismatch")
    require(git("rev-list", "--count", MAIN + ".." + TIP).strip() == b"46",
            "historical stack commit count mismatch")
    # Preserve the exact historical CONS-01A scope, then verify the explicit
    # integrated successor separately rather than weakening the old inventory.
    git("merge-base", "--is-ancestor", STORED_CANDIDATE, "HEAD")
    baseline, current = tree(TIP), tree(STORED_CANDIDATE)
    require(len(baseline) == 98, "unexpected #16 inventory")
    require(baseline.get(REF) == REF_ENTRY, "historical reference schema drift")
    require(set(current) - set(baseline) == ADDITIONS,
            "unexpected consolidation additions")
    require(all(current.get(path) == meta for path, meta in baseline.items()),
            "existing source, test, workflow, schema or document changed")
    require(all(current[p].startswith(b"100644 blob ") for p in ADDITIONS),
            "consolidation file mode mismatch")
    require(len(current) == 101, "unexpected consolidated inventory")
    git("diff", "--exit-code", "HEAD", "--")
    print("PASS historical CONS-01A: 98 blobs unchanged; exactly 3 additive review paths")
    print("PASS 46 historical Stored commits retained")
    subprocess.run([sys.executable, str(ROOT / "scripts/check_live_consolidation.py")], check=True)
    print("Scope: source candidate only. No operational authority or physical gate.")


if __name__ == "__main__":
    main()
