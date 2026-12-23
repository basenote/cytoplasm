#!/usr/bin/env bash
set -euo pipefail

readonly REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
readonly RUNNER="${DEPLOY_SMOKE_RUNNER:-$REPO_ROOT/automation/deploy-skill.sh}"
readonly STATE_PATH="${DEPLOY_SMOKE_STATE:-$HOME/.hermes/deploy-smoke/tick.json}"
readonly TIMESTAMP="$(date -u +'%Y-%m-%dT%H:%M:%SZ')"
readonly ARGV=(hello-autophagy --sandbox-only)
readonly SYSTEM_TIMER="autophagy-deploy-smoke.timer"
readonly SYSTEM_SERVICE="autophagy-deploy-smoke.service"

#: The operator's user timer (DEPLOY_SMOKE_SCOPE=user, placed by deploy_smoke_release.sh) and the
#: root-installed system timer run the same smoke. A system unit that runs as the operator (new
#: installs) owns the run, so the user timer logs a skip and leaves the tick alone: both write the
#: operator's tick.json, and a skip must not overwrite the system run's real result. A system unit
#: still running as ops (installed before the fix; a release cannot rewrite it) can never pass, so
#: there the user timer runs and the ops run below exits without a tick or a fault.
system_timer_runs_as_me() {
  [[ "$(systemctl is-enabled "$SYSTEM_TIMER" 2>/dev/null)" == enabled \
    && "$(systemctl show -p User --value "$SYSTEM_SERVICE" 2>/dev/null)" == "$(id -un)" ]]
}

ops_account() {
  python3 -I -B -c '
import sys
sys.path.insert(0, sys.argv[1])
from automation.notice_bot import node_config
print(node_config().ops_account)
' "$REPO_ROOT"
}

#: Opens (failure) or closes (success) one `deploy-smoke` issue in the ops fault ledger, the one the
#: lead's inbox bridge reads. ops writes it (ledger_dir maps the ops home to the private root); the
#: operator reaches ops through the orchestration grant. A ledger that cannot be written is said on
#: stderr and never changes the smoke's own exit code.
raise_alarm() { # raise_alarm <outcome> <exit-code>
  if [[ -n "${DEPLOY_SMOKE_ALARM_CMD:-}" ]]; then
    read -r -a alarm_cmd <<< "$DEPLOY_SMOKE_ALARM_CMD"
    "${alarm_cmd[@]}" "$1" "$2"
    return
  fi
  local ops
  ops="$(ops_account)" || return 1
  local -a as_ops=()
  [[ "$(id -un)" == "$ops" ]] || as_ops=(sudo -n -u "$ops" -H)
  "${as_ops[@]}" env PYTHONDONTWRITEBYTECODE=1 python3 -I -B - "$REPO_ROOT" "$1" "$2" <<'PY'
import sys
from datetime import datetime, timezone

sys.path.insert(0, sys.argv[1])
from automation import fault_inbox
from automation.notice_bot import node_config

outcome, code = sys.argv[2], sys.argv[3]
issues = []
if outcome == "failure":
    issues.append(fault_inbox.Issue(
        "deploy-smoke", "sandbox-smoke",
        f"일일 배포 점검 시험(hello-autophagy --sandbox-only)이 실패했다(exit {code})",
        "운영자 계정에서 bash /srv/autophagy-agent-current/automation/deploy-smoke.sh 로 다시 돌려 출력을 본다",
    ))
fault_inbox.sync(node_config().ops_home, "deploy-smoke", issues, datetime.now(timezone.utc))
PY
}

write_tick() { # write_tick <outcome> <exit-code>
  local state_dir temporary
  state_dir="$(dirname "$STATE_PATH")"
  umask 077
  mkdir -p "$state_dir"
  temporary="$(mktemp "$state_dir/.tick.XXXXXXXX")"
  python3 - "$temporary" "$TIMESTAMP" "$1" "$2" <<'PY'
import json
import sys
from pathlib import Path

path = Path(sys.argv[1])
payload = {
    "argv": ["hello-autophagy", "--sandbox-only"],
    "exit_code": int(sys.argv[4]),
    "outcome": sys.argv[3],
    "timestamp": sys.argv[2],
    "version": 1,
}
path.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
PY
  chmod 0600 "$temporary"
  mv -f "$temporary" "$STATE_PATH"
}

if [[ "${DEPLOY_SMOKE_SCOPE:-}" == user ]] && system_timer_runs_as_me; then
  printf '[deploy-smoke] skipped: the system %s runs this smoke as this account\n' "$SYSTEM_TIMER" >&2
  exit 0
fi
if [[ "${DEPLOY_SMOKE_SCOPE:-}" != user && "$(id -un)" == "$(ops_account)" ]]; then
  printf '[deploy-smoke] skipped: ops cannot switch to agent or peer; the operator timer %s runs this smoke\n' \
    "autophagy-deploy-smoke-operator.timer" >&2
  exit 0
fi

runner_rc=0
"$RUNNER" "${ARGV[@]}" || runner_rc=$?

outcome=success
(( runner_rc == 0 )) || outcome=failure
write_tick "$outcome" "$runner_rc"
raise_alarm "$outcome" "$runner_rc" \
  || printf '[deploy-smoke] FAULT-LEDGER-FAIL: could not record outcome=%s in the fault ledger\n' "$outcome" >&2
exit "$runner_rc"
