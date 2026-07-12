#!/usr/bin/env python3
"""pipeflow-mcp one-click deploy script.

Packages pipeflow_mcp source code (no wheel build), writes MCP launch
config for Claude Code and/or opencode, deploys the pipeflow skill,
and pushes a test pipeline YAML for verification.

Zero external dependencies — stdlib only. Requires Python 3.11+.

Usage:
    python scripts/deploy.py --target /path/to/project
    python scripts/deploy.py --target /path/to/project --client claude
    python scripts/deploy.py --target /path/to/project --client opencode --skip-venv
"""

from __future__ import annotations

import argparse
import contextlib
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

# ── Constants ──────────────────────────────────────────────────────────────

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src" / "pipeflow_mcp"
SKILLS_DIR = PROJECT_ROOT / "skills" / "pipeflow"

_MINIMAL_PYPROJECT = '''\
[build-system]
requires = ["setuptools>=68.0"]
build-backend = "setuptools.build_meta"

[project]
name = "pipeflow-mcp"
version = "0.2.0"
description = "Pipeline MCP Server"
requires-python = ">=3.11"
dependencies = [
    "mcp[cli]>=1.27,<2",
    "transitions>=0.9.0,<2",
    "jsonschema>=4.0,<5",
    "pyyaml>=6.0,<7",
    "pydantic>=2.6,<3",
    "jinja2>=3.1",
]

[project.scripts]
pipeflow-mcp = "pipeflow_mcp.__main__:run"

[tool.setuptools.packages.find]
where = ["src"]
'''

_TEST_PIPELINE_YAML = """\
name: pipeflow-deploy-verify
metadata:
  iteration: 1
  time_budget_seconds: 300
stages:
  - name: verify
    prompt: |
      Verify pipeflow-mcp is working. Call pipeflow_health,
      then pipeflow_get_state, then complete this stage.
    expected_reports:
      decision: 1
"""

_VERIFY_SCRIPT = (
    "#!/usr/bin/env python3\n"
    "# Verify pipeflow-mcp deployment.\n"
    "import json, os, sys\n"
    "os.environ.setdefault('PIPEFLOW_LOG_LEVEL', 'WARNING')\n"
    "\n"
    "from pipeflow_mcp.resources import introspect\n"
    "from pipeflow_mcp.storage.db import init_db\n"
    "from pipeflow_mcp.orchestration.create import create_pipeline\n"
    "\n"
    "info = introspect()\n"
    "print(f'server: {info[\"server\"]}')\n"
    "print(f'protocol_version: {info[\"protocol_version\"]}')\n"
    "print(f'server_version: {info[\"server_version\"]}')\n"
    "print(f'resources: {len(info[\"resources\"])} endpoints')\n"
    "\n"
    "db = os.path.join(os.path.dirname(__file__), 'pipeflow-test.db')\n"
    "init_db(db)\n"
    "p = create_pipeline(db, name='deploy-verify', stages=[{'name': 'verify'}])\n"
    "print(f'test pipeline created: {p.pipeline_id}')\n"
    "print('DEPLOY VERIFICATION PASSED')\n"
)


# ── Helpers ────────────────────────────────────────────────────────────────

def _log(msg: str) -> None:
    print(f"[deploy] {msg}")


def _run(cmd: list[str], check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, check=check, capture_output=True, text=True)


def _which(name: str) -> str | None:
    result = shutil.which(name)
    return result


# ── Step 1: Package source code ───────────────────────────────────────────

def package_source(target: Path) -> None:
    """Copy pipeflow_mcp source to {target}/src/pipeflow_mcp/."""
    dest = target / "src" / "pipeflow_mcp"
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(SRC_DIR, dest)
    _log(f"source packaged: {dest} ({sum(1 for _ in dest.rglob('*'))} files)")


# ── Step 2: Write pyproject.toml ──────────────────────────────────────────

def write_pyproject(target: Path) -> None:
    """Write minimal pyproject.toml for pip install -e ."""
    pyproject = target / "pyproject.toml"
    pyproject.write_text(_MINIMAL_PYPROJECT)
    _log(f"pyproject.toml written: {pyproject}")


# ── Step 3: Create venv ───────────────────────────────────────────────────

def create_venv(target: Path) -> None:
    """Create .venv and install pipeflow-mcp in editable mode."""
    venv_dir = target / ".venv"
    py_version = f"{sys.version_info.major}.{sys.version_info.minor}"
    uv = _which("uv")
    if uv:
        _log("creating venv with uv")
        _run([uv, "venv", "--python", py_version, str(venv_dir)])
        _run([uv, "pip", "install", "--python", str(venv_dir / "bin" / "python"), "-e", str(target)])
    else:
        _log("creating venv with python -m venv (uv not found)")
        _run([sys.executable, "-m", "venv", str(venv_dir)])
        pip = str(venv_dir / "bin" / "pip")
        _run([pip, "install", "-e", str(target)])
    _log(f"venv ready: {venv_dir}")


# ── Step 4: Write MCP config ──────────────────────────────────────────────

def write_mcp_config_claude(target: Path) -> None:
    """Write .mcp.json for Claude Code."""
    mcp_file = target / ".mcp.json"
    python_path = str((target / ".venv" / "bin" / "python").absolute())
    config: dict[str, Any] = {}
    if mcp_file.exists():
        with contextlib.suppress(json.JSONDecodeError):
            config = json.loads(mcp_file.read_text())
    mcp_servers = config.setdefault("mcpServers", {})
    mcp_servers["pipeflow"] = {
        "type": "stdio",
        "command": python_path,
        "args": ["-m", "pipeflow_mcp"],
        "env": {
            "PIPEFLOW_DB_PATH": str((target / "pipeflow.db").resolve()),
            "PIPEFLOW_EXPORT_DIR": str((target / "pipeflow-exports").resolve()),
            "PIPEFLOW_LOG_LEVEL": "WARNING",
        },
    }
    mcp_file.write_text(json.dumps(config, indent=2) + "\n")
    _log(f"Claude Code MCP config written: {mcp_file}")


def write_mcp_config_opencode(target: Path) -> None:
    """Write .opencode/opencode.json for opencode."""
    opencode_dir = target / ".opencode"
    opencode_dir.mkdir(parents=True, exist_ok=True)
    config_file = opencode_dir / "opencode.json"
    python_path = str((target / ".venv" / "bin" / "python").absolute())
    config: dict[str, Any] = {}
    if config_file.exists():
        with contextlib.suppress(json.JSONDecodeError):
            config = json.loads(config_file.read_text())
    mcp = config.setdefault("mcp", {})
    mcp["pipeflow"] = {
        "type": "local",
        "command": [python_path, "-m", "pipeflow_mcp"],
        "environment": {
            "PIPEFLOW_DB_PATH": str((target / "pipeflow.db").resolve()),
            "PIPEFLOW_EXPORT_DIR": str((target / "pipeflow-exports").resolve()),
            "PIPEFLOW_LOG_LEVEL": "WARNING",
        },
        "enabled": True,
        "timeout": 30000,
    }
    config_file.write_text(json.dumps(config, indent=2) + "\n")
    _log(f"opencode MCP config written: {config_file}")


import yaml as _yaml  # pyyaml — available via pipeflow-mcp dependency


# ── Frontmatter Adapters ────────────────────────────────────────────────────

# Fields supported by each skill host. Keys not listed are stripped.
_CLAUDE_CODE_FIELDS: frozenset[str] = frozenset({
    "name", "description", "allowed-tools",
})
_OPENCODE_FIELDS: frozenset[str] = frozenset({
    "name", "description", "when_to_use", "argument-hint", "arguments",
    "allowed-tools", "trigger_keywords", "compatibility", "metadata",
})


def _adapt_frontmatter(skill_text: str, keep_fields: frozenset[str]) -> str:
    """Strip unsupported frontmatter fields for a target host."""
    if not skill_text.startswith("---"):
        return skill_text
    end = skill_text.find("---", 3)
    if end == -1:
        return skill_text
    fm_text = skill_text[3:end].strip()
    body = skill_text[end + 3:]
    try:
        fm = _yaml.safe_load(fm_text) or {}
    except _yaml.YAMLError:
        return skill_text
    filtered = {k: v for k, v in fm.items() if k in keep_fields}
    return "---\n" + _yaml.dump(filtered, default_flow_style=False).strip() + "\n---" + body


# ── Step 5: Deploy skill ──────────────────────────────────────────────────

def deploy_skill_claude(target: Path) -> None:
    """Deploy pipeflow skill to {target}/.claude/commands/ (Claude Code)."""
    commands_dir = target / ".claude" / "commands"
    commands_dir.mkdir(parents=True, exist_ok=True)
    skill_src = SKILLS_DIR / "SKILL.md"
    if not skill_src.exists():
        _log(f"WARNING: skill source not found: {skill_src}")
        return
    adapted = _adapt_frontmatter(skill_src.read_text(), _CLAUDE_CODE_FIELDS)
    skill_dest = commands_dir / "pipeflow.md"
    skill_dest.write_text(adapted)
    _log(f"Claude Code skill deployed: {skill_dest}")


def deploy_skill_opencode(target: Path) -> None:
    """Deploy skills/pipeflow/ to {target}/.opencode/skills/pipeflow/."""
    if not SKILLS_DIR.exists():
        _log(f"WARNING: skill source not found: {SKILLS_DIR}")
        return
    dest = target / ".opencode" / "skills" / "pipeflow"
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(SKILLS_DIR, dest)
    # Adapt frontmatter for OpenCode (keep all supported fields)
    skill_file = dest / "SKILL.md"
    if skill_file.exists():
        adapted = _adapt_frontmatter(skill_file.read_text(), _OPENCODE_FIELDS)
        skill_file.write_text(adapted)
    file_count = sum(1 for _ in dest.rglob("*") if _.is_file())
    _log(f"opencode skill deployed: {dest} ({file_count} files)")


# ── Step 6: Push test config ──────────────────────────────────────────────

def push_test_config(target: Path) -> None:
    """Write test pipeline YAML and verify script."""
    test_yaml = target / "test-pipeline.yaml"
    test_yaml.write_text(_TEST_PIPELINE_YAML)
    _log(f"test pipeline YAML written: {test_yaml}")

    verify_script = target / "verify-deploy.py"
    verify_script.write_text(_VERIFY_SCRIPT)
    verify_script.chmod(verify_script.stat().st_mode | 0o755)
    _log(f"verify script written: {verify_script}")


# ── Step 7: Run verification ──────────────────────────────────────────────

def run_verification(target: Path) -> None:
    """Run the verify script to confirm MCP server works."""
    verify = target / "verify-deploy.py"
    python = str((target / ".venv" / "bin" / "python").absolute())
    if not Path(python).exists():
        python = sys.executable
    _log("running deploy verification...")
    result = _run([python, str(verify)], check=False)
    if result.returncode == 0:
        _log("verification PASSED")
        for line in result.stdout.strip().split("\n"):
            if line:
                _log(f"  {line}")
    else:
        _log("verification FAILED")
        if result.stdout:
            _log(f"  stdout: {result.stdout[:500]}")
        if result.stderr:
            _log(f"  stderr: {result.stderr[:500]}")


# ── Main ───────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        prog="deploy.py",
        description="One-click deploy: pipeflow-mcp source + MCP config + skill + test config",
    )
    parser.add_argument(
        "--target", required=True, type=Path,
        help="Target directory (created if not exists)",
    )
    parser.add_argument(
        "--client", choices=["claude", "opencode", "all"], default="all",
        help="Which client to configure (default: all)",
    )
    parser.add_argument(
        "--skip-venv", action="store_true",
        help="Skip venv creation (assume target already has one)",
    )
    parser.add_argument(
        "--skip-test", action="store_true",
        help="Skip verification step",
    )
    args = parser.parse_args()

    target = args.target.resolve()
    target.mkdir(parents=True, exist_ok=True)

    _log(f"deploying pipeflow-mcp to {target}")
    _log(f"client: {args.client}")

    # Step 1: Package source
    package_source(target)

    # Step 2: Write pyproject.toml
    write_pyproject(target)

    # Step 3: Create venv
    if not args.skip_venv:
        create_venv(target)
    else:
        _log("skipping venv creation (--skip-venv)")

    # Step 4: Write MCP config
    if args.client in ("claude", "all"):
        write_mcp_config_claude(target)
    if args.client in ("opencode", "all"):
        write_mcp_config_opencode(target)

    # Step 5: Deploy skill
    if args.client in ("claude", "all"):
        deploy_skill_claude(target)
    if args.client in ("opencode", "all"):
        deploy_skill_opencode(target)

    # Step 6: Push test config
    push_test_config(target)

    # Step 7: Verify
    if not args.skip_test:
        run_verification(target)
    else:
        _log("skipping verification (--skip-test)")

    _log("DONE")


if __name__ == "__main__":
    main()
