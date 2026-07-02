"""Integration tests for B1 (`add-pipeflow-fsm-and-advance`).

These tests exercise the orchestration layer against the real SQLite
storage layer (no mocking). They rely on the shared `tmp_db`, `db_conn`,
and `with_pipeline` fixtures from `tests/conftest.py`.

The FSM reset fixture lives in `tests/conftest.py` (autouse across the
whole `tests/` tree) so it correctly scopes to every test, not just
those that import this package.
"""
