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
        const portNum = Number(p.port) || 0;
        const pidNum = Number(p.pid) || 0;
        const tagHtml = p.tag ? `<span class="port-tag">${escapeHtml(p.tag)}</span>` : "";
        let btnHtml = "";
        if (p.is_self) {
          btnHtml = `<button class="glass-btn subtle-btn sm" disabled>WinBar</button>`;
        } else if (!p.killable) {
          btnHtml = `<button class="glass-btn subtle-btn sm" disabled>System</button>`;
        } else {
          btnHtml = `<button class="glass-btn danger-btn sm" data-kill-pid="${pidNum}" data-port="${portNum}">Kill :${portNum}</button>`;
        }
        return `
          <div class="port-row ${p.is_dev_port ? "dev-port" : ""}">
            <div class="port-info">
              <span class="port-num">:${portNum}</span>
              <span class="port-proc">${escapeHtml(p.process_name)}</span>
              <span class="port-pid">PID ${pidNum}</span>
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
        const itemId = Number(item.id) || 0;
        const charCount = Number(item.char_count) || 0;
        const pinLabel = item.pinned ? "★" : "☆";
        return `
          <div class="clip-row ${item.pinned ? "is-pinned" : ""}">
            <div class="clip-body">
              <div class="clip-text">${escapeHtml(item.preview || item.content)}</div>
              <div class="clip-meta">
                <span>${charCount} chars</span>
                <span>·</span>
                <span>${formatRelativeTime(item.created_at)}</span>
                ${item.pinned ? "<span>· Pinned</span>" : ""}
              </div>
            </div>
            <div class="clip-actions">
              <button class="glass-btn sm pin-btn ${item.pinned ? "is-pinned" : ""}" data-clip-pin="${itemId}" title="${item.pinned ? "Unpin" : "Pin"}">${pinLabel}</button>
              <button class="glass-btn primary-btn sm" data-clip-copy="${itemId}">Copy</button>
              <button class="glass-btn subtle-btn sm" data-clip-del="${itemId}" title="Delete">✕</button>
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
      if (data.plugins) {
        $("tab-plugin-count").textContent = String(data.plugins.enabled ?? 0);
      }
      if (activeTab === "clipboard") {
        fetchClipboard();
      }
      if (activeTab === "plugins") {
        fetchPlugins();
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

  // Tab switching helper
  const TAB_ORDER = ["overview", "clipboard", "tools", "plugins"];

  function switchTab(target) {
    if (!TAB_ORDER.includes(target)) return;
    activeTab = target;
    document.querySelectorAll(".tab-btn").forEach((b) => {
      const isAct = b.getAttribute("data-tab") === target;
      b.classList.toggle("is-active", isAct);
      b.setAttribute("aria-selected", String(isAct));
    });
    TAB_ORDER.forEach((name) => {
      $(`panel-${name}`).classList.toggle("hidden", name !== target);
    });
    if (target === "clipboard") {
      fetchClipboard();
    }
    if (target === "plugins") {
      fetchPlugins();
    }
  }

  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.getAttribute("data-tab")));
  });

  // Header & Overview controls
  $("btn-refresh").addEventListener("click", () => {
    fetchStatus();
    if (activeTab === "clipboard") fetchClipboard();
    if (activeTab === "plugins") fetchPlugins();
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
      const res = await apiRequest(`/api/ports/${encodeURIComponent(pid)}/kill`, "POST");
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
        const res = await apiRequest(`/api/clipboard/${encodeURIComponent(id)}/copy`, "POST");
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
        const res = await apiRequest(`/api/clipboard/${encodeURIComponent(id)}/pin`, "POST");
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
        const res = await apiRequest(`/api/clipboard/${encodeURIComponent(id)}`, "DELETE");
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

  // --- Modular Plugins & Widgets ---
  function renderPomodoroWidget(plugin) {
    const st = plugin.state || {};
    const phaseLabel = st.phase === "break" ? "Break" : "Focus";
    const badgeClass = st.running ? "active-focus" : (st.phase === "break" ? "active-battery" : "");
    return `
      <section class="glass-card plugin-widget-card" data-plugin-card="pomodoro">
        <div class="card-head">
          <h2>${escapeHtml(plugin.icon || "🍅")} ${escapeHtml(plugin.name)}</h2>
          <span class="pill-tag ${badgeClass}">${phaseLabel}${st.running ? " · Running" : ""}</span>
        </div>
        <div class="pomodoro-clock">${escapeHtml(st.remaining_display || "25:00")}</div>
        <div class="progress-track">
          <div class="progress-fill cpu-fill" style="width:${Number(st.progress_percent || 0)}%"></div>
        </div>
        <div class="meta-text" style="display:flex;justify-content:space-between;">
          <span>${st.work_minutes || 25}m work / ${st.break_minutes || 5}m break</span>
          <span>Completed: ${st.completed_sessions || 0}</span>
        </div>
        <div class="pomodoro-controls">
          <button class="glass-btn primary-btn sm" data-plugin-id="pomodoro" data-plugin-action="${st.running ? "pause" : "start"}">
            ${st.running ? "⏸ Pause" : "▶ Start"}
          </button>
          <button class="glass-btn sm" data-plugin-id="pomodoro" data-plugin-action="reset">↺ Reset</button>
          <button class="glass-btn subtle-btn sm" data-plugin-id="pomodoro" data-plugin-action="switch_phase">
            ${st.phase === "break" ? "Focus" : "Break"}
          </button>
        </div>
      </section>
    `;
  }

  function renderOllamaWidget(plugin) {
    const st = plugin.state || {};
    const online = Boolean(st.online);
    const runningSet = new Set((st.running_models || []).map((m) => m.name));
    let bodyHtml = "";
    if (!online) {
      bodyHtml = `<div class="empty-state">${escapeHtml(st.message || "Ollama is offline.")}</div>`;
    } else if (!st.models || !st.models.length) {
      bodyHtml = `<div class="empty-state">Ollama is online, but no models are installed yet.</div>`;
    } else {
      bodyHtml = `<div class="ollama-models-list">${st.models
        .map((m) => {
          const isRun = runningSet.has(m.name);
          return `
            <div class="ollama-model-row ${isRun ? "is-running" : ""}">
              <div>
                <strong>${escapeHtml(m.name)}</strong>
                ${m.parameter_size ? `<span class="meta-text"> · ${escapeHtml(m.parameter_size)}</span>` : ""}
              </div>
              <span class="pill-tag ${isRun ? "active-battery" : ""}">${isRun ? "Loaded" : escapeHtml(m.size_display || "")}</span>
            </div>
          `;
        })
        .join("")}</div>`;
    }
    return `
      <section class="glass-card plugin-widget-card" data-plugin-card="ollama">
        <div class="card-head">
          <h2>${escapeHtml(plugin.icon || "🦙")} ${escapeHtml(plugin.name)}</h2>
          <div style="display:flex;align-items:center;gap:6px;">
            <span class="pill-tag ${online ? "active-battery" : "active-warn"}">${online ? "Online" : "Offline"}</span>
            <button class="glass-btn subtle-btn sm" data-plugin-id="ollama" data-plugin-action="refresh" title="Refresh Ollama">↻</button>
          </div>
        </div>
        <p class="meta-text">${escapeHtml(st.message || "")}</p>
        ${bodyHtml}
      </section>
    `;
  }

  function renderNotesWidget(plugin) {
    const st = plugin.state || {};
    const notes = st.notes || [];
    const listHtml = notes.length
      ? notes
          .map(
            (n) => `
          <div class="note-item ${n.done ? "is-done" : ""}">
            <label class="note-label">
              <input type="checkbox" data-note-toggle="${escapeHtml(n.id)}" ${n.done ? "checked" : ""} />
              <span class="note-text">${escapeHtml(n.text)}</span>
            </label>
            <button class="glass-btn subtle-btn sm" data-note-del="${escapeHtml(n.id)}" title="Delete note">✕</button>
          </div>
        `
          )
          .join("")
      : `<div class="empty-state">No scratchpad notes yet. Add a quick reminder above.</div>`;

    return `
      <section class="glass-card plugin-widget-card full-span" data-plugin-card="notes">
        <div class="card-head">
          <div>
            <h2>${escapeHtml(plugin.icon || "📝")} ${escapeHtml(plugin.name)}</h2>
            <span class="meta-text">${st.pending_count || 0} active · ${st.done_count || 0} done · ~/.winbar/notes.json</span>
          </div>
          <button class="glass-btn subtle-btn sm" data-plugin-id="notes" data-plugin-action="clear_done">Clear Done</button>
        </div>
        <form class="notes-add-row" id="notes-add-form">
          <input type="text" id="note-new-input" class="glass-input" placeholder="Jot down a quick note or Markdown task…" autocomplete="off" />
          <button type="submit" class="glass-btn primary-btn sm">Add</button>
        </form>
        <div class="notes-list">${listHtml}</div>
      </section>
    `;
  }

  function renderGenericPluginWidget(plugin) {
    const st = plugin.state || {};
    const entries = Object.entries(st);
    const kvHtml = entries.length
      ? `<div class="plugin-kv-list">${entries
          .map(
            ([k, v]) => `
            <div class="plugin-kv-row">
              <span class="meta-text">${escapeHtml(k)}</span>
              <strong>${escapeHtml(typeof v === "object" ? JSON.stringify(v) : String(v))}</strong>
            </div>
          `
          )
          .join("")}</div>`
      : `<div class="empty-state">Plugin active (no state keys).</div>`;
    return `
      <section class="glass-card plugin-widget-card" data-plugin-card="${escapeHtml(plugin.id)}">
        <div class="card-head">
          <h2>${escapeHtml(plugin.icon || "🧩")} ${escapeHtml(plugin.name)}</h2>
          <span class="pill-tag active-focus">v${escapeHtml(plugin.version || "1.0.0")}</span>
        </div>
        <p class="meta-text">${escapeHtml(plugin.description || "")}</p>
        ${kvHtml}
      </section>
    `;
  }

  function renderPlugins(data) {
    const plugins = data.plugins || [];
    const enabledPlugins = plugins.filter((p) => p.enabled);

    $("tab-plugin-count").textContent = String(enabledPlugins.length);
    $("plugins-enabled-badge").textContent = `${enabledPlugins.length} / ${plugins.length} Enabled`;
    if (data.plugins_dir) {
      $("plugins-dir-hint").textContent = `Custom plugins folder: ${data.plugins_dir}`;
    }

    const activeInput = document.activeElement;
    const isTypingNote = activeInput && activeInput.id === "note-new-input";
    const draftNoteText = isTypingNote ? activeInput.value : "";

    const widgetsGrid = $("plugins-widgets-grid");
    if (!enabledPlugins.length) {
      widgetsGrid.innerHTML = `<div class="glass-card full-span empty-state">All plugins are disabled. Toggle one below to show its widget.</div>`;
    } else {
      widgetsGrid.innerHTML = enabledPlugins
        .map((p) => {
          if (p.id === "pomodoro") return renderPomodoroWidget(p);
          if (p.id === "ollama") return renderOllamaWidget(p);
          if (p.id === "notes") return renderNotesWidget(p);
          return renderGenericPluginWidget(p);
        })
        .join("");
    }

    if (isTypingNote && $("note-new-input")) {
      $("note-new-input").value = draftNoteText;
      $("note-new-input").focus();
    }

    const manageList = $("plugins-manage-list");
    manageList.innerHTML = plugins
      .map(
        (p) => `
        <div class="plugin-manage-row">
          <div class="plugin-manage-info">
            <span class="plugin-icon">${escapeHtml(p.icon || "🧩")}</span>
            <div>
              <strong>${escapeHtml(p.name)}</strong>
              <span class="meta-text"> · v${escapeHtml(p.version)} ${p.builtin ? "(Built-in)" : "(Custom)"}</span>
              <p class="meta-text">${escapeHtml(p.description || "")}</p>
            </div>
          </div>
          <label class="glass-switch" aria-label="Toggle ${escapeHtml(p.name)}">
            <input type="checkbox" data-plugin-toggle="${escapeHtml(p.id)}" ${p.enabled ? "checked" : ""} />
            <span class="switch-slider"></span>
          </label>
        </div>
      `
      )
      .join("");
  }

  async function fetchPlugins() {
    try {
      const res = await fetch("/api/plugins");
      if (!res.ok) return;
      const data = await res.json();
      renderPlugins(data);
    } catch (_err) {
      // ignore transient errors
    }
  }

  $("plugins-widgets-grid").addEventListener("click", async (event) => {
    const actBtn = event.target.closest("[data-plugin-action]");
    if (actBtn) {
      const id = actBtn.getAttribute("data-plugin-id");
      const action = actBtn.getAttribute("data-plugin-action");
      try {
        const res = await apiRequest(`/api/plugins/${encodeURIComponent(id)}/action`, "POST", { action, payload: {} });
        showToast(res.message || "Action executed.");
        fetchPlugins();
      } catch (e) {
        showToast(e.message);
      }
      return;
    }

    const delNoteBtn = event.target.closest("[data-note-del]");
    if (delNoteBtn) {
      const noteId = delNoteBtn.getAttribute("data-note-del");
      try {
        const res = await apiRequest("/api/plugins/notes/action", "POST", {
          action: "delete",
          payload: { id: noteId },
        });
        showToast(res.message || "Deleted note.");
        fetchPlugins();
      } catch (e) {
        showToast(e.message);
      }
    }
  });

  $("plugins-widgets-grid").addEventListener("change", async (event) => {
    const cb = event.target.closest("[data-note-toggle]");
    if (!cb) return;
    const noteId = cb.getAttribute("data-note-toggle");
    try {
      await apiRequest("/api/plugins/notes/action", "POST", {
        action: "toggle",
        payload: { id: noteId },
      });
      fetchPlugins();
    } catch (e) {
      showToast(e.message);
    }
  });

  $("plugins-widgets-grid").addEventListener("submit", async (event) => {
    if (event.target.id !== "notes-add-form") return;
    event.preventDefault();
    const input = $("note-new-input");
    const text = (input ? input.value : "").trim();
    if (!text) return;
    try {
      const res = await apiRequest("/api/plugins/notes/action", "POST", {
        action: "add",
        payload: { text },
      });
      if (input) input.value = "";
      showToast(res.message || "Added note.");
      fetchPlugins();
    } catch (e) {
      showToast(e.message);
    }
  });

  $("plugins-manage-list").addEventListener("change", async (event) => {
    const toggle = event.target.closest("[data-plugin-toggle]");
    if (!toggle) return;
    const id = toggle.getAttribute("data-plugin-toggle");
    const enabled = toggle.checked;
    try {
      const res = await apiRequest(`/api/plugins/${encodeURIComponent(id)}/toggle`, "POST", { enabled });
      showToast(res.message || "Updated plugin.");
      fetchPlugins();
      fetchStatus();
    } catch (e) {
      showToast(e.message);
      toggle.checked = !enabled;
    }
  });

  // --- Voice-to-Action Command Bar (Web Speech API + Text Fallback) ---
  async function runVoiceCommand(transcript) {
    const text = (transcript || "").trim();
    if (!text) return;
    const feedback = $("voice-feedback");
    feedback.textContent = `Running: "${text}"…`;
    feedback.className = "voice-feedback";
    try {
      const res = await apiRequest("/api/voice/command", "POST", { transcript: text });
      feedback.textContent = `${res.ok ? "✓" : "⚠"} ${res.message || "Done."}`;
      feedback.className = "voice-feedback" + (res.ok ? "" : " is-error");
      showToast(res.message || "Command executed.");
      fetchStatus();
      if (activeTab === "plugins") fetchPlugins();
    } catch (e) {
      feedback.textContent = `⚠ ${e.message}`;
      feedback.className = "voice-feedback is-error";
      showToast(e.message);
    }
  }

  $("btn-voice-run").addEventListener("click", () => {
    runVoiceCommand($("voice-input").value);
  });

  $("voice-input").addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      runVoiceCommand($("voice-input").value);
    }
  });

  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  let recognition = null;
  let isListening = false;

  $("btn-voice-mic").addEventListener("click", () => {
    if (!SpeechRecognition) {
      showToast("Web Speech API unavailable in this browser — type your command in the bar!");
      $("voice-input").focus();
      return;
    }
    if (isListening && recognition) {
      recognition.stop();
      return;
    }
    recognition = new SpeechRecognition();
    recognition.lang = "en-US";
    recognition.interimResults = false;
    recognition.maxAlternatives = 1;

    recognition.onstart = () => {
      isListening = true;
      $("btn-voice-mic").classList.add("is-listening");
      $("voice-input").placeholder = "Listening… speak a WinBar command";
    };

    recognition.onresult = (event) => {
      const spoken = event.results[0][0].transcript;
      $("voice-input").value = spoken;
      runVoiceCommand(spoken);
    };

    recognition.onerror = (event) => {
      showToast(`Voice recognition error: ${event.error}`);
    };

    recognition.onend = () => {
      isListening = false;
      $("btn-voice-mic").classList.remove("is-listening");
      $("voice-input").placeholder = 'Speak or type: "kill port 3000", "focus mode on", "start pomodoro", "status"…';
    };

    recognition.start();
  });

  // --- Beginner-Friendly Quick Guide Modal ---
  const GUIDE_STORAGE_KEY = "winbar_guide_seen_v1";

  function openHelpModal() {
    const modal = $("help-modal");
    if (modal) modal.classList.remove("hidden");
  }

  function closeHelpModal() {
    const modal = $("help-modal");
    if (modal) modal.classList.add("hidden");
    try {
      localStorage.setItem(GUIDE_STORAGE_KEY, "1");
    } catch (_err) {
      // ignore storage restrictions
    }
  }

  if ($("btn-help")) {
    $("btn-help").addEventListener("click", () => {
      const modal = $("help-modal");
      if (modal && modal.classList.contains("hidden")) {
        openHelpModal();
      } else {
        closeHelpModal();
      }
    });
  }
  if ($("btn-help-close")) $("btn-help-close").addEventListener("click", closeHelpModal);
  if ($("btn-help-done")) $("btn-help-done").addEventListener("click", closeHelpModal);
  if ($("help-modal")) {
    $("help-modal").addEventListener("click", (event) => {
      if (event.target === $("help-modal")) closeHelpModal();
    });
  }

  try {
    if (!localStorage.getItem(GUIDE_STORAGE_KEY)) {
      openHelpModal();
    }
  } catch (_err) {
    // ignore storage restrictions
  }

  // --- Power-User Keyboard Ergonomics ---
  function isEditableTarget(el) {
    if (!el) return false;
    const tag = el.tagName;
    return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || el.isContentEditable;
  }

  document.addEventListener("keydown", (event) => {
    if (event.ctrlKey || event.altKey || event.metaKey) return;

    const modal = $("help-modal");
    const modalOpen = modal && !modal.classList.contains("hidden");

    if (event.key === "Escape") {
      if (modalOpen) {
        closeHelpModal();
        return;
      }
      const wslConfirm = $("wsl-confirm-bar");
      if (wslConfirm && !wslConfirm.classList.contains("hidden")) {
        wslConfirm.classList.add("hidden");
        return;
      }
      const clipSearch = $("clip-search");
      if (document.activeElement === clipSearch || (activeTab === "clipboard" && clipSearch && clipSearch.value)) {
        if (clipSearch) {
          clipSearch.value = "";
          clipSearch.blur();
          fetchClipboard();
        }
        return;
      }
      const voiceInput = $("voice-input");
      if (document.activeElement === voiceInput) {
        if (voiceInput.value) {
          voiceInput.value = "";
        } else {
          voiceInput.blur();
        }
        $("voice-feedback").classList.add("hidden");
      }
      return;
    }

    if (modalOpen || isEditableTarget(document.activeElement)) return;

    if (event.key === "/") {
      event.preventDefault();
      const voiceInput = $("voice-input");
      if (voiceInput) {
        voiceInput.focus();
        voiceInput.select();
      }
      return;
    }

    if (event.key === "?") {
      event.preventDefault();
      openHelpModal();
      return;
    }

    if (event.key >= "1" && event.key <= "4") {
      const idx = Number(event.key) - 1;
      if (TAB_ORDER[idx]) {
        event.preventDefault();
        switchTab(TAB_ORDER[idx]);
      }
    }
  });

  // Start live polling every 2 seconds
  fetchStatus();
  pollTimer = setInterval(fetchStatus, 2000);
  window.addEventListener("beforeunload", () => clearInterval(pollTimer));
})();
