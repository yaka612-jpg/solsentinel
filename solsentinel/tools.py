"""Verified on-chain toolbelt for SolSentinel (CoinGecko Onchain + Solana RPC + Jupiter)."""

from __future__ import annotations

import json
import os
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any

from .config import Settings

SOLANA_ADDR_RE = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")
SOL_MINT = "So11111111111111111111111111111111111111112"
USDC_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
SPL_TOKEN_PROGRAM = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
TOKEN_2022_PROGRAM = "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"

DEMO_WALLETS = [
    {
        "label": "Jupiter Treasury / Active DeFi Wallet",
        "address": "2AQdpHJ2JpcEgPiATUXjQxA8QmafFegfQwSLWSprPicm",
    },
    {
        "label": "Solana Ecosystem Liquidity Wallet",
        "address": "H8sMJSCQxfKiFTCfDR3DUMLPwcRbM61LGFJ8N4dK3WjS",
    },
]


def is_valid_solana_address(addr: str) -> bool:
    return bool(addr and SOLANA_ADDR_RE.match(addr.strip()))


def _ssl_context() -> ssl.SSLContext:
    for candidate in ("/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt"):
        if os.path.exists(candidate):
            return ssl.create_default_context(cafile=candidate)
    return ssl.create_default_context()


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        if val is None or val == "":
            return default
        return float(val)
    except (TypeError, ValueError):
        return default


class TTLCache:
    def __init__(self) -> None:
        self._data: dict[str, tuple[float, Any]] = {}

    def get(self, key: str) -> Any | None:
        item = self._data.get(key)
        if not item:
            return None
        if time.time() > item[0]:
            self._data.pop(key, None)
            return None
        return item[1]

    def set(self, key: str, val: Any, ttl_sec: float) -> None:
        self._data[key] = (time.time() + ttl_sec, val)


class OnchainToolbelt:
    """Grounded data tools with zero-hallucination raw evidence payloads."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.ctx = _ssl_context()
        self.cache = TTLCache()

    def _cg_get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        qs = urllib.parse.urlencode(params or {})
        suffix = f"?{qs}" if qs else ""
        use_pro = bool(self.settings.coingecko_api_key) and self.settings.coingecko_api_tier == "pro"
        if use_pro:
            url = f"https://pro-api.coingecko.com/api/v3/onchain{path}{suffix}"
            headers = {
                "Accept": "application/json",
                "User-Agent": "SolSentinel/1.0",
                "x-cg-pro-api-key": self.settings.coingecko_api_key,
            }
        else:
            url = f"https://api.geckoterminal.com/api/v2{path}{suffix}"
            headers = {
                "Accept": "application/json;version=20230302",
                "User-Agent": "SolSentinel/1.0",
            }
            if self.settings.coingecko_api_key and self.settings.coingecko_api_tier == "demo":
                headers["x-cg-demo-api-key"] = self.settings.coingecko_api_key

        for attempt in range(2):
            req = urllib.request.Request(url, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=20, context=self.ctx) as resp:
                    return json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                if exc.code == 429 and attempt == 0:
                    time.sleep(1.8)
                    continue
                raise RuntimeError(f"CoinGecko HTTP {exc.code}: {exc.reason}") from exc
            except Exception as exc:
                if attempt == 0:
                    time.sleep(0.6)
                    continue
                raise RuntimeError(f"CoinGecko network error: {exc}") from exc
        raise RuntimeError("CoinGecko request failed")

    def coingecko_trending_pools(self, limit: int = 8) -> list[dict[str, Any]]:
        cached = self.cache.get("trending_pools")
        if cached is not None:
            return cached[:limit]
        raw = self._cg_get("/networks/solana/trending_pools", {"include": "base_token,dex"})
        out: list[dict[str, Any]] = []
        for item in raw.get("data", []):
            pa = item.get("attributes", {})
            rels = item.get("relationships", {})
            base_id = rels.get("base_token", {}).get("data", {}).get("id", "")
            mint = base_id.replace("solana_", "") if base_id.startswith("solana_") else base_id
            dex_id = rels.get("dex", {}).get("data", {}).get("id", "solana-dex")
            tvl = _safe_float(pa.get("reserve_in_usd"))
            vol24 = _safe_float(pa.get("volume_usd", {}).get("h24"))
            chg24 = _safe_float(pa.get("price_change_percentage", {}).get("h24"))
            name = pa.get("name", "Unknown Pool")
            sym = name.split("/")[0].strip() if "/" in name else name[:10]
            out.append(
                {
                    "symbol": sym,
                    "pool_name": name,
                    "pool_address": pa.get("address", ""),
                    "mint": mint,
                    "dex": dex_id,
                    "price_usd": _safe_float(pa.get("base_token_price_usd")),
                    "tvl_usd": round(tvl, 2),
                    "volume_24h_usd": round(vol24, 2),
                    "vol_to_tvl": round(vol24 / tvl, 2) if tvl > 0 else 0.0,
                    "price_change_24h_pct": round(chg24, 2),
                    "txns_24h": int((pa.get("transactions", {}).get("h24", {}) or {}).get("buys", 0))
                    + int((pa.get("transactions", {}).get("h24", {}) or {}).get("sells", 0)),
                    "fetched_at_utc": datetime.now(timezone.utc).isoformat(),
                }
            )
        self.cache.set("trending_pools", out, ttl_sec=120.0)
        return out[:limit]

    def coingecko_token_snapshot(self, mint: str) -> dict[str, Any]:
        key = f"tok:{mint}"
        cached = self.cache.get(key)
        if cached is not None:
            return cached
        raw = self._cg_get(f"/networks/solana/tokens/{mint}", {"include": "top_pools"})
        attrs = raw.get("data", {}).get("attributes", {})
        pools = []
        for item in raw.get("included", []):
            if item.get("type") != "pool":
                continue
            pa = item.get("attributes", {})
            tvl = _safe_float(pa.get("reserve_in_usd"))
            vol24 = _safe_float(pa.get("volume_usd", {}).get("h24"))
            pools.append(
                {
                    "address": pa.get("address", ""),
                    "name": pa.get("name", ""),
                    "dex": item.get("relationships", {}).get("dex", {}).get("data", {}).get("id", "solana"),
                    "tvl_usd": round(tvl, 2),
                    "volume_24h_usd": round(vol24, 2),
                }
            )
        pools.sort(key=lambda p: (1 if p["volume_24h_usd"] >= 500 else 0, p["volume_24h_usd"], p["tvl_usd"]), reverse=True)
        snap = {
            "mint": mint,
            "symbol": attrs.get("symbol") or mint[:6],
            "name": attrs.get("name") or "Solana Token",
            "price_usd": _safe_float(attrs.get("price_usd")),
            "volume_24h_usd": _safe_float(attrs.get("volume_usd", {}).get("h24")),
            "total_reserve_in_usd": _safe_float(attrs.get("total_reserve_in_usd")),
            "decimals": int(attrs.get("decimals") or 6),
            "top_pool": pools[0] if pools else None,
            "pools": pools[:5],
            "fetched_at_utc": datetime.now(timezone.utc).isoformat(),
        }
        self.cache.set(key, snap, ttl_sec=120.0)
        return snap

    def _rpc_post(self, method: str, params: list[Any]) -> dict[str, Any]:
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode("utf-8")
        req = urllib.request.Request(
            self.settings.solana_rpc_url,
            data=body,
            headers={"Content-Type": "application/json", "User-Agent": "SolSentinel/1.0"},
        )
        with urllib.request.urlopen(req, timeout=15, context=self.ctx) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def solana_rpc_mint_audit(self, mint: str) -> dict[str, Any]:
        if mint == SOL_MINT:
            return {
                "verified": True,
                "program": "native-sol",
                "mint_authority_active": False,
                "freeze_authority_active": False,
                "extensions": [],
                "risk_flags": [],
            }
        key = f"rpc_mint:{mint}"
        cached = self.cache.get(key)
        if cached is not None:
            return cached
        try:
            res = self._rpc_post("getAccountInfo", [mint, {"encoding": "jsonParsed"}])
            val = (res.get("result") or {}).get("value") or {}
            data = val.get("data") or {}
            program = data.get("program", "unknown")
            info = (data.get("parsed") or {}).get("info") or {}
            exts = [e.get("extension") for e in (info.get("extensions") or []) if isinstance(e, dict)]
            mint_auth = bool(info.get("mintAuthority"))
            freeze_auth = bool(info.get("freezeAuthority"))
            flags = []
            if mint_auth:
                flags.append("ACTIVE_MINT_AUTHORITY")
            if freeze_auth:
                flags.append("ACTIVE_FREEZE_AUTHORITY")
            if "transferFeeConfig" in exts:
                flags.append("TOKEN_2022_TRANSFER_FEE")
            if "permanentDelegate" in exts:
                flags.append("TOKEN_2022_PERMANENT_DELEGATE")
            out = {
                "verified": True,
                "program": program,
                "mint_authority_active": mint_auth,
                "freeze_authority_active": freeze_auth,
                "extensions": exts,
                "risk_flags": flags,
            }
            self.cache.set(key, out, ttl_sec=600.0)
            return out
        except Exception as exc:
            return {
                "verified": False,
                "program": "rpc-unavailable",
                "mint_authority_active": None,
                "freeze_authority_active": None,
                "extensions": [],
                "risk_flags": ["RPC_UNAVAILABLE"],
                "error": str(exc),
            }

    def solana_rpc_wallet_holdings(self, wallet: str) -> list[dict[str, Any]]:
        holdings: list[dict[str, Any]] = []
        # 1. Native SOL balance
        try:
            bal_res = self._rpc_post("getBalance", [wallet])
            lamports = int((bal_res.get("result") or {}).get("value") or 0)
            if lamports > 0:
                holdings.append(
                    {
                        "mint": SOL_MINT,
                        "ui_amount": round(lamports / 1e9, 6),
                        "decimals": 9,
                        "raw_amount": str(lamports),
                        "program": "native-sol",
                    }
                )
        except Exception:
            pass

        # 2. SPL & Token-2022 accounts
        for prog in (SPL_TOKEN_PROGRAM, TOKEN_2022_PROGRAM):
            try:
                res = self._rpc_post(
                    "getTokenAccountsByOwner",
                    [wallet, {"programId": prog}, {"encoding": "jsonParsed"}],
                )
                for item in (res.get("result") or {}).get("value") or []:
                    info = ((item.get("account") or {}).get("data") or {}).get("parsed", {}).get("info", {})
                    ta = info.get("tokenAmount") or {}
                    ui = _safe_float(ta.get("uiAmount"))
                    if ui <= 0:
                        continue
                    holdings.append(
                        {
                            "mint": info.get("mint", ""),
                            "ui_amount": ui,
                            "decimals": int(ta.get("decimals") or 6),
                            "raw_amount": str(ta.get("amount") or "0"),
                            "program": "spl-token-2022" if prog == TOKEN_2022_PROGRAM else "spl-token",
                        }
                    )
            except Exception:
                continue
        return holdings

    def jupiter_exit_quote(self, mint: str, raw_amount: str, paper_usd: float) -> dict[str, Any]:
        """Measure realizable USDC exit value via live Jupiter quote."""
        if mint == USDC_MINT:
            return {
                "quoted": True,
                "realizable_usd": round(paper_usd, 2),
                "haircut_pct": 0.0,
                "price_impact_pct": 0.0,
                "route_venues": ["Native USDC"],
            }
        try:
            amt = int(raw_amount)
            if amt <= 0:
                raise ValueError("Zero amount")
            url = (
                "https://lite-api.jup.ag/swap/v1/quote?"
                + urllib.parse.urlencode({"inputMint": mint, "outputMint": USDC_MINT, "amount": str(amt), "slippageBps": 100})
            )
            req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "SolSentinel/1.0"})
            with urllib.request.urlopen(req, timeout=15, context=self.ctx) as resp:
                q = json.loads(resp.read().decode("utf-8"))
            out_usdc = _safe_float(q.get("outAmount")) / 1e6
            impact = abs(_safe_float(q.get("priceImpactPct"))) * 100.0
            venues = list(
                dict.fromkeys(
                    step.get("swapInfo", {}).get("label", "DEX")
                    for step in (q.get("routePlan") or [])
                    if isinstance(step, dict)
                )
            )
            haircut = ((paper_usd - out_usdc) / paper_usd * 100.0) if paper_usd > 0 else 0.0
            return {
                "quoted": True,
                "realizable_usd": round(out_usdc, 2),
                "haircut_pct": round(max(0.0, haircut), 2),
                "price_impact_pct": round(impact, 2),
                "route_venues": venues or ["Jupiter"],
            }
        except Exception as exc:
            return {
                "quoted": False,
                "realizable_usd": None,
                "haircut_pct": None,
                "price_impact_pct": None,
                "route_venues": [],
                "error": str(exc),
            }
