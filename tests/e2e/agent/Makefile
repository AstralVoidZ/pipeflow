# Agent-driven test shortcuts (run from tests/e2e/agent/)

.PHONY: run-task list-tasks run-eval

# Usage: make run-task TASK=coverage-config [MODEL=opencode/...]
run-task:
	./run.sh $(TASK) $(if $(MODEL),--model $(MODEL))

list-tasks:
	./run.sh --list-tasks

# Evaluation task shortcuts
# These run the structured verification tasks covering all 6 evaluation dimensions

run-eval-fsm:     make run-task TASK=e2e-fsm-core-verification
run-eval-decision: make run-task TASK=e2e-decision-support-verification
run-eval-recovery: make run-task TASK=e2e-failure-recovery-verification
run-eval-protocol: make run-task TASK=e2e-protocol-compliance-verification
run-eval-sdlc:    make run-task TASK=e2e-realworld-sdlc-verification

# Run all evaluation tasks in sequence
run-eval-all:
	./run.sh e2e-fsm-core-verification
	./run.sh e2e-decision-support-verification
	./run.sh e2e-failure-recovery-verification
	./run.sh e2e-protocol-compliance-verification
	./run.sh e2e-realworld-sdlc-verification
