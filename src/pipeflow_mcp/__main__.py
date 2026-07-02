"""Entry point: python -m pipeflow_mcp."""

from pipeflow_mcp.config import configure_logging
from pipeflow_mcp.server import main


def run() -> None:
    configure_logging()
    main()


if __name__ == "__main__":
    run()
