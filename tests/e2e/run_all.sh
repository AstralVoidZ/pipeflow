#!/bin/bash
# tests/e2e/run_all.sh — gated e2e test runner: wire → bench → agent
#
# Wire must pass before bench runs. Bench must achieve ≥80% pass rate
# before agent tests are eligible (agent runs individually, not here).
#
# Usage: ./run_all.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="${SCRIPT_DIR}/../.."

echo "=========================================="
echo "e2e Test Suite — Gated Execution"
echo "=========================================="

# ---------------------------------------------------------------------------
# Layer 1: Wire (pytest, no LLM)
# ---------------------------------------------------------------------------
echo ""
echo "[gate 1/2] Running wire tests..."
cd "${PROJECT_ROOT}"
uv run pytest tests/e2e/wire/ -v --tb=short
WIRE_EXIT=$?

if [ ${WIRE_EXIT} -ne 0 ]; then
    echo ""
    echo "=========================================="
    echo "GATE FAILED: Wire tests failed (exit ${WIRE_EXIT})"
    echo "Bench and agent tests will NOT run."
    echo "=========================================="
    exit 1
fi
echo "[gate 1/2] Wire tests PASSED"

# ---------------------------------------------------------------------------
# Layer 2: Bench (opencode + LLM)
# ---------------------------------------------------------------------------
echo ""
echo "[gate 2/2] Running bench tests..."
cd "${SCRIPT_DIR}/bench"
./run_bench.sh --all 2>&1 | tee /tmp/bench-output.txt
BENCH_EXIT=$?

if [ ${BENCH_EXIT} -ne 0 ]; then
    # Count pass/fail from output
    PASS_COUNT=$(grep -c '\[bench\].*: PASS' /tmp/bench-output.txt 2>/dev/null || echo 0)
    FAIL_COUNT=$(grep -c '\[bench\].*: FAIL' /tmp/bench-output.txt 2>/dev/null || echo 0)
    TOTAL=$((PASS_COUNT + FAIL_COUNT))
    if [ ${TOTAL} -gt 0 ]; then
        PASS_RATE=$((PASS_COUNT * 100 / TOTAL))
    else
        PASS_RATE=0
    fi

    if [ ${PASS_RATE} -lt 80 ]; then
        echo ""
        echo "=========================================="
        echo "GATE FAILED: Bench pass rate ${PASS_RATE}% < 80%"
        echo "Agent tests will NOT run."
        echo "=========================================="
        exit 1
    else
        echo "[gate 2/2] Bench pass rate ${PASS_RATE}% ≥ 80% — gate passed (some tasks failed)"
    fi
else
    echo "[gate 2/2] Bench tests PASSED"
fi

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------
echo ""
echo "=========================================="
echo "All gates PASSED"
echo ""
echo "Next steps:"
echo "  make e2e-agent TASK=<name>  # Run individual agent tests"
echo "=========================================="
