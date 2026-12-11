"""HTTP router for SolSentinel Web Mission Control, Solana Actions & MCP Server."""

from __future__ import annotations

import json
import mimetypes
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any

from .agent import SolSentinelEngine
from .config import BASE_DIR, Settings
from .mcp_server import MCP_TOOLS, handle_mcp_jsonrpc
from .store import SentinelStore
from .tools import DEMO_WALLETS, KNOWN_TOKEN_MINTS, OnchainToolbelt

STATIC_DIR = BASE_DIR / "static"


class SolSentinelApp:
    def __init__(
        self,
        settings: Settings,
        tools: OnchainToolbelt | None = None,
        store: SentinelStore | None = None,
    ) -> None:
        self.settings = settings
        self.tools = tools or OnchainToolbelt(settings)
        self.store = store or SentinelStore(settings.database_path)
        self.engine = SolSentinelEngine(self.tools, self.store)


def make_handler(app: SolSentinelApp):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            try:
                return json.loads(raw.decode("utf-8"))
            except Exception:
                return {}

        def _send_json(self, status: int, payload: dict[str, Any]) -> None:
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def _send_file(self, path: Path) -> None:
            if not path.exists() or not path.is_file():
                self._send_json(404, {"error": "File not found"})
                return
            mime, _ = mimetypes.guess_type(str(path))
            data = path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", mime or "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_OPTIONS(self) -> None:
            self.send_response(HTTPStatus.NO_CONTENT)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Action-Version, X-Blockchain-Ids")
            self.end_headers()

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            qs = urllib.parse.parse_qs(parsed.query)

            if path == "/":
                self._send_file(STATIC_DIR / "index.html")
                return
            if path.startswith("/static/"):
                rel = path[len("/static/") :]
                target = (STATIC_DIR / rel).resolve()
                if STATIC_DIR.resolve() not in target.parents and target != STATIC_DIR.resolve():
                    self._send_json(403, {"error": "Forbidden"})
                    return
                self._send_file(target)
                return
            if path == "/actions.json":
                self._send_json(
                    200,
                    {
                        "rules": [
                            {"pathPattern": "/api/actions/audit*", "apiPath": "/api/actions/audit*"},
                        ]
                    },
                )
                return
            if path == "/api/actions/audit":
                mint = (qs.get("mint") or [KNOWN_TOKEN_MINTS["BONK"]])[0].strip()
                try:
                    dd = app.engine.investigate_token(mint, exit_test_usd=10000.0)
                    self._send_json(
                        200,
                        {
                            "type": "action",
                            "icon": "https://www.coingecko.com/favicon.ico",
                            "title": f"SolSentinel Pre-Swap Guard: {dd['symbol']} [{dd['swap_guard']}]",
                            "description": (
                                f"Verdict: {dd['verdict']} | Top-10 Whales: {dd['top10_whales_pct']}% | "
                                f"Wash Flag: {'YES' if dd['wash_trade_flag'] else 'NO'} | "
                                f"Attestation: {dd['attestation_sha256'][:12]}"
                            ),
                            "label": f"SWAP GUARD: {dd['swap_guard']}",
                        },
                    )
                except Exception as exc:
                    self._send_json(400, {"error": str(exc)})
                return
            if path == "/api/health":
                self._send_json(
                    200,
                    {
                        "status": "ok",
                        "service": "SolSentinel",
                        "coingecko_tier": app.settings.coingecko_api_tier,
                        "coingecko_key_configured": bool(app.settings.coingecko_api_key),
                        "patrol_stats": app.store.stats(),
                        "mcp_tools": [t["name"] for t in MCP_TOOLS],
                        "demo_wallets": DEMO_WALLETS,
                    },
                )
                return
            if path == "/api/patrol/logs":
                self._send_json(
                    200,
                    {
                        "stats": app.store.stats(),
                        "alerts": app.store.list_alerts(limit=25),
                    },
                )
                return
            self._send_json(404, {"error": f"Unknown route: {path}"})

        def do_POST(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            body = self._read_json()

            if path == "/api/patrol/run":
                try:
                    max_pools = min(8, max(1, int(body.get("max_pools", 5))))
                    res = app.engine.run_patrol_cycle(max_pools=max_pools)
                    self._send_json(200, res)
                except Exception as exc:
                    self._send_json(502, {"error": str(exc)})
                return

            if path == "/api/mission/ask":
                prompt = str(body.get("prompt", "")).strip()
                if not prompt:
                    self._send_json(400, {"error": "Prompt is required."})
                    return
                try:
                    res = app.engine.ask_agent(prompt)
                    self._send_json(200, res)
                except ValueError as exc:
                    self._send_json(400, {"error": str(exc)})
                except Exception as exc:
                    self._send_json(502, {"error": str(exc)})
                return

            if path == "/api/mission/token":
                mint = str(body.get("mint", "")).strip()
                exit_usd = float(body.get("exit_test_usd", 10000.0))
                try:
                    res = app.engine.investigate_token(mint, exit_test_usd=exit_usd)
                    self._send_json(200, res)
                except ValueError as exc:
                    self._send_json(400, {"error": str(exc)})
                except Exception as exc:
                    self._send_json(502, {"error": str(exc)})
                return

            if path == "/api/mission/wallet":
                wallet = str(body.get("wallet", "")).strip()
                try:
                    res = app.engine.audit_wallet(wallet)
                    self._send_json(200, res)
                except ValueError as exc:
                    self._send_json(400, {"error": str(exc)})
                except Exception as exc:
                    self._send_json(502, {"error": str(exc)})
                return

            if path == "/mcp":
                res = handle_mcp_jsonrpc(app.engine, body)
                self._send_json(200, res)
                return

            self._send_json(404, {"error": f"Unknown route: {path}"})

    return Handler
