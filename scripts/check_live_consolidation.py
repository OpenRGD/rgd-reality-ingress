#!/usr/bin/env python3
"""Exact source-only RI-CONS-01C union guard. No source/authority qualification."""
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
COMMON = "30a10bd123e4b8d88a5faae26a5254b4d16cdf4e"
STORED = "8f1929b9cf6663caae9b6e1abfed411ed46be58d"
LIVE = "b99f6712e04ae43f2fd0d5d02e75c52353a7bc04"
UNION = "e2cfc1c8e74f027b331139969b9709f0d3979fb6"
UNION_TREE = "7dca9042c79955304221e6659fb9e60da0aa4d59"
LIVE_STACK = (
    (15, "c11d1dde299bc27e3d5f05c8c9bef9a4451dd41c"),
    (17, "d1295346378d15ea4a2f8bdc71870179bbc227c7"),
    (18, "fa5a48b5bad41041ccb110a55b990ea9a46d9650"),
    (19, "3430f4c8267fb0879c4f69692479325d869b3741"),
    (20, "55fb244afa419436321582b0da5d56b3c5400e2c"),
    (22, "0ac1502e805dbb060b5eab6bdda09e48a7d83161"),
    (24, LIVE),
)
MODIFIED = {
    b"scripts/check_stored_consolidation.py",
    b"scripts/check_live_lease_scope.py",
}
ADDITIONS = {
    b"scripts/check_live_consolidation.py",
    b"docs/RI-CONS-01C-LIVE-DELIVERY.md",
    b".github/workflows/ri-cons-01c-live-delivery.yml",
    b"tests_live_consolidation/test_stored_live_integration.py",
}


class ScopeError(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise ScopeError(message)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, timeout=30)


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


def three_way_union(common, stored, live):
    """Preserve both exact, disjoint reviewed deltas, including file modes."""
    require((len(common), len(stored), len(live)) == (95, 101, 121),
            "frozen parent tree inventory mismatch")
    require(set(common) <= set(stored) and set(common) <= set(live),
            "unexpected parent deletion")
    stored_delta = {p for p in stored if stored[p] != common.get(p)}
    live_delta = {p for p in live if live[p] != common.get(p)}
    require(len(stored_delta) == 9 and len(live_delta) == 26,
            "unexpected parent delta")
    require(not stored_delta & live_delta, "overlapping parent delta")
    require(not live_delta & set(stored), "live delta must be additive")
    result = dict(stored)
    result.update({p: live[p] for p in live_delta})
    require(len(result) == 127, "unexpected union inventory")
    return result


def verify_scope(expected, current):
    """Only these six review paths may differ from the immutable union."""
    require(set(expected) <= set(current), "unexpected deletion")
    require(set(current) - set(expected) == ADDITIONS,
            "unexpected review additions")
    changed = {p for p in expected if current[p] != expected[p]}
    require(changed == MODIFIED, "unexpected review modifications")
    require(all(current[p].startswith(b"100644 blob ")
                for p in MODIFIED | ADDITIONS), "review path mode mismatch")
    require(len(current) == 131, "unexpected candidate inventory")


def frozen_union():
    require(git("merge-base", "--all", STORED, LIVE).decode().split() == [COMMON],
            "common ancestor mismatch")
    parents = git("rev-list", "--parents", "-n", "1", UNION).decode().split()
    require(parents == [UNION, STORED, LIVE], "union commit parents mismatch")
    require(git("rev-parse", UNION + "^{tree}").decode().strip() == UNION_TREE,
            "union tree pin mismatch")
    expected = three_way_union(tree(COMMON), tree(STORED), tree(LIVE))
    require(tree(UNION) == expected, "union commit tree differs from parents")
    return expected


def check():
    for ref in (STORED, LIVE, UNION):
        git("merge-base", "--is-ancestor", ref, "HEAD")
    previous = COMMON
    for number, ref in LIVE_STACK:
        git("merge-base", "--is-ancestor", previous, ref)
        git("merge-base", "--is-ancestor", ref, "HEAD")
        print(f"PASS historical Live PR #{number} retained: {ref}")
        previous = ref
    require(git("rev-list", "--count", COMMON + ".." + LIVE).strip() == b"46",
            "live historical commit count mismatch")
    verify_scope(frozen_union(), tree("HEAD"))
    # Track content and mode drift in the checkout, not untracked local data.
    git("diff", "--exit-code", "HEAD", "--")
    print("PASS exact Stored + Live union: 127 blobs, 125 unchanged, two review modifications, four additions")
    print("PASS accepted #24 source/tests and all stored implementations preserved")
    print("Scope: source candidate only. No operational or physical acceptance.")


if __name__ == "__main__":
    try:
        check()
    except ScopeError as error:
        raise SystemExit("RI-CONS-01C HOLD: " + str(error))
