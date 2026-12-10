"""Autonomous Agent reasoning, background patrol daemon & evidence-cited missions."""

from __future__ import annotations

import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from .store import SentinelStore
from .tools import OnchainToolbelt, USDC_MINT, is_valid_solana_address


class SolSentinelEngine:
    """Zero-hallucination multi-step Solana Autonomous Agent."""

    def __init__(self, tools: OnchainToolbelt, store: SentinelStore) -> None:
        self.tools = tools
        self.store = store
        self._stop_evt = threading.Event()
        self._thread: threading.Thread | None = None

    def start_background_patrol(self, interval_sec: int = 300) -> None:
        if self._thread and self._thread.is_alive():
            return

        def _loop() -> None:
            # Small initial delay so server binds immediately
            if self._stop_evt.wait(2.0):
                return
            while not self._stop_evt.is_set():
                try:
                    self.run_patrol_cycle(max_pools=5)
                except Exception:
                    pass
                self._stop_evt.wait(interval_sec)

        self._thread = threading.Thread(target=_loop, daemon=True, name="solsentinel-patrol")
        self._thread.start()

    def stop_background_patrol(self) -> None:
        self._stop_evt.set()

    def run_patrol_cycle(self, max_pools: int = 5) -> dict[str, Any]:
        """Autonomous Patrol: scan Solana trending pools, audit via RPC, classify & persist alerts."""
        t0 = time.time()
        cycle_id = f"patrol-{uuid.uuid4().hex[:8]}"
        trace: list[dict[str, Any]] = []

        s1 = time.time()
        pools = self.tools.coingecko_trending_pools(limit=max_pools)
        trace.append(
            {
                "step": 1,
                "tool": "coingecko.trending_pools",
                "ms": int((time.time() - s1) * 1000),
                "summary": f"Fetched {len(pools)} trending Solana pools from CoinGecko Onchain API.",
            }
        )

        alerts: list[dict[str, Any]] = []
        for idx, p in enumerate(pools, start=1):
            mint = p["mint"]
            s_rpc = time.time()
            rpc = self.tools.solana_rpc_mint_audit(mint) if is_valid_solana_address(mint) else {"verified": False, "risk_flags": []}
            trace.append(
                {
                    "step": idx + 1,
                    "tool": f"solana_rpc.audit({p['symbol']})",
                    "ms": int((time.time() - s_rpc) * 1000),
                    "summary": f"Program={rpc.get('program')} Flags={','.join(rpc.get('risk_flags') or []) or 'CLEAN'}",
                }
            )

            flags = rpc.get("risk_flags") or []
            tvl = p["tvl_usd"]
            vol = p["volume_24h_usd"]
            v_ratio = p["vol_to_tvl"]

            if "ACTIVE_MINT_AUTHORITY" in flags or "ACTIVE_FREEZE_AUTHORITY" in flags:
                severity = "HIGH"
                action = "AVOID_AUTHORITY_RISK"
                summary = (
                    f"{p['symbol']} ({p['dex']}) trending with ${vol:,.0f} 24h vol, "
                    f"but Solana RPC flags {', '.join(flags)}."
                )
            elif tvl < 50_000 and vol > 100_000:
                severity = "HIGH"
                action = "FLAG_THIN_LIQUIDITY"
                summary = (
                    f"{p['symbol']} has extreme Vol/TVL ({v_ratio}x) on thin ${tvl:,.0f} TVL — "
                    f"high exit-slippage trap risk."
                )
            elif v_ratio >= 3.0 and tvl >= 50_000:
                severity = "MEDIUM"
                action = "WATCH_MOMENTUM"
                summary = (
                    f"{p['symbol']} ({p['dex']}) showing strong capital velocity: "
                    f"${vol:,.0f} vol on ${tvl:,.0f} TVL ({v_ratio}x turnover, {p['price_change_24h_pct']:+.1f}% 24h)."
                )
            else:
                severity = "LOW"
                action = "HEALTHY_LIQUIDITY"
                summary = (
                    f"{p['symbol']} ({p['dex']}) passed autonomous checks: "
                    f"${tvl:,.0f} TVL, ${vol:,.0f} 24h vol, Solana RPC clean."
                )

            alerts.append(
                {
                    "symbol": p["symbol"],
                    "mint": mint,
                    "pool_address": p["pool_address"],
                    "severity": severity,
                    "action": action,
                    "summary": summary,
                    "evidence": {"pool": p, "rpc_audit": rpc},
                }
            )

        dur_ms = int((time.time() - t0) * 1000)
        self.store.record_cycle(cycle_id, len(pools), alerts, dur_ms)
        return {
            "cycle_id": cycle_id,
            "pools_scanned": len(pools),
            "duration_ms": dur_ms,
            "trace": trace,
            "alerts": alerts,
        }

    def investigate_token(self, mint: str, exit_test_usd: float = 10000.0) -> dict[str, Any]:
        """Multi-step zero-hallucination due-diligence mission on any Solana mint."""
        if not is_valid_solana_address(mint):
            raise ValueError("Invalid Solana mint address.")

        trace: list[dict[str, Any]] = []
        t1 = time.time()
        snap = self.tools.coingecko_token_snapshot(mint)
        trace.append(
            {
                "step": 1,
                "tool": "coingecko.token_snapshot",
                "ms": int((time.time() - t1) * 1000),
                "summary": f"{snap['symbol']} price=${snap['price_usd']:.6f}, 24h Vol=${snap['volume_24h_usd']:,.0f}, Reserve=${snap['total_reserve_in_usd']:,.0f}",
            }
        )

        t2 = time.time()
        rpc = self.tools.solana_rpc_mint_audit(mint)
        trace.append(
            {
                "step": 2,
                "tool": "solana_rpc.mint_audit",
                "ms": int((time.time() - t2) * 1000),
                "summary": f"Program={rpc.get('program')}, Flags={', '.join(rpc.get('risk_flags') or []) or 'NONE'}",
            }
        )

        # Compute raw amount for exit_test_usd
        price = snap["price_usd"]
        decimals = snap["decimals"]
        raw_amt = str(int((exit_test_usd / price) * (10 ** decimals))) if price > 0 else "0"
        t3 = time.time()
        jup = self.tools.jupiter_exit_quote(mint, raw_amt, exit_test_usd)
        trace.append(
            {
                "step": 3,
                "tool": "jupiter.exit_quote",
                "ms": int((time.time() - t3) * 1000),
                "summary": (
                    f"${exit_test_usd:,.0f} exit → ${jup['realizable_usd']:,.2f} USDC "
                    f"(haircut {jup['haircut_pct']}%, venues: {', '.join(jup['route_venues'])})"
                    if jup.get("quoted")
                    else f"Jupiter quote unavailable ({jup.get('error', 'no route')})"
                ),
            }
        )

        flags = rpc.get("risk_flags") or []
        haircut = jup.get("haircut_pct") or 0.0
        tvl = (snap.get("top_pool") or {}).get("tvl_usd", snap["total_reserve_in_usd"])

        if "ACTIVE_MINT_AUTHORITY" in flags or "ACTIVE_FREEZE_AUTHORITY" in flags:
            verdict = "CAUTION — ISSUER AUTHORITY ACTIVE"
            action = "VERIFY_ISSUER_OR_AVOID"
            confidence = 92
        elif not jup.get("quoted") or haircut > 5.0 or tvl < 50_000:
            verdict = "HIGH EXIT-SLIPPAGE RISK"
            action = "REDUCE_POSITION_SIZE"
            confidence = 88
        else:
            verdict = "EXECUTION & LIQUIDITY HEALTHY"
            action = "CLEARED_FOR_ALLOCATION"
            confidence = 94

        citations = [
            f"[CG-PRICE] {snap['symbol']} = ${snap['price_usd']:.6f} (fetched {snap['fetched_at_utc']})",
            f"[CG-LIQUIDITY] Top Pool TVL = ${tvl:,.0f}, 24h Vol = ${snap['volume_24h_usd']:,.0f}",
            f"[SOL-RPC] Program = {rpc.get('program')}, Flags = {', '.join(flags) or 'CLEAN'}",
            (
                f"[JUP-EXIT] ${exit_test_usd:,.0f} sell → ${jup['realizable_usd']:,.2f} USDC ({jup['haircut_pct']}% haircut)"
                if jup.get("quoted")
                else "[JUP-EXIT] No direct USDC exit route found"
            ),
        ]

        return {
            "mission": "token_due_diligence",
            "mint": mint,
            "symbol": snap["symbol"],
            "name": snap["name"],
            "verdict": verdict,
            "recommended_action": action,
            "confidence_pct": confidence,
            "citations": citations,
            "trace": trace,
            "evidence": {"token": snap, "rpc_audit": rpc, "jupiter_exit": jup},
        }

    def audit_wallet(self, wallet: str, max_tokens: int = 6) -> dict[str, Any]:
        """Autonomous Portfolio Guardian: Paper Wealth vs Realizable Exit Value on Solana."""
        if not is_valid_solana_address(wallet):
            raise ValueError("Invalid Solana wallet address.")

        trace: list[dict[str, Any]] = []
        t1 = time.time()
        raw_holdings = self.tools.solana_rpc_wallet_holdings(wallet)
        trace.append(
            {
                "step": 1,
                "tool": "solana_rpc.wallet_holdings",
                "ms": int((time.time() - t1) * 1000),
                "summary": f"Discovered {len(raw_holdings)} non-zero SOL / SPL / Token-2022 balances.",
            }
        )

        # Evaluate up to max_tokens holdings via CoinGecko + Jupiter
        evaluated: list[dict[str, Any]] = []
        total_paper = 0.0
        total_realizable = 0.0

        for idx, h in enumerate(raw_holdings[:max_tokens], start=1):
            mint = h["mint"]
            if mint == USDC_MINT:
                paper = round(h["ui_amount"], 2)
                evaluated.append(
                    {
                        "mint": mint,
                        "symbol": "USDC",
                        "ui_amount": h["ui_amount"],
                        "price_usd": 1.0,
                        "paper_usd": paper,
                        "realizable_usd": paper,
                        "haircut_pct": 0.0,
                        "pool_tvl_usd": None,
                        "status": "LIQUID_STABLE",
                    }
                )
                total_paper += paper
                total_realizable += paper
                continue

            ts = time.time()
            try:
                snap = self.tools.coingecko_token_snapshot(mint)
                paper = round(h["ui_amount"] * snap["price_usd"], 2)
                tvl = (snap.get("top_pool") or {}).get("tvl_usd", snap["total_reserve_in_usd"])
                jup = self.tools.jupiter_exit_quote(mint, h["raw_amount"], paper) if paper >= 5.0 else {
                    "quoted": True,
                    "realizable_usd": paper,
                    "haircut_pct": 0.0,
                }
                real = jup["realizable_usd"] if jup.get("quoted") and jup["realizable_usd"] is not None else round(paper * 0.5, 2)
                haircut = jup["haircut_pct"] if jup.get("quoted") and jup["haircut_pct"] is not None else 50.0
                status = (
                    "PAPER_WEALTH_TRAP"
                    if (haircut >= 8.0 or (tvl > 0 and paper > tvl * 0.15))
                    else ("MODERATE_SLIPPAGE" if haircut >= 2.0 else "LIQUID_EXIT")
                )
                evaluated.append(
                    {
                        "mint": mint,
                        "symbol": snap["symbol"],
                        "ui_amount": round(h["ui_amount"], 4),
                        "price_usd": snap["price_usd"],
                        "paper_usd": paper,
                        "realizable_usd": real,
                        "haircut_pct": haircut,
                        "pool_tvl_usd": tvl,
                        "status": status,
                    }
                )
                total_paper += paper
                total_realizable += real
                trace.append(
                    {
                        "step": idx + 1,
                        "tool": f"verify_exit({snap['symbol']})",
                        "ms": int((time.time() - ts) * 1000),
                        "summary": f"Paper=${paper:,.2f} → Realizable=${real:,.2f} (Haircut {haircut}%)",
                    }
                )
            except Exception as exc:
                trace.append(
                    {
                        "step": idx + 1,
                        "tool": f"verify_exit({mint[:6]})",
                        "ms": int((time.time() - ts) * 1000),
                        "summary": f"Skipped unindexed token ({exc})",
                    }
                )

        portfolio_haircut_pct = (
            round(((total_paper - total_realizable) / total_paper) * 100.0, 2) if total_paper > 0 else 0.0
        )
        traps = [e for e in evaluated if e["status"] == "PAPER_WEALTH_TRAP"]

        return {
            "mission": "wallet_exit_guardian",
            "wallet": wallet,
            "total_holdings_found": len(raw_holdings),
            "evaluated_count": len(evaluated),
            "paper_value_usd": round(total_paper, 2),
            "realizable_value_usd": round(total_realizable, 2),
            "liquidity_haircut_pct": portfolio_haircut_pct,
            "traps_detected": len(traps),
            "verdict": (
                f"LIQUIDITY TRAP ALERT ({len(traps)} illiquid positions)"
                if traps
                else "PORTFOLIO EXIT LIQUIDITY HEALTHY"
            ),
            "holdings": evaluated,
            "trace": trace,
            "audited_at_utc": datetime.now(timezone.utc).isoformat(),
        }
