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
DOC_MAIN = "250f8bf4bf5a33ef30b636e5bcdb9a104c1028f1"
DOC_HISTORICAL = "a4f2a5a83af6d9a63731b0de3db34ef80f93ac2e"
DOC_UNION = "f3033531282d69f7c64548218e414d2946b4dc3e"
DOC_UNION_TREE = "89b8b9f697d53ddef75d577c9c1838fd891bbd3b"
DOC_ORIGINAL = b"docs/RI-PROP-CAL-01-NATIVE-EVIDENCE-BOUNDARY.md"
DOC_ORIGINAL_ENTRY = b"100644 blob 6b15582492a180e76bc45a9de5a87625cce00f57"
A04B_BASE = "53330fec13fea6e53dd5d15cf86e4a7d8d981bd7"
A04B_BASE_TREE = "53021ca1f48b94b66e9c9a7a12c12e9577c323f1"
A04B1 = "e2a8f8913ba8fc158858570bb536339c4ace10a4"
A04B1_TREE = "003b2b67f9d032adc632a938eb01f3632ce06537"
A04B2 = "5b041bf397073b516b91122a18c0da913a02d162"
A04B2_TREE = "5bf78cb927bc51207dafc2471a0d31109e724f5e"
A04B21_MODIFIED = {b"src/reality_ingress/supplied_view.py",
                   b"tests_supplied_view/test_supplied_view.py",
                   b"scripts/check_live_consolidation.py"}
A04B21_ADDITIONS = {b"tests_a04b21/test_assessment_scope.py",
                    b"tests_a04b21/test_corrected_evol.py",
                    b"docs/RI-A04B21-ASSESSMENT-SCOPE-COMMITMENT.md",
                    b".github/workflows/ri-a04b21-assessment-scope.yml"}
A04B2_MODIFIED = {b"scripts/check_live_consolidation.py",
                  b"tests_supplied_view/test_supplied_view.py"}
A04B2_ADDITIONS = {b"tests_a04b2/test_consumer_preflight.py",
                   b"docs/RI-A04B2-CONSUMER-PREFLIGHT.md",
                   b".github/workflows/ri-a04b2-consumer-preflight.yml"}
A04B_MODIFIED = {b"scripts/check_live_consolidation.py",
                 b"tests_live_consolidation/test_stored_live_integration.py"}
A04B_ADDITIONS = {b"src/reality_ingress/supplied_view.py",
                  b"tests_supplied_view/test_supplied_view.py",
                  b"docs/RI-A04B1-STABLE-SUPPLIED-EVIDENCE-VIEW.md",
                  b".github/workflows/ri-a04b1-supplied-view.yml"}
DOC_MODIFIED = {b"scripts/check_live_consolidation.py",
                b"tests_live_consolidation/test_stored_live_integration.py"}
DOC_ADDITIONS = {b"docs/RI-CONS-01B-CROSS-OWNER-DOCUMENTATION.md",
                 b".github/workflows/ri-cons-01b-documentation.yml"}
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


def frozen_document_union():
    """Retain the exact integrated main and original #21 document."""
    prior = tree(DOC_MAIN)
    verify_scope(frozen_union(), prior)
    original = tree(DOC_HISTORICAL)
    require(original.get(DOC_ORIGINAL) == DOC_ORIGINAL_ENTRY,
            "historical #21 document blob mismatch")
    require(DOC_ORIGINAL not in prior, "unexpected prior document path")
    parents = git("rev-list", "--parents", "-n", "1", DOC_UNION).decode().split()
    require(parents == [DOC_UNION, DOC_MAIN, DOC_HISTORICAL],
            "document union parents mismatch")
    require(git("rev-parse", DOC_UNION + "^{tree}").decode().strip() == DOC_UNION_TREE,
            "document union tree mismatch")
    expected = dict(prior)
    expected[DOC_ORIGINAL] = DOC_ORIGINAL_ENTRY
    require(len(expected) == 132 and tree(DOC_UNION) == expected,
            "document union must preserve all integrated source and original #21")
    return expected


def verify_documentation_scope(expected, current):
    """Only explicit CONS-01B review additions and guard/test changes."""
    require(len(expected) == 132 and expected.get(DOC_ORIGINAL) == DOC_ORIGINAL_ENTRY,
            "unexpected document union baseline")
    require(set(expected) <= set(current), "unexpected documentation-stage deletion")
    require(set(current) - set(expected) == DOC_ADDITIONS,
            "unexpected documentation-stage additions")
    changed = {p for p in expected if current[p] != expected[p]}
    require(changed == DOC_MODIFIED, "unexpected documentation-stage modifications")
    require(all(current[p].startswith(b"100644 blob ")
                for p in DOC_MODIFIED | DOC_ADDITIONS), "documentation-stage mode mismatch")
    require(len(current) == 134, "unexpected documentation-stage inventory")


def verify_a04b_scope(expected, current):
    """Keep the entire reviewed source baseline except two review guard paths."""
    require(len(expected) == 134, "unexpected A04B baseline inventory")
    require(set(expected) <= set(current), "unexpected A04B deletion")
    require(set(current) - set(expected) == A04B_ADDITIONS,
            "unexpected A04B additions")
    changed = {p for p in expected if current[p] != expected[p]}
    require(changed == A04B_MODIFIED, "unexpected A04B existing path modification")
    require(all(current[p].startswith(b"100644 blob ")
                for p in A04B_MODIFIED | A04B_ADDITIONS), "A04B review path mode mismatch")
    require(len(current) == 138, "unexpected A04B candidate inventory")


def verify_a04b2_scope(expected, current):
    """Review-only successor; preserve the exact A04B.1 implementation."""
    require(len(expected) == 138, "unexpected A04B.1 inventory")
    require(set(expected) <= set(current), "unexpected A04B.2 deletion")
    require(set(current) - set(expected) == A04B2_ADDITIONS,
            "unexpected A04B.2 additions")
    require({p for p in expected if current[p] != expected[p]} == A04B2_MODIFIED,
            "unexpected A04B.2 existing path modification")
    require(all(current[p].startswith(b"100644 blob ")
                for p in A04B2_MODIFIED | A04B2_ADDITIONS), "A04B.2 mode mismatch")
    require(len(current) == 141, "unexpected A04B.2 inventory")


def verify_a04b21_scope(expected, current):
    """Explicit corrective delta, preserving the original consumer finding."""
    require(len(expected) == 141, "unexpected A04B.2 baseline inventory")
    require(set(expected) <= set(current), "unexpected A04B.2.1 deletion")
    require(set(current) - set(expected) == A04B21_ADDITIONS,
            "unexpected A04B.2.1 additions")
    require({p for p in expected if current[p] != expected[p]} == A04B21_MODIFIED,
            "unexpected A04B.2.1 existing path modification")
    require(all(current[p].startswith(b"100644 blob ")
                for p in A04B21_MODIFIED | A04B21_ADDITIONS), "A04B.2.1 mode mismatch")
    require(len(current) == 145, "unexpected A04B.2.1 inventory")


def check():
    for ref in (STORED, LIVE, UNION, DOC_MAIN, DOC_HISTORICAL, DOC_UNION, A04B_BASE, A04B1, A04B2):
        git("merge-base", "--is-ancestor", ref, "HEAD")
    previous = COMMON
    for number, ref in LIVE_STACK:
        git("merge-base", "--is-ancestor", previous, ref)
        git("merge-base", "--is-ancestor", ref, "HEAD")
        print(f"PASS historical Live PR #{number} retained: {ref}")
        previous = ref
    require(git("rev-list", "--count", COMMON + ".." + LIVE).strip() == b"46",
            "live historical commit count mismatch")
    # Historical CONS-01C is still checked on its exact merged tree. The
    # documentary successor has a separate, strictly bounded scope.
    require(git("rev-parse", A04B_BASE + "^{tree}").decode().strip() == A04B_BASE_TREE,
            "frozen A04B base tree mismatch")
    baseline = tree(A04B_BASE)
    verify_documentation_scope(frozen_document_union(), baseline)
    require(git("rev-parse", A04B1 + "^{tree}").decode().strip() == A04B1_TREE,
            "frozen A04B.1 tree mismatch")
    reviewed = tree(A04B1)
    verify_a04b_scope(baseline, reviewed)
    require(git("rev-parse", A04B2 + "^{tree}").decode().strip() == A04B2_TREE,
            "frozen A04B.2 tree mismatch")
    preflight = tree(A04B2)
    verify_a04b2_scope(reviewed, preflight)
    verify_a04b21_scope(preflight, tree("HEAD"))
    # Track content and mode drift in the checkout, not untracked local data.
    git("diff", "--exit-code", "HEAD", "--")
    print("PASS historical CONS-01C scope: 127-blob union and 131-blob main")
    print("PASS CONS-01B: 132-blob documentary union, 130 unchanged, two review modifications, two additions")
    print("PASS historical documentary baseline: original #21 and runtime/schema preserved")
    print("PASS A04B.1: 134 historical blobs, 132 unchanged, two review modifications, four additions")
    print("PASS A04B.2 preflight: 138 parent blobs, 136 unchanged, two review modifications, three additions")
    print("PASS A04B.2.1: 141 parent blobs, 138 unchanged, three reviewed modifications, four additions")
    print("PASS accepted #24 source/tests and all stored implementations preserved")
    print("Scope: source candidate only. No operational or physical acceptance.")


if __name__ == "__main__":
    try:
        check()
    except ScopeError as error:
        raise SystemExit("RI-A04B.2.1 HOLD: " + str(error))
