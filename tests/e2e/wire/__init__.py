"""MCP stdio wire-level end-to-end tests.

These tests spawn ``python -m pipeflow_mcp`` as a real subprocess and
drive it through the JSON-RPC protocol over stdio.  They exercise the
wire contract: ``outputSchema``, ``isError`` envelope, opaque cursors,
view-model round-trips, etc.

If a test doesn't spawn a subprocess, it belongs in
``tests/integration/`` instead.
"""
