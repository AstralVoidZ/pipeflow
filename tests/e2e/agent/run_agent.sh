#!/bin/bash
# tests/e2e/agent/run_agent.sh — agent e2e test runner
#
# Usage:
#   ./run_agent.sh --list
#   ./run_agent.sh <task-name> [--model <model>]
#
# Uses scripts/deploy.py for sandbox deployment (eliminates duplicated
# venv/MCP/skill setup code that was inline in the old run.sh).

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="${SCRIPT_DIR}/../../.."
TASKS_DIR="${SCRIPT_DIR}/tasks"
SANDBOX_BASE="${SCRIPT_DIR}/.sandbox"

MODEL="opencode/deepseek-v4-flash-free"

# Parse arguments
TASK=""
while [[ $# -gt 0 ]]; do
    case "$1" in
        --model)
            MODEL="${2}"
            shift 2
            ;;
        --list)
            echo "Available agent tasks:"
            for f in "${TASKS_DIR}"/*.yaml; do
                basename "$f" .yaml
            done
            exit 0
            ;;
        *)
            TASK="$1"
            shift
            ;;
    esac
done

if [ -z "${TASK}" ]; then
    echo "Usage: $0 <task-name> [--model <model>]" >&2
    echo "       $0 --list" >&2
    exit 1
fi

TASK_YAML="${TASKS_DIR}/${TASK}.yaml"
if [ ! -f "${TASK_YAML}" ]; then
    echo "Task YAML not found: ${TASK_YAML}" >&2
    echo "Available: $(ls "${TASKS_DIR}"/*.yaml | xargs -I{} basename {} .yaml)" >&2
    exit 1
fi

# ---------------------------------------------------------------------------
# Create per-run sandbox
# ---------------------------------------------------------------------------
RUN_ID="$(date +%Y%m%dT%H%M%S)"
SANDBOX="${SANDBOX_BASE}/${RUN_ID}-${TASK}"
mkdir -p "${SANDBOX}"

# Auto-clean old sandboxes
find "${SANDBOX_BASE}" -maxdepth 1 -type d -mtime +7 -exec rm -rf {} \; 2>/dev/null || true

EXPORT_DIR="${SANDBOX}/exports"
RESULTS_DIR="${SANDBOX}/results"
DB_PATH="/tmp/pipeflow-agent-test-${TASK}-${RUN_ID}.db"
mkdir -p "${EXPORT_DIR}" "${RESULTS_DIR}"

export PIPEFLOW_DB_PATH="${DB_PATH}"
export PIPEFLOW_EXPORT_DIR="${EXPORT_DIR}"
export PIPEFLOW_LOG_LEVEL="WARNING"

cleanup() {
    rm -f "${DB_PATH}"
}
trap cleanup EXIT

echo "[agent] Sandbox: ${SANDBOX}"
echo "[agent] DB:      ${DB_PATH}"

# ---------------------------------------------------------------------------
# Deploy via scripts/deploy.py
# ---------------------------------------------------------------------------
echo "[agent] Deploying to sandbox..."
uv run python "${PROJECT_ROOT}/scripts/deploy.py" \
    --target "${SANDBOX}" \
    --client opencode \
    --skip-test

# Copy agent command into sandbox
mkdir -p "${SANDBOX}/.opencode/commands"
cp "${SCRIPT_DIR}/.opencode/commands/pipeflow-task.md" "${SANDBOX}/.opencode/commands/"

# ---------------------------------------------------------------------------
# Validate task YAML
# ---------------------------------------------------------------------------
echo "[agent] Validating task YAML..."
VENV_PYTHON="${SANDBOX}/.venv/bin/python"
"${VENV_PYTHON}" -c "
from pathlib import Path
from pipeflow_mcp.spec.yaml_parser import parse_pipeline_yaml
from pipeflow_mcp.models.stage import StageInput
yaml_text = Path('${TASK_YAML}').read_text()
p = parse_pipeline_yaml(yaml_text)
for s in p['stages']:
    StageInput(**s)
print(f'YAML OK: {p[\"name\"]} ({len(p[\"stages\"])} stages)')
"

# ---------------------------------------------------------------------------
# Run the agent
# ---------------------------------------------------------------------------
echo "[agent] Starting agent (model=${MODEL}, task=${TASK})..."
cd "${SANDBOX}"

START_TS=$(date +%s)

opencode run \
    -m "${MODEL}" \
    --dangerously-skip-permissions \
    --format json \
    "/pipeflow-task ${TASK}" \
    > "${RESULTS_DIR}/session.jsonl" \
    2> >(tee "${RESULTS_DIR}/stderr.log" >&2)

AGENT_EXIT=$?
END_TS=$(date +%s)
ELAPSED=$((END_TS - START_TS))
echo "[agent] Agent exited with code ${AGENT_EXIT} (elapsed: ${ELAPSED}s)"

# ---------------------------------------------------------------------------
# Run verification
# ---------------------------------------------------------------------------
cd "${SCRIPT_DIR}"

VERIFY_PYTHON="${PROJECT_ROOT}/.venv/bin/python"
if [ ! -x "${VERIFY_PYTHON}" ]; then
    echo "[agent] WARNING: project dev venv not found; falling back to sandbox python"
    VERIFY_PYTHON="${VENV_PYTHON}"
fi

echo "[agent] Running verification..."
# Use the sandbox DB (deploy.py sets PIPEFLOW_DB_PATH in opencode.json to ${SANDBOX}/pipeflow.db)
SANDBOX_DB="${SANDBOX}/pipeflow.db"
VERIFY_DB="${DB_PATH}"
if [ -f "${SANDBOX_DB}" ]; then
    VERIFY_DB="${SANDBOX_DB}"
fi
"${VERIFY_PYTHON}" -m harness.runner \
    --task-yaml "${TASK_YAML}" \
    --db-path "${VERIFY_DB}" \
    --results-dir "${RESULTS_DIR}" \
    --project-root "${PROJECT_ROOT}" || true

# Mirror results
MAIN_RESULTS="${SCRIPT_DIR}/results/${TASK}/${RUN_ID}"
mkdir -p "$(dirname "${MAIN_RESULTS}")"
cp -r "${RESULTS_DIR}" "${MAIN_RESULTS}" 2>/dev/null || true

echo "[agent] Done. Sandbox: ${SANDBOX}"
echo "[agent] Results (mirrored): ${MAIN_RESULTS}"
