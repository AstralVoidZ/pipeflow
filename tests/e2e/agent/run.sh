#!/bin/bash
# pipeflow-mcp agent-driven e2e test runner (per-run sandbox isolation)
# Usage: ./run.sh <task-name> [--model <model>]
#        ./run.sh --list-tasks
#
# Each run creates an isolated sandbox under .sandbox/<timestamp>-<task>/
# so opencode's CWD contains only runtime artifacts — no old sessions,
# no harness code, no package.json pollution from prior runs.
#
# Tasks: coverage-config, coverage-models, lint-naming,
#        e2e-fsm-core-verification, e2e-decision-support-verification,
#        e2e-failure-recovery-verification, e2e-protocol-compliance-verification,
#        e2e-realworld-sdlc-verification

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "${SCRIPT_DIR}"

# Parse arguments: ./run.sh <task> [--model <model>]
TASK=""
MODEL="opencode/deepseek-v4-flash-free"
while [[ $# -gt 0 ]]; do
    case "$1" in
        --model)
            MODEL="${2:-${MODEL}}"
            shift 2
            ;;
        --list-tasks)
            echo "Available tasks:"
            for f in tasks/*.yaml; do
                echo "  $(basename "$f" .yaml)"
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
    echo "Usage: $0 <task-name> [--model <model>]"
    exit 1
fi

TASK_YAML="${SCRIPT_DIR}/tasks/${TASK}.yaml"
PROJECT_ROOT="${SCRIPT_DIR}/../../.."

if [ ! -f "${TASK_YAML}" ]; then
    echo "Task YAML not found: ${TASK_YAML}"
    echo "Available: $(ls tasks/*.yaml | xargs -I{} basename {} .yaml)"
    exit 1
fi

# ---------------------------------------------------------------------------
# Step 0: Create per-run sandbox
# ---------------------------------------------------------------------------
RUN_ID="$(date +%Y%m%dT%H%M%S)"
SANDBOX_DIR="${SCRIPT_DIR}/.sandbox/${RUN_ID}-${TASK}"

# Auto-clean sandboxes older than 7 days (one-time; failures are not fatal)
find "${SCRIPT_DIR}/.sandbox" -maxdepth 1 -type d -mtime +7 \
    -exec rm -rf {} \; 2>/dev/null || true

mkdir -p "${SANDBOX_DIR}"

EXPORT_DIR="${SANDBOX_DIR}/exports"
RESULTS_DIR="${SANDBOX_DIR}/results"
DB_PATH="/tmp/pipeflow-agent-test-${TASK}-${RUN_ID}.db"

mkdir -p "${EXPORT_DIR}" "${RESULTS_DIR}"

export PIPEFLOW_DB_PATH="${DB_PATH}"
export PIPEFLOW_EXPORT_DIR="${EXPORT_DIR}"
export PIPEFLOW_LOG_LEVEL="WARNING"

cleanup() {
    rm -f "${DB_PATH}"
}
trap cleanup EXIT

echo "[run.sh] Sandbox: ${SANDBOX_DIR}"
echo "[run.sh] DB:      ${DB_PATH}"

# ---------------------------------------------------------------------------
# Step 1: Set up isolated virtual environment inside sandbox
# ---------------------------------------------------------------------------
echo "[run.sh] Setting up isolated venv..."
VENV_DIR="${SANDBOX_DIR}/.opencode/.venv"
uv venv "${VENV_DIR}" --quiet --clear

uv pip install --python "${VENV_DIR}/bin/python" --quiet \
    "mcp[cli]>=1.27" \
    "transitions>=0.9.0" \
    "jsonschema>=4.0" \
    "pyyaml>=6.0" \
    "jinja2>=3.0" \
    "pydantic>=2.6"
echo "[run.sh] Dependencies installed"

uv pip install --python "${VENV_DIR}/bin/python" --quiet \
    "${PROJECT_ROOT}" \
    --reinstall --no-deps
echo "[run.sh] pipeflow-mcp installed in ${VENV_DIR}"

# ---------------------------------------------------------------------------
# Step 2: Generate opencode.json inside sandbox
# ---------------------------------------------------------------------------
PYTHON_BIN="${VENV_DIR}/bin/python"
sed "s|{{VENV_PYTHON}}|${PYTHON_BIN}|g" \
    "${SCRIPT_DIR}/.opencode/opencode.json.template" \
    > "${SANDBOX_DIR}/.opencode/opencode.json"
echo "[run.sh] opencode config written"

# ---------------------------------------------------------------------------
# Step 3: Deploy pipeflow skill + commands inside sandbox
# ---------------------------------------------------------------------------
mkdir -p "${SANDBOX_DIR}/.opencode/skills"
cp -r "${PROJECT_ROOT}/src/pipeflow-intro" \
      "${SANDBOX_DIR}/.opencode/skills/pipeflow-intro"
echo "[run.sh] pipeflow-intro skill deployed"

cp -r "${PROJECT_ROOT}/.opencode/commands" \
      "${SANDBOX_DIR}/.opencode/"
echo "[run.sh] opencode commands deployed"

# ---------------------------------------------------------------------------
# Step 4: Validate task YAML (uses installed package)
# ---------------------------------------------------------------------------
echo "[run.sh] Validating task YAML..."
"${PYTHON_BIN}" -c "
from pathlib import Path
from pipeflow_mcp.spec.yaml_parser import parse_pipeline_yaml
from pipeflow_mcp.models.stage import StageInput
yaml_text = Path('${TASK_YAML}').read_text()
p = parse_pipeline_yaml(yaml_text)
for s in p['stages']:
    StageInput(**s)
print(f'YAML OK: {p[\"name\"]} ({len(p[\"stages\"])} stages)')
"
echo "[run.sh] Task YAML validated"

# ---------------------------------------------------------------------------
# Step 5: Run the agent from inside the sandbox (clean CWD)
# ---------------------------------------------------------------------------
echo "[run.sh] Starting agent (model=${MODEL}, task=${TASK})..."
echo "[run.sh] Session will be written to ${RESULTS_DIR}/session.jsonl"

cd "${SANDBOX_DIR}"

START_TS=$(date +%s)

# Capture stdout+stderr jointly for debugging (combined.log), while also
# splitting stdout→session.jsonl and stderr→stderr.log for structured
# post-processing.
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

echo "[run.sh] Agent exited with code ${AGENT_EXIT} (elapsed: ${ELAPSED}s / $((ELAPSED / 60))m $((ELAPSED % 60))s)"

# Combined log for manual debugging: session JSON lines + stderr interleaved
{ echo "=== exit_code=${AGENT_EXIT} elapsed_s=${ELAPSED} model=${MODEL} task=${TASK} ===="; \
  echo "=== stdout (session.jsonl) ==="; \
  cat "${RESULTS_DIR}/session.jsonl" 2>/dev/null; \
  echo "=== stderr ==="; \
  cat "${RESULTS_DIR}/stderr.log" 2>/dev/null; } \
  > "${RESULTS_DIR}/combined.log" 2>/dev/null || true

# ---------------------------------------------------------------------------
# Step 6: Run verification (back in script dir for harness imports)
# ---------------------------------------------------------------------------
cd "${SCRIPT_DIR}"

# Use project dev venv for verification so pytest / pytest-cov are available.
# The sandbox venv only installs runtime deps used by the agent + MCP server.
VERIFY_PYTHON="${PROJECT_ROOT}/.venv/bin/python"
if [ ! -x "${VERIFY_PYTHON}" ]; then
    echo "[run.sh] WARNING: project dev venv not found at ${VERIFY_PYTHON}; falling back to sandbox python"
    VERIFY_PYTHON="${PYTHON_BIN}"
fi

echo "[run.sh] Running verification..."
"${VERIFY_PYTHON}" -m harness.runner \
  --task "${TASK}" \
  --db-path "${DB_PATH}" \
  --results-dir "${RESULTS_DIR}" \
  --project-root "${PROJECT_ROOT}" || true

# Mirror results to the shared results directory for convenience
MAIN_RESULTS="${SCRIPT_DIR}/results/${TASK}/${RUN_ID}"
mkdir -p "$(dirname "${MAIN_RESULTS}")"
cp -r "${RESULTS_DIR}" "${MAIN_RESULTS}" 2>/dev/null || true

echo "[run.sh] Done. Sandbox: ${SANDBOX_DIR}"
echo "[run.sh] Results (mirrored): ${MAIN_RESULTS}"
