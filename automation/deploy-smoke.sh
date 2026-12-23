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
#: root-installed system timer run the same smoke. A system timer that is enabled, active and runs
#: as the operator (new installs) owns the run, so the user timer logs a skip and leaves the tick alone: both write the
#: operator's tick.json, and a skip must not overwrite the system run's real result. A system unit
#: still running as ops (installed before the fix; a release cannot rewrite it) can never pass, so
#: there the user timer runs and the ops run below exits without a tick or a fault.
system_timer_runs_as_me() {
  [[ "$(systemctl is-enabled "$SYSTEM_TIMER" 2>/dev/null)" == enabled \
    && "$(systemctl is-active "$SYSTEM_TIMER" 2>/dev/null)" == active \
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

#: The ops side of the smoke, run as ops (ledger_dir maps the ops home to the private root; the
#: operator reaches ops through the orchestration grant):
#:   result <outcome> <code>  open (failure) or close (pass) one `deploy-smoke` issue in the fault ledger
#:                            the lead's inbox bridge reads; a user-timer run also leaves a heartbeat
#:                            there, the evidence an old ops-run unit checks below.
#:   ops-run                  rc 0 when an operator run left a heartbeat within 48 h (and closes
#:                            `deploy-smoke-ops`); otherwise opens that issue and rc 3 — a node that
#:                            updates only through the reconciler never gets the operator timer, and its
#:                            ops unit must not turn the missing check into a silent green.
ops_ledger() { # ops_ledger result <outcome> <code> | ops_ledger ops-run
  if [[ -n "${DEPLOY_SMOKE_ALARM_CMD:-}" ]]; then
    read -r -a alarm_cmd <<< "$DEPLOY_SMOKE_ALARM_CMD"
    "${alarm_cmd[@]}" "$@"
    return
  fi
  local ops
  ops="$(ops_account)" || return 1
  local -a as_ops=()
  [[ "$(id -un)" == "$ops" ]] || as_ops=(sudo -n -u "$ops" -H)
  "${as_ops[@]}" env PYTHONDONTWRITEBYTECODE=1 python3 -I -B - "$REPO_ROOT" "${DEPLOY_SMOKE_SCOPE:-}" "$@" <<'PY'
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, sys.argv[1])
from automation import fault_inbox
from automation.notice_bot import node_config

scope, mode, args = sys.argv[2], sys.argv[3], sys.argv[4:]
node, now = node_config(), datetime.now(timezone.utc)
heartbeat = node.private_root / "deploy-reconcile" / "deploy-smoke-operator.heartbeat"
rerun = f"운영자 계정에서 bash {node.release_current}/automation/deploy-smoke.sh 로 다시 돌려 출력을 본다"
if mode == "result":
    outcome, code = args
    issues = [] if outcome != "failure" else [fault_inbox.Issue(
        "deploy-smoke", "sandbox-smoke",
        f"일일 배포 점검 시험(hello-autophagy --sandbox-only)이 실패했다(exit {code})", rerun)]
    fault_inbox.sync(node.ops_home, "deploy-smoke", issues, now)
    # A result at all means the smoke ran under an account other than ops (a reprovisioned system
    # unit never reaches ops-run again); an unrepaired node's next ops tick reopens it.
    fault_inbox.sync(node.ops_home, "deploy-smoke-ops", [], now)
    if scope == "user":
        heartbeat.parent.mkdir(parents=True, exist_ok=True)
        heartbeat.write_text(now.isoformat(timespec="seconds") + "\n", encoding="utf-8")
    raise SystemExit(0)
try:
    fresh = now - datetime.fromtimestamp(heartbeat.stat().st_mtime, timezone.utc) < timedelta(hours=48)
except OSError:
    fresh = False
issues = [] if fresh else [fault_inbox.Issue(
    "deploy-smoke-ops", "system-unit-as-ops",
    "일일 배포 점검 시험이 돌지 않는다: 시스템 유닛은 ops 라 통과할 수 없고 운영자 타이머가 48시간 안에 돈 기록이 없다",
    f"릴리스 호스트에서 deploy_all.sh --apply 로 운영자 타이머를 놓는다. 이미 놓였는데 안 돌면 운영자 계정에서 "
    f"systemctl --user enable --now autophagy-deploy-smoke-operator.timer, linger 가 꺼졌으면 root 로 "
    f"loginctl enable-linger {node.operator_account}. 릴리스 호스트가 닿지 않는 노드는 root 로 "
    f"bash {node.release_current}/automation/provision-deploy-smoke.sh")]
fault_inbox.sync(node.ops_home, "deploy-smoke-ops", issues, now)
raise SystemExit(0 if fresh else 3)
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
  if ops_ledger ops-run; then
    printf '[deploy-smoke] skipped: ops cannot switch to agent or peer; the operator timer %s ran within 48 h\n' \
      "autophagy-deploy-smoke-operator.timer" >&2
    exit 0
  fi
  printf '[deploy-smoke] FAIL: this unit runs as ops, which cannot pass, and no operator timer ran within 48 h\n' >&2
  exit 4
fi

runner_rc=0
"$RUNNER" "${ARGV[@]}" || runner_rc=$?

outcome=success
(( runner_rc == 0 )) || outcome=failure
write_tick "$outcome" "$runner_rc"
ops_ledger result "$outcome" "$runner_rc" \
  || printf '[deploy-smoke] FAULT-LEDGER-FAIL: could not record outcome=%s in the fault ledger\n' "$outcome" >&2
exit "$runner_rc"
