#!/usr/bin/env bash
# Prune outdated GitHub Actions caches for shared prefixes.
#
# Usage:
#   scripts/prune-caches.sh startup <prefix> [prefix ...]
#   scripts/prune-caches.sh post-save <prefix> <saved_key>
set -euo pipefail

mode=${1:?usage: prune-caches.sh <startup|post-save> ...}
shift

if [[ -z "${GH_TOKEN:-}" || -z "${GITHUB_REPOSITORY:-}" ]]; then
    echo "Skipping cache prune: GH_TOKEN or GITHUB_REPOSITORY is unset."
    exit 0
fi

export MODE="$mode"
export DEFAULT_BRANCH="${DEFAULT_BRANCH:-master}"

python3 - "$@" <<'PY'
import json
import os
import subprocess
import sys
import time

repo = os.environ["GITHUB_REPOSITORY"]
mode = os.environ["MODE"]
current_ref = os.environ.get("GITHUB_REF", "")
default_ref = f"refs/heads/{os.environ.get('DEFAULT_BRANCH', 'master')}"


def gh_json(endpoint):
    proc = subprocess.run(
        ["gh", "api", "--paginate", endpoint],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        print(f"::warning::Failed to list caches ({proc.stderr.strip()})")
        return []
    caches = []
    decoder = json.JSONDecoder()
    raw = proc.stdout.strip()
    pos = 0
    while pos < len(raw):
        while pos < len(raw) and raw[pos].isspace():
            pos += 1
        if pos >= len(raw):
            break
        obj, pos = decoder.raw_decode(raw, pos)
        caches.extend(obj.get("actions_caches", []))
    return caches


def delete_cache(entry):
    cid = entry["id"]
    size_mb = entry.get("size_in_bytes", 0) / (1024 * 1024)
    proc = subprocess.run(
        ["gh", "api", "-X", "DELETE", f"repos/{repo}/actions/caches/{cid}"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode == 0:
        print(f"  deleted id={cid} ref={entry.get('ref')} size={size_mb:.1f}MiB key={entry.get('key')}")
    else:
        print(f"  skip-delete id={cid} (already gone or error): {proc.stderr.strip()}")


all_caches = gh_json(f"repos/{repo}/actions/caches?per_page=100")

if mode == "startup":
    prefixes = sys.argv[1:]
    for prefix in prefixes:
        matched = [c for c in all_caches if c.get("key", "").startswith(prefix)]
        matched.sort(key=lambda c: c.get("created_at", ""), reverse=True)
        print(f"[startup] prefix={prefix} matched={len(matched)} current_ref={current_ref}")
        if not matched:
            continue

        keep_ids = set()
        default_entries = [c for c in matched if c.get("ref") == default_ref]
        if default_entries:
            keep_ids.add(default_entries[0]["id"])
        if current_ref and current_ref != default_ref:
            branch_entries = [c for c in matched if c.get("ref") == current_ref]
            if branch_entries:
                keep_ids.add(branch_entries[0]["id"])

        for c in matched:
            if c["id"] in keep_ids:
                size_mb = c.get("size_in_bytes", 0) / (1024 * 1024)
                print(f"  keep    id={c['id']} ref={c.get('ref')} size={size_mb:.1f}MiB key={c.get('key')}")
            else:
                delete_cache(c)

elif mode == "post-save":
    if len(sys.argv) < 3:
        sys.exit("post-save requires <prefix> <saved_key>")
    prefix, saved_key = sys.argv[1], sys.argv[2]
    matched = []
    saved_entries = []
    for attempt in range(2):
        if attempt > 0:
            time.sleep(3)
            all_caches = gh_json(f"repos/{repo}/actions/caches?per_page=100")
        matched = [c for c in all_caches if c.get("key", "").startswith(prefix)]
        matched.sort(key=lambda c: c.get("created_at", ""), reverse=True)
        saved_entries = [c for c in matched if c.get("key") == saved_key and c.get("ref") == current_ref]
        if saved_entries:
            break
    print(f"[post-save] prefix={prefix} saved_key={saved_key} matched={len(matched)} current_ref={current_ref}")

    if not saved_entries:
        print("  saved key not yet visible in API; skipping post-save prune (next startup will clean up)")
        sys.exit(0)

    keep_ids = {saved_entries[0]["id"]}
    if current_ref != default_ref:
        default_entries = [c for c in matched if c.get("ref") == default_ref]
        if default_entries:
            keep_ids.add(default_entries[0]["id"])

    for c in matched:
        if c["id"] in keep_ids:
            size_mb = c.get("size_in_bytes", 0) / (1024 * 1024)
            print(f"  keep    id={c['id']} ref={c.get('ref')} size={size_mb:.1f}MiB key={c.get('key')}")
        else:
            delete_cache(c)
else:
    sys.exit(f"Unknown mode: {mode}")
PY
