(() => {
  const MAX_HISTORY = 30;
  const cpuHistory = [];
  const ramHistory = [];
  let pollTimer = null;
  let toastTimer = null;

  const $ = (id) => document.getElementById(id);

  function showToast(message) {
    const el = $("toast");
    el.textContent = message;
    el.classList.remove("hidden");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.add("hidden"), 3400);
  }

  function formatUptime(totalSeconds) {
    const days = Math.floor(totalSeconds / 86400);
    const hrs = Math.floor((totalSeconds % 86400) / 3600);
    const mins = Math.floor((totalSeconds % 3600) / 60);
    if (days > 0) return `Uptime ${days}d ${hrs}h ${mins}m`;
    return `Uptime ${hrs}h ${mins}m`;
  }

  function renderSparkline(values, lineId) {
    const line = $(lineId);
    if (!line || values.length < 2) return;
    const width = 400;
    const height = 50;
    const step = width / (MAX_HISTORY - 1);
    const offset = MAX_HISTORY - values.length;
    const points = values
      .map((v, idx) => {
        const x = ((idx + offset) * step).toFixed(1);
        const y = (height - (Math.min(100, Math.max(0, v)) / 100) * (height - 6) - 3).toFixed(1);
        return `${x},${y}`;
      })
      .join(" ");
    line.setAttribute("points", points);
  }

  function renderMetrics(metrics) {
    $("host-info").textContent = `${metrics.hostname} · ${metrics.os}`;
    $("uptime-text").textContent = formatUptime(metrics.uptime_seconds || 0);

    const { cpu, memory, disk, battery, network } = metrics;

    $("cpu-pct").textContent = `${cpu.percent.toFixed(1)}%`;
    $("cpu-bar").style.width = `${Math.min(100, cpu.percent)}%`;
    $("cpu-sub").textContent = `${cpu.cores_physical}P / ${cpu.cores_logical}L cores${cpu.freq_mhz ? ` · ${cpu.freq_mhz} MHz` : ""}`;

    $("ram-pct").textContent = `${memory.percent.toFixed(1)}%`;
    $("ram-bar").style.width = `${Math.min(100, memory.percent)}%`;
    $("ram-sub").textContent = `${memory.used_display} / ${memory.total_display}`;

    $("disk-pct").textContent = `${disk.percent.toFixed(1)}%`;
    $("disk-bar").style.width = `${Math.min(100, disk.percent)}%`;
    $("disk-sub").textContent = `${disk.used_display} / ${disk.total_display}`;

    if (battery.present && battery.percent !== null) {
      $("batt-pct").textContent = `${battery.percent.toFixed(0)}%`;
      $("batt-bar").style.width = `${Math.min(100, battery.percent)}%`;
      $("batt-sub").textContent = battery.status;
    } else {
      $("batt-pct").textContent = "AC";
      $("batt-bar").style.width = "100%";
      $("batt-sub").textContent = battery.status || "Desktop / AC";
    }

    $("net-down").textContent = network.download_display;
    $("net-up").textContent = network.upload_display;

    cpuHistory.push(cpu.percent);
    ramHistory.push(memory.percent);
    if (cpuHistory.length > MAX_HISTORY) cpuHistory.shift();
    if (ramHistory.length > MAX_HISTORY) ramHistory.shift();
    renderSparkline(cpuHistory, "cpu-line");
    renderSparkline(ramHistory, "ram-line");
  }

  function renderPower(power) {
    const mode = power.mode || "normal";
    const badge = $("power-mode-badge");
    badge.textContent = mode.charAt(0).toUpperCase() + mode.slice(1);
    badge.className = "pill-tag";
    if (mode === "focus") badge.classList.add("active-focus");
    if (mode === "battery") badge.classList.add("active-battery");

    $("power-plan-name").textContent = power.active_scheme ? power.active_scheme.name : "Unavailable";
    $("btn-focus").classList.toggle("is-active", mode === "focus");
    $("btn-battery").classList.toggle("is-active", mode === "battery");
  }

  function renderWsl(wsl) {
    const badge = $("wsl-badge");
    badge.textContent = wsl.wsl_running ? "Running" : "Idle";
    badge.className = "pill-tag" + (wsl.wsl_running ? " active-warn" : "");

    $("wsl-mem").textContent = wsl.wsl_total_display || "0 B";
    $("sys-avail").textContent = wsl.system_available_display || "--";

    if (wsl.running_distros && wsl.running_distros.length > 0) {
      $("wsl-distros").textContent = `Active distros: ${wsl.running_distros.join(", ")}`;
    } else if (wsl.wsl_running) {
      $("wsl-distros").textContent = `WSL2 VM process detected (${wsl.wsl_processes.map((p) => p.name).join(", ")}).`;
    } else {
      $("wsl-distros").textContent = "No active WSL2 vmmem process detected.";
    }
  }

  function renderPorts(ports) {
    const list = $("ports-list");
    const devCount = ports.filter((p) => p.is_dev_port).length;
    $("ports-summary").textContent = `${ports.length} listening (${devCount} dev ports highlighted)`;

    if (!ports.length) {
      list.innerHTML = `<div class="empty-state">No matching listening TCP ports right now.</div>`;
      return;
    }

    list.innerHTML = ports
      .map((p) => {
        const tagHtml = p.tag ? `<span class="port-tag">${p.tag}</span>` : "";
        let btnHtml = "";
        if (p.is_self) {
          btnHtml = `<button class="glass-btn subtle-btn sm" disabled>WinBar</button>`;
        } else if (!p.killable) {
          btnHtml = `<button class="glass-btn subtle-btn sm" disabled>System</button>`;
        } else {
          btnHtml = `<button class="glass-btn danger-btn sm" data-kill-pid="${p.pid}" data-port="${p.port}">Kill :${p.port}</button>`;
        }
        return `
          <div class="port-row ${p.is_dev_port ? "dev-port" : ""}">
            <div class="port-info">
              <span class="port-num">:${p.port}</span>
              <span class="port-proc">${escapeHtml(p.process_name)}</span>
              <span class="port-pid">PID ${p.pid}</span>
              ${tagHtml}
            </div>
            <div>${btnHtml}</div>
          </div>
        `;
      })
      .join("");
  }

  function escapeHtml(str) {
    return String(str).replace(/[&<>"']/g, (ch) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    }[ch]));
  }

  async function fetchStatus() {
    try {
      const includeAll = $("chk-all-ports").checked;
      const res = await fetch(`/api/status?include_all_ports=${includeAll}`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      $("app-version").textContent = `v${data.version}`;
      $("live-status").textContent = "Live";
      renderMetrics(data.metrics);
      renderPower(data.power);
      renderWsl(data.wsl);
      renderPorts(data.ports);
    } catch (err) {
      $("live-status").textContent = "Reconnecting…";
    }
  }

  async function postJson(url, body = {}) {
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || data.message || `Request failed (${res.status})`);
    }
    return data;
  }

  // Event wiring
  $("btn-refresh").addEventListener("click", () => {
    fetchStatus();
    showToast("Telemetry refreshed.");
  });

  $("chk-all-ports").addEventListener("change", fetchStatus);

  $("btn-focus").addEventListener("click", async () => {
    try {
      const res = await postJson("/api/power/toggle", { mode: "focus" });
      showToast(res.message || "Updated Focus Mode.");
      fetchStatus();
    } catch (e) {
      showToast(e.message);
    }
  });

  $("btn-battery").addEventListener("click", async () => {
    try {
      const res = await postJson("/api/power/toggle", { mode: "battery" });
      showToast(res.message || "Updated Battery Mode.");
      fetchStatus();
    } catch (e) {
      showToast(e.message);
    }
  });

  $("btn-restore-power").addEventListener("click", async () => {
    try {
      const res = await postJson("/api/power/toggle", { mode: "normal" });
      showToast(res.message || "Restored power plan.");
      fetchStatus();
    } catch (e) {
      showToast(e.message);
    }
  });

  $("btn-trim-ram").addEventListener("click", async () => {
    const btn = $("btn-trim-ram");
    btn.disabled = true;
    try {
      const res = await postJson("/api/wsl/reclaim", { shutdown_wsl: false });
      showToast(`Reclaimed ${res.freed_display} · Available: ${res.available_after_display}`);
      fetchStatus();
    } catch (e) {
      showToast(e.message);
    } finally {
      btn.disabled = false;
    }
  });

  $("btn-wsl-shutdown").addEventListener("click", () => {
    $("wsl-confirm-bar").classList.remove("hidden");
  });

  $("btn-wsl-confirm-no").addEventListener("click", () => {
    $("wsl-confirm-bar").classList.add("hidden");
  });

  $("btn-wsl-confirm-yes").addEventListener("click", async () => {
    $("wsl-confirm-bar").classList.add("hidden");
    try {
      const res = await postJson("/api/wsl/reclaim", { shutdown_wsl: true });
      showToast(res.wsl_message || `WSL2 shutdown complete. Freed ${res.wsl_freed_display}.`);
      fetchStatus();
    } catch (e) {
      showToast(e.message);
    }
  });

  $("ports-list").addEventListener("click", async (event) => {
    const btn = event.target.closest("[data-kill-pid]");
    if (!btn) return;
    const pid = btn.getAttribute("data-kill-pid");
    const port = btn.getAttribute("data-port");
    btn.disabled = true;
    btn.textContent = "Killing…";
    try {
      const res = await postJson(`/api/ports/${pid}/kill`);
      showToast(res.message || `Killed port :${port}`);
      fetchStatus();
    } catch (e) {
      showToast(e.message);
      btn.disabled = false;
      btn.textContent = `Kill :${port}`;
    }
  });

  // Start live polling every 2 seconds
  fetchStatus();
  pollTimer = setInterval(fetchStatus, 2000);
  window.addEventListener("beforeunload", () => clearInterval(pollTimer));
})();
