# pipeflow-mcp development shortcuts

.PHONY: test unit integration wire e2e agent-test lint typecheck

test:
	pytest tests/ -v --cov=pipeflow_mcp

unit:
	pytest tests/unit/ -v

integration:
	pytest tests/integration/ -v

wire:
	pytest tests/e2e/wire/ -v

e2e: wire

# Usage: make agent-test TASK=coverage-config [MODEL=opencode/...]
agent-test:
	cd tests/e2e/agent && $(MAKE) run-task TASK=$(TASK) $(if $(MODEL),MODEL=$(MODEL))

lint:
	ruff check src/pipeflow_mcp/ tests/

typecheck:
	mypy src/pipeflow_mcp/
