"""Entry point: python -m pipeflow_mcp [--db-path <path>] [--export-dir <path>].

CLI options take precedence over environment variables.
"""

from __future__ import annotations

import argparse
import os
import sys

from pipeflow_mcp.config import _validate_path, configure_logging
from pipeflow_mcp.server import main


def run() -> None:
    parser = argparse.ArgumentParser(
        prog="pipeflow-mcp",
        description="Pipeline MCP Server — state anchoring + dashboard for long-running agent tasks.",
    )
    parser.add_argument(
        "--db-path",
        default=os.environ.get("PIPEFLOW_DB_PATH", ""),
        help="SQLite database path (overrides PIPEFLOW_DB_PATH env var; default: ~/.pipeflow_mcp/state.db)",
    )
    parser.add_argument(
        "--export-dir",
        default=os.environ.get("PIPEFLOW_EXPORT_DIR", ""),
        help="HTML dashboard export directory (overrides PIPEFLOW_EXPORT_DIR env var; default: ~/.pipeflow_mcp/exports)",
    )
    # Accept but ignore unknown args so the MCP SDK (FastMCP) can process its
    # own flags if needed.  We only consume --db-path and --export-dir.
    args, _ = parser.parse_known_args(sys.argv[1:])

    if args.db_path:
        _validate_path(args.db_path, "--db-path")
        os.environ["PIPEFLOW_DB_PATH"] = args.db_path
    if args.export_dir:
        _validate_path(args.export_dir, "--export-dir")
        os.environ["PIPEFLOW_EXPORT_DIR"] = args.export_dir

    configure_logging()
    main()


if __name__ == "__main__":
    run()
