#!/usr/bin/env bash
# automation/deploy_smoke_release.sh — the daily sandbox smoke as the operator's user timer, kept by every release.
#
# The smoke runs deploy-skill.sh, which switches account through `sudo -n -u agent|peer|ops`; only the
# operator holds that grant (sudoers.d/autophagy-orchestration). The root-installed system unit ran as
# ops and could never pass, and a release cannot rewrite a unit under /etc/systemd/system without root
# (RULES 「릴리스 태그 규칙」: no manual node step after a release). So, like the healthcheck wrapper
# refresh, the release itself places this account's own user units after convergence:
#
#   refresh   on the deploy host, as the operator: render automation/systemd/user/<unit> from the live
#             release, replace what differs, daemon-reload (every time: a reload that failed once is
#             retried). The timer is enabled (--now) until one enable has succeeded, which the marker
#             .<timer>.placed beside the units records; after that a timer the operator disabled stays
#             disabled (RULES: an existing node keeps its stopped units) and reports `kept-disabled`.
#             Output one line `DEPLOY-SMOKE-REFRESH|<host>|<installed|current|kept-disabled|failed>|<linger-on|linger-off|why>`, rc 0.
#
# The units land in the operator's own ~/.config/systemd/user, written here and not through push_file,
# deploy_tree_swap or converge_cron: those helpers write the agent, peer and ops homes the deploy
# manifests declare, and the operator is the account this script already runs as.
#
# Linger off means the user manager stops at logout and the timer never fires. Turning it on needs
# root (`loginctl enable-linger`), so that is reported as `linger-off` and left to the owner; the
# release is never blocked by it.
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
node_env="$(python3 "$SCRIPT_DIR/node_config_sh.py" --print-env)" || exit 1
eval "$node_env" || exit 1

host="${DEPLOY_SSH_HOST:-${NODE_DEPLOY_SSH_HOST:-}}"
runtime_root="${DEPLOY_ALL_RUNTIME_ROOT:-${NODE_RELEASE_CURRENT:-/srv/autophagy-agent-current}}"
read -r -a ssh_cmd <<< "${DEPLOY_SMOKE_RELEASE_SSH:-ssh -o BatchMode=yes}"
readonly UNITS="autophagy-deploy-smoke-operator.service autophagy-deploy-smoke-operator.timer"
readonly TIMER="autophagy-deploy-smoke-operator.timer"

refresh() {
  local out status
  [[ -n "$host" ]] || { printf 'DEPLOY-SMOKE-REFRESH|-|failed|deploy-host-unset\n'; return 0; }
  local remote
  printf -v remote 'runtime=%q units=%q timer=%q bash -s' "$runtime_root" "$UNITS" "$TIMER"
  out="$("${ssh_cmd[@]}" "$host" "$remote" <<'REMOTE'
set -u
export XDG_RUNTIME_DIR="/run/user/$(id -u)"
src="$runtime/automation/systemd/user" dst="$HOME/.config/systemd/user"
work="$(mktemp -d)" || { echo "failed|no-temp"; exit 0; }
trap 'rm -rf -- "$work"' EXIT
mkdir -p "$dst" || { echo "failed|unit-dir"; exit 0; }
placed="$dst/.$timer.placed"
changed=0
for unit in $units; do
  PYTHONDONTWRITEBYTECODE=1 python3 "$runtime/automation/node_asset_renderer.py" "$src/$unit" "$work/$unit" >/dev/null 2>&1 \
    || { echo "failed|render-$unit"; exit 0; }
  if ! cmp -s "$work/$unit" "$dst/$unit"; then
    install -m 0644 "$work/$unit" "$dst/$unit.new" && mv -f "$dst/$unit.new" "$dst/$unit" \
      || { echo "failed|install-$unit"; exit 0; }
    changed=1
  fi
done
systemctl --user daemon-reload || { echo "failed|daemon-reload"; exit 0; }
linger="$(loginctl show-user "$(id -un)" -p Linger --value 2>/dev/null)"
[ "$linger" = yes ] && linger=linger-on || linger=linger-off
if [ ! -e "$placed" ]; then
  systemctl --user enable --now "$timer" >/dev/null 2>&1 || { echo "failed|enable"; exit 0; }
  : > "$placed" || { echo "failed|placed-marker"; exit 0; }
elif [ "$(systemctl --user is-enabled "$timer" 2>/dev/null)" != enabled ]; then
  echo "kept-disabled|$linger"; exit 0
fi
[ "$(systemctl --user is-enabled "$timer" 2>/dev/null)" = enabled ] || { echo "failed|not-enabled"; exit 0; }
(( changed )) && echo "installed|$linger" || echo "current|$linger"
REMOTE
)" || out=""
  status="${out##*$'\n'}"
  [[ "$status" =~ ^(installed|current|kept-disabled|failed)\|[a-z0-9.-]+$ ]] || status="failed|unfinished"
  printf 'DEPLOY-SMOKE-REFRESH|%s|%s\n' "$host" "$status"
}

case "${1:-}" in
  refresh) (( $# == 1 )) || { echo "usage: deploy_smoke_release.sh refresh" >&2; exit 2; }; refresh ;;
  *) echo "usage: deploy_smoke_release.sh refresh" >&2; exit 2 ;;
esac
