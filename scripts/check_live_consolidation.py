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
A01B_BASE = "53330fec13fea6e53dd5d15cf86e4a7d8d981bd7"
A01B_BASE_TREE = "53021ca1f48b94b66e9c9a7a12c12e9577c323f1"
A01B_MODIFIED = {b"README.md", b"docs/BOUNDARIES.md",
                 b"docs/compatibility/README.md", b"docs/handoffs/README.md",
                 b"scripts/check_integration_stack.py",
                 b"scripts/check_live_consolidation.py",
                 b"tests_live_consolidation/test_stored_live_integration.py"}
A01B_ADDITIONS = {b"docs/compatibility/registry.snapshot-2026-12-23.json",
                  b"docs/compatibility/registry.v0.2.schema.json",
                  b"scripts/check_compat_registry_v02.py",
                  b"tests_registry/test_compat_registry_v02.py",
                  b".github/workflows/ri-a01b-registry-identity.yml"}
REMEDIATION_BASE = "4f46a27d2ddb55a24a41a5bc8728d753e1de33aa"
REMEDIATION_TREE = "72cb098c2f4bd7f07ae854bf67c3750f9bf4d7d9"
REMEDIATION_APP = b"src/reality_ingress/bounded_intake.py"
REMEDIATION_APP_BLOB = "0d75080fc119ca4e73f7e2dab6a869caa76166e3"
REMEDIATION_MODIFIED = {REMEDIATION_APP, b"tests_intake/test_bounded_intake.py",
                        b"scripts/check_live_consolidation.py",
                        b"scripts/check_integration_stack.py",
                        b"scripts/check_compat_registry_v02.py",
                        b"tests_registry/test_compat_registry_v02.py"}
REMEDIATION_ADDITIONS = {b"docs/RI-REMEDIATION-01A-CRASH-RECOVERY.md",
                         b"tests_remediation/test_crash_recovery.py",
                         b".github/workflows/ri-remediation-01a.yml"}
BOUNDARY_BASE = "8b216da717251dc0c28c94c5c2a3ecbbbd88871c"
BOUNDARY_TREE = "5dd6f8612a6ef74795291860aa07891a855d0260"
BOUNDARY_APP_BLOB = "58c429a975dc460c5278de1c0ba7d8b30ebe49d3"
BOUNDARY_MODULE = b"src/reality_ingress/boundary_artifact.py"
BOUNDARY_MODULE_BLOB = "71385739993e156660c6a4eb3bab69f9b3e24b88"
BOUNDARY_MODIFIED = {REMEDIATION_APP, b"scripts/check_live_consolidation.py",
                     b"scripts/check_integration_stack.py",
                     b"scripts/check_compat_registry_v02.py",
                     b"tests_registry/test_compat_registry_v02.py",
                     b".github/workflows/ri-remediation-01a.yml"}
BOUNDARY_ADDITIONS = {BOUNDARY_MODULE, b"tests_remediation/test_boundary_artifact.py",
                      b"docs/RI-REMEDIATION-01B-BOUNDARY-ARTIFACT.md"}
COVERAGE_BASE = "6be6a2c2cd80a6f57a54becaf65fb1d14b5f3eb6"
COVERAGE_TREE = "1d6d9aef6354809f6b9f308a0a378f4529381456"
COVERAGE_APP_BLOB = "63f764e408e8d80055535e06fe9b161c77f2bd93"
COVERAGE_MODIFIED = {BOUNDARY_MODULE, b"scripts/check_live_consolidation.py",
                     b"scripts/check_compat_registry_v02.py",
                     b"tests_registry/test_compat_registry_v02.py",
                     b"tests_remediation/test_boundary_artifact.py",
                     b".github/workflows/ri-remediation-01a.yml"}
COVERAGE_ADDITIONS = {b"docs/RI-REMEDIATION-01C-ADMISSION-COVERAGE.md"}
MEMBERSHIP_BASE = "c17600ac5b9e5b5168b18891f15946687f41796e"
MEMBERSHIP_TREE = "7905ab0288b5778825207210daef1ba4511fb369"
MEMBERSHIP_MODULE = b"src/reality_ingress/sealed_batch.py"
MEMBERSHIP_APP_BLOB = "e6d6ce34bcac79bac3e9a4a4c71e8b8b50d1eedc"
MEMBERSHIP_MODIFIED = {b"scripts/check_live_consolidation.py",
                       b"scripts/check_compat_registry_v02.py",
                       b"tests_registry/test_compat_registry_v02.py",
                       b"tests_remediation/test_boundary_artifact.py",
                       b".github/workflows/ri-remediation-01a.yml"}
MEMBERSHIP_ADDITIONS = {MEMBERSHIP_MODULE,
                         b"docs/RI-REMEDIATION-01D-SEALED-BATCH.md"}
P01_BASE = "b1f88d14303082980afffa72a0dfef3dc031e91e"
P01_TREE = "378a971ebb5ebb430c5e03d44fbdbc3c6dd45986"
P01_BLOBS = {
    b"scripts/pilot_review.py": b"100644 blob b0d18767af694fb14b8e13b731a63a604b2199da",
    b"tests_integration/test_stack_rehearsal.py": b"100644 blob f11d0ae0571d73001b520560b03647ab03169150",
    b"tests_integration_external/test_merged_console.py": b"100644 blob 414d71b23e2889fc0c8a8565b3c4a6d525347416",
    b"tests_integration_owner/test_private_producer.py": b"100644 blob 200b977f67fb070af0103cb64f9e53c3bfc5e2fc",
}
P01_MODIFIED = set(P01_BLOBS) | {b"scripts/check_live_consolidation.py",
                  b"scripts/check_compat_registry_v02.py",
                  b"scripts/check_integration_stack.py",
                  b"tests_registry/test_compat_registry_v02.py"}
P01_ADDITIONS = {b"docs/RI-P01-CONS-01-PILOT-READINESS.md"}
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


def verify_a01b_scope(expected, current):
    """Only documentation and review tooling may change in this successor."""
    require(len(expected) == 134, "unexpected A01B baseline inventory")
    require(set(expected) <= set(current), "unexpected A01B deletion")
    require(set(current) - set(expected) == A01B_ADDITIONS,
            "unexpected A01B additions")
    require({p for p in expected if current[p] != expected[p]} == A01B_MODIFIED,
            "unexpected A01B modifications")
    require(all(current[p].startswith(b"100644 blob ")
                for p in A01B_MODIFIED | A01B_ADDITIONS), "A01B mode mismatch")
    require(len(current) == 139, "unexpected A01B candidate inventory")


def verify_remediation_scope(expected, current):
    require(len(expected) == 139, "unexpected remediation baseline inventory")
    require(set(expected) <= set(current), "unexpected remediation deletion")
    require(set(current) - set(expected) == REMEDIATION_ADDITIONS,
            "unexpected remediation additions")
    require({p for p in expected if current[p] != expected[p]} ==
            REMEDIATION_MODIFIED, "unexpected remediation modifications")
    require(all(current[p].startswith(b"100644 blob ")
                for p in REMEDIATION_MODIFIED | REMEDIATION_ADDITIONS),
            "remediation path mode mismatch")
    require(current[REMEDIATION_APP] == b"100644 blob " + REMEDIATION_APP_BLOB.encode(),
            "remediation application blob mismatch")
    require(len(current) == 142, "unexpected remediation inventory")


def verify_boundary_scope(expected, current):
    require(len(expected) == 142, "unexpected boundary parent inventory")
    require(set(expected) <= set(current), "unexpected boundary deletion")
    require(set(current) - set(expected) == BOUNDARY_ADDITIONS,
            "unexpected boundary additions")
    require({p for p in expected if current[p] != expected[p]} ==
            BOUNDARY_MODIFIED, "unexpected boundary modifications")
    require(all(current[p].startswith(b"100644 blob ")
                for p in BOUNDARY_MODIFIED | BOUNDARY_ADDITIONS),
            "boundary path mode mismatch")
    require(current[REMEDIATION_APP] == b"100644 blob " + BOUNDARY_APP_BLOB.encode()
            and current[BOUNDARY_MODULE] == b"100644 blob " + BOUNDARY_MODULE_BLOB.encode(),
            "boundary application blob mismatch")
    require(len(current) == 145, "unexpected boundary inventory")


def verify_coverage_scope(expected, current):
    require(len(expected) == 145, "unexpected coverage parent inventory")
    require(set(expected) <= set(current), "unexpected coverage deletion")
    require(set(current) - set(expected) == COVERAGE_ADDITIONS,
            "unexpected coverage additions")
    require({p for p in expected if current[p] != expected[p]} ==
            COVERAGE_MODIFIED, "unexpected coverage modifications")
    require(all(current[p].startswith(b"100644 blob ")
                for p in COVERAGE_MODIFIED | COVERAGE_ADDITIONS),
            "coverage path mode mismatch")
    require(current[BOUNDARY_MODULE] == b"100644 blob " + COVERAGE_APP_BLOB.encode(),
            "coverage application blob mismatch")
    require(len(current) == 146, "unexpected coverage inventory")


def verify_membership_scope(expected, current):
    require(len(expected) == 146, "unexpected membership parent inventory")
    require(set(expected) <= set(current), "unexpected membership deletion")
    require(set(current) - set(expected) == MEMBERSHIP_ADDITIONS,
            "unexpected membership additions")
    require({p for p in expected if current[p] != expected[p]} ==
            MEMBERSHIP_MODIFIED, "unexpected membership modifications")
    require(all(current[p].startswith(b"100644 blob ")
                for p in MEMBERSHIP_MODIFIED | MEMBERSHIP_ADDITIONS),
            "membership path mode mismatch")
    require(current[MEMBERSHIP_MODULE] == b"100644 blob " + MEMBERSHIP_APP_BLOB.encode(),
            "membership application blob mismatch")
    require(len(current) == 148, "unexpected membership inventory")


def verify_p01_scope(expected, current):
    require(len(expected) == 148, "unexpected P01 parent inventory")
    require(set(expected) <= set(current), "unexpected P01 deletion")
    require(set(current) - set(expected) == P01_ADDITIONS,
            "unexpected P01 additions")
    require({p for p in expected if current[p] != expected[p]} ==
            P01_MODIFIED, "unexpected P01 modifications")
    require(all(current[p].startswith(b"100644 blob ")
                for p in P01_MODIFIED | P01_ADDITIONS), "P01 mode mismatch")
    require(all(current[p] == entry for p, entry in P01_BLOBS.items()),
            "P01 reviewed harness blob mismatch")
    require(len(current) == 149, "unexpected P01 inventory")


def check():
    for ref in (STORED, LIVE, UNION, DOC_MAIN, DOC_HISTORICAL, DOC_UNION, A01B_BASE):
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
    require(git("rev-parse", A01B_BASE + "^{tree}").decode().strip() == A01B_BASE_TREE,
            "frozen A01B base tree mismatch")
    baseline = tree(A01B_BASE)
    verify_documentation_scope(frozen_document_union(), baseline)
    git("merge-base", "--is-ancestor", REMEDIATION_BASE, "HEAD")
    require(git("rev-parse", REMEDIATION_BASE + "^{tree}").decode().strip() ==
            REMEDIATION_TREE, "frozen remediation parent tree mismatch")
    before = tree(REMEDIATION_BASE)
    verify_a01b_scope(baseline, before)
    git("merge-base", "--is-ancestor", BOUNDARY_BASE, "HEAD")
    require(git("rev-parse", BOUNDARY_BASE + "^{tree}").decode().strip() ==
            BOUNDARY_TREE, "frozen 01A.2 parent tree mismatch")
    prior = tree(BOUNDARY_BASE)
    verify_remediation_scope(before, prior)
    git("merge-base", "--is-ancestor", COVERAGE_BASE, "HEAD")
    require(git("rev-parse", COVERAGE_BASE + "^{tree}").decode().strip() ==
            COVERAGE_TREE, "frozen 01B parent tree mismatch")
    boundary = tree(COVERAGE_BASE)
    verify_boundary_scope(prior, boundary)
    git("merge-base", "--is-ancestor", MEMBERSHIP_BASE, "HEAD")
    require(git("rev-parse", MEMBERSHIP_BASE + "^{tree}").decode().strip() ==
            MEMBERSHIP_TREE, "frozen 01C parent tree mismatch")
    coverage = tree(MEMBERSHIP_BASE)
    verify_coverage_scope(boundary, coverage)
    git("merge-base", "--is-ancestor", P01_BASE, "HEAD")
    require(git("rev-parse", P01_BASE + "^{tree}").decode().strip() ==
            P01_TREE, "frozen 01D parent tree mismatch")
    membership = tree(P01_BASE)
    verify_membership_scope(coverage, membership)
    verify_p01_scope(membership, tree("HEAD"))
    # Track content and mode drift in the checkout, not untracked local data.
    git("diff", "--exit-code", "HEAD", "--")
    print("PASS historical CONS-01C scope: 127-blob union and 131-blob main")
    print("PASS CONS-01B: 132-blob documentary union, 130 unchanged, two review modifications, two additions")
    print("PASS original #21 document and all runtime/schema bytes preserved")
    print("PASS A01B: 134 prior blobs, 127 unchanged, seven document/review changes, five additions")
    print("PASS accepted #24 source/tests; historical A03 remains pinned")
    print("PASS remediation: 139 original blobs, 133 unchanged, six reviewed changes, three additions")
    print("PASS 01B: 142 parent blobs, 136 unchanged, six modifications, three additions")
    print("PASS 01C: 145 parent blobs, 139 unchanged, six modifications, one addition")
    print("PASS 01D: 146 parent blobs, 141 unchanged, five modifications, two additions")
    print("PASS P01: 148 parent blobs, 140 unchanged, eight harness/guard changes, one document; application unchanged")
    print("Scope: source candidate only. No operational or physical acceptance.")


if __name__ == "__main__":
    try:
        check()
    except ScopeError as error:
        raise SystemExit("RI-A01B HOLD: " + str(error))
