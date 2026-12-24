#!/usr/bin/env bash
# Usage: build-setup-bundle.sh /ABSOLUTE/NEW_DIRECTORY, from a clean checkout.
# Downloads public dependencies, seals them, then proves an install and the
# offline setup command without network. Prints commit and manifest digest.
set -euo pipefail
test "$#" = 1
out="$1"
case "$out" in /*) ;; *) echo "ABSOLUTE_PATH_REQUIRED" >&2; exit 1;; esac
state="$(git status --porcelain --untracked-files=all)"  # a failing git stops here
test -z "$state" || { echo "CHECKOUT_NOT_CLEAN" >&2; exit 1; }
commit="$(git rev-parse HEAD)"
mkdir -m 700 "$out"
mkdir -p "$out/bundle/wheels" "$out/source"
# Build from the exact commit: no build directory left in the checkout.
git archive "$commit" | tar -x -C "$out/source"
python -m pip wheel --quiet --disable-pip-version-check "$out/source" --wheel-dir "$out/bundle/wheels" >&2
manifest="$(python -B ops/portable/seal.py "$out/bundle")"
python -B ops/portable/install.py "$out/bundle" "$manifest" "$out/release" >&2
setup="$out/release/venv/bin/simmer-master-setup"
env -i HOME="$out" PATH=/usr/bin:/bin "$setup" --check-public-profile SX_MAINNET_PUBLIC \
  --release-dir "$out/release" --artifact-sha256 "$manifest" > "$out/check.json" 2>&1 || { cat "$out/check.json" >&2; exit 1; }
python - "$out/check.json" <<'PY' >&2
import json, sys
report = json.load(open(sys.argv[1], encoding="utf-8"))
assert report["artifact"] == "MATCHED_LOCAL_INSTALL_RECEIPT" and report["descriptor_check"] == "PASS"
assert report["provider_calls"] == 0 and report["local_launch_ready"] is False
PY
printf 'commit=%s\nmanifest_sha256=%s\nwheels=%s\n' "$commit" "$manifest" "$(ls "$out/bundle/wheels" | wc -l)"
