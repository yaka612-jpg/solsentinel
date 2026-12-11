"""Standard MCP (Model Context Protocol) JSON-RPC 2.0 server for SolSentinel."""

from __future__ import annotations

import json
from typing import Any

from .agent import SolSentinelEngine

MCP_TOOLS = [
    {
        "name": "solana_patrol_trending",
        "description": "Autonomously scan trending Solana DEX pools via CoinGecko Onchain API and audit each mint on Solana RPC for authority, wash-volume & thin-liquidity traps.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "max_pools": {"type": "integer", "default": 5, "minimum": 1, "maximum": 10}
            },
        },
    },
    {
        "name": "solana_token_due_diligence",
        "description": "Run a 4-step zero-hallucination audit on any Solana token mint (CoinGecko pools + wash-trade check + Solana RPC Token-2022 & Top-10 whale concentration + Jupiter exit-liquidity test) returning ALLOW/WARN/BLOCK Swap Guard & SHA-256 attestation.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "mint": {"type": "string", "description": "Solana SPL or Token-2022 mint address"},
                "exit_test_usd": {"type": "number", "default": 10000},
            },
            "required": ["mint"],
        },
    },
    {
        "name": "solana_wallet_exit_guardian",
        "description": "Compare Paper Mark-to-Market Value vs Realizable Jupiter Exit Value for any Solana wallet to detect Paper Wealth liquidity traps.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "wallet": {"type": "string", "description": "Solana wallet public key"}
            },
            "required": ["wallet"],
        },
    },
    {
        "name": "solana_ask_sentinel",
        "description": "Natural-language autonomous mission router (e.g. 'Can I safely swap $25k into BONK?' or 'Scan trending pools for wash-trade traps') returning zero-hallucination evidence citations and SHA-256 attestation.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "description": "Natural-language Solana risk, swap-guard, patrol, or wallet query"}
            },
            "required": ["prompt"],
        },
    },
]


def handle_mcp_jsonrpc(engine: SolSentinelEngine, payload: dict[str, Any]) -> dict[str, Any]:
    req_id = payload.get("id")
    method = payload.get("method", "")
    params = payload.get("params") or {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "serverInfo": {"name": "solsentinel-mcp", "version": "1.1.0"},
                "capabilities": {"tools": {}},
            },
        }

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": MCP_TOOLS}}

    if method == "tools/call":
        name = params.get("name", "")
        args = params.get("arguments") or {}
        try:
            if name == "solana_patrol_trending":
                res = engine.run_patrol_cycle(max_pools=int(args.get("max_pools", 5)))
            elif name == "solana_token_due_diligence":
                res = engine.investigate_token(
                    mint=str(args.get("mint", "")),
                    exit_test_usd=float(args.get("exit_test_usd", 10000.0)),
                )
            elif name == "solana_wallet_exit_guardian":
                res = engine.audit_wallet(wallet=str(args.get("wallet", "")))
            elif name == "solana_ask_sentinel":
                res = engine.ask_agent(prompt=str(args.get("prompt", "")))
            else:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"Unknown MCP tool: {name}"},
                }
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"content": [{"type": "text", "text": json.dumps(res, indent=2)}]},
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32000, "message": str(exc)},
            }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Unsupported MCP method: {method}"},
    }
