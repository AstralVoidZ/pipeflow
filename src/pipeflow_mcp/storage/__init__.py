"""Storage layer: SQLite connection management, schema, migrations, and DAO.

Subpackages:
- `migrations`: incremental vN_to_vM migration scripts
- `dao`: data access objects (one per table)
"""

from pipeflow_mcp.storage.db import (
    CURRENT_SCHEMA_VERSION,
    connect,
    get_user_version,
    init_db,
    run_migrations,
    set_user_version,
    transaction,
)

__all__ = [
    "CURRENT_SCHEMA_VERSION",
    "connect",
    "get_user_version",
    "init_db",
    "run_migrations",
    "set_user_version",
    "transaction",
]
