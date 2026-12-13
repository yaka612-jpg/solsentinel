"""Unit, MCP JSON-RPC, Solana Actions, and HTTP tests for SolSentinel."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from solsentinel.app import SolSentinelApp, make_handler
from solsentinel.config import Settings
from solsentinel.mcp_server import handle_mcp_jsonrpc
from solsentinel.store import SentinelStore


class _FakeTools:
    def resolve_symbol_or_mint(self, query_token: str):
        if query_token.upper() == "BONK":
            return "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263"
        return query_token

    def coingecko_trending_pools(self, limit: int = 5):
        return [
            {
                "symbol": "BONK",
                "pool_name": "BONK / USDC",
                "pool_address": "Pool111111111111111111111111111111111111111",
                "mint": "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263",
                "dex": "meteora",
                "price_usd": 0.000018,
                "tvl_usd": 1_500_000.0,
                "volume_24h_usd": 6_000_000.0,
                "vol_to_tvl": 4.0,
                "price_change_24h_pct": 12.5,
                "txns_24h": 4200,
                "wash_trade_flag": False,
                "fetched_at_utc": "2026-12-10T00:00:00+00:00",
            },
            {
                "symbol": "WASH",
                "pool_name": "WASH / SOL",
                "pool_address": "Pool222222222222222222222222222222222222222",
                "mint": "EKpQGSJtjMFqKZ9KQanSqYXRcF8fBopzLHYxdM65zcjm",
                "dex": "raydium",
                "price_usd": 0.42,
                "tvl_usd": 12_000.0,
                "volume_24h_usd": 450_000.0,
                "vol_to_tvl": 37.5,
                "price_change_24h_pct": 85.0,
                "txns_24h": 80,
                "wash_trade_flag": True,
                "fetched_at_utc": "2026-12-10T00:00:00+00:00",
            },
        ][:limit]

    def coingecko_token_snapshot(self, mint: str):
        return {
            "mint": mint,
            "symbol": "BONK",
            "name": "Bonk",
            "price_usd": 0.00002,
            "volume_24h_usd": 5_000_000.0,
            "total_reserve_in_usd": 2_000_000.0,
            "decimals": 5,
            "top_pool": {"address": "Pool1", "name": "BONK/USDC", "dex": "meteora", "tvl_usd": 1_500_000.0, "volume_24h_usd": 4_000_000.0},
            "microstructure": {"txns_24h": 5400, "vol_to_tvl": 2.67, "wash_trade_flag": False},
            "pools": [],
            "fetched_at_utc": "2026-12-10T00:00:00+00:00",
        }

    def solana_rpc_mint_audit(self, mint: str):
        return {
            "verified": True,
            "program": "spl-token",
            "mint_authority_active": False,
            "freeze_authority_active": False,
            "extensions": [],
            "risk_flags": [],
        }

    def solana_rpc_top_holders(self, mint: str):
        return {"verified": True, "top1_pct": 6.4, "top10_pct": 28.5, "holders_sampled": 10}

    def solana_rpc_wallet_holdings(self, wallet: str):
        return [
            {"mint": "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263", "ui_amount": 500_000_000.0, "decimals": 5, "raw_amount": "50000000000000", "program": "spl-token"}
        ]

    def jupiter_exit_quote(self, mint: str, raw_amount: str, paper_usd: float):
        return {
            "quoted": True,
            "realizable_usd": round(paper_usd * 0.985, 2),
            "haircut_pct": 1.5,
            "price_impact_pct": 1.4,
            "route_venues": ["Meteora DLMM"],
        }


class SolSentinelTests(unittest.TestCase):
    def test_patrol_token_wallet_ask_and_mcp(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "test.db"
            settings = Settings("127.0.0.1", 0, "", "demo", "https://api.mainnet-beta.solana.com", 300, False, db)
            app = SolSentinelApp(settings, tools=_FakeTools(), store=SentinelStore(db))

            patrol = app.engine.run_patrol_cycle(max_pools=2)
            self.assertEqual(patrol["pools_scanned"], 2)
            self.assertEqual(patrol["alerts"][0]["action"], "WATCH_MOMENTUM")
            self.assertEqual(patrol["alerts"][1]["action"], "FLAG_WASH_VOLUME")
            self.assertEqual(app.store.stats()["total_cycles"], 1)

            dd = app.engine.investigate_token("DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263", exit_test_usd=25000.0)
            self.assertEqual(dd["recommended_action"], "CLEARED_FOR_ALLOCATION")
            self.assertEqual(dd["swap_guard"], "ALLOW")
            self.assertEqual(dd["top10_whales_pct"], 28.5)
            self.assertEqual(len(dd["attestation_sha256"]), 64)
            self.assertIn("SHA-256 Evidence Attestation", dd["dossier_markdown"])
            self.assertEqual(len(dd["citations"]), 7)
            self.assertIn("quant_model", dd)
            self.assertGreater(dd["quant_model"]["quant_safety_score"], 50.0)
            self.assertGreaterEqual(dd["quant_model"]["kyle_lambda_bps_per_1k"], 0.0)

            ask = app.engine.ask_agent("Can I safely swap $25k into BONK right now?")
            self.assertEqual(ask["intent"], "token_due_diligence")
            self.assertIn("SWAP GUARD: ALLOW", ask["agent_reply"])
            self.assertEqual(ask["payload"]["exit_test_usd"], 25000.0)

            wa = app.engine.audit_wallet("2AQdpHJ2JpcEgPiATUXjQxA8QmafFegfQwSLWSprPicm")
            self.assertEqual(wa["paper_value_usd"], 10000.0)
            self.assertEqual(wa["realizable_value_usd"], 9850.0)

            mcp_list = handle_mcp_jsonrpc(app.engine, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
            self.assertEqual(len(mcp_list["result"]["tools"]), 4)

            mcp_call = handle_mcp_jsonrpc(
                app.engine,
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {"name": "solana_ask_sentinel", "arguments": {"prompt": "Audit BONK $10k"}},
                },
            )
            self.assertIn("SWAP GUARD: ALLOW", mcp_call["result"]["content"][0]["text"])

    def test_http_endpoints(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "http.db"
            settings = Settings("127.0.0.1", 0, "", "demo", "https://api.mainnet-beta.solana.com", 300, False, db)
            app = SolSentinelApp(settings, tools=_FakeTools(), store=SentinelStore(db))
            srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(app))
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health") as r:
                    self.assertEqual(r.status, 200)
                    h = json.loads(r.read())
                    self.assertEqual(h["service"], "SolSentinel")
                    self.assertEqual(len(h["mcp_tools"]), 4)
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/actions.json") as r:
                    self.assertEqual(r.status, 200)
                    self.assertIn("rules", json.loads(r.read()))
                req_ask = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/mission/ask",
                    data=json.dumps({"prompt": "Can I safely buy $25k of BONK?"}).encode(),
                    headers={"Content-Type": "application/json"},
                )
                with urllib.request.urlopen(req_ask) as r:
                    self.assertEqual(r.status, 200)
                    d = json.loads(r.read())
                    self.assertEqual(d["payload"]["swap_guard"], "ALLOW")
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/mcp",
                    data=json.dumps({"jsonrpc": "2.0", "id": 9, "method": "tools/list"}).encode(),
                    headers={"Content-Type": "application/json"},
                )
                with urllib.request.urlopen(req) as r:
                    self.assertEqual(r.status, 200)
                    self.assertEqual(len(json.loads(r.read())["result"]["tools"]), 4)
            finally:
                srv.shutdown()
                srv.server_close()


if __name__ == "__main__":
    unittest.main()
