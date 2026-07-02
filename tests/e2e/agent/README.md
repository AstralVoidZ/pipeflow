# tests/e2e/agent — self-contained agent-driven test environment

This directory is a **self-contained, realistic agent testing sandbox** for pipeflow-mcp.

## How it works

1. `run.sh` creates an isolated virtual environment under `.opencode/.venv/`
2. Installs pipeflow-mcp as a **non-editable** package from the repo root
3. Configures `.opencode/opencode.json` to register pipeflow-mcp as an MCP server
4. Sets up `.opencode/commands/pipeflow-task.md` and `.opencode/skills/pipeflow/`
5. Runs `opencode` with the requested task YAML
6. Verifies the agent's results via `harness/runner.py`

## Prerequisites

- Python 3.13+
- `uv` (Astral package manager)
- `opencode` CLI available on PATH

## Usage

```bash
# Run an agent test task
./run.sh coverage-config
./run.sh coverage-models
./run.sh lint-naming

# List available tasks
./run.sh --list-tasks

# Use a specific model
./run.sh coverage-config --model opencode/gpt-4o
```

## Directory structure

```
tests/e2e/agent/
├── run.sh                 # Main entry point
├── Makefile               # make run-task TASK=coverage-config
├── README.md              # This file
├── .gitignore
├── .opencode/             # Isolated opencode configuration (gitignored venv + generated)
│   ├── opencode.json      # Generated at runtime by run.sh
│   └── skills/pipeflow/   # Deployed at runtime by run.sh
├── tasks/                 # Pipeline task YAML definitions
├── harness/               # Verification framework (from examples/test_harness/)
└── results/               # Run artifacts (gitignored)
```
