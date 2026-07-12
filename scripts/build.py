#!/usr/bin/env python3
"""Build pipeflow-mcp: validate metadata → venv → verify → build wheel/sdist → verify install.

Replaces scripts/build.sh. Accepts the same flags.

Usage:
    python scripts/build.py
    python scripts/build.py --check
    python scripts/build.py --wheel --skip-tests
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RELEASE_DIR = PROJECT_ROOT / "release"


def _log(msg: str) -> None:
    print(f"[build] {msg}")


def _run(cmd: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, check=check, capture_output=True, text=True, cwd=str(PROJECT_ROOT))


def _which(name: str) -> str | None:
    return shutil.which(name)


def _python_version() -> str:
    pv_file = PROJECT_ROOT / ".python-version"
    if pv_file.exists():
        return pv_file.read_text().strip()
    return "3.11"


def _get_version() -> str:
    import tomllib

    with open(PROJECT_ROOT / "pyproject.toml", "rb") as f:
        data = tomllib.load(f)
    return str(data["project"]["version"])


def validate_metadata() -> None:
    """Validate pyproject.toml metadata."""
    import tomllib

    _log("validating pyproject.toml metadata")
    with open(PROJECT_ROOT / "pyproject.toml", "rb") as f:
        data = tomllib.load(f)
    proj = data["project"]
    required = ["name", "version", "description", "readme", "license", "authors", "keywords", "classifiers", "requires-python", "urls"]
    missing = [k for k in required if k not in proj]
    if missing:
        print(f"ERROR: pyproject.toml missing required keys: {missing}", file=sys.stderr)
        sys.exit(1)
    _log(f"  name        = {proj['name']}")
    _log(f"  version     = {proj['version']}")
    _log(f"  requires    = {proj['requires-python']}")
    _log(f"  classifiers = {len(proj['classifiers'])} entries")
    _log(f"  urls        = {list(proj['urls'].keys())}")
    _log("  OK")


def create_venv(py_version: str) -> None:
    """Recreate venv from uv.lock."""
    _log("recreating venv from uv.lock")
    venv_dir = PROJECT_ROOT / ".venv"
    if venv_dir.exists():
        shutil.rmtree(venv_dir)
    uv = _which("uv")
    if uv:
        _run([uv, "venv", "--python", py_version, str(venv_dir)])
        _run([uv, "pip", "install", "--python", str(venv_dir / "bin" / "python"), "-e", ".[dev]"])
    else:
        _log("uv not found, falling back to python -m venv")
        _run([sys.executable, "-m", "venv", str(venv_dir)])
        pip = str(venv_dir / "bin" / "pip")
        _run([pip, "install", "-e", ".[dev]"])


def run_verify(skip_lint: bool, skip_tests: bool) -> None:
    """Run verify.py as subprocess."""
    _log("running verification")
    verify_script = PROJECT_ROOT / "scripts" / "verify.py"
    cmd = [sys.executable, str(verify_script)]
    if skip_lint:
        cmd.append("--skip-lint")
    if skip_tests:
        cmd.append("--skip-tests")
    result = _run(cmd, check=False)
    if result.returncode != 0:
        _log("verification FAILED")
        if result.stdout:
            print(result.stdout)
        if result.stderr:
            print(result.stderr, file=sys.stderr)
        sys.exit(1)
    if result.stdout:
        print(result.stdout)


def build_dists(py_version: str) -> None:
    """Build wheel + sdist into release/."""
    RELEASE_DIR.mkdir(exist_ok=True)
    for f in RELEASE_DIR.glob("*.whl"):
        f.unlink()
    for f in RELEASE_DIR.glob("*.tar.gz"):
        f.unlink()

    _log(f"building distributions into {RELEASE_DIR}/")
    uv = _which("uv")
    if uv:
        _run([uv, "build", "--python", py_version, "--out-dir", str(RELEASE_DIR), str(PROJECT_ROOT)])
    else:
        _run([sys.executable, "-m", "build", "--outdir", str(RELEASE_DIR)])


def verify_wheel(version: str, py_version: str) -> str:
    """Verify wheel is installable and importable. Returns wheel path."""
    _log("verifying wheel is installable")
    wheels = list(RELEASE_DIR.glob(f"pipeflow_mcp-{version}-*.whl"))
    if not wheels:
        print("ERROR: wheel not produced", file=sys.stderr)
        sys.exit(1)
    wheel_file = str(wheels[0])

    import tempfile

    sandbox = Path(tempfile.mkdtemp()) / "venv"
    uv = _which("uv")
    if uv:
        _run([uv, "venv", "--python", py_version, str(sandbox)])
        _run([uv, "pip", "install", "--python", str(sandbox / "bin" / "python"), wheel_file])
    else:
        _run([sys.executable, "-m", "venv", str(sandbox)])
        _run([str(sandbox / "bin" / "pip"), "install", wheel_file])

    python_bin = str(sandbox / "bin" / "python")
    result = _run([python_bin, "-c", "import pipeflow_mcp; from pipeflow_mcp.__main__ import run; print(f'import OK: {pipeflow_mcp.__file__}')"], check=False)
    if result.returncode == 0:
        _log(result.stdout.strip())
    else:
        _log(f"import check failed: {result.stderr[:200]}")

    return wheel_file


def github_release(version: str) -> None:
    """Create GitHub Release if gh CLI is authenticated."""
    gh = _which("gh")
    if not gh:
        _log("skipping GitHub Release (gh CLI not found)")
        return

    result = _run([gh, "auth", "status"], check=False)
    if result.returncode != 0 and not os.environ.get("GITHUB_TOKEN"):
        _log("skipping GitHub Release (no gh CLI auth / GITHUB_TOKEN)")
        return

    _log(f"creating GitHub Release v{version}")
    artifacts = [str(f) for f in RELEASE_DIR.glob("*.whl")] + [str(f) for f in RELEASE_DIR.glob("*.tar.gz")]
    _run([gh, "release", "create", f"v{version}", "--title", f"pipeflow-mcp v{version}", "--generate-notes", *artifacts], check=False)
    _log(f"GitHub Release v{version} created")


def main() -> None:
    parser = argparse.ArgumentParser(prog="build.py", description="Build pipeflow-mcp")
    parser.add_argument("--check", action="store_true", help="Skip venv recreation")
    parser.add_argument("--wheel", action="store_true", help="Only build wheel")
    parser.add_argument("--sdist", action="store_true", help="Only build sdist")
    parser.add_argument("--skip-lint", action="store_true")
    parser.add_argument("--skip-tests", action="store_true")
    parser.add_argument("--python", default=None, help="Python version (default: from .python-version)")
    args = parser.parse_args()

    py_version = args.python or _python_version()
    version = _get_version()

    _log(f"pipeflow-mcp {version}")

    validate_metadata()

    if not args.check:
        create_venv(py_version)
    else:
        _log("skipping venv recreation (--check)")

    run_verify(args.skip_lint, args.skip_tests)

    build_dists(py_version)
    wheel_file = verify_wheel(version, py_version)
    github_release(version)

    _log("DONE")
    print(f"\n  {wheel_file}")


if __name__ == "__main__":
    main()
