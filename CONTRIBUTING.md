# Contributing to pipeflow-mcp

## Development Setup

```bash
git clone <repo-url> pipeflow-mcp
cd pipeflow-mcp
uv venv --python 3.14 .venv
source .venv/bin/activate
uv pip install -e ".[dev]"
```

Python version is pinned to 3.14 (see `.python-version`).

## Tests

```bash
pytest tests/ -v --cov=pipeflow_mcp --cov-fail-under=85

# Run subsets
make unit          # tests/unit/
make integration   # tests/integration/
make wire          # tests/e2e/wire/
```

## Lint & Type Check

```bash
ruff check src/pipeflow_mcp/ tests/
mypy src/pipeflow_mcp/
```

Both must pass clean before committing.

## Architecture

5-layer strict one-way dependency: protocol → view → orchestration → {FSM, Spec} → data contract → error. `CLAUDE.md` documents invariants, architecture, and conventions in detail.

## Change Workflow (OpenSpec)

This project uses OpenSpec for all non-trivial changes:

1. `opsx-propose <name>` — create proposal + design + tasks
2. Implement following the task list
3. `opsx-verify <name>` — verify against specs
4. `opsx-archive <name>` — freeze into `openspec/changes/archive/`

See `openspec/config.yaml` for project context.

## Commit Convention

Follow conventional commits: `feat:`, `fix:`, `refactor:`, `test:`, `docs:`, `chore:`. Enforced by commitizen pre-commit hook.

## Pre-commit

```bash
pre-commit install
```

Runs ruff check/format, mypy, end-of-file/trailing-whitespace fixers, and commitizen commit-msg hook.
