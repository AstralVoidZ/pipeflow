#!/usr/bin/env python3
"""Standalone verification: ruff + mypy + pytest.

Usage:
    python scripts/verify.py
    python scripts/verify.py --skip-lint
    python scripts/verify.py --skip-tests
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _run(cmd: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, check=check, cwd=str(PROJECT_ROOT), text=True)


def main() -> None:
    parser = argparse.ArgumentParser(prog="verify.py", description="Run lint + type check + tests")
    parser.add_argument("--skip-lint", action="store_true")
    parser.add_argument("--skip-tests", action="store_true")
    args = parser.parse_args()

    if not args.skip_lint:
        print("[verify] ruff check")
        _run([sys.executable, "-m", "ruff", "check", "src/pipeflow_mcp/", "tests/"])

        print("[verify] mypy --strict")
        _run([sys.executable, "-m", "mypy", "src/pipeflow_mcp/"])

    if not args.skip_tests:
        print("[verify] pytest")
        _run([
            sys.executable, "-m", "pytest", "tests/",
            "-q", "--cov=pipeflow_mcp", "--cov-fail-under=85", "--cov-report=term",
        ])

    print("[verify] PASSED")


if __name__ == "__main__":
    main()
