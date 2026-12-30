#!/usr/bin/env python3
"""Check the immutable reviewed RI stack; no network or device access.

This is an engineering drift check, NOT validation of a remote CI result,
approval, installation, authorization, or hardware readiness.
"""
from pathlib import Path
import json
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "docs/integration/stack-review-2026-11-28.json"
TOP = "60c41b333527dfed6205d4bf0bae4926a6e3bae3"
ORIGINAL = "5372f758df79c93fc887f3858d878635447f4a4d"
# Explicit successor scope. Original #14 and its historical guard remain
# immutable; do not generalize this exception to other files or revisions.
COMPAT_PARENT = "30a10bd123e4b8d88a5faae26a5254b4d16cdf4e"
COMPAT_BLOBS = {
    "src/reality_ingress/bounded_intake.py": "250819ed97d51e2cb1c343d38b43d10c2a2abd55",
    "tests_integration_owner/test_private_producer.py": "3d715100bc0a7002b903f9139b2786623c0f8101",
}
COMPAT_GUARD = "scripts/check_integration_stack.py"
A01B_PARENT = "53330fec13fea6e53dd5d15cf86e4a7d8d981bd7"
EXPECTED = (4, 7, 8, 9, 10, 11, 12, 13)
SCHEMA = "contracts/consumer-observation-ref.v0.1-candidate.schema.json"
SCHEMA_BLOB = "3d92e074e71593bf6db0a735394c628ea131668d"

def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, timeout=20)

def require(ok, message):
    if not ok:
        raise ValueError(message)

def tree(commit):
    result = {}
    for item in git("ls-tree", "-r", "-z", commit).split(b"\0"):
        if item:
            meta, path = item.split(b"\t", 1)
            result[path] = meta
    return result

def check():
    data = json.loads(SNAPSHOT.read_bytes())
    require(data["reviewed_stack_head"] == TOP, "reviewed stack pin changed")
    require(all(data[k] is False for k in ("normative", "physical_commissioning",
                                            "deployment_authorized")), "authority escalation")
    stack = data["stack"]
    require(tuple(s["pr"] for s in stack) == EXPECTED, "stack order changed")
    require(stack[0]["head"] == ORIGINAL and stack[-1]["head"] == TOP, "baseline changed")
    for i, step in enumerate(stack):
        require(step["state_at_review"] == "open_draft", "historic state changed")
        if i:
            require(step["base"] == stack[i-1]["head"], "stack dependency mismatch")
        git("merge-base", "--is-ancestor", step["base"], step["head"])
        git("merge-base", "--is-ancestor", step["head"], "HEAD")
        if i:
            before, after = tree(step["base"]), tree(step["head"])
            require(all(after.get(p) == meta for p, meta in before.items()),
                    "historical stack step changed existing files")
    # Preserve the exact historic accepted scope. The dated documentary
    # successor has its own strict delta check; do not broaden COMPAT_BLOBS.
    git("merge-base", "--is-ancestor", A01B_PARENT, "HEAD")
    before, after = tree(TOP), tree(A01B_PARENT)
    git("merge-base", "--is-ancestor", COMPAT_PARENT, "HEAD")
    original_parent = tree(COMPAT_PARENT)
    changed = {p.decode("utf-8") for p, meta in original_parent.items()
               if after.get(p) != meta}
    require(changed == set(COMPAT_BLOBS) | {COMPAT_GUARD},
            "unexpected changes beyond explicit RI-IMU-COMPAT-02 successor scope")
    for path, sha in COMPAT_BLOBS.items():
        if path == "src/reality_ingress/bounded_intake.py":
            # The historical a5 blob is checked on its original tree below;
            # the explicit remediation guard checks the successor and worktree.
            require(git("rev-parse", A01B_PARENT + ":" + path).decode().strip() == sha,
                    "historical a5 blob mismatch")
            require(git("hash-object", path).decode().strip() == "58c429a975dc460c5278de1c0ba7d8b30ebe49d3",
                    "01B a5 successor blob mismatch")
        elif path == "tests_integration_owner/test_private_producer.py":
            require(git("rev-parse", A01B_PARENT + ":" + path).decode().strip() == sha,
                    "historical a5 owner rehearsal mismatch")
            require(git("hash-object", path).decode().strip() == "200b977f67fb070af0103cb64f9e53c3bfc5e2fc",
                    "P01 owner rehearsal blob mismatch")
        else:
            require(git("hash-object", path).decode().strip() == sha,
                    "reviewed successor blob mismatch")
        require(after.get(path.encode()) == b"100644 blob " + sha.encode(),
                "reviewed successor tree entry mismatch")
    require(all(after.get(p) == meta for p, meta in before.items()
                if p.decode("utf-8") not in COMPAT_BLOBS),
            "unexpected historical stack drift")
    require(git("hash-object", SCHEMA).decode().strip() == SCHEMA_BLOB, "schema pin mismatch")
    # Also ensure working tree bytes match tracked HEAD. Untracked local data is
    # outside the Git snapshot and must not be included in any pilot artifact.
    git("diff", "--exit-code", "HEAD", "--")
    require(len(data["reviewed_stack_ci"]) == 8 and
            all(c["head"] == TOP and c["conclusion"] == "success"
                for c in data["reviewed_stack_ci"]), "recorded CI head mismatch")
    subprocess.run([sys.executable, str(ROOT / "scripts/check_live_consolidation.py")],
                   check=True)
    return {"status":"REVIEWED_EXPLICIT_COMPAT_SUCCESSOR","stack_steps":len(stack),
            "preserved_parent_files":len(original_parent)-len(changed),
            "reviewed_changed_paths":len(changed), "remote_ci_verified_by_checker":False,
            "physical_authorized":False}

if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
