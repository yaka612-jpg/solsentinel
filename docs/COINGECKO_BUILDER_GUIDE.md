# Building Solana Wallets & AI Agents with CoinGecko Onchain Data

First-hand builder lessons from shipping **[SolSentinel](https://github.com/yaka612-jpg/solsentinel)** (24/7 Solana AI Agent & MCP Server) and **[SeekerFlow](https://github.com/yaka612-jpg/seekerflow)** (Native Android Solana Seeker Wallet Sweeper).

- **Live Video Walkthrough (YouTube):** https://youtu.be/8sdCUZa4rpY

---

## 1. What Breaks First on Long-Tail Solana Tokens
- **Fake "Paper Wealth":** Raw Solana RPC returns token balances and decimals, not pool liquidity. A spam token with an `$80` pool can display `$48,000` in paper value while real exit liquidity is `$0`.
- **Copycat Ticker Traps:** Fake SPL mints reuse popular symbols like `$BONK` or `$JUP` to trick mobile wallet users when sharing links from X or Telegram.
- **Zero-Sell Honeypots:** Pools with 60 buys and `0 sells` in the last hour look bullish on price percentage alone—until a batch dust sweep reverts.
- **Hallucinating AI Agents:** Asking an ungrounded LLM whether a `$25k` swap is safe produces guessed numbers instead of real liquidity checks.

---

## 2. Which CoinGecko Endpoints We Chose (and Why)
- **`/onchain/networks/solana/trending_pools?include=base_token`**
  - Used for 24/7 background agent patrol.
  - Gives DEX pool reserve depth (`reserve_in_usd`), 1h/24h volume, and 1h buy/sell transaction counts in one request.
- **`/onchain/networks/solana/tokens/multi/{addresses}`**
  - Used for wallet valuation and dust sweeping.
  - Prices up to 30 SPL mints plus total pool reserve depth in **1 batched call** instead of 30 single-token loops.
- **`/onchain/search/pools?query={symbol}&network=solana`**
  - Used for **Clone Shield** copycat defense.
  - Compares an intercepted mint's pool TVL against the canonical Solana pool for the same ticker (`<20%` TVL gets flagged high risk before signing).
- **`/onchain/networks/solana/pools/{pool}/ohlcv/hour?limit=24`**
  - Feeds lightweight 24-hour sparklines straight into native Android Compose charts.
- **`/simple/price?ids=solana&vs_currencies=usd`**
  - Fast cached reference check to value `+0.00203928 SOL` rent reclaimed per closed SPL token account.

---

## 3. Three Reusable Patterns for Other Builders

### Pattern A — Filter Liquidity & Buy/Sell Skew Before Trusting Price
```python
if reserve_usd < 1500:
    return "TRAP_FILTERED"
if sells_1h == 0 and buys_1h > 15:
    return "HONEYPOT_RISK"
if reserve_usd > 0 and (vol_24h / reserve_usd) >= 30:
    return "WASH_VOLUME_WARN"
```

### Pattern B — Batch Multi-Mint Lookups + 60s TTL Cache
- Combine wallet mints into comma-separated batches (`/tokens/multi/{csv_mints}`).
- Cache responses for 30–120 seconds so a 24/7 patrol agent or mobile swipe deck never hits `HTTP 429` limits.
- Never bundle `COINGECKO_API_KEY` inside a mobile APK; terminate requests on a lightweight backend proxy.

### Pattern C — Keep LLMs Out of the Math Loop (Grounded MCP Tools)
- Wrap **CoinGecko Onchain + Solana Mainnet RPC + Jupiter Exit Quotes** inside deterministic Python MCP tools (`POST /mcp`).
- Return structured verdicts (`ALLOW / WARN / BLOCK`) and cited numbers so Claude or any AI agent explains verified facts instead of guessing.

---

## Open-Source Reference Repos
- **SolSentinel (AI Agent + MCP Server):** https://github.com/yaka612-jpg/solsentinel
- **SeekerFlow (Native Android Solana Seeker Wallet Sweeper):** https://github.com/yaka612-jpg/seekerflow
- *Market & DEX pool data powered by [CoinGecko API](https://www.coingecko.com/en/api) & [GeckoTerminal](https://www.geckoterminal.com/).*
