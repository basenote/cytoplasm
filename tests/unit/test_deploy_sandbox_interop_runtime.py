"""Which interop runtime the stage-1 sandbox hands a skill scenario, run on the shipped shell.

The Hermes interop bundle is ``policy=retired`` (``automation/interop/deploy-manifest.txt``), so
a node installed after that retirement never gets ``~peer/.hermes/interop_runtime`` while its
peer is still active. Stage 1 then refused every skill with ``SANDBOX-HOME-BLOCK interop runtime
missing`` (2026-12-21: a new core node on v2.7.87, ``deploy-skill.sh mail --sandbox-only``). The
release root carries the same ``automation/interop`` tree and is already the runtime for a
retired peer.

These cases sit in their own file instead of ``test_skill_deploy_boundary.py``: that file only
reads the script text, while these run deploy-skill.sh's own scenario statement in bash.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
DEPLOY = ROOT / "automation" / "deploy-skill.sh"


def _run_sandbox_scenario(
    tmp_path: Path, *, peer: str, peer_interop_runtime: bool, release_root: bool
) -> subprocess.CompletedProcess[str]:
    """Run the stage-1 scenario statement against a fake sandbox account home.

    The statement and the node-side runtime-root snippet are cut from the script itself, so the
    test exercises the shipped shell, not a copy of its logic. ``run_as`` runs the node-side
    script locally with HOME pointed at the fake account.
    """
    script = DEPLOY.read_text(encoding="utf-8")
    start = script.index("SCENARIO_OUT=")
    tail = '|| sandbox_block "scenario failed under dummy secrets"'
    statement = script[start : script.index(tail, start) + len(tail)]
    snippet = next(line for line in script.splitlines() if line.startswith("NODE_RUNTIME_ROOT_SNIPPET="))
    home = tmp_path / "home"
    scenario = home / ".hermes/skills/demo/scripts/scenario.sh"
    scenario.parent.mkdir(parents=True)
    scenario.write_text('printf "INTEROP_RUNTIME=%s\\n" "$INTEROP_RUNTIME"\necho SCENARIO-PASS\n', encoding="utf-8")
    if peer_interop_runtime:
        (home / ".hermes/interop_runtime/automation/interop").mkdir(parents=True)
    release = tmp_path / "release"
    if release_root:
        (release / "automation/interop").mkdir(parents=True)
    harness = "\n".join(
        (
            f"NODE_RELEASE_CURRENT={release}; NODE_DEPLOY_CHECKOUT={tmp_path / 'no-checkout'}",
            snippet,
            f'run_as() {{ HOME="{home}" bash -c "$2"; }}',
            'sandbox_block() { echo "SANDBOX-BLOCK: $1"; exit 2; }',
            f"SANDBOX_ACCOUNT=peer; PEER_RETIRED={peer}; SANDBOX_HOME='$HOME'; SKILL=demo",
            statement,
            'printf "%s\\n" "$SCENARIO_OUT"',
        )
    )
    return subprocess.run(["bash", "-c", harness], capture_output=True, text=True, check=False)


def test_sandbox_when_a_new_node_has_no_peer_interop_runtime_then_uses_the_release_root(tmp_path: Path) -> None:
    # Given / When
    completed = _run_sandbox_scenario(tmp_path, peer="active", peer_interop_runtime=False, release_root=True)

    # Then
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert f"INTEROP_RUNTIME={tmp_path / 'release'}\n" in completed.stdout
    assert "SCENARIO-PASS" in completed.stdout


@pytest.mark.parametrize(
    ("peer", "peer_interop_runtime", "expected"),
    [
        ("active", True, "home/.hermes/interop_runtime"),
        ("retired", True, "release"),
        ("retired", False, "release"),
    ],
)
def test_sandbox_when_choosing_the_interop_runtime_then_existing_nodes_keep_their_choice(
    tmp_path: Path, peer: str, peer_interop_runtime: bool, expected: str
) -> None:
    # Given / When
    completed = _run_sandbox_scenario(tmp_path, peer=peer, peer_interop_runtime=peer_interop_runtime, release_root=True)

    # Then
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert f"INTEROP_RUNTIME={tmp_path / expected}\n" in completed.stdout


def test_sandbox_when_neither_interop_runtime_nor_release_root_exists_then_still_blocks(tmp_path: Path) -> None:
    # Given / When
    completed = _run_sandbox_scenario(tmp_path, peer="active", peer_interop_runtime=False, release_root=False)

    # Then
    assert completed.returncode == 2
    assert "SANDBOX-HOME-BLOCK interop runtime missing" in completed.stderr
    assert "SCENARIO-PASS" not in completed.stdout
