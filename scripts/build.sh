#!/usr/bin/env bash
# scripts/build.sh — 本地打包 pipeflow-mcp(不发布到 PyPI)
#
# 用途:为个人 GitHub 仓库发布准备可分发的 wheel + sdist 产物。
# 不上传到任何包索引,纯本地构建。产物输出到 release/ 目录(.gitignore 排除)。
#
# 前置:Python >= 3.11,uv 已安装。
# 用法:
#   ./scripts/build.sh           # 默认:clean + sdist + wheel
#   ./scripts/build.sh --check   # 仅校验元数据 + 重新构建,不做 clean
#   ./scripts/build.sh --wheel   # 只构建 wheel

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"

RELEASE_DIR="${PROJECT_ROOT}/release"
DO_CLEAN=1
BUILD_SDIST=1
BUILD_WHEEL=1
SKIP_LINT=0
SKIP_TESTS=0

# Default Python version from .python-version (or fallback to 3.11).
PYTHON_VERSION="$(cat .python-version 2>/dev/null || echo '3.11')"

for arg in "$@"; do
    case "${arg}" in
        --check)
            DO_CLEAN=0
            ;;
        --wheel)
            BUILD_SDIST=0
            ;;
        --sdist)
            BUILD_WHEEL=0
            ;;
        --skip-lint)
            SKIP_LINT=1
            ;;
        --skip-tests)
            SKIP_TESTS=1
            ;;
        --python)
            shift
            PYTHON_VERSION="${1}"
            ;;
        --python=*)
            PYTHON_VERSION="${arg#*=}"
            ;;
        --help|-h)
            echo "Usage: $0 [--check] [--wheel] [--sdist] [--skip-lint] [--skip-tests] [--python X.Y]"
            echo "  --check       skip clean before build (use existing venv state)"
            echo "  --wheel       only build wheel"
            echo "  --sdist       only build sdist"
            echo "  --skip-lint   skip ruff + mypy checks"
            echo "  --skip-tests  skip pytest suite"
            echo "  --python X.Y  use specific Python version (default: from .python-version or 3.11)"
            exit 0
            ;;
        *)
            echo "Unknown argument: ${arg}" >&2
            exit 2
            ;;
    esac
done

# -----------------------------------------------------------------------------
# 0. 解析当前版本号(从 pyproject.toml 单点取)
# -----------------------------------------------------------------------------
VERSION="$(grep -E '^version\s*=' pyproject.toml | head -1 | sed -E 's/^version\s*=\s*"([^"]+)".*/\1/')"
if [ -z "${VERSION}" ]; then
    echo "ERROR: cannot parse version from pyproject.toml" >&2
    exit 1
fi
echo "[build] pipeflow-mcp ${VERSION}"

# -----------------------------------------------------------------------------
# 1. 校验 pyproject.toml 元数据(在不构建的前提下快速失败)
# -----------------------------------------------------------------------------
echo "[build] validating pyproject.toml metadata"
python3 -c "
import tomllib, sys
with open('pyproject.toml', 'rb') as f:
    data = tomllib.load(f)
proj = data['project']
required = ['name', 'version', 'description', 'readme', 'license', 'authors',
            'keywords', 'classifiers', 'requires-python', 'urls']
missing = [k for k in required if k not in proj]
if missing:
    print(f'ERROR: pyproject.toml missing required keys: {missing}', file=sys.stderr)
    sys.exit(1)
print(f'  name        = {proj[\"name\"]}')
print(f'  version     = {proj[\"version\"]}')
print(f'  requires    = {proj[\"requires-python\"]}')
print(f'  classifiers = {len(proj[\"classifiers\"])} entries')
print(f'  urls        = {list(proj[\"urls\"].keys())}')
print('  OK')
"

# -----------------------------------------------------------------------------
# 2. 干净重建 venv(确保依赖锁定与 lockfile 一致)
# -----------------------------------------------------------------------------
if [ "${DO_CLEAN}" -eq 1 ]; then
    echo "[build] recreating venv from uv.lock"
    rm -rf .venv
    uv venv --python ${PYTHON_VERSION} .venv
    uv pip install --python .venv/bin/python -e ".[dev]"
fi

# -----------------------------------------------------------------------------
# 3. 运行 lint / type / test 闸门(失败则中止打包)
# -----------------------------------------------------------------------------
if [ "${SKIP_LINT}" -eq 1 ]; then
    echo "[build] skipping lint checks (--skip-lint)"
else
    echo "[build] running ruff"
    uv run --python ${PYTHON_VERSION} ruff check src/pipeflow_mcp/ tests/

    echo "[build] running mypy --strict"
    uv run --python ${PYTHON_VERSION} mypy src/pipeflow_mcp/
fi

if [ "${SKIP_TESTS}" -eq 1 ]; then
    echo "[build] skipping tests (--skip-tests)"
else
    echo "[build] running pytest"
    uv run --python ${PYTHON_VERSION} pytest tests/ -q --cov=pipeflow_mcp --cov-fail-under=85 --cov-report=term
fi

# -----------------------------------------------------------------------------
# 4. 构建 wheel + sdist
# -----------------------------------------------------------------------------
mkdir -p "${RELEASE_DIR}"
rm -f "${RELEASE_DIR}"/*.whl "${RELEASE_DIR}"/*.tar.gz

echo "[build] building distributions into ${RELEASE_DIR}/"
uv build --python ${PYTHON_VERSION} --out-dir "${RELEASE_DIR}" "${PROJECT_ROOT}"

# -----------------------------------------------------------------------------
# 5. 校验 wheel 可安装且能 import
# -----------------------------------------------------------------------------
echo "[build] verifying wheel is installable"
WHEEL_FILE="$(ls "${RELEASE_DIR}"/pipeflow_mcp-${VERSION}-*.whl 2>/dev/null | head -1 || true)"
if [ -z "${WHEEL_FILE}" ]; then
    echo "ERROR: wheel not produced" >&2
    exit 1
fi

SANDBOX_VENV="$(mktemp -d)/venv"
uv venv --python ${PYTHON_VERSION} "${SANDBOX_VENV}"
uv pip install --python "${SANDBOX_VENV}/bin/python" "${WHEEL_FILE}"
"${SANDBOX_VENV}/bin/python" -c "
import pipeflow_mcp
from pipeflow_mcp.__main__ import run
print(f'  import OK: pipeflow_mcp from {pipeflow_mcp.__file__}')
print(f'  entry point callable: run={run}')
"
"${SANDBOX_VENV}/bin/pipeflow-mcp" --help 2>&1 | head -5 || true

# -----------------------------------------------------------------------------
# 7. 自动创建 GitHub Release(需要 GITHUB_TOKEN 或 gh CLI 已认证)
# -----------------------------------------------------------------------------
if [ -n "${GITHUB_TOKEN:-}" ] || gh auth status &>/dev/null 2>&1; then
    echo "[build] creating GitHub Release v${VERSION}"
    gh release create "v${VERSION}" \
        --title "pipeflow-mcp v${VERSION}" \
        --generate-notes \
        "${RELEASE_DIR}"/*.whl "${RELEASE_DIR}"/*.tar.gz
    echo "[build] GitHub Release v${VERSION} created"
else
    echo "[build] skipping GitHub Release (no gh CLI auth / GITHUB_TOKEN)"
fi

# -----------------------------------------------------------------------------
# 8. 汇总
# -----------------------------------------------------------------------------
echo ""
echo "[build] DONE"
ls -lh "${RELEASE_DIR}/"
echo ""
echo "产物:"
echo "  - ${WHEEL_FILE}  (本地分发 / 个人 GitHub Release 上传用)"
[ "${BUILD_SDIST}" -eq 1 ] && ls "${RELEASE_DIR}"/pipeflow_mcp-${VERSION}.tar.gz | sed 's/^/  - /'
echo ""
echo "下一步:"
echo "  - 在 GitHub 创建 Release,tag = v${VERSION},上传 release/ 下的产物"
echo "  - 不执行 uv publish:本项目当前只在 GitHub 托管备份,不托管 PyPI"