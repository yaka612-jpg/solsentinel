(() => {
  const $ = (id) => document.getElementById(id);
  const DEMO_WALLET = "2AQdpHJ2JpcEgPiATUXjQxA8QmafFegfQwSLWSprPicm";
  const BONK_MINT = "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263";
  const TSLAX_MINT = "XsDoVfqeBukxuZHWhdvWHBhgEHjGNst4MLodqsJHzoB";
  let latestDossierMd = "";
  let latestDossierSym = "solsentinel";

  function switchTab(tabId) {
    document.querySelectorAll(".nav-tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === tabId));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${tabId}`));
  }

  document.querySelectorAll(".nav-tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      switchTab(btn.dataset.tab);
      if (btn.dataset.tab === "patrol") refreshPatrolLogs();
      if (btn.dataset.tab === "mcp") queryMcp();
    });
  });

  const showError = (msg) => {
    const el = $("errorBanner");
    if (!msg) { el.classList.remove("show"); el.textContent = ""; }
    else { el.textContent = msg; el.classList.add("show"); }
  };

  const setReply = (txt) => {
    const el = $("agentReplyBox");
    if (!txt) { el.classList.remove("show"); el.textContent = ""; }
    else { el.textContent = txt; el.classList.add("show"); }
  };

  const resetTokenExtras = () => {
    $("swapGuardBadge").style.display = "none";
    $("downloadDossierBtn").style.display = "none";
    $("attestHash").textContent = "";
    latestDossierMd = "";
  };

  const renderTrace = (trace) => {
    const list = trace || [];
    $("traceWrap").style.display = list.length ? "block" : "none";
    const el = $("traceList");
    el.innerHTML = "";
    list.forEach((t) => {
      const div = document.createElement("div");
      div.className = "trace-item";
      div.innerHTML = `
        <div><span class="trace-tool">[Step ${t.step}] ${t.tool}</span><div style="color:#cbd5e1;margin-top:2px;">${t.summary}</div></div>
        <span class="trace-ms">${t.ms} ms</span>
      `;
      el.appendChild(div);
    });
  };

  async function refreshPatrolLogs() {
    try {
      const res = await fetch("/api/patrol/logs");
      const data = await res.json();
      const st = data.stats || {};
      $("daemonStatus").textContent = `PATROL ACTIVE · ${st.total_cycles || 0} Cycles · ${st.total_alerts || 0} Alerts`;
      $("patrolSub").textContent = st.last_patrol_utc
        ? `Last run: ${st.last_patrol_utc.slice(0, 19).replace("T", " ")} UTC`
        : "Starting initial autonomous patrol…";

      const list = $("alertList");
      list.innerHTML = "";
      const alerts = data.alerts || [];
      if (!alerts.length) {
        list.innerHTML = `<div style="color:var(--muted);font-size:12.5px;">No alerts yet — click "Patrol Trending Pools" to run immediately.</div>`;
        return;
      }
      alerts.forEach((a) => {
        const div = document.createElement("div");
        div.className = "alert-item";
        div.innerHTML = `
          <div class="alert-top">
            <div><strong>${a.symbol}</strong> <span class="pill sev-${a.severity}">${a.severity}</span> <span class="pill pill-action">${a.action}</span></div>
            <span class="num" style="font-size:10.5px;color:var(--muted)">${a.created_at.slice(11, 19)} UTC</span>
          </div>
          <div style="font-size:12px;color:#e2e8f0;">${a.summary}</div>
        `;
        list.appendChild(div);
      });
    } catch (err) {
      showError(err.message);
    }
  }

  function renderPatrolResult(d) {
    resetTokenExtras();
    $("holdingsTableWrap").style.display = "none";
    const hsc = $("humanSafetyCard");
    if (hsc) {
      const highCnt = d.alerts.filter((a) => a.severity === "HIGH").length;
      hsc.style.display = "block";
      hsc.className = `human-safety-card ${highCnt > 0 ? "warn" : ""}`;
      hsc.innerHTML = `
        <div class="human-safety-head">${highCnt > 0 ? "⚠️" : "🟢"} 24/7 Patrol Finished — Checked ${d.pools_scanned} Trending Solana Pools</div>
        <ul class="human-safety-list">
          <li>Found <strong>${highCnt}</strong> high-risk or thin-liquidity trap alert(s) to avoid.</li>
          <li>All live alerts are saved automatically to the 24/7 Patrol Feed (SQLite).</li>
        </ul>`;
    }
    $("missionTitle").textContent = `Autonomous Patrol Complete (${d.cycle_id})`;
    $("missionSub").textContent = `Scanned ${d.pools_scanned} live Solana trending pools in ${d.duration_ms} ms and persisted to SQLite.`;
    $("missionVerdict").textContent = `${d.alerts.length} ALERTS LOGGED`;
    $("missionKpis").innerHTML = `
      <div class="kpi"><div class="lbl">Pools Scanned</div><div class="val num">${d.pools_scanned}</div><div class="sub">CoinGecko Trending</div></div>
      <div class="kpi"><div class="lbl">High Risk Flags</div><div class="val num" style="color:var(--red)">${d.alerts.filter(a => a.severity === "HIGH").length}</div><div class="sub">RPC / Wash / Thin TVL</div></div>
      <div class="kpi"><div class="lbl">Wash-Trade Alerts</div><div class="val num" style="color:var(--amber)">${d.alerts.filter(a => a.action === "FLAG_WASH_VOLUME").length}</div><div class="sub">Vol/TVL anomaly</div></div>
      <div class="kpi"><div class="lbl">Latency</div><div class="val num" style="color:var(--cyan)">${d.duration_ms} ms</div><div class="sub">Multi-tool cycle</div></div>
    `;
    $("citationsWrap").style.display = "block";
    $("citationsBox").innerHTML = d.alerts.map((a) => `<div>[${a.action}] ${a.summary}</div>`).join("");
    renderTrace(d.trace);
  }

  function renderTokenResult(d) {
    $("holdingsTableWrap").style.display = "none";
    const qm = d.quant_model || {};
    $("missionTitle").textContent = `Token Audit — ${d.symbol} (${d.name})`;
    $("missionSub").textContent = `Action: ${d.recommended_action} · Safety ${qm.quant_safety_score ?? "—"}/100 (Trap Prob ${qm.trap_probability_pct ?? "—"}%) · Size: $${Number(d.exit_test_usd || 10000).toLocaleString()}`;
    $("missionVerdict").textContent = d.verdict;

    const sg = d.swap_guard || "ALLOW";
    const sgEl = $("swapGuardBadge");
    sgEl.textContent = `SWAP GUARD: ${sg}`;
    sgEl.className = `pill guard-${sg}`;
    sgEl.style.display = "inline-block";

    latestDossierMd = d.dossier_markdown || "";
    latestDossierSym = (d.symbol || "token").toLowerCase();
    $("downloadDossierBtn").style.display = latestDossierMd ? "inline-block" : "none";
    $("attestHash").textContent = d.attestation_sha256 ? `SHA-256: ${d.attestation_sha256.slice(0, 12)}…` : "";

    const jup = d.evidence?.jupiter_exit || {};
    const top10 = Number(d.top10_whales_pct || 0);
    const score = qm.quant_safety_score ?? 85;
    const trapPct = qm.trap_probability_pct ?? 10;
    const rpcFlags = d.evidence?.rpc_audit?.risk_flags || [];

    const hsc = $("humanSafetyCard");
    if (hsc) {
      const cls = sg === "BLOCK" ? "danger" : sg === "WARN" ? "warn" : "";
      const icon = sg === "BLOCK" ? "🔴 DO NOT SWAP — HIGH TRAP RISK" : sg === "WARN" ? "🟡 CAUTION — USE SMALL SIZE" : "🟢 SAFE TO SWAP";
      const exitLine = jup.quoted
        ? `Selling $${Number(d.exit_test_usd || 10000).toLocaleString()} loses only ~${jup.haircut_pct}% to slippage (Kyle's λ: ${qm.kyle_lambda_bps_per_1k ?? "—"} bps/$1k).`
        : "Jupiter live exit route unavailable — treat liquidity with caution.";
      const rpcLine = rpcFlags.length === 0
        ? "Clean Solana contract: no active minting or freeze backdoors detected."
        : `Contract warning: ${rpcFlags.length} on-chain flag(s) detected (${rpcFlags.join(", ")}).`;
      const volLine = d.wash_trade_flag
        ? "Warning: abnormal volume-to-liquidity spike suggests possible wash trading."
        : `Healthy pool activity: top 10 wallets hold ${top10}% of supply and volume looks organic.`;
      hsc.style.display = "block";
      hsc.className = `human-safety-card ${cls}`;
      hsc.innerHTML = `
        <div class="human-safety-head">${icon} · Safety Score ${score}/100 (Est. Trap Risk ${trapPct}%)</div>
        <ul class="human-safety-list">
          <li>${exitLine}</li>
          <li>${rpcLine}</li>
          <li>${volLine}</li>
        </ul>`;
    }

    $("missionKpis").innerHTML = `
      <div class="kpi"><div class="lbl">Safety Score</div><div class="val num" style="color:${score >= 70 ? "var(--green)" : score >= 45 ? "var(--amber)" : "var(--red)"}">${score}/100</div><div class="sub">Trap Prob ${trapPct}%</div></div>
      <div class="kpi"><div class="lbl">Est. Loss ($10k Sell)</div><div class="val num" style="color:var(--amber)">${jup.quoted ? jup.haircut_pct + "%" : "N/A"}</div><div class="sub">Live Jupiter Exit</div></div>
      <div class="kpi"><div class="lbl">Top-10 Whales</div><div class="val num" style="color:${top10 > 65 ? "var(--red)" : "var(--green)"}">${top10}%</div><div class="sub">Solana RPC Holders</div></div>
      <div class="kpi"><div class="lbl">Contract Check</div><div class="val num" style="font-size:14px;color:${d.wash_trade_flag ? "var(--red)" : "var(--cyan)"}">${d.wash_trade_flag ? "WASH FLAG" : d.evidence.rpc_audit.program}</div><div class="sub">${rpcFlags.length} RPC flags</div></div>
    `;
    $("citationsWrap").style.display = "block";
    $("citationsBox").innerHTML = (d.citations || []).map((c) => `<div>${c}</div>`).join("");
    renderTrace(d.trace);
  }

  function renderWalletResult(d) {
    resetTokenExtras();
    const hsc = $("humanSafetyCard");
    if (hsc) {
      const hasTraps = Number(d.traps_detected || 0) > 0 || Number(d.liquidity_haircut_pct || 0) > 5;
      hsc.style.display = "block";
      hsc.className = `human-safety-card ${hasTraps ? "warn" : ""}`;
      hsc.innerHTML = `
        <div class="human-safety-head">${hasTraps ? "⚠️ Paper Wealth Alert" : "🟢 Healthy Realizable Wallet"} — Real Exit Value $${Number(d.realizable_value_usd).toLocaleString()}</div>
        <ul class="human-safety-list">
          <li>Paper balance says <strong>$${Number(d.paper_value_usd).toLocaleString()}</strong>, while live Jupiter sell quotes return <strong>$${Number(d.realizable_value_usd).toLocaleString()}</strong> (${d.liquidity_haircut_pct}% liquidity haircut).</li>
          <li>Detected <strong>${d.traps_detected}</strong> illiquid "Paper Wealth" token trap(s) across audited holdings.</li>
        </ul>`;
    }
    $("missionTitle").textContent = `Wallet Exit Guardian (${d.wallet.slice(0, 6)}…${d.wallet.slice(-4)})`;
    $("missionSub").textContent = `Found ${d.total_holdings_found} balances; verified top ${d.evaluated_count} via CoinGecko + Jupiter.`;
    $("missionVerdict").textContent = d.verdict;
    $("missionKpis").innerHTML = `
      <div class="kpi"><div class="lbl">Paper Value (MTM)</div><div class="val num">$${Number(d.paper_value_usd).toLocaleString()}</div><div class="sub">Spot × Balance</div></div>
      <div class="kpi"><div class="lbl">Realizable Exit</div><div class="val num" style="color:var(--green)">$${Number(d.realizable_value_usd).toLocaleString()}</div><div class="sub">Live Jupiter Quote</div></div>
      <div class="kpi"><div class="lbl">Liquidity Haircut</div><div class="val num" style="color:${d.liquidity_haircut_pct > 5 ? "var(--red)" : "var(--cyan)"}">${d.liquidity_haircut_pct}%</div><div class="sub">Mark vs Realizable</div></div>
      <div class="kpi"><div class="lbl">Illiquid Traps</div><div class="val num" style="color:${d.traps_detected > 0 ? "var(--red)" : "var(--green)"}">${d.traps_detected}</div><div class="sub">Paper Wealth flags</div></div>
    `;
    $("citationsWrap").style.display = "block";
    $("citationsBox").innerHTML = `
      <div>[SOL-RPC] Audited ${d.wallet} at ${d.audited_at_utc}</div>
      <div>[EXIT-REALITY] Paper $${Number(d.paper_value_usd).toLocaleString()} vs Realizable $${Number(d.realizable_value_usd).toLocaleString()} (${d.liquidity_haircut_pct}% haircut)</div>
    `;
    const tbody = $("holdingsBody");
    tbody.innerHTML = "";
    (d.holdings || []).forEach((h) => {
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td><strong>${h.symbol}</strong></td>
        <td class="num">${Number(h.ui_amount).toLocaleString()}</td>
        <td class="num">$${Number(h.paper_usd).toLocaleString()}</td>
        <td class="num">$${Number(h.realizable_usd).toLocaleString()}</td>
        <td class="num">${h.haircut_pct}%</td>
        <td><span class="pill ${h.status === "PAPER_WEALTH_TRAP" ? "sev-HIGH" : "sev-LOW"}">${h.status}</span></td>
      `;
      tbody.appendChild(tr);
    });
    $("holdingsTableWrap").style.display = (d.holdings || []).length ? "block" : "none";
    renderTrace(d.trace);
  }

  async function runPatrol() {
    showError(""); setReply("");
    $("missionTitle").textContent = "Running Autonomous Trending-Pool Patrol…";
    $("missionVerdict").textContent = "SCANNING";
    try {
      const res = await fetch("/api/patrol/run", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ max_pools: 5 }) });
      const d = await res.json();
      if (!res.ok) throw new Error(d.error || "Patrol failed");
      renderPatrolResult(d);
      await refreshPatrolLogs();
    } catch (err) {
      showError(err.message);
    }
  }

  async function auditToken(mint) {
    showError(""); setReply("");
    $("missionTitle").textContent = `Auditing Token ${mint.slice(0, 8)}…`;
    $("missionVerdict").textContent = "AUDITING";
    try {
      const res = await fetch("/api/mission/token", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ mint, exit_test_usd: 10000 }) });
      const d = await res.json();
      if (!res.ok) throw new Error(d.error || "Audit failed");
      renderTokenResult(d);
    } catch (err) {
      showError(err.message);
    }
  }

  async function auditWallet(wallet) {
    showError(""); setReply("");
    $("missionTitle").textContent = `Auditing Wallet ${wallet.slice(0, 8)}…`;
    $("missionVerdict").textContent = "AUDITING";
    try {
      const res = await fetch("/api/mission/wallet", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ wallet }) });
      const d = await res.json();
      if (!res.ok) throw new Error(d.error || "Wallet audit failed");
      renderWalletResult(d);
    } catch (err) {
      showError(err.message);
    }
  }

  async function askAgent() {
    const prompt = $("nlPromptInput").value.trim();
    if (!prompt) return;
    showError(""); setReply("Executing multi-tool grounded mission…");
    $("missionVerdict").textContent = "THINKING";
    try {
      const res = await fetch("/api/mission/ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ prompt }) });
      const d = await res.json();
      if (!res.ok) throw new Error(d.error || "Agent mission failed");
      setReply(d.agent_reply || "");
      if (d.intent === "wallet_exit_guardian") renderWalletResult(d.payload);
      else if (d.intent === "patrol_trending") { renderPatrolResult(d.payload); await refreshPatrolLogs(); }
      else renderTokenResult(d.payload);
    } catch (err) {
      setReply("");
      showError(err.message);
    }
  }

  async function queryMcp() {
    try {
      const res = await fetch("/mcp", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/list" }),
      });
      const d = await res.json();
      $("mcpWrap").style.display = "block";
      $("mcpOut").textContent = JSON.stringify(d, null, 2);
    } catch (err) {
      showError(err.message);
    }
  }

  $("askAgentBtn").addEventListener("click", askAgent);
  $("nlPromptInput").addEventListener("keydown", (e) => { if (e.key === "Enter") askAgent(); });
  $("mPatrol").addEventListener("click", runPatrol);
  $("runPatrolTabBtn").addEventListener("click", runPatrol);
  $("mBonk").addEventListener("click", () => auditToken(BONK_MINT));
  $("mTslax").addEventListener("click", () => auditToken(TSLAX_MINT));
  $("mWallet").addEventListener("click", () => auditWallet(DEMO_WALLET));
  async function callMcpTool(toolName, argsObj) {
    $("mcpOut").textContent = `Calling live POST /mcp -> tools/call (${toolName})…`;
    try {
      const res = await fetch("/mcp", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          jsonrpc: "2.0",
          id: Date.now(),
          method: "tools/call",
          params: { name: toolName, arguments: argsObj },
        }),
      });
      const d = await res.json();
      $("mcpWrap").style.display = "block";
      $("mcpOut").textContent = JSON.stringify(d, null, 2);
    } catch (err) {
      showError(err.message);
    }
  }

  $("testMcpBtn").addEventListener("click", queryMcp);
  if ($("mcpTestBonkBtn")) {
    $("mcpTestBonkBtn").addEventListener("click", () =>
      callMcpTool("solana_token_due_diligence", { mint: BONK_MINT, exit_test_usd: 10000 })
    );
  }
  if ($("mcpTestPatrolBtn")) {
    $("mcpTestPatrolBtn").addEventListener("click", () =>
      callMcpTool("solana_patrol_trending", { max_pools: 4 })
    );
  }
  if ($("copyClaudeCfgBtn")) {
    $("copyClaudeCfgBtn").addEventListener("click", async () => {
      const cfg = JSON.stringify({
        mcpServers: {
          solsentinel: {
            command: "python3",
            args: ["/path/to/solsentinel/mcp_stdio.py"],
          },
        },
      }, null, 2);
      await navigator.clipboard.writeText(cfg);
      $("copyClaudeCfgBtn").textContent = "Copied Config!";
      setTimeout(() => { $("copyClaudeCfgBtn").textContent = "📋 Copy Claude Config"; }, 1600);
    });
  }
  $("refreshLogsBtn").addEventListener("click", refreshPatrolLogs);
  $("downloadDossierBtn").addEventListener("click", () => {
    if (!latestDossierMd) return;
    const blob = new Blob([latestDossierMd], { type: "text/markdown;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `solsentinel_${latestDossierSym}_dossier.md`;
    a.click();
    URL.revokeObjectURL(a.href);
  });
  $("auditMintBtn").addEventListener("click", () => {
    const v = $("addrInput").value.trim();
    if (v) auditToken(v);
  });
  $("auditWalletBtn").addEventListener("click", () => {
    const v = $("addrInput").value.trim();
    if (v) auditWallet(v);
  });
  $("phantomBtn").addEventListener("click", async () => {
    const p = window.solana;
    if (!p || !p.isPhantom) {
      showError("Phantom not detected — click 'Audit Demo Wallet' or expand Custom Address to paste any Solana wallet.");
      return;
    }
    try {
      const resp = await p.connect();
      const addr = resp.publicKey.toString();
      $("addrInput").value = addr;
      $("phantomBtn").textContent = `${addr.slice(0, 4)}…${addr.slice(-4)}`;
      await auditWallet(addr);
    } catch (err) {
      showError(err.message);
    }
  });

  refreshPatrolLogs();
  auditToken(BONK_MINT);
})();
