(() => {
  const MAX_HISTORY = 30;
  const cpuHistory = [];
  const ramHistory = [];
  let pollTimer = null;
  let toastTimer = null;
  let searchTimer = null;
  let activeTab = "overview";
  let lastOcrText = "";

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

  function formatRelativeTime(epochSeconds) {
    const diff = Math.max(0, Math.floor(Date.now() / 1000 - epochSeconds));
    if (diff < 10) return "just now";
    if (diff < 60) return `${diff}s ago`;
    if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
    if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
    return `${Math.floor(diff / 86400)}d ago`;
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

    // Auto-Unplug UI sync
    const autoEnabled = Boolean(power.auto_unplug);
    $("chk-auto-unplug").checked = autoEnabled;
    const autoBadge = $("autounplug-badge");
    autoBadge.textContent = autoEnabled ? (power.auto_unplug_triggered ? "Active (Battery)" : "Armed") : "Disabled";
    autoBadge.className = "pill-tag" + (autoEnabled ? " active-battery" : "");

    if (power.power_plugged === true) {
      $("autounplug-ac-state").textContent = "AC status: Plugged in (AC Power)";
    } else if (power.power_plugged === false) {
      $("autounplug-ac-state").textContent = "AC status: On Battery (Unplugged)";
    } else {
      $("autounplug-ac-state").textContent = "AC status: Desktop / No battery sensor";
    }
  }

  function renderCaffeine(caffeine) {
    if (!caffeine) return;
    const active = Boolean(caffeine.active);
    const badge = $("caffeine-badge");
    badge.textContent = active ? (caffeine.indefinite ? "Indefinite" : "Active") : "Off";
    badge.className = "pill-tag" + (active ? " active-warn" : "");

    $("caffeine-remaining").textContent = caffeine.remaining_display || (active ? "Awake" : "Off");

    const headerPill = $("header-caffeine-pill");
    if (active) {
      headerPill.textContent = `☕ ${caffeine.remaining_display}`;
      headerPill.className = "pill-tag active-warn";
    } else {
      headerPill.classList.add("hidden");
    }

    document.querySelectorAll("[data-caffeine-min]").forEach((btn) => {
      const mins = Number(btn.getAttribute("data-caffeine-min"));
      btn.classList.toggle("is-active", active && caffeine.duration_minutes === mins);
    });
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

  function renderClipboardEntries(data) {
    const entries = data.entries || [];
    $("tab-clip-count").textContent = String(data.total ?? entries.length);
    $("clip-summary").textContent = `${data.total ?? entries.length} saved (${data.pinned_count ?? 0} pinned) · Deduplicated SQLite`;

    const list = $("clip-list");
    if (!entries.length) {
      const q = $("clip-search").value.trim();
      list.innerHTML = `<div class="empty-state">${
        q ? `No clipboard entries matching "${escapeHtml(q)}".` : "No clipboard history yet. Copy text anywhere on Windows to capture it."
      }</div>`;
      return;
    }

    list.innerHTML = entries
      .map((item) => {
        const pinLabel = item.pinned ? "★" : "☆";
        return `
          <div class="clip-row ${item.pinned ? "is-pinned" : ""}">
            <div class="clip-body">
              <div class="clip-text">${escapeHtml(item.preview || item.content)}</div>
              <div class="clip-meta">
                <span>${item.char_count} chars</span>
                <span>·</span>
                <span>${formatRelativeTime(item.created_at)}</span>
                ${item.pinned ? "<span>· Pinned</span>" : ""}
              </div>
            </div>
            <div class="clip-actions">
              <button class="glass-btn sm pin-btn ${item.pinned ? "is-pinned" : ""}" data-clip-pin="${item.id}" title="${item.pinned ? "Unpin" : "Pin"}">${pinLabel}</button>
              <button class="glass-btn primary-btn sm" data-clip-copy="${item.id}">Copy</button>
              <button class="glass-btn subtle-btn sm" data-clip-del="${item.id}" title="Delete">✕</button>
            </div>
          </div>
        `;
      })
      .join("");
  }

  async function fetchClipboard() {
    try {
      const q = encodeURIComponent($("clip-search").value.trim());
      const res = await fetch(`/api/clipboard?q=${q}`);
      if (!res.ok) return;
      const data = await res.json();
      renderClipboardEntries(data);
    } catch (_err) {
      // ignore transient errors
    }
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
      renderCaffeine(data.caffeine);
      if (data.clipboard) {
        $("tab-clip-count").textContent = String(data.clipboard.total ?? 0);
      }
      if (activeTab === "clipboard") {
        fetchClipboard();
      }
    } catch (_err) {
      $("live-status").textContent = "Reconnecting…";
    }
  }

  async function apiRequest(url, method = "POST", body = undefined) {
    const opts = { method, headers: {} };
    if (body !== undefined) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    const res = await fetch(url, opts);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || data.message || `Request failed (${res.status})`);
    }
    return data;
  }

  // Tab switching
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.getAttribute("data-tab");
      activeTab = target;
      document.querySelectorAll(".tab-btn").forEach((b) => {
        const isAct = b.getAttribute("data-tab") === target;
        b.classList.toggle("is-active", isAct);
        b.setAttribute("aria-selected", String(isAct));
      });
      ["overview", "clipboard", "tools"].forEach((name) => {
        $(`panel-${name}`).classList.toggle("hidden", name !== target);
      });
      if (target === "clipboard") {
        fetchClipboard();
      }
    });
  });

  // Header & Overview controls
  $("btn-refresh").addEventListener("click", () => {
    fetchStatus();
    if (activeTab === "clipboard") fetchClipboard();
    showToast("Refreshed.");
  });

  $("chk-all-ports").addEventListener("change", fetchStatus);

  $("btn-focus").addEventListener("click", async () => {
    try {
      const res = await apiRequest("/api/power/toggle", "POST", { mode: "focus" });
      showToast(res.message || "Updated Focus Mode.");
      fetchStatus();
    } catch (e) {
      showToast(e.message);
    }
  });

  $("btn-battery").addEventListener("click", async () => {
    try {
      const res = await apiRequest("/api/power/toggle", "POST", { mode: "battery" });
      showToast(res.message || "Updated Battery Mode.");
      fetchStatus();
    } catch (e) {
      showToast(e.message);
    }
  });

  $("btn-restore-power").addEventListener("click", async () => {
    try {
      const res = await apiRequest("/api/power/toggle", "POST", { mode: "normal" });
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
      const res = await apiRequest("/api/wsl/reclaim", "POST", { shutdown_wsl: false });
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
      const res = await apiRequest("/api/wsl/reclaim", "POST", { shutdown_wsl: true });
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
      const res = await apiRequest(`/api/ports/${pid}/kill`, "POST");
      showToast(res.message || `Killed port :${port}`);
      fetchStatus();
    } catch (e) {
      showToast(e.message);
      btn.disabled = false;
      btn.textContent = `Kill :${port}`;
    }
  });

  // Clipboard History controls
  $("clip-search").addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(fetchClipboard, 180);
  });

  $("btn-clip-clear").addEventListener("click", async () => {
    try {
      const res = await apiRequest("/api/clipboard/clear", "POST");
      showToast(res.message || "Cleared unpinned entries.");
      fetchClipboard();
      fetchStatus();
    } catch (e) {
      showToast(e.message);
    }
  });

  $("clip-list").addEventListener("click", async (event) => {
    const copyBtn = event.target.closest("[data-clip-copy]");
    if (copyBtn) {
      const id = copyBtn.getAttribute("data-clip-copy");
      try {
        const res = await apiRequest(`/api/clipboard/${id}/copy`, "POST");
        showToast(res.message || "Copied to clipboard.");
        fetchClipboard();
      } catch (e) {
        showToast(e.message);
      }
      return;
    }

    const pinBtn = event.target.closest("[data-clip-pin]");
    if (pinBtn) {
      const id = pinBtn.getAttribute("data-clip-pin");
      try {
        const res = await apiRequest(`/api/clipboard/${id}/pin`, "POST");
        showToast(res.message || "Updated pin.");
        fetchClipboard();
      } catch (e) {
        showToast(e.message);
      }
      return;
    }

    const delBtn = event.target.closest("[data-clip-del]");
    if (delBtn) {
      const id = delBtn.getAttribute("data-clip-del");
      try {
        const res = await apiRequest(`/api/clipboard/${id}`, "DELETE");
        showToast(res.message || "Deleted entry.");
        fetchClipboard();
        fetchStatus();
      } catch (e) {
        showToast(e.message);
      }
    }
  });

  // Quick Tools: Caffeine
  document.querySelectorAll("[data-caffeine-min]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const mins = Number(btn.getAttribute("data-caffeine-min"));
      try {
        const res = await apiRequest("/api/caffeine", "POST", {
          enabled: true,
          duration_minutes: mins,
        });
        showToast(res.message || "Caffeine enabled.");
        renderCaffeine(res.status);
      } catch (e) {
        showToast(e.message);
      }
    });
  });

  $("btn-caffeine-off").addEventListener("click", async () => {
    try {
      const res = await apiRequest("/api/caffeine", "POST", { enabled: false });
      showToast(res.message || "Caffeine disabled.");
      renderCaffeine(res.status);
    } catch (e) {
      showToast(e.message);
    }
  });

  // Quick Tools: Auto-Unplug
  $("chk-auto-unplug").addEventListener("change", async (event) => {
    const enabled = event.target.checked;
    try {
      const res = await apiRequest("/api/power/auto-unplug", "POST", { enabled });
      showToast(res.message || "Updated Auto-Unplug rule.");
      fetchStatus();
    } catch (e) {
      showToast(e.message);
      event.target.checked = !enabled;
    }
  });

  // Quick Tools: Screenshot OCR
  async function runOcrCapture(mode) {
    const btnFull = $("btn-ocr-full");
    const btnWin = $("btn-ocr-window");
    const badge = $("ocr-status-badge");
    btnFull.disabled = true;
    btnWin.disabled = true;
    badge.textContent = "Scanning…";
    badge.className = "pill-tag active-focus";
    try {
      const res = await apiRequest("/api/ocr/capture", "POST", { mode });
      lastOcrText = res.text || "";
      $("ocr-preview").textContent = lastOcrText || "(No readable text detected on screen.)";
      $("ocr-meta").textContent = `${res.char_count || 0} chars · ${res.resolution || "screen"}${res.copied ? " · Copied to clipboard" : ""}`;
      $("btn-ocr-copy").classList.toggle("hidden", !lastOcrText);
      badge.textContent = lastOcrText ? "Extracted" : "No Text";
      badge.className = "pill-tag " + (lastOcrText ? "active-battery" : "");
      showToast(res.message || "OCR complete.");
      fetchStatus();
    } catch (e) {
      badge.textContent = "Error";
      badge.className = "pill-tag active-warn";
      showToast(e.message);
    } finally {
      btnFull.disabled = false;
      btnWin.disabled = false;
    }
  }

  $("btn-ocr-full").addEventListener("click", () => runOcrCapture("full"));
  $("btn-ocr-window").addEventListener("click", () => runOcrCapture("active_window"));
  $("btn-ocr-copy").addEventListener("click", async () => {
    if (!lastOcrText) return;
    try {
      await navigator.clipboard.writeText(lastOcrText);
      showToast("Copied OCR text to clipboard.");
    } catch (_err) {
      showToast("OCR text was already copied by WinBar.");
    }
  });

  // Start live polling every 2 seconds
  fetchStatus();
  pollTimer = setInterval(fetchStatus, 2000);
  window.addEventListener("beforeunload", () => clearInterval(pollTimer));
})();
