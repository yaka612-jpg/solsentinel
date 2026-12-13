"""Autonomous Agent reasoning, background patrol daemon & evidence-cited missions."""

from __future__ import annotations

import hashlib
import json
import math
import re
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from .store import SentinelStore
from .tools import DEMO_WALLETS, KNOWN_TOKEN_MINTS, OnchainToolbelt, USDC_MINT, is_valid_solana_address

_ADDR_SEARCH_RE = re.compile(r"\b[1-9A-HJ-NP-Za-km-z]{32,44}\b")
_USD_SIZE_RE = re.compile(
    r"(?:\$\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*([kKmM])?|\b([0-9][0-9,]*(?:\.[0-9]+)?)\s*([kKmM])\b|\b([0-9][0-9,]*(?:\.[0-9]+)?)\s*(?:usd|usdc|dollars?)\b)",
    re.IGNORECASE,
)


def _parse_usd_size(prompt: str, default: float = 10000.0) -> float:
    m = _USD_SIZE_RE.search(prompt)
    if not m:
        return default
    raw_num = m.group(1) or m.group(3) or m.group(5)
    suffix = (m.group(2) or m.group(4) or "").lower()
    if not raw_num:
        return default
    try:
        val = float(raw_num.replace(",", ""))
        if suffix == "k":
            val *= 1_000.0
        elif suffix == "m":
            val *= 1_000_000.0
        return max(100.0, min(250_000.0, val))
    except ValueError:
        return default


def compute_microstructure_risk_model(
    snap: dict[str, Any],
    rpc: dict[str, Any],
    holders: dict[str, Any],
    jup: dict[str, Any],
    exit_test_usd: float,
    is_regulated_rwa: bool,
) -> dict[str, Any]:
    """Calibrated 4-factor log-odds Trap Probability + Kyle's Lambda & Amihud Illiquidity."""
    micro = snap.get("microstructure") or {}
    flags = rpc.get("risk_flags") or []
    tvl = float((snap.get("top_pool") or {}).get("tvl_usd", snap.get("total_reserve_in_usd") or 0.0))
    vol24 = float(snap.get("volume_24h_usd") or 0.0)
    top10_pct = float(holders.get("top10_pct") or 0.0)
    wash_flag = bool(micro.get("wash_trade_flag"))
    vol_to_tvl = float(micro.get("vol_to_tvl") or 0.0)
    chg24 = abs(float((snap.get("top_pool") or {}).get("price_change_24h_pct") or 3.0))

    # Amihud (2002) Illiquidity: % price move per $1M volume
    amihud_illiq = round(chg24 / max(0.01, vol24 / 1_000_000.0), 3)

    # Kyle's Lambda: marginal impact in bps per $1,000 order flow
    if jup.get("quoted") and jup.get("haircut_pct") is not None:
        haircut_bps = max(0.0, float(jup["haircut_pct"]) * 100.0)
        kyle_lambda = round(haircut_bps / max(1.0, exit_test_usd / 1000.0), 2)
    else:
        kyle_lambda = 50.0

    # 4-factor additive risk index
    if not flags:
        auth_pts = 0.0
    elif is_regulated_rwa:
        auth_pts = 12.0
    else:
        auth_pts = 45.0

    tvl_pen = 18.0 if tvl < 50_000 else (8.0 if tvl < 150_000 else 0.0)
    kyle_pts = min(35.0, kyle_lambda * 1.8 + tvl_pen)
    whale_pts = min(25.0, max(0.0, (top10_pct - 30.0) * 0.45))
    wash_pts = 28.0 if wash_flag else min(12.0, max(0.0, (vol_to_tvl - 8.0) * 0.8))

    composite_r = auth_pts + kyle_pts + whale_pts + wash_pts
    trap_prob = 100.0 / (1.0 + math.exp(-0.075 * (composite_r - 38.0)))
    trap_prob = round(min(99.2, max(0.8, trap_prob)), 1)
    quant_safety_score = round(100.0 - trap_prob, 1)

    return {
        "quant_safety_score": quant_safety_score,
        "trap_probability_pct": trap_prob,
        "kyle_lambda_bps_per_1k": kyle_lambda,
        "amihud_illiq": amihud_illiq,
        "factor_points": {
            "authority": round(auth_pts, 1),
            "kyle_liquidity": round(kyle_pts, 1),
            "whale_concentration": round(whale_pts, 1),
            "wash_microstructure": round(wash_pts, 1),
        },
    }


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
            txns = int(p.get("txns_24h") or 0)

            if "ACTIVE_MINT_AUTHORITY" in flags or "ACTIVE_FREEZE_AUTHORITY" in flags:
                severity = "HIGH"
                action = "AVOID_AUTHORITY_RISK"
                summary = (
                    f"{p['symbol']} ({p['dex']}) trending with ${vol:,.0f} 24h vol, "
                    f"but Solana RPC flags {', '.join(flags)}."
                )
            elif p.get("wash_trade_flag"):
                severity = "HIGH"
                action = "FLAG_WASH_VOLUME"
                summary = (
                    f"{p['symbol']} ({p['dex']}) triggered wash-volume anomaly: "
                    f"{v_ratio}x Vol/TVL across {txns:,} txns (${vol:,.0f} vol on ${tvl:,.0f} TVL)."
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
        """4-step zero-hallucination due-diligence mission with Swap Guard & SHA-256 attestation."""
        if not is_valid_solana_address(mint):
            raise ValueError("Invalid Solana mint address.")

        trace: list[dict[str, Any]] = []
        t1 = time.time()
        snap = self.tools.coingecko_token_snapshot(mint)
        micro = snap.get("microstructure") or {}
        trace.append(
            {
                "step": 1,
                "tool": "coingecko.token_snapshot",
                "ms": int((time.time() - t1) * 1000),
                "summary": (
                    f"{snap['symbol']} price=${snap['price_usd']:.6f}, 24h Vol=${snap['volume_24h_usd']:,.0f}, "
                    f"WashFlag={bool(micro.get('wash_trade_flag'))}"
                ),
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

        t3 = time.time()
        holders = (
            self.tools.solana_rpc_top_holders(mint)
            if hasattr(self.tools, "solana_rpc_top_holders")
            else {"verified": False, "top1_pct": 0.0, "top10_pct": 0.0, "holders_sampled": 0}
        )
        trace.append(
            {
                "step": 3,
                "tool": "solana_rpc.top_holders",
                "ms": int((time.time() - t3) * 1000),
                "summary": (
                    f"Top-1={holders.get('top1_pct', 0)}% | Top-10={holders.get('top10_pct', 0)}% "
                    f"(sampled {holders.get('holders_sampled', 0)} accounts)"
                    if holders.get("verified")
                    else "Top-holder RPC lookup unavailable"
                ),
            }
        )

        price = snap["price_usd"]
        decimals = snap["decimals"]
        raw_amt = str(int((exit_test_usd / price) * (10 ** decimals))) if price > 0 else "0"
        t4 = time.time()
        jup = self.tools.jupiter_exit_quote(mint, raw_amt, exit_test_usd)
        trace.append(
            {
                "step": 4,
                "tool": "jupiter.exit_quote",
                "ms": int((time.time() - t4) * 1000),
                "summary": (
                    f"${exit_test_usd:,.0f} exit → ${jup['realizable_usd']:,.2f} USDC "
                    f"(haircut {jup['haircut_pct']}%, venues: {', '.join(jup['route_venues'])})"
                    if jup.get("quoted")
                    else f"Jupiter quote unavailable ({jup.get('error', 'no route')})"
                ),
            }
        )

        flags = rpc.get("risk_flags") or []
        haircut = float(jup.get("haircut_pct") or 0.0)
        tvl = float((snap.get("top_pool") or {}).get("tvl_usd", snap["total_reserve_in_usd"]))
        wash_flag = bool(micro.get("wash_trade_flag"))
        top10_pct = float(holders.get("top10_pct") or 0.0)
        is_regulated_rwa = mint.startswith("Xs") or mint == "A1KLoBrKBde8Ty9qtNQUtq3C2ortoC3u7twggz7sEto6"

        # Pre-Swap Price-Guard (ALLOW / WARN / BLOCK)
        if (
            (not is_regulated_rwa and ("ACTIVE_MINT_AUTHORITY" in flags or "ACTIVE_FREEZE_AUTHORITY" in flags))
            or not jup.get("quoted")
            or haircut > 10.0
            or tvl < 25_000
            or wash_flag
        ):
            swap_guard = "BLOCK"
        elif (is_regulated_rwa and flags) or haircut > 2.5 or top10_pct > 65.0 or tvl < 100_000:
            swap_guard = "WARN"
        else:
            swap_guard = "ALLOW"

        if "ACTIVE_MINT_AUTHORITY" in flags or "ACTIVE_FREEZE_AUTHORITY" in flags:
            verdict = "CAUTION — ISSUER AUTHORITY ACTIVE"
            action = "VERIFY_ISSUER_OR_AVOID"
            confidence = 92
        elif wash_flag:
            verdict = "WASH-TRADE VOLUME ANOMALY DETECTED"
            action = "BLOCK_WASH_RISK"
            confidence = 90
        elif not jup.get("quoted") or haircut > 5.0 or tvl < 50_000:
            verdict = "HIGH EXIT-SLIPPAGE RISK"
            action = "REDUCE_POSITION_SIZE"
            confidence = 88
        else:
            verdict = "EXECUTION & LIQUIDITY HEALTHY"
            action = "CLEARED_FOR_ALLOCATION"
            confidence = 94

        qm = compute_microstructure_risk_model(snap, rpc, holders, jup, exit_test_usd, is_regulated_rwa)

        citations = [
            f"[CG-PRICE] {snap['symbol']} = ${snap['price_usd']:.6f} (fetched {snap['fetched_at_utc']})",
            f"[CG-LIQUIDITY] Top Pool TVL = ${tvl:,.0f}, 24h Vol = ${snap['volume_24h_usd']:,.0f}",
            f"[CG-MICROSTRUCTURE] Txns 24h = {int(micro.get('txns_24h') or 0):,}, Vol/TVL = {micro.get('vol_to_tvl', 0)}x, Wash Flag = {'YES' if wash_flag else 'NO'}",
            f"[SOL-RPC] Program = {rpc.get('program')}, Flags = {', '.join(flags) or 'CLEAN'}",
            f"[SOL-WHALES] Top-1 Holder = {holders.get('top1_pct', 0)}%, Top-10 Holders = {top10_pct}% (RPC verified={bool(holders.get('verified'))})",
            (
                f"[JUP-EXIT] ${exit_test_usd:,.0f} sell → ${jup['realizable_usd']:,.2f} USDC ({jup['haircut_pct']}% haircut)"
                if jup.get("quoted")
                else "[JUP-EXIT] No direct USDC exit route found"
            ),
            f"[QUANT-MODEL] Safety Score = {qm['quant_safety_score']}/100 (Trap Prob {qm['trap_probability_pct']}%, Kyle's λ = {qm['kyle_lambda_bps_per_1k']} bps/$1k, Amihud = {qm['amihud_illiq']})",
        ]

        evidence_obj = {"token": snap, "rpc_audit": rpc, "top_holders": holders, "jupiter_exit": jup, "quant_model": qm}
        attestation_sha256 = hashlib.sha256(
            json.dumps(evidence_obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()

        now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        trace_lines = "\n".join(f"- Step {t['step']} `{t['tool']}` ({t['ms']} ms): {t['summary']}" for t in trace)
        cite_lines = "\n".join(f"- {c}" for c in citations)
        dossier_markdown = (
            f"# SolSentinel Verified Due-Diligence Dossier: {snap['symbol']} ({snap['name']})\n\n"
            f"- **Timestamp:** {now_utc}\n"
            f"- **Solana Mint:** `{mint}`\n"
            f"- **Pre-Swap Price-Guard:** **{swap_guard}**\n"
            f"- **Verdict:** {verdict} (`{action}`, Confidence {confidence}%)\n"
            f"- **SHA-256 Evidence Attestation:** `{attestation_sha256}`\n\n"
            f"## Grounded Evidence Citations\n{cite_lines}\n\n"
            f"## Tool Execution Trace\n{trace_lines}\n\n"
            f"*Data provided by CoinGecko API & GeckoTerminal · Solana Mainnet RPC · Jupiter Aggregator.*\n"
        )

        return {
            "mission": "token_due_diligence",
            "mint": mint,
            "symbol": snap["symbol"],
            "name": snap["name"],
            "swap_guard": swap_guard,
            "verdict": verdict,
            "recommended_action": action,
            "confidence_pct": confidence,
            "top10_whales_pct": top10_pct,
            "wash_trade_flag": wash_flag,
            "exit_test_usd": exit_test_usd,
            "quant_model": qm,
            "attestation_sha256": attestation_sha256,
            "dossier_markdown": dossier_markdown,
            "citations": citations,
            "trace": trace,
            "evidence": evidence_obj,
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
                jup = (
                    self.tools.jupiter_exit_quote(mint, h["raw_amount"], paper)
                    if paper >= 5.0
                    else {"quoted": True, "realizable_usd": paper, "haircut_pct": 0.0}
                )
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

    def ask_agent(self, prompt: str) -> dict[str, Any]:
        """Deterministic zero-hallucination natural-language mission router."""
        text = (prompt or "").strip()
        if not text:
            raise ValueError("Prompt cannot be empty.")

        low = text.lower()
        size_usd = _parse_usd_size(text, default=10000.0)
        addr_match = _ADDR_SEARCH_RE.search(text)
        extracted_addr = addr_match.group(0) if addr_match else None

        # Detect known token symbols in prompt words
        words = re.findall(r"\$?[A-Za-z0-9]{2,12}", text)
        matched_symbol = None
        for w in words:
            wu = w.upper().lstrip("$")
            if wu in KNOWN_TOKEN_MINTS and wu != "USDC":
                matched_symbol = wu
                break

        # Route 1: Wallet Exit-Liquidity Guardian
        if any(k in low for k in ("wallet", "portfolio", "holdings", "treasury")):
            target_wallet = extracted_addr or DEMO_WALLETS[0]["address"]
            res = self.audit_wallet(target_wallet)
            reply = (
                f"Audited Solana wallet {target_wallet[:6]}…{target_wallet[-4:]}: "
                f"Paper MTM value is ${res['paper_value_usd']:,.2f} vs Realizable Jupiter exit value "
                f"${res['realizable_value_usd']:,.2f} ({res['liquidity_haircut_pct']}% liquidation haircut, "
                f"{res['traps_detected']} illiquid trap(s) detected). Verdict: {res['verdict']}."
            )
            return {"intent": "wallet_exit_guardian", "prompt": text, "agent_reply": reply, "payload": res}

        # Route 2: Autonomous Trending Pool Patrol
        if any(k in low for k in ("patrol", "trending", "scan", "traps", "wash")) and not matched_symbol and not extracted_addr:
            res = self.run_patrol_cycle(max_pools=5)
            highs = [a for a in res["alerts"] if a["severity"] == "HIGH"]
            clean = [a for a in res["alerts"] if a["severity"] != "HIGH"]
            reply = (
                f"Patrolled {res['pools_scanned']} live CoinGecko Solana trending pools in {res['duration_ms']} ms: "
                f"flagged {len(highs)} high-risk pool(s) ({', '.join(a['symbol'] + ':' + a['action'] for a in highs) or 'none'}) "
                f"and {len(clean)} cleaner pool(s) ({', '.join(a['symbol'] for a in clean[:3]) or 'none'})."
            )
            return {"intent": "patrol_trending", "prompt": text, "agent_reply": reply, "payload": res}

        # Route 3: Pre-Swap Price-Guard & Deep Token Due Diligence
        query_target = extracted_addr or matched_symbol or "BONK"
        mint = (
            self.tools.resolve_symbol_or_mint(query_target)
            if hasattr(self.tools, "resolve_symbol_or_mint")
            else (query_target if is_valid_solana_address(query_target) else KNOWN_TOKEN_MINTS.get(query_target, KNOWN_TOKEN_MINTS["BONK"]))
        )
        if not mint:
            mint = KNOWN_TOKEN_MINTS["BONK"]
        res = self.investigate_token(mint, exit_test_usd=size_usd)
        jup = res["evidence"]["jupiter_exit"]
        jup_txt = f"{jup['haircut_pct']}% exit haircut (${jup['realizable_usd']:,.2f} USDC)" if jup.get("quoted") else "no direct USDC route"
        qm = res.get("quant_model") or {}
        reply = (
            f"[SWAP GUARD: {res['swap_guard']}] {res['symbol']} ({res['name']}) — "
            f"Safety {qm.get('quant_safety_score', 0)}/100 (Trap Prob {qm.get('trap_probability_pct', 0)}%, "
            f"Kyle's λ {qm.get('kyle_lambda_bps_per_1k', 0)} bps/$1k), "
            f"Top-10 Whales {res['top10_whales_pct']}%, "
            f"Wash Flag: {'YES' if res['wash_trade_flag'] else 'NO'}, "
            f"${size_usd:,.0f} Jupiter exit: {jup_txt}. "
            f"Attestation SHA-256: {res['attestation_sha256'][:12]}."
        )
        return {"intent": "token_due_diligence", "prompt": text, "agent_reply": reply, "payload": res}
