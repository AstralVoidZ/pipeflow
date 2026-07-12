"""Sandbox deployment — wraps scripts/deploy.py via subprocess.

Does NOT import scripts/deploy.py directly (not on Python path as a
package).  Instead, invokes it as a subprocess with --skip-test to
avoid running the deploy verification inside the sandbox.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
_DEPLOY_SCRIPT = _PROJECT_ROOT / "scripts" / "deploy.py"


def deploy_to_sandbox(target: Path, client: str = "opencode") -> None:
    """Deploy pipeflow-mcp to a sandbox directory.

    Calls ``python scripts/deploy.py --target <target> --client <client>
    --skip-test`` as a subprocess.
    """
    if not _DEPLOY_SCRIPT.exists():
        raise FileNotFoundError(f"deploy script not found: {_DEPLOY_SCRIPT}")

    cmd = [
        sys.executable,
        str(_DEPLOY_SCRIPT),
        "--target", str(target),
        "--client", client,
        "--skip-test",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(
            f"deploy failed (exit {result.returncode}):\n"
            f"  stdout: {result.stdout[:500]}\n"
            f"  stderr: {result.stderr[:500]}"
        )
