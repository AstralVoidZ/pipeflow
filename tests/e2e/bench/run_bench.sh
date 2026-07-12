#!/bin/bash
# tests/e2e/bench/run_bench.sh — unified entry point for bench e2e tests
#
# Usage:
#   ./run_bench.sh --list
#   ./run_bench.sh --all
#   ./run_bench.sh --task T01
#   ./run_bench.sh --task T01 --model opencode/deepseek-v4-flash-free

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="${SCRIPT_DIR}/../../.."
TASKS_DIR="${SCRIPT_DIR}/tasks"
SANDBOX_BASE="${SCRIPT_DIR}/.sandbox"

MODEL="opencode/deepseek-v4-flash-free"

# Parse arguments
MODE=""
TASK=""
while [[ $# -gt 0 ]]; do
    case "$1" in
        --list)
            echo "Available bench tasks:"
            for f in "${TASKS_DIR}"/T*.yaml; do
                basename "$f" .yaml
            done
            exit 0
            ;;
        --all)
            MODE="all"
            shift
            ;;
        --task)
            TASK="${2}"
            MODE="single"
            shift 2
            ;;
        --model)
            MODEL="${2}"
            shift 2
            ;;
        *)
            echo "Usage: $0 [--list] [--all] [--task T01] [--model <model>]" >&2
            exit 1
            ;;
    esac
done

if [ -z "${MODE}" ]; then
    echo "Usage: $0 [--list] [--all] [--task T01] [--model <model>]" >&2
    exit 1
fi

# Get task list
if [ "${MODE}" = "all" ]; then
    TASKS=()
    for f in "${TASKS_DIR}"/T*.yaml; do
        TASKS+=("$(basename "$f" .yaml)")
    done
else
    TASKS=("${TASK}")
    if [ ! -f "${TASKS_DIR}/${TASK}.yaml" ]; then
        echo "Task YAML not found: ${TASKS_DIR}/${TASK}.yaml" >&2
        exit 1
    fi
fi

# ---------------------------------------------------------------------------
# Run each task
# ---------------------------------------------------------------------------
PASS=0
FAIL=0
TOTAL=${#TASKS[@]}

for T in "${TASKS[@]}"; do
    echo ""
    echo "=========================================="
    echo "[bench] Running ${T}"
    echo "=========================================="

    RUN_ID="$(date +%Y%m%dT%H%M%S)"
    SANDBOX="${SANDBOX_BASE}/${RUN_ID}-${T}"
    mkdir -p "${SANDBOX}"

    DB_PATH="/tmp/pipeflow-bench-${T}-${RUN_ID}.db"
    EXPORT_DIR="${SANDBOX}/exports"
    RESULTS_DIR="${SANDBOX}/results"
    mkdir -p "${EXPORT_DIR}" "${RESULTS_DIR}"

    export PIPEFLOW_DB_PATH="${DB_PATH}"
    export PIPEFLOW_EXPORT_DIR="${EXPORT_DIR}"
    export PIPEFLOW_LOG_LEVEL="WARNING"

    cleanup() {
        rm -f "${DB_PATH}"
    }
    trap cleanup EXIT

    # Deploy via scripts/deploy.py
    echo "[bench] Deploying to sandbox..."
    uv run python "${PROJECT_ROOT}/scripts/deploy.py" \
        --target "${SANDBOX}" \
        --client opencode \
        --skip-test

    # Copy bench command into sandbox
    mkdir -p "${SANDBOX}/.opencode/commands"
    cp "${SCRIPT_DIR}/commands/bench-run.md" "${SANDBOX}/.opencode/commands/"

    # Generate opencode.json
    VENV_PYTHON="${SANDBOX}/.venv/bin/python"
    sed -e "s|{{VENV_PYTHON}}|${VENV_PYTHON}|g" \
        -e "s|{{PIPEFLOW_DB_PATH}}|${DB_PATH}|g" \
        -e "s|{{PIPEFLOW_EXPORT_DIR}}|${EXPORT_DIR}|g" \
        "${SCRIPT_DIR}/.opencode/opencode.json.template" \
        > "${SANDBOX}/.opencode/opencode.json"

    # Run opencode agent
    echo "[bench] Starting agent (model=${MODEL}, task=${T})..."
    cd "${SANDBOX}"

    START_TS=$(date +%s)
    opencode run \
        -m "${MODEL}" \
        --dangerously-skip-permissions \
        --format json \
        "/bench-run ${T}" \
        > "${RESULTS_DIR}/session.jsonl" \
        2> >(tee "${RESULTS_DIR}/stderr.log" >&2) || true

    END_TS=$(date +%s)
    ELAPSED=$((END_TS - START_TS))
    echo "[bench] Agent exited (elapsed: ${ELAPSED}s)"

    # Run verification
    cd "${SCRIPT_DIR}"
    VERIFY_PYTHON="${PROJECT_ROOT}/.venv/bin/python"
    echo "[bench] Running verification..."
    "${VERIFY_PYTHON}" -m harness.runner \
        --task-yaml "${TASKS_DIR}/${T}.yaml" \
        --db-path "${DB_PATH}" \
        --results-dir "${RESULTS_DIR}" \
        --project-root "${PROJECT_ROOT}" || true

    # Check result
    if [ -f "${RESULTS_DIR}/verdict.json" ]; then
        STATUS=$(python3 -c "import json; d=json.load(open('${RESULTS_DIR}/verdict.json')); print('pass' if d['score'] >= 0.8 else 'fail')" 2>/dev/null || echo "error")
    else
        STATUS="error"
    fi

    if [ "${STATUS}" = "pass" ]; then
        PASS=$((PASS + 1))
        echo "[bench] ${T}: PASS"
    else
        FAIL=$((FAIL + 1))
        echo "[bench] ${T}: FAIL"
    fi

    trap - EXIT
    cleanup
done

echo ""
echo "=========================================="
echo "[bench] Results: ${PASS}/${TOTAL} passed, ${FAIL} failed"
echo "=========================================="

# Aggregate verdicts into bench-summary.json
RESULTS_DIR="${SCRIPT_DIR}/results"
mkdir -p "${RESULTS_DIR}"
# Copy per-task verdicts into central results dir
for T in "${TASKS[@]}"; do
    # Find the most recent sandbox for this task
    LATEST_SANDBOX=$(ls -dt "${SANDBOX_BASE}"/*-"${T}" 2>/dev/null | head -1)
    if [ -n "${LATEST_SANDBOX}" ] && [ -f "${LATEST_SANDBOX}/results/verdict.json" ]; then
        cp "${LATEST_SANDBOX}/results/verdict.json" "${RESULTS_DIR}/${T}-verdict.json" 2>/dev/null || true
    fi
done
VERIFY_PYTHON="${PROJECT_ROOT}/.venv/bin/python"
if [ -f "${VERIFY_PYTHON}" ]; then
    echo "[bench] Aggregating results..."
    cd "${SCRIPT_DIR}"
    "${VERIFY_PYTHON}" -m harness.bench_eval "${RESULTS_DIR}" || true
fi

if [ "${FAIL}" -gt 0 ]; then
    exit 1
fi
