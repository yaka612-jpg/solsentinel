"""Stdio MCP server entry point for Claude Desktop / Cursor / Antigravity."""

from __future__ import annotations

import json
import sys

from solsentinel.app import SolSentinelApp
from solsentinel.config import Settings
from solsentinel.mcp_server import handle_mcp_jsonrpc


def main() -> None:
    settings = Settings.from_env()
    app = SolSentinelApp(settings)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            resp = handle_mcp_jsonrpc(app.engine, req)
        except Exception as exc:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(exc)}}
        sys.stdout.write(json.dumps(resp) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
