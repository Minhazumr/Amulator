"""CLI entry point for mcp_server stdio stub."""

from __future__ import annotations

import sys

from .server import run_stdio_server


if __name__ == "__main__":
    raise SystemExit(run_stdio_server(sys.stdin, sys.stdout, sys.stderr))
