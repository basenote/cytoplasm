"""The daily sandbox smoke as the operator's user timer: release refresh, system-timer skip, fault ledger."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]
_SMOKE = _REPO / "automation" / "deploy-smoke.sh"
_REFRESH = _REPO / "automation" / "deploy_smoke_release.sh"
_TIMER = "autophagy-deploy-smoke-operator.timer"


def _executable(path: Path, body: str) -> None:
    path.write_text("#!/usr/bin/env bash\n" + body, encoding="utf-8")
    path.chmod(0o755)


def _node_config(tmp_path: Path, ops: str = "opsx") -> Path:
    config = tmp_path / "node.toml"
    config.write_text(
        f'ops_account = "{ops}"\nops_home = "{tmp_path / "opshome"}"\nprivate_root = "{tmp_path / "private"}"\n',
        encoding="utf-8",
    )
    return config


def _smoke(tmp_path: Path, runner_rc: int, *, scope: str = "", system_timer: str = "disabled",
           system_user: str = "", system_active: str = "active", ops: str = "opsx",
           alarm: str | None = None) -> tuple[subprocess.CompletedProcess[str], dict[str, object] | None, Path]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    runner_calls = tmp_path / "runner.calls"
    sudo_calls = tmp_path / "sudo.calls"
    _executable(tmp_path / "runner", f'echo ran >> "{runner_calls}"\nexit {runner_rc}\n')
    _executable(bin_dir / "systemctl",
                f'case "$1" in is-enabled) echo {system_timer} ;; is-active) echo {system_active} ;;\n'
                f'  show) echo "{system_user}" ;; esac\n')
    _executable(
        bin_dir / "sudo",
        f'printf "%s\\n" "$*" >> "{sudo_calls}"\n'
        'while [[ "$1" == -* ]]; do case "$1" in -u) shift 2 ;; *) shift ;; esac; done\n'
        'exec "$@"\n',
    )
    env = {
        **os.environ,
        "HOME": str(tmp_path / "home"),
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "DEPLOY_SMOKE_RUNNER": str(tmp_path / "runner"),
        "DEPLOY_SMOKE_SCOPE": scope,
        "HEALTHCHECK_NODE_CONFIG_PATH": str(_node_config(tmp_path, ops)),
    }
    if alarm is not None:
        env["DEPLOY_SMOKE_ALARM_CMD"] = alarm
    result = subprocess.run(("bash", str(_SMOKE)), capture_output=True, text=True, env=env, check=False)
    tick_path = tmp_path / "home/.hermes/deploy-smoke/tick.json"
    tick = json.loads(tick_path.read_text(encoding="utf-8")) if tick_path.exists() else None
    return result, tick, runner_calls


def _faults(tmp_path: Path) -> list[dict[str, object]]:
    ledger = tmp_path / "private/deploy-reconcile/zz-alerts/faults.jsonl"
    return [json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines()]


def test_a_failed_smoke_opens_one_fault_in_the_ops_ledger_and_a_pass_closes_it(tmp_path: Path) -> None:
    # Given: the smoke fails, then passes on the next tick.
    failed, tick, _ = _smoke(tmp_path, 23)

    # Then: the exit code is kept and the ledger the lead's inbox reads holds one open fault, written as ops.
    assert failed.returncode == 23, failed.stderr
    assert tick is not None and tick["outcome"] == "failure"
    assert [(row["kind"], row["source"]) for row in _faults(tmp_path)] == [("fault-open", "deploy-smoke")]
    assert "-u opsx" in (tmp_path / "sudo.calls").read_text(encoding="utf-8")

    passed, _, _ = _smoke(tmp_path, 0)

    assert passed.returncode == 0, passed.stderr
    assert [row["kind"] for row in _faults(tmp_path)] == ["fault-open", "fault-close"]


def test_a_ledger_that_cannot_be_written_never_changes_the_smoke_exit(tmp_path: Path) -> None:
    result, tick, _ = _smoke(tmp_path, 7, alarm="false")

    assert result.returncode == 7
    assert tick is not None and tick["outcome"] == "failure"
    assert "FAULT-LEDGER-FAIL" in result.stderr


def _me() -> str:
    return subprocess.run(("id", "-un"), capture_output=True, text=True, check=True).stdout.strip()


def test_the_user_timer_skips_while_the_system_timer_runs_as_this_account_and_keeps_its_result(
    tmp_path: Path,
) -> None:
    # Given: the system timer's run failed and wrote the operator's tick.
    _, system_tick, _ = _smoke(tmp_path, 9, alarm="true")
    (tmp_path / "runner.calls").unlink()

    # When: the user timer fires while the system timer is enabled and runs as the operator.
    result, tick, runner_calls = _smoke(tmp_path, 0, scope="user", system_timer="enabled", system_user=_me(),
                                        alarm="false")

    # Then: nothing runs and the failure record is still the one there.
    assert result.returncode == 0, result.stderr
    assert not runner_calls.exists()
    assert "skipped" in result.stderr
    assert tick == system_tick


def test_the_user_timer_runs_while_an_old_system_unit_runs_as_ops(tmp_path: Path) -> None:
    # Given: a node installed before the fix: the system timer is enabled with User=ops.
    result, tick, runner_calls = _smoke(tmp_path, 0, scope="user", system_timer="enabled", system_user="opsx",
                                        alarm="true")

    # Then: the operator's timer runs the smoke instead of skipping.
    assert result.returncode == 0, result.stderr
    assert runner_calls.read_text(encoding="utf-8") == "ran\n"
    assert tick is not None and tick["outcome"] == "success"


def test_an_ops_run_without_an_operator_heartbeat_fails_and_opens_a_fault(tmp_path: Path) -> None:
    # Given: a node that updates only through the reconciler: the old ops unit fires, no operator timer ever ran.
    result, tick, runner_calls = _smoke(tmp_path, 0, ops=_me())

    # Then: it does not run, but it does not turn the missing check into a green unit either.
    assert result.returncode == 4
    assert not runner_calls.exists()
    assert tick is None
    assert [(row["kind"], row["source"]) for row in _faults(tmp_path)] == [("fault-open", "deploy-smoke-ops")]


def test_an_ops_run_exits_quietly_while_the_operator_timer_keeps_running(tmp_path: Path) -> None:
    # Given: the operator's user timer passed and left its heartbeat.
    passed, _, _ = _smoke(tmp_path, 0, scope="user", alarm=None)
    assert passed.returncode == 0, passed.stderr
    assert (tmp_path / "private/deploy-reconcile/deploy-smoke-operator.heartbeat").is_file()
    (tmp_path / "runner.calls").unlink()

    # When: the old ops unit fires.
    result, _, runner_calls = _smoke(tmp_path, 0, ops=_me())

    # Then: it exits 0 without running and opens no fault.
    assert result.returncode == 0, result.stderr
    assert not runner_calls.exists()
    assert not (tmp_path / "private/deploy-reconcile/zz-alerts/faults.jsonl").exists()


def test_the_ops_fault_closes_once_the_operator_timer_runs(tmp_path: Path) -> None:
    # Given: an ops run opened deploy-smoke-ops, then deploy_all placed the operator timer and it passed.
    _ = _smoke(tmp_path, 0, ops=_me())
    _ = _smoke(tmp_path, 0, scope="user", alarm=None)

    # When: the old ops unit fires again.
    result, _, _ = _smoke(tmp_path, 0, ops=_me())

    # Then: the fault is closed.
    assert result.returncode == 0, result.stderr
    assert [(row["kind"], row["source"]) for row in _faults(tmp_path)] == [
        ("fault-open", "deploy-smoke-ops"), ("fault-close", "deploy-smoke-ops")]


def test_the_ops_fault_closes_when_the_reprovisioned_system_unit_passes(tmp_path: Path) -> None:
    # Given: an ops run opened deploy-smoke-ops, then root reprovisioned the system unit as the operator.
    _ = _smoke(tmp_path, 0, ops=_me())

    # When: the system unit (no user scope) runs as the operator and passes.
    result, _, _ = _smoke(tmp_path, 0, alarm=None)

    # Then: the fault is closed, though no ops run will ever happen again.
    assert result.returncode == 0, result.stderr
    assert [(row["kind"], row["source"]) for row in _faults(tmp_path)] == [
        ("fault-open", "deploy-smoke-ops"), ("fault-close", "deploy-smoke-ops")]


def test_the_user_timer_runs_while_the_system_timer_is_enabled_but_stopped(tmp_path: Path) -> None:
    # Given: the system timer runs as the operator but was stopped without being disabled.
    result, tick, runner_calls = _smoke(tmp_path, 0, scope="user", system_timer="enabled", system_user=_me(),
                                        system_active="inactive", alarm="true")

    # Then: the user timer does not skip, so the daily check keeps running.
    assert result.returncode == 0, result.stderr
    assert runner_calls.read_text(encoding="utf-8") == "ran\n"
    assert tick is not None and tick["outcome"] == "success"


def test_an_ops_run_with_an_expired_heartbeat_fails_and_opens_a_fault(tmp_path: Path) -> None:
    # Given: the operator timer last ran more than 48 hours ago.
    _ = _smoke(tmp_path, 0, scope="user", alarm=None)
    heartbeat = tmp_path / "private/deploy-reconcile/deploy-smoke-operator.heartbeat"
    stale = heartbeat.stat().st_mtime - 49 * 3600
    os.utime(heartbeat, (stale, stale))

    # When: the old ops unit fires.
    result, _, _ = _smoke(tmp_path, 0, ops=_me())

    # Then: it fails and opens deploy-smoke-ops.
    assert result.returncode == 4
    assert [(row["kind"], row["source"]) for row in _faults(tmp_path)] == [("fault-open", "deploy-smoke-ops")]


def test_a_failing_user_run_keeps_the_heartbeat_and_swaps_the_ops_fault_for_a_smoke_fault(tmp_path: Path) -> None:
    # Given: an ops run opened deploy-smoke-ops.
    _ = _smoke(tmp_path, 0, ops=_me())

    # When: the operator timer runs and the smoke fails.
    result, _, _ = _smoke(tmp_path, 5, scope="user", alarm=None)

    # Then: the heartbeat proves the timer runs, the ops fault closes and the smoke failure opens.
    assert result.returncode == 5
    assert (tmp_path / "private/deploy-reconcile/deploy-smoke-operator.heartbeat").is_file()
    assert sorted((row["kind"], row["source"]) for row in _faults(tmp_path)) == [
        ("fault-close", "deploy-smoke-ops"), ("fault-open", "deploy-smoke"), ("fault-open", "deploy-smoke-ops")]


def test_the_user_timer_runs_when_the_system_timer_is_not_enabled(tmp_path: Path) -> None:
    result, tick, runner_calls = _smoke(tmp_path, 0, scope="user", system_timer="disabled", alarm="true")

    assert result.returncode == 0, result.stderr
    assert runner_calls.read_text(encoding="utf-8") == "ran\n"
    assert tick is not None and tick["outcome"] == "success"


def _refresh(tmp_path: Path, *, linger: str = "yes", ssh_rc: int = 0, runtime: Path = _REPO,
             extra_env: dict[str, str] | None = None, expect_rc: int = 0) -> tuple[str, str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    calls = tmp_path / "systemctl.calls"
    enabled = tmp_path / "timer.enabled"
    _executable(
        bin_dir / "systemctl",
        f'printf "%s\\n" "$*" >> "{calls}"\n'
        f'case "$2" in enable) if [ -e "{tmp_path / "fail.enable"}" ]; then rm "{tmp_path / "fail.enable"}"; exit 1; fi\n'
        f'  echo enabled > "{enabled}" ;; disable) echo disabled > "{enabled}" ;;\n'
        f'  is-enabled) cat "{enabled}" 2>/dev/null || echo disabled ;; esac\nexit 0\n',
    )
    _executable(bin_dir / "loginctl", f"echo {linger}\n")
    # The deploy host is this machine: run the remote command with the script on stdin.
    _executable(tmp_path / "ssh", f'echo ssh >> "{tmp_path / "ssh.calls"}"\n(( {ssh_rc} == 0 )) || exit {ssh_rc}\n'
                'shift\nexec bash -c "$1"\n')
    env = {
        **os.environ,
        "HOME": str(tmp_path / "home"),
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "DEPLOY_SSH_HOST": "nodex",
        "DEPLOY_SMOKE_RELEASE_SSH": str(tmp_path / "ssh"),
        "DEPLOY_ALL_RUNTIME_ROOT": str(runtime),
        **(extra_env or {}),
    }
    result = subprocess.run(("bash", str(_REFRESH), "refresh"), capture_output=True, text=True, env=env, check=False)
    assert result.returncode == expect_rc, result.stderr
    return result.stdout, calls.read_text(encoding="utf-8") if calls.exists() else ""


def test_a_release_places_and_enables_the_operator_timer_once(tmp_path: Path) -> None:
    out, calls = _refresh(tmp_path)

    assert out == "DEPLOY-SMOKE-REFRESH|nodex|installed|linger-on\n"
    units = tmp_path / "home/.config/systemd/user"
    service = (units / "autophagy-deploy-smoke-operator.service").read_text(encoding="utf-8")
    assert "Environment=DEPLOY_SMOKE_SCOPE=user" in service
    assert "$NODE_" not in service
    assert (units / _TIMER).is_file()
    assert "--user daemon-reload" in calls
    assert f"--user enable --now {_TIMER}" in calls

    again, _ = _refresh(tmp_path)

    assert again == "DEPLOY-SMOKE-REFRESH|nodex|current|linger-on\n"


def test_a_timer_the_operator_disabled_stays_disabled_after_a_release(tmp_path: Path) -> None:
    # Given: the timer was placed by an earlier release, then the operator disabled it.
    _ = _refresh(tmp_path)
    (tmp_path / "timer.enabled").write_text("disabled\n", encoding="utf-8")
    (tmp_path / "systemctl.calls").unlink()

    # When: the next release refreshes.
    out, calls = _refresh(tmp_path)

    # Then: it is left disabled and said so.
    assert out == "DEPLOY-SMOKE-REFRESH|nodex|kept-disabled|linger-on\n"
    assert "enable" not in calls.replace("is-enabled", "")


def test_a_first_enable_that_failed_is_retried_by_the_next_release(tmp_path: Path) -> None:
    # Given: the first release placed the units but enable failed.
    (tmp_path / "fail.enable").write_text("", encoding="utf-8")
    first, _ = _refresh(tmp_path)
    assert first == "DEPLOY-SMOKE-REFRESH|nodex|failed|enable\n"

    # When: the next release refreshes with nothing to replace.
    out, calls = _refresh(tmp_path)

    # Then: it reloads and enables the timer instead of reporting it as the operator's choice.
    assert out == "DEPLOY-SMOKE-REFRESH|nodex|current|linger-on\n"
    assert "--user daemon-reload" in calls
    assert f"--user enable --now {_TIMER}" in calls


def test_a_node_config_that_fails_to_load_stops_before_any_ssh(tmp_path: Path) -> None:
    out, _ = _refresh(tmp_path, extra_env={"HEALTHCHECK_NODE_CONFIG_PATH": str(tmp_path / "absent.toml")},
                      expect_rc=1)

    assert out == ""
    assert not (tmp_path / "ssh.calls").exists()


def test_a_release_path_with_a_quote_still_places_the_units(tmp_path: Path) -> None:
    runtime = tmp_path / "it's-current"
    runtime.symlink_to(_REPO)

    out, _ = _refresh(tmp_path, runtime=runtime)

    assert out == "DEPLOY-SMOKE-REFRESH|nodex|installed|linger-on\n"
    service = (tmp_path / "home/.config/systemd/user/autophagy-deploy-smoke-operator.service").read_text(encoding="utf-8")
    assert "deploy-smoke.sh" in service


def test_linger_off_is_reported_without_failing(tmp_path: Path) -> None:
    out, _ = _refresh(tmp_path, linger="no")

    assert out == "DEPLOY-SMOKE-REFRESH|nodex|installed|linger-off\n"


def test_an_unreachable_deploy_host_reports_a_failure_line(tmp_path: Path) -> None:
    out, _ = _refresh(tmp_path, ssh_rc=255)

    assert out == "DEPLOY-SMOKE-REFRESH|nodex|failed|unfinished\n"
