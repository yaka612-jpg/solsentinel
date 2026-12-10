(() => {
  const $ = (id) => document.getElementById(id);
  const DEMO_WALLET = "2AQdpHJ2JpcEgPiATUXjQxA8QmafFegfQwSLWSprPicm";
  const BONK_MINT = "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263";
  const TSLAX_MINT = "XsDoVfqeBukxuZHWhdvWHBhgEHjGNst4MLodqsJHzoB";

  const showError = (msg) => {
    const el = $("errorBanner");
    if (!msg) { el.classList.remove("show"); el.textContent = ""; }
    else { el.textContent = msg; el.classList.add("show"); }
  };

  const renderTrace = (trace) => {
    const el = $("traceList");
    el.innerHTML = "";
    (trace || []).forEach((t) => {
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
        ? `Last autonomous patrol: ${st.last_patrol_utc.slice(0, 19).replace("T", " ")} UTC`
        : "Waiting for first autonomous patrol cycle…";

      const list = $("alertList");
      list.innerHTML = "";
      const alerts = data.alerts || [];
      if (!alerts.length) {
        list.innerHTML = `<div style="color:var(--muted);font-size:13px;">No alerts yet — click "Run Patrol Cycle Now" to trigger immediately.</div>`;
        return;
      }
      alerts.forEach((a) => {
        const div = document.createElement("div");
        div.className = "alert-item";
        div.innerHTML = `
          <div class="alert-top">
            <div><strong>${a.symbol}</strong> <span class="pill sev-${a.severity}">${a.severity}</span> <span class="pill pill-action">${a.action}</span></div>
            <span class="num" style="font-size:11px;color:var(--muted)">${a.cycle_id}</span>
          </div>
          <div style="font-size:12.5px;color:#e2e8f0;margin-bottom:6px;">${a.summary}</div>
          <div style="font-size:11px;color:var(--muted);font-family:var(--font-mono)">Mint: ${a.mint.slice(0, 10)}…${a.mint.slice(-6)} · ${a.created_at.slice(11, 19)} UTC</div>
        `;
        list.appendChild(div);
      });
    } catch (err) {
      showError(err.message);
    }
  }

  async function runPatrol() {
    showError("");
    $("missionTitle").textContent = "Running Autonomous Trending-Pool Patrol…";
    $("missionVerdict").textContent = "SCANNING";
    $("holdingsTableWrap").style.display = "none";
    try {
      const res = await fetch("/api/patrol/run", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ max_pools: 5 }) });
      const d = await res.json();
      if (!res.ok) throw new Error(d.error || "Patrol failed");
      $("missionTitle").textContent = `Autonomous Patrol Complete (${d.cycle_id})`;
      $("missionSub").textContent = `Scanned ${d.pools_scanned} live Solana trending pools in ${d.duration_ms} ms and persisted to SQLite.`;
      $("missionVerdict").textContent = `${d.alerts.length} ALERTS LOGGED`;
      $("missionKpis").innerHTML = `
        <div class="kpi"><div class="lbl">Pools Scanned</div><div class="val num">${d.pools_scanned}</div><div class="sub">CoinGecko Trending</div></div>
        <div class="kpi"><div class="lbl">High Risk Flags</div><div class="val num" style="color:var(--red)">${d.alerts.filter(a => a.severity === "HIGH").length}</div><div class="sub">RPC / Thin TVL</div></div>
        <div class="kpi"><div class="lbl">Execution Time</div><div class="val num" style="color:var(--cyan)">${d.duration_ms} ms</div><div class="sub">End-to-end trace</div></div>
      `;
      $("citationsBox").innerHTML = d.alerts.map((a) => `<div>[${a.action}] ${a.summary}</div>`).join("");
      renderTrace(d.trace);
      await refreshPatrolLogs();
    } catch (err) {
      showError(err.message);
    }
  }

  async function auditToken(mint) {
    showError("");
    $("missionTitle").textContent = `Auditing Token ${mint.slice(0, 8)}…`;
    $("missionVerdict").textContent = "AUDITING";
    $("holdingsTableWrap").style.display = "none";
    try {
      const res = await fetch("/api/mission/token", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ mint, exit_test_usd: 10000 }) });
      const d = await res.json();
      if (!res.ok) throw new Error(d.error || "Audit failed");
      $("missionTitle").textContent = `Token Due Diligence — ${d.symbol} (${d.name})`;
      $("missionSub").textContent = `Recommended Action: ${d.recommended_action} · Confidence: ${d.confidence_pct}%`;
      $("missionVerdict").textContent = d.verdict;
      const jup = d.evidence?.jupiter_exit || {};
      $("missionKpis").innerHTML = `
        <div class="kpi"><div class="lbl">Live Price</div><div class="val num">$${Number(d.evidence.token.price_usd).toFixed(6)}</div><div class="sub">CoinGecko Onchain</div></div>
        <div class="kpi"><div class="lbl">$10k Exit Haircut</div><div class="val num" style="color:var(--amber)">${jup.quoted ? jup.haircut_pct + "%" : "N/A"}</div><div class="sub">Live Jupiter Quote</div></div>
        <div class="kpi"><div class="lbl">Solana RPC Program</div><div class="val num" style="font-size:15px;color:var(--cyan)">${d.evidence.rpc_audit.program}</div><div class="sub">${(d.evidence.rpc_audit.risk_flags || []).length} flags</div></div>
      `;
      $("citationsBox").innerHTML = (d.citations || []).map((c) => `<div>${c}</div>`).join("");
      renderTrace(d.trace);
    } catch (err) {
      showError(err.message);
    }
  }

  async function auditWallet(wallet) {
    showError("");
    $("missionTitle").textContent = `Auditing Solana Wallet ${wallet.slice(0, 8)}…`;
    $("missionVerdict").textContent = "AUDITING";
    try {
      const res = await fetch("/api/mission/wallet", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ wallet }) });
      const d = await res.json();
      if (!res.ok) throw new Error(d.error || "Wallet audit failed");
      $("missionTitle").textContent = `Wallet Exit-Liquidity Guardian (${wallet.slice(0, 6)}…${wallet.slice(-4)})`;
      $("missionSub").textContent = `Discovered ${d.total_holdings_found} on-chain balances; verified top ${d.evaluated_count} via CoinGecko + Jupiter.`;
      $("missionVerdict").textContent = d.verdict;
      $("missionKpis").innerHTML = `
        <div class="kpi"><div class="lbl">Paper Value (MTM)</div><div class="val num">$${Number(d.paper_value_usd).toLocaleString()}</div><div class="sub">Spot × Balance</div></div>
        <div class="kpi"><div class="lbl">Realizable Exit Value</div><div class="val num" style="color:var(--green)">$${Number(d.realizable_value_usd).toLocaleString()}</div><div class="sub">Live Jupiter Liquidation</div></div>
        <div class="kpi"><div class="lbl">Liquidity Haircut</div><div class="val num" style="color:${d.liquidity_haircut_pct > 5 ? "var(--red)" : "var(--cyan)"}">${d.liquidity_haircut_pct}%</div><div class="sub">${d.traps_detected} illiquid traps</div></div>
      `;
      $("citationsBox").innerHTML = `
        <div>[SOL-RPC] Audited wallet ${d.wallet} at ${d.audited_at_utc}</div>
        <div>[EXIT-REALITY] Paper $${Number(d.paper_value_usd).toLocaleString()} vs Realizable $${Number(d.realizable_value_usd).toLocaleString()} (${d.liquidity_haircut_pct}% liquidation haircut)</div>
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
    } catch (err) {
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
      $("mcpOut").textContent = JSON.stringify(d, null, 2);
    } catch (err) {
      showError(err.message);
    }
  }

  $("runPatrolBtn").addEventListener("click", runPatrol);
  $("mPatrol").addEventListener("click", runPatrol);
  $("mBonk").addEventListener("click", () => auditToken(BONK_MINT));
  $("mTslax").addEventListener("click", () => auditToken(TSLAX_MINT));
  $("mWallet").addEventListener("click", () => auditWallet(DEMO_WALLET));
  $("mMcp").addEventListener("click", queryMcp);
  $("testMcpBtn").addEventListener("click", queryMcp);
  $("refreshLogsBtn").addEventListener("click", refreshPatrolLogs);
  $("auditMintBtn").addEventListener("click", () => {
    const m = $("mintInput").value.trim();
    if (m) auditToken(m);
  });
  $("auditWalletBtn").addEventListener("click", () => {
    const w = $("walletInput").value.trim();
    if (w) auditWallet(w);
  });
  $("phantomBtn").addEventListener("click", async () => {
    const p = window.solana;
    if (!p || !p.isPhantom) {
      showError("Phantom wallet not detected in this browser — paste any Solana address or click 'Audit Demo Solana Wallet'.");
      return;
    }
    try {
      const resp = await p.connect();
      const addr = resp.publicKey.toString();
      $("walletInput").value = addr;
      $("phantomBtn").textContent = `${addr.slice(0, 4)}…${addr.slice(-4)}`;
      await auditWallet(addr);
    } catch (err) {
      showError(err.message);
    }
  });

  refreshPatrolLogs();
  queryMcp();
})();
