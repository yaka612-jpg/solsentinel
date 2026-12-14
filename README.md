# SolSentinel — 24/7 Autonomous Solana On-Chain Agent & MCP Server

- **Demo Video (1080p Full-HD Walkthrough):** https://youtu.be/htIW5B6baO8

> **An autonomous, zero-hallucination Solana watchdog agent that patrols trending DEX pools 24/7, audits wallets for Paper Wealth vs Realizable Exit Liquidity, and exposes verified CoinGecko + Solana tools via standard MCP.**

Built from scratch for the **Long Tail: AI Agents with CoinGecko Data** track (Superteam Earn × CoinGecko, Dec 2026).

---

## Why SolSentinel?
1. **Truly Autonomous (Not a Passive Chatbot):** Starts a background patrol daemon on boot that continuously scans CoinGecko Solana trending pools, flags **wash-volume anomalies** (`Vol/TVL` + txn skew), audits each mint on Solana Mainnet RPC, and logs actionable alerts into SQLite.
2. **Zero-Hallucination Natural-Language Agent, Kyle's Lambda & Log-Odds Trap Model (`ALLOW / WARN / BLOCK`):** Ask natural-language questions (e.g. *"Can I safely swap $25k into BONK?"*) — runs a deterministic 4-step tool state machine (`CoinGecko Pools & Wash-Trade Check → Solana RPC Mint/Token-2022 Audit → Solana RPC Top-10 Whale Concentration → Jupiter Exit Quote`), computes **Kyle's Lambda ($\lambda$ bps/$1k)**, **Amihud Illiquidity**, and a calibrated **4-factor Log-Odds Trap Probability & Safety Score**, returning exact `[Citation]` proofs and a downloadable **SHA-256 Attested Markdown Dossier**.
3. **Paper Wealth vs Realizable Exit Guardian:** Discovers a Solana wallet's SOL, SPL & Token-2022 balances via Solana RPC, prices them via CoinGecko, and tests actual USDC liquidation via Jupiter to expose illiquid traps.
4. **Dual-Mode Standard MCP Server & Solana Actions:** Exposes 4 tools (`solana_patrol_trending`, `solana_token_due_diligence`, `solana_wallet_exit_guardian`, `solana_ask_sentinel`) via both HTTP `POST /mcp` (JSON-RPC 2.0) and `python3 mcp_stdio.py`, plus Solana Actions discovery at `/actions.json`.

---

## How CoinGecko API is Used
`solsentinel/tools.py` queries **CoinGecko Pro Onchain API** (`pro-api.coingecko.com/api/v3/onchain/...`, with automatic GeckoTerminal v2 fallback):
- `/networks/solana/trending_pools` — feeds the 24/7 Autonomous Patrol Daemon with live Vol/TVL velocity and 24h momentum.
- `/networks/solana/tokens/{mint}?include=top_pools` — prices wallet holdings and measures real DEX pool TVL depth.

Data provided by [CoinGecko API](https://www.coingecko.com/en/api/?utm_source=solsentinel&utm_medium=referral) · Powered by [GeckoTerminal](https://www.geckoterminal.com/?utm_source=solsentinel&utm_medium=referral).

## How Solana is Used
- Direct **Solana Mainnet RPC** (`getAccountInfo`, `getBalance`, `getTokenAccountsByOwner`) across both `spl-token` and `spl-token-2022` programs.
- Live **Jupiter Aggregator** liquidation quotes (`Token → USDC`) measuring exact exit haircut and venue routing.
- Non-custodial **Phantom Wallet** connect for instant personal portfolio audits.

## Quickstart
```bash
cd solsentinel
cp .env.example .env
python3 server.py
# Open http://127.0.0.1:8790
```

### Run Tests
```bash
python3 -m unittest discover -s tests -v
```

---

## Screenshots

### 1. Autonomous Agent Missions & Zero-Hallucination Tool Execution Trace
![SolSentinel Agent Missions](docs/screenshots/tab1_missions.png)

### 2. 24/7 Background Patrol Alert Feed (SQLite)
![SolSentinel 24/7 Patrol Feed](docs/screenshots/tab2_patrol.png)

### 3. Standard MCP JSON-RPC Server (`POST /mcp` & `mcp_stdio.py`)
![SolSentinel MCP Server](docs/screenshots/tab3_mcp.png)
