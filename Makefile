# pipeflow-mcp development shortcuts

.PHONY: test unit integration wire e2e agent-test lint typecheck verify build deploy e2e-wire e2e-bench e2e-agent

test:
	uv run pytest tests/ -v --cov=pipeflow_mcp

unit:
	uv run pytest tests/unit/ -v

integration:
	uv run pytest tests/integration/ -v

wire:
	uv run pytest tests/e2e/wire/ -v

e2e: wire

# Usage: make agent-test TASK=coverage-config [MODEL=opencode/...]
agent-test:
	cd tests/e2e/agent && $(MAKE) run-task TASK=$(TASK) $(if $(MODEL),MODEL=$(MODEL))

lint:
	uv run ruff check src/pipeflow_mcp/ tests/

typecheck:
	uv run mypy src/pipeflow_mcp/

# Build tooling (replaces build.sh)
verify:
	uv run python scripts/verify.py

build:
	uv run python scripts/build.py

deploy:
	uv run python scripts/deploy.py --target $(TARGET)

# e2e layer targets
e2e-wire:
	uv run pytest tests/e2e/wire/ -v

e2e-bench:
	./tests/e2e/bench/run_bench.sh --all

# Usage: make e2e-agent TASK=coverage-config
e2e-agent:
	./tests/e2e/agent/run_agent.sh $(TASK)
