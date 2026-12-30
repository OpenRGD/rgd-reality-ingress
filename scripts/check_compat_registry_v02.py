#!/usr/bin/env python3
"""RI-A01B dated engineering snapshot validation, offline and development-only.

The historical v0.1 checker and schema remain unchanged. This successor
checks the new inventory and local pins, not remote execution or authority.
"""
from pathlib import Path
import json
import sys

from jsonschema import Draft202012Validator, FormatChecker

if __package__:
    from . import check_compat_registry as old
    from . import check_live_consolidation as guard
else:
    import check_compat_registry as old
    import check_live_consolidation as guard

ROOT = old.ROOT
FOLDER = ROOT / "docs" / "compatibility"
SNAPSHOT = FOLDER / "registry.snapshot-2026-12-23.json"
SCHEMA = FOLDER / "registry.v0.2.schema.json"
BASELINE = "53330fec13fea6e53dd5d15cf86e4a7d8d981bd7"
TREE = "53021ca1f48b94b66e9c9a7a12c12e9577c323f1"
RI_REFS = {
    "RI-MAIN": (BASELINE, 26, "merged_main", "source_pass"),
    "RI-LIVE-22": ("0ac1502e805dbb060b5eab6bdda09e48a7d83161", 22, "closed_consolidated", "change"),
    "RI-LIVE-24": ("b99f6712e04ae43f2fd0d5d02e75c52353a7bc04", 24, "closed_consolidated", "accept_scoped"),
    "RI-A04B-27": ("e2a8f8913ba8fc158858570bb536339c4ace10a4", 27, "open_draft", "change"),
    "RI-A04B-28": ("5b041bf397073b516b91122a18c0da913a02d162", 28, "open_draft", "change"),
    "RI-A04B-29": ("bfe9e36d8f7878bbc8facf023e28a13d83ce5583", 29, "open_draft", "source_pass"),
}
ORIGINAL_ROUTES = {f"RI-H{i:02d}" for i in range(1, 11)}
ADDITIONAL_ROUTES = {"RI-X01", "RI-X02"}
OWNER_NAMES = {"CAL", "PROP", "COG", "EVOL"}


def require(ok, reason):
    if not ok:
        raise old.RegistryError(reason)


def local_scope(path):
    return (path.startswith(("src/reality_ingress/", "contracts/"))
            or path == "pyproject.toml"
            or (path.startswith("docs/compatibility/registry") and path.endswith(".json")))


def validate_snapshot(doc, schema):
    Draft202012Validator.check_schema(schema)
    errors = sorted(Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(doc),
                    key=lambda error: str(list(error.path)))
    require(not errors, "invalid v0.2 snapshot shape")
    base = doc["baseline"]
    require((base["commit"], base["tree"], base["tracked_blobs"], base["package_version"]) ==
            (BASELINE, TREE, 134, "0.4.0"), "historical baseline mismatch")
    pins = base["frozen_files"]
    paths = [item["path"] for item in pins]
    require(len(paths) == len(set(paths)) == 34, "local pin inventory mismatch")
    require(all(old.safe_path(path) and local_scope(path) for path in paths),
            "invalid local pin path")
    records = doc["checkpoints"]
    by_id = {record["id"]: record for record in records}
    require(len(by_id) == len(records) == 19, "checkpoint inventory mismatch")
    for key, expected in RI_REFS.items():
        row = by_id.get(key)
        require(row is not None and row["repository"] == base["repository"]
                and tuple(row[k] for k in ("commit", "pull_request",
                    "state_at_review", "disposition")) == expected,
                "RI checkpoint drift or historical promotion")
    seen_runs = set()
    for record in records:
        check = record["ci"]
        if record["evidence_kind"] in ("documentary_review", "source_observation"):
            require(check is None and record["disposition"] == "review_only",
                    "documentary/observed source is not executed conformance")
        else:
            require(check is not None, "missing test evidence")
        if check is not None:
            require(check["tested_commit"] == record["commit"],
                    "CI head does not match checkpoint")
            require(check["success"] <= check["returned"], "invalid CI count")
            if record["disposition"] in ("source_pass", "accept_scoped"):
                require(check["success"] == check["returned"], "unresolved failed workflow")
            key = (record["repository"], check["example_run_id"])
            require(key not in seen_runs, "duplicate CI run")
            seen_runs.add(key)
        if record["state_at_review"] == "observed_main":
            require(record["pull_request"] is None, "observed main is not a PR head")
    require(by_id.get("CHR-16", {}).get("evidence_kind") == "independent_synthetic"
            and by_id["CHR-16"]["disposition"] == "accept_scoped",
            "independent receiver-order scope missing")
    original, supplemental = doc["historical_routes"], doc["supplemental_routes"]
    require({row["id"] for row in original} == ORIGINAL_ROUTES
            and {row["id"] for row in supplemental} == ADDITIONAL_ROUTES,
            "original routes and supplementary routes must remain distinct")
    referenced = set()
    for row in original + supplemental:
        refs = row["checkpoints"]
        pending = row["status"] in ("awaiting_return", "blocked_repository_unavailable")
        require(bool(refs) != pending, "route evidence/status mismatch")
        require(set(refs) <= set(by_id) and not set(refs) & set(RI_REFS),
                "route references unknown or inappropriate checkpoint")
        referenced.update(refs)
    require(referenced == set(by_id) - set(RI_REFS), "unreferenced owner checkpoint")
    review = doc["a04b_review"]
    accepts, pending = set(review["independent_accepts"]), set(review["pending"])
    require(not accepts and pending == OWNER_NAMES, "no independent #29 acceptance recorded")
    require(set(review["purpose_holds"]) == {"proprioception", "evolution"},
            "unreviewed purpose expansion")
    require(sum(bool(row["checkpoints"]) for row in original) == 8,
            "original returned-route count mismatch")


def verify_local(doc):
    """Validate historical pins and the explicit, exact A03 remediation delta."""
    require(guard.git("rev-parse", BASELINE + "^{tree}").decode().strip() == TREE,
            "baseline Git tree mismatch")
    tree = guard.tree(BASELINE)
    require(len(tree) == 134, "baseline tree inventory mismatch")
    expected = {p.decode(): entry.decode().split(" ") for p, entry in tree.items()
                if local_scope(p.decode())}
    actual = {item["path"]: [item["mode"], "blob", item["git_blob_sha1"]]
              for item in doc["baseline"]["frozen_files"]}
    require(expected == actual, "snapshot pins differ from exact baseline tree")
    for rel, (_, _, sha) in actual.items():
        path = ROOT
        for part in rel.split("/"):
            path = path / part
            require(not path.is_symlink(), "symlink in historical pin")
        require(path.is_file(), "missing historical pin")
        with path.open("rb") as file:
            data = file.read(old.MAX_FILE + 1)
        if rel.encode() == guard.REMEDIATION_APP:
            original = guard.git("show", BASELINE + ":" + rel)
            require(len(original) <= old.MAX_FILE and old.git_blob_sha1(original) == sha,
                    "historical A03 pin mismatch")
            require(len(data) <= old.MAX_FILE and
                    old.git_blob_sha1(data) == guard.BOUNDARY_APP_BLOB,
                    "exact remediation A03 pin mismatch")
            prior = guard.tree(guard.BOUNDARY_BASE)
            guard.verify_remediation_scope(guard.tree(guard.REMEDIATION_BASE), prior)
            boundary = guard.tree(guard.COVERAGE_BASE)
            guard.verify_boundary_scope(prior, boundary)
            coverage = guard.tree(guard.MEMBERSHIP_BASE)
            guard.verify_coverage_scope(boundary, coverage)
            membership = guard.tree(guard.P01_BASE)
            guard.verify_membership_scope(coverage, membership)
            guard.verify_p01_scope(membership, guard.tree("HEAD"))
        else:
            require(len(data) <= old.MAX_FILE and old.git_blob_sha1(data) == sha,
                    "historical pin bytes changed")


def summary(doc):
    return {
        "registry_status": "VALID_DATED_ENGINEERING_SNAPSHOT",
        "snapshot_date": doc["snapshot_date"],
        "historical_routes": len(doc["historical_routes"]),
        "returned_routes": sum(bool(row["checkpoints"]) for row in doc["historical_routes"]),
        "supplemental_routes": len(doc["supplemental_routes"]),
        "checkpoints": len(doc["checkpoints"]),
        "local_pins": len(doc["baseline"]["frozen_files"]),
        "independent_a04b_accepts": len(doc["a04b_review"]["independent_accepts"]),
        "runtime_authority": False,
        "physical_commissioning": False,
        "remote_ci_reexecuted": False,
    }


def main():
    try:
        # Validate both immutable earlier snapshots with their original checker.
        legacy_schema = old.load_json(ROOT / old.SCHEMA)
        for path in (ROOT / old.REGISTRY,
                     FOLDER / "registry.snapshot-2026-11-26-cal-021-c.json"):
            prior = old.load_json(path)
            old.validate_registry(prior, legacy_schema)
            old.verify_files(prior, ROOT)
            old.verify_git_baseline(prior, ROOT)
        doc, schema = old.load_json(SNAPSHOT), old.load_json(SCHEMA)
        validate_snapshot(doc, schema)
        verify_local(doc)
        print(json.dumps(summary(doc), sort_keys=True))
        return 0
    except (old.RegistryError, guard.ScopeError, OSError, ValueError, TypeError, KeyError) as exc:
        print("A01B INVALID:", str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
