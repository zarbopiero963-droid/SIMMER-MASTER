#!/usr/bin/env bash
# Synthetic U40 gate for a disposable GitHub-hosted Linux runner only.
set -Eeuo pipefail
umask 077
phase=${1:?}
case "$phase" in A|B|A-return) ;; *) exit 2 ;; esac
: "${CANDIDATE:?}" "${RUNNER_TEMP:?}" "${GITHUB_OUTPUT:?}"
test "${GITHUB_ACTIONS:-}" = true
[[ "$CANDIDATE" =~ ^[0-9a-f]{40}$ ]]
test "$(git rev-parse HEAD)" = "$CANDIDATE"
test "$(ps -p 1 -o comm=)" = systemd
boot=$(cat /proc/sys/kernel/random/boot_id)
root="$RUNNER_TEMP/u40"
mkdir -m 700 -p "$root"
baseline=7266c75862f58a85d86dc8d5b2627bfb2011c6d8
release=$baseline
source_tree="$PWD/u40-baseline"
if [[ "$phase" == B ]]; then
  release=$CANDIDATE
  source_tree=$PWD
fi
if [[ "$phase" != A-return ]]; then
  test "$(git -C "$source_tree" rev-parse HEAD)" = "$release"
  test -z "$(git -C "$source_tree" status --porcelain --untracked-files=no)"
fi
if [[ "$phase" == A ]]; then
  mkdir -m 700 -p "$root/bundle/wheels"
  python -m pip wheel "$source_tree" --wheel-dir "$root/bundle/wheels"
  WHEEL_SHA=$(python ops/portable/seal.py "$root/bundle")
else
  : "${WHEEL_SHA:?}" "${PREVIOUS_SHA:?}" "${FENCE_SHA:?}" "${A_BOOT:?}" "${PREVIOUS_APP:?}" "${PREVIOUS_WHEEL:?}"
  [[ "$WHEEL_SHA" =~ ^[0-9a-f]{64}$ && "$PREVIOUS_SHA" =~ ^[0-9a-f]{64}$ &&
     "$FENCE_SHA" =~ ^[0-9a-f]{64}$ && "$PREVIOUS_APP" =~ ^[0-9a-f]{64}$ &&
     "$PREVIOUS_WHEEL" =~ ^[0-9a-f]{64}$ ]]
  test "$boot" != "$A_BOOT"
  previous_release=$baseline
  previous_boot=$A_BOOT
  if [[ "$phase" == A-return ]]; then
    test "$boot" != "${B_BOOT:?}"
    previous_release=$CANDIDATE
    previous_boot=$B_BOOT
  fi
  test "$(sha256sum "$root/inbound/handoff.json" | cut -d' ' -f1)" = "$PREVIOUS_SHA"
  test "$(sha256sum "$root/inbound/fence.json" | cut -d' ' -f1)" = "$FENCE_SHA"
  test "$(jq -r '.release' "$root/inbound/handoff.json")" = "$previous_release"
  test "$(jq -r '.boot' "$root/inbound/handoff.json")" = "$previous_boot"
  test "$(jq -r '.application_sha' "$root/inbound/handoff.json")" = "$PREVIOUS_APP"
  test "$(jq -r '.wheel_bundle_sha' "$root/inbound/handoff.json")" = "$PREVIOUS_WHEEL"
  python ops/portable/install.py "$root/bundle" "$WHEEL_SHA"
  if [[ "$phase" == B ]]; then
    # Change only the application wheel; require byte-identical verified dependencies.
    test "$WHEEL_SHA" = "$PREVIOUS_WHEEL"
    deps_filter='.wheels | with_entries(select(.key | startswith("simmer_master-") | not))'
    jq -S "$deps_filter" "$root/bundle/manifest.json" > "$root/deps-before.json"
    mapfile -t old_app < <(find "$root/bundle/wheels" -maxdepth 1 -type f -name 'simmer_master-*.whl')
    test "${#old_app[@]}" = 1
    test "$(sha256sum "${old_app[0]}" | cut -d' ' -f1)" = "$PREVIOUS_APP"
    if python ops/hard-final/verify_portable_wheel.py "$source_tree" "$release" "${old_app[0]}" > "$root/old-as-new.log" 2>&1; then
      echo "Baseline application incorrectly matched candidate source" >&2; exit 1
    fi
    grep -Fq "Wheel Python inventory differs from tracked source" "$root/old-as-new.log"
    echo "Old wheel rejected against exact candidate source"
    rm -- "${old_app[0]}" "$root/bundle/manifest.json"
    python -m pip wheel --no-deps "$source_tree" --wheel-dir "$root/bundle/wheels"
    WHEEL_SHA=$(python ops/portable/seal.py "$root/bundle")
    jq -S "$deps_filter" "$root/bundle/manifest.json" > "$root/deps-after.json"
    cmp "$root/deps-before.json" "$root/deps-after.json"
    echo "Non-application wheel names and byte digests unchanged"
  fi
fi
mkdir -m 700 "$root/state" "$root/outbound"
mapfile -t apps < <(find "$root/bundle/wheels" -maxdepth 1 -type f -name 'simmer_master-*.whl')
test "${#apps[@]}" = 1
application_sha=$(sha256sum "${apps[0]}" | cut -d' ' -f1)
if [[ "$phase" != A ]]; then test "$application_sha" != "$PREVIOUS_APP"; fi
if [[ "$phase" == A-return ]]; then
  test "$application_sha" = "${BASELINE_APP:?}"
else
  python ops/hard-final/verify_portable_wheel.py "$source_tree" "$release" "${apps[0]}"
fi
jq -n --arg release "$release" --arg application_sha "$application_sha" --arg wheel_bundle_sha "$WHEEL_SHA" \
  '{release:$release,application_sha:$application_sha,wheel_bundle_sha:$wheel_bundle_sha}' > "$root/state/release.json"
python ops/portable/install.py "$root/bundle" "$WHEEL_SHA" "$root/release"
py="$root/release/venv/bin/python"
script="$PWD/ops/hard-final/portable_fixture.py"
build=$(printf '%s %s %s %s\n' "$CANDIDATE" "$release" "$WHEEL_SHA" "$application_sha" | sha256sum | cut -d' ' -f1)
unit=u40-portability-fixture.service
cleanup() {
  result=$?
  if [ "$result" -ne 0 ]; then sudo journalctl -u "$unit" --no-pager -n 40 || true; fi
  sudo systemctl stop "$unit" || true
}
trap cleanup EXIT
sudo install -d /usr/local/lib/systemd/system
printf '[Service]\nUser=%s\nRestart=on-failure\nRestartSec=1\nPrivateNetwork=yes\nNoNewPrivileges=yes\nUMask=0077\nExecStart=%s -I %s supervise %s %s %s %s %s %s\n' \
  "$(id -un)" "$py" "$script" "$root/state" "$phase" "$CANDIDATE" "$build" \
  "$root/inbound" "${PREVIOUS_SHA:-none}" |
  sudo tee "/usr/local/lib/systemd/system/$unit" >/dev/null
sudo systemctl daemon-reload
sudo systemctl start "$unit"
for _ in {1..100}; do test ! -s "$root/state/result.json" || break; sleep 0.2; done
test -s "$root/state/result.json"
test "$(systemctl show -p ActiveState --value "$unit")" = active
pid=$(systemctl show -p MainPID --value "$unit")
test "$pid" -gt 0
test "$(sudo readlink "/proc/$pid/ns/net")" != "$(readlink /proc/self/ns/net)"
cat "$root/state/result.json"
cp "$root/state/result.json" "$root/outbound/result.json"
"$py" -I "$script" pause "$root/state" "$phase" "$CANDIDATE" "$build" "$root/outbound"
sudo systemctl mask --now "$unit"
if sudo systemctl start "$unit"; then echo 'Fenced source could restart' >&2; exit 1; fi
active=$(systemctl show -p ActiveState --value "$unit")
pid=$(systemctl show -p MainPID --value "$unit")
unit_state=$(systemctl show -p UnitFileState --value "$unit")
test "$active" = inactive; test "$pid" = 0; test "$unit_state" = masked
"$py" -I "$script" source "$root/state" "$phase" "$CANDIDATE" "$build" "$root/outbound"
sha=$(sha256sum "$root/outbound/handoff.json" | cut -d' ' -f1)
jq -n --arg hash "$sha" --arg active "$active" --arg state "$unit_state" --argjson pid "$pid" \
  '{handoff_sha256:$hash,active_state:$active,main_pid:$pid,unit_state:$state,restart_denied:true}' > "$root/outbound/fence.json"
fence=$(sha256sum "$root/outbound/fence.json" | cut -d' ' -f1)
printf 'boot=%s\nwheel=%s\nhandoff=%s\nfence=%s\n' "$boot" "$WHEEL_SHA" "$sha" "$fence" >> "$GITHUB_OUTPUT"
printf 'application=%s\n' "$application_sha" >> "$GITHUB_OUTPUT"
