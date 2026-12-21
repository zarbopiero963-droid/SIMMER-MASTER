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
if [[ "$phase" == A ]]; then
  mkdir -m 700 -p "$root/bundle/wheels"
  python -m pip wheel . --wheel-dir "$root/bundle/wheels"
  WHEEL_SHA=$(python ops/portable/seal.py "$root/bundle")
else
  : "${WHEEL_SHA:?}" "${PREVIOUS_SHA:?}" "${FENCE_SHA:?}" "${A_BOOT:?}"
  [[ "$WHEEL_SHA" =~ ^[0-9a-f]{64}$ && "$PREVIOUS_SHA" =~ ^[0-9a-f]{64}$ && "$FENCE_SHA" =~ ^[0-9a-f]{64}$ ]]
  test "$boot" != "$A_BOOT"
  if [[ "$phase" == A-return ]]; then
    test "$boot" != "${B_BOOT:?}"
  fi
  test "$(sha256sum "$root/inbound/handoff.json" | cut -d' ' -f1)" = "$PREVIOUS_SHA"
  test "$(sha256sum "$root/inbound/fence.json" | cut -d' ' -f1)" = "$FENCE_SHA"
fi
mkdir -m 700 "$root/state" "$root/outbound"
python ops/portable/install.py "$root/bundle" "$WHEEL_SHA" "$root/release"
py="$root/release/venv/bin/python"
script="$PWD/ops/hard-final/portable_fixture.py"
pin_lane=A
if [[ "$phase" == B ]]; then pin_lane=B; fi
build=$(printf '%s %s %s\n' "$CANDIDATE" "$WHEEL_SHA" "$pin_lane" | sha256sum | cut -d' ' -f1)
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
