/**
 * USB HID Sentinel Dashboard — Client Controller
 */

import {
  renderKeystrokeRateChart,
  renderSeverityChart,
  renderTimelineChart,
} from "/charts.js";

const POLL_INTERVAL_MS = 3000;
const THEME_STORAGE_KEY = "usb_hid_dashboard_theme";

const EVENT_TYPE_LABELS = {
  device_connected: "Device Connected",
  device_disconnected: "Device Disconnected",
  behavior_report: "Behavior Report",
};

const SEVERITY_LABELS = {
  info: "Info",
  low: "Low",
  medium: "Medium",
  high: "High",
};

const SEVERITY_ORDER = { info: 0, low: 1, medium: 2, high: 3 };

const OVERALL_STATUS_LABELS = {
  idle: { text: "No events recorded", cls: "severity-idle", hint: "No USB detection events are available yet" },
  normal: { text: "No suspicious activity observed", cls: "severity-info", hint: "No suspicious events in the recorded data. This is not a guarantee of device safety." },
  warning: { text: "Activity needs review", cls: "severity-medium", hint: "Behavioral indicators were observed in recorded events" },
  high: { text: "High severity detected", cls: "severity-high", hint: "The detection engine escalated correlated indicators" },
  error: { text: "Monitoring data unavailable", cls: "severity-high", hint: "The event data could not be read" },
};

const FILE_STATUS_LABELS = {
  ok: { text: "Available", cls: "severity-info" },
  missing: { text: "Source not found", cls: "severity-idle" },
  empty: { text: "No activity recorded yet", cls: "severity-idle" },
  partial_error: { text: "Some entries could not be read", cls: "severity-medium" },
  invalid_data: { text: "Activity data could not be read", cls: "severity-high" },
  read_error: { text: "Source could not be opened", cls: "severity-high" },
};

const state = {
  mode: "live", // "live" | "demo"
  activeView: "overview", // "overview" | "devices" | "events" | "monitor"
  theme: "light", // resolved theme: "light" | "dark"
  themePreference: "system", // "light" | "dark" | "system"
  pollingEnabled: true,
  pollTimer: null,
  loading: true,
  fetchError: null,
  lastCheckedAt: null,
  payload: null,
  liveDevices: null,
  deviceInventoryError: null,
  selectedKey: null,
  filters: {
    search: "",
    eventType: "all",
    severity: "all",
    timeRange: "all",
  },
};

const dom = {
  navItems: Array.from(document.querySelectorAll(".nav-item[data-view]")),
  navDevicesCount: document.getElementById("navDevicesCount"),
  navAlertsBadge: document.getElementById("navAlertsBadge"),

  modeBadge: document.getElementById("modeBadge"),
  connectionDot: document.getElementById("connectionDot"),
  connectionText: document.getElementById("connectionText"),
  themeSelect: document.getElementById("themeSelect"),
  toggleModeBtn: document.getElementById("toggleModeBtn"),
  togglePollingBtn: document.getElementById("togglePollingBtn"),
  refreshBtn: document.getElementById("refreshBtn"),

  bannerContainer: document.getElementById("bannerContainer"),
  lastCheckedText: document.getElementById("lastCheckedText"),

  viewOverview: document.getElementById("viewOverview"),
  viewDevices: document.getElementById("viewDevices"),
  viewMonitor: document.getElementById("viewMonitor"),
  eventsWorkspaceSection: document.getElementById("eventsWorkspaceSection"),
  eventsSectionTitle: document.getElementById("eventsSectionTitle"),
  currentPageLabel: document.getElementById("currentPageLabel"),

  overallStatusBadge: document.getElementById("overallStatusBadge"),
  overallStatusHint: document.getElementById("overallStatusHint"),
  totalEventsValue: document.getElementById("totalEventsValue"),
  eventBreakdownHint: document.getElementById("eventBreakdownHint"),
  connectedDevicesValue: document.getElementById("connectedDevicesValue"),
  connectedDevicesHint: document.getElementById("connectedDevicesHint"),
  alertsValue: document.getElementById("alertsValue"),
  alertsHint: document.getElementById("alertsHint"),

  keystrokeChartContainer: document.getElementById("keystrokeChartContainer"),
  keystrokeChartScope: document.getElementById("keystrokeChartScope"),
  keystrokeDemoTag: document.getElementById("keystrokeDemoTag"),
  severityChartContainer: document.getElementById("severityChartContainer"),
  timelineChartContainer: document.getElementById("timelineChartContainer"),
  timelineChartScope: document.getElementById("timelineChartScope"),

  devicesTableCount: document.getElementById("devicesTableCount"),
  devicesSourceNote: document.getElementById("devicesSourceNote"),
  devicesTableContainer: document.getElementById("devicesTableContainer"),

  monitorStatusPill: document.getElementById("monitorStatusPill"),
  monitorDetailsBody: document.getElementById("monitorDetailsBody"),
  monitorJsonSnapshot: document.getElementById("monitorJsonSnapshot"),

  eventsCountNote: document.getElementById("eventsCountNote"),
  resetFiltersBtn: document.getElementById("resetFiltersBtn"),
  searchInput: document.getElementById("searchInput"),
  eventTypeFilter: document.getElementById("eventTypeFilter"),
  severityFilter: document.getElementById("severityFilter"),
  timeRangeFilter: document.getElementById("timeRangeFilter"),

  eventsContainer: document.getElementById("eventsContainer"),
  detailLineBadge: document.getElementById("detailLineBadge"),
  detailContainer: document.getElementById("detailContainer"),
};

function escapeHtml(value) {
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function recordKey(item) {
  return `${item.line_number}::${item.event?.timestamp ?? ""}`;
}

function formatNullable(value, mono = true) {
  if (value === null || value === undefined || value === "") {
    return '<span class="val-null">Not available (null)</span>';
  }
  const cls = mono ? 'class="mono"' : "";
  return `<span ${cls}>${escapeHtml(value)}</span>`;
}

function formatTimestamp(isoString) {
  if (!isoString) {
    return { utc: "Not available", local: "Not available" };
  }
  const parsed = new Date(isoString);
  if (Number.isNaN(parsed.getTime())) {
    return { utc: String(isoString), local: "Invalid timestamp" };
  }
  const pad = (n) => String(n).padStart(2, "0");
  const utc =
    `${parsed.getUTCFullYear()}-${pad(parsed.getUTCMonth() + 1)}-${pad(parsed.getUTCDate())} ` +
    `${pad(parsed.getUTCHours())}:${pad(parsed.getUTCMinutes())}:${pad(parsed.getUTCSeconds())} UTC`;
  const local = parsed.toLocaleString("en-GB", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  });
  return { utc, local };
}

function formatDeviceId(device) {
  if (!device) {
    return { title: "Unavailable", path: null };
  }
  const vid = device.vendor_id || "—";
  const pid = device.product_id || "—";
  const idLabel =
    device.vendor_id || device.product_id ? `${vid}:${pid}` : "ID unavailable";
  return {
    title: idLabel,
    path: device.device_path || null,
  };
}

function getTimeCutoffMs(range) {
  const now = Date.now();
  if (range === "15m") return now - 15 * 60 * 1000;
  if (range === "1h") return now - 60 * 60 * 1000;
  if (range === "24h") return now - 24 * 60 * 60 * 1000;
  return null;
}

function matchesSearch(item, query) {
  if (!query) return true;
  const ev = item.event;
  const parts = [
    ev.timestamp,
    ev.event_type,
    ev.severity,
    ev.input_device,
    ev.device?.device_path,
    ev.device?.vendor_id,
    ev.device?.product_id,
    ev.behavior_summary?.connected_at,
    ev.behavior_summary?.keystroke_error,
  ];

  for (const ind of ev.indicators || []) {
    parts.push(ind.id, ind.category, ind.severity, ind.description);
    if (ind.evidence && typeof ind.evidence === "object") {
      parts.push(...Object.keys(ind.evidence), ...Object.values(ind.evidence));
    }
  }

  const haystack = parts
    .filter((v) => v !== null && v !== undefined)
    .join(" ")
    .toLowerCase();
  return haystack.includes(query);
}

function getFilteredRecords() {
  const events = state.payload?.events || [];
  const query = state.filters.search.trim().toLowerCase();
  const cutoffMs = getTimeCutoffMs(state.filters.timeRange);

  const filtered = events.filter((item) => {
    const ev = item.event;
    if (
      state.filters.eventType !== "all" &&
      ev.event_type !== state.filters.eventType
    ) {
      return false;
    }
    if (
      state.filters.severity !== "all" &&
      ev.severity !== state.filters.severity
    ) {
      return false;
    }
    if (cutoffMs !== null) {
      const ts = Date.parse(ev.timestamp || "");
      if (Number.isNaN(ts) || ts < cutoffMs) {
        return false;
      }
    }
    return matchesSearch(item, query);
  });

  return filtered.sort((a, b) => {
    const tA = Date.parse(a.event?.timestamp || "") || 0;
    const tB = Date.parse(b.event?.timestamp || "") || 0;
    if (tB !== tA) return tB - tA;
    return (b.line_number || 0) - (a.line_number || 0);
  });
}

function hasActiveFilters() {
  return (
    state.filters.search.trim() !== "" ||
    state.filters.eventType !== "all" ||
    state.filters.severity !== "all" ||
    state.filters.timeRange !== "all"
  );
}

function applyTheme(preference, persist = true) {
  state.themePreference = ["light", "dark", "system"].includes(preference) ? preference : "system";
  state.theme = state.themePreference === "system"
    ? (window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light")
    : state.themePreference;
  document.documentElement.setAttribute("data-theme", state.theme);
  document.documentElement.setAttribute("data-theme-preference", state.themePreference);
  if (dom.themeSelect) dom.themeSelect.value = state.themePreference;
  if (persist) {
    try {
      localStorage.setItem(THEME_STORAGE_KEY, state.themePreference);
    } catch {
      // Ignore storage unavailability.
    }
  }
}

function renderNavigation() {
  const pageLabels = {
    overview: "Overview",
    devices: "Connected devices",
    events: "Activity history",
    monitor: "Data source",
  };
  dom.currentPageLabel.textContent = pageLabels[state.activeView] || "Overview";
  for (const btn of dom.navItems) {
    const view = btn.getAttribute("data-view");
    const isCurrent = view === state.activeView;
    btn.classList.toggle("active", isCurrent);
    if (isCurrent) btn.setAttribute("aria-current", "page");
    else btn.removeAttribute("aria-current");
  }

  dom.viewOverview.classList.toggle("hidden", state.activeView !== "overview");
  dom.viewDevices.classList.toggle("hidden", state.activeView !== "devices");
  dom.viewMonitor.classList.toggle("hidden", state.activeView !== "monitor");

  const showEventsWorkspace =
    state.activeView === "overview" || state.activeView === "events";
  dom.eventsWorkspaceSection.classList.toggle("hidden", !showEventsWorkspace);
  dom.eventsSectionTitle.textContent =
    state.activeView === "events" ? "All activity" : "Recent activity";

  const stats = state.payload?.stats;
  const connectedCount = state.liveDevices?.supported
    ? (state.deviceInventoryError ? null : state.liveDevices.devices?.length ?? 0)
    : stats?.connected_devices_count ?? 0;
  const alertsCount = stats?.alerts_count ?? 0;

  dom.navDevicesCount.textContent = connectedCount === null ? "—" : String(connectedCount);
  dom.navDevicesCount.classList.toggle("hidden", connectedCount === 0 || connectedCount === null);

  dom.navAlertsBadge.textContent = String(alertsCount);
  dom.navAlertsBadge.classList.toggle("hidden", alertsCount === 0);
}

function renderTopControls() {
  const isDemo = state.mode === "demo";

  dom.modeBadge.textContent = isDemo ? "Demo data" : "Live data";
  dom.modeBadge.className = `badge ${isDemo ? "badge-demo" : "badge-live"}`;
  dom.toggleModeBtn.textContent = isDemo
    ? "Return to Live Mode"
    : "Load Demo Data";

  dom.togglePollingBtn.disabled = isDemo;
  dom.togglePollingBtn.setAttribute("aria-pressed", String(state.pollingEnabled));
  dom.togglePollingBtn.textContent = state.pollingEnabled
    ? "Pause Auto-Refresh"
    : "Resume Auto-Refresh";

  dom.connectionDot.className = "status-dot";
  if (state.fetchError) {
    dom.connectionDot.classList.add("error");
    dom.connectionText.textContent = "Connection unavailable";
  } else if (isDemo) {
    dom.connectionDot.classList.add("paused");
    dom.connectionText.textContent = "Showing demo data";
  } else if (state.pollingEnabled) {
    dom.connectionDot.classList.add("connected");
    dom.connectionText.textContent = "Dashboard connected";
  } else {
    dom.connectionDot.classList.add("paused");
    dom.connectionText.textContent = "Refresh paused";
  }

  dom.lastCheckedText.textContent = state.lastCheckedAt || "—";
}

function renderBanners() {
  const banners = [];
  const payload = state.payload;

  if (state.fetchError) {
    banners.push(`
      <div class="banner banner-error">
        <div class="banner-content">
          <strong>Unable to reach local dashboard server</strong>
          <span>${escapeHtml(state.fetchError)} — Verify that <code>app/server.py</code> is still running.</span>
        </div>
        <button type="button" class="btn btn-secondary btn-sm" data-action="retry-fetch">Retry</button>
      </div>
    `);
  }

  if (payload?.is_demo) {
    banners.push(`
      <div class="banner banner-demo">
        <div class="banner-content">
          <strong>DEMO DATA — Simulated Telemetry Active</strong>
          <span>These records are synthetic samples matching <code>OUTPUT_SCHEMA.md</code>, not live events from your host.</span>
        </div>
        <button type="button" class="btn btn-secondary btn-sm" data-action="switch-live">Return to Live Mode</button>
      </div>
    `);
  } else if (payload) {
    if (payload.status === "read_error") {
      banners.push(`
        <div class="banner banner-error">
          <div class="banner-content">
            <strong>Failed to read Detection Engine output file</strong>
            <span>${escapeHtml(payload.error_message || "Unknown filesystem error")}</span>
          </div>
          <button type="button" class="btn btn-secondary btn-sm" data-action="retry-fetch">Retry</button>
        </div>
      `);
    } else if (payload.status === "invalid_data") {
      banners.push(`
        <div class="banner banner-error">
          <div class="banner-content">
            <strong>No valid JSONL records found</strong>
            <span>Detected ${payload.invalid_line_count} invalid line(s); none matched the DetectionResult schema.</span>
          </div>
        </div>
      `);
    } else if (payload.status === "partial_error") {
      const lastNote = payload.last_line_incomplete
        ? " (the final line appears incomplete and may still be flushing)"
        : "";
      const samples = (payload.invalid_lines || [])
        .slice(0, 3)
        .map(
          (l) =>
            `<li>Line ${l.line_number}: ${escapeHtml(l.reason)} — <code>${escapeHtml(l.preview)}</code></li>`
        )
        .join("");

      banners.push(`
        <div class="banner banner-warning">
          <div class="banner-content">
            <strong>Skipped ${payload.invalid_line_count} invalid JSONL line(s)${lastNote}</strong>
            <span>All valid historical records were loaded safely without interruption.</span>
            ${samples ? `<ul class="banner-details">${samples}</ul>` : ""}
          </div>
        </div>
      `);
    }
  }

  dom.bannerContainer.innerHTML = banners.join("");
}

function renderSummary() {
  const payload = state.payload;
  const stats = payload?.stats;

  if (!payload || state.loading) {
    dom.overallStatusBadge.textContent = "Loading...";
    dom.overallStatusBadge.className = "severity-pill severity-idle";
    dom.overallStatusHint.textContent = "Inspecting data source";
    dom.totalEventsValue.textContent = "—";
    dom.eventBreakdownHint.textContent = "—";
    dom.connectedDevicesValue.textContent = "—";
    dom.connectedDevicesHint.textContent = "—";
    dom.alertsValue.textContent = "—";
    dom.alertsHint.textContent = "—";
    return;
  }

  const sourceUnavailable = ["missing", "empty", "read_error", "invalid_data"].includes(payload.status);
  const statusKey =
    state.fetchError || sourceUnavailable
      ? "error"
      : stats?.overall_status || "idle";
  const statusMeta = { ...(OVERALL_STATUS_LABELS[statusKey] || OVERALL_STATUS_LABELS.idle) };
  if (!state.fetchError && payload.status === "missing") {
    statusMeta.text = "Event source not found";
    statusMeta.hint = "The dashboard cannot confirm monitoring activity until the event file appears.";
    statusMeta.cls = "severity-medium";
  } else if (!state.fetchError && payload.status === "empty") {
    statusMeta.text = "No events received";
    statusMeta.hint = "The event source is empty; monitoring activity cannot be confirmed.";
    statusMeta.cls = "severity-idle";
  }

  dom.overallStatusBadge.textContent = statusMeta.text;
  dom.overallStatusBadge.className = `severity-pill ${statusMeta.cls}`;
  const statusCard = dom.overallStatusBadge.closest(".summary-card-status");
  if (statusCard) {
    statusCard.classList.remove("status-idle", "status-normal", "status-warning", "status-high", "status-error");
    statusCard.classList.add(`status-${statusKey}`);
  }
  dom.overallStatusHint.textContent = statusMeta.hint;

  const et = stats.event_type_counts || {};
  const sev = stats.severity_counts || {};
  const connectedCount = state.liveDevices?.supported
    ? (state.deviceInventoryError ? null : state.liveDevices.devices?.length ?? 0)
    : stats.connected_devices_count ?? 0;
  dom.totalEventsValue.textContent = String(stats.total_events ?? 0);
  dom.eventBreakdownHint.textContent =
    `Connected: ${et.device_connected ?? 0} · Disconnected: ${et.device_disconnected ?? 0} · Reports: ${et.behavior_report ?? 0}`;

  if (state.liveDevices?.supported) {
    dom.connectedDevicesValue.textContent = state.deviceInventoryError ? "—" : String(connectedCount ?? 0);
    dom.connectedDevicesHint.textContent = state.deviceInventoryError
      ? "Windows USB inventory is unavailable; current device count is unknown"
      : "Current USB devices reported by Windows; not a security assessment";
  } else {
    dom.connectedDevicesValue.textContent = String(stats.connected_devices_count ?? 0);
    dom.connectedDevicesHint.textContent =
      stats.connected_devices_count > 0
        ? "Derived from connect/disconnect events"
        : "No devices currently marked connected in recorded events";
  }

  dom.alertsValue.textContent = String(stats.alerts_count ?? 0);
  dom.alertsHint.textContent =
    `High: ${sev.high ?? 0} · Medium: ${sev.medium ?? 0} · Low: ${sev.low ?? 0}`;
}

function buildDeviceHistory() {
  const map = new Map();
  for (const item of state.payload?.events || []) {
    const ev = item.event;
    const dev = ev.device;
    if (!dev || !dev.device_path) continue;
    const path = dev.device_path;

    if (!map.has(path)) {
      map.set(path, {
        device_path: path,
        vendor_id: dev.vendor_id ?? null,
        product_id: dev.product_id ?? null,
        state: "disconnected",
        input_device: null,
        last_seen_utc: ev.timestamp,
        highest_severity: ev.severity || "info",
        event_count: 0,
      });
    }

    const entry = map.get(path);
    entry.event_count += 1;
    entry.last_seen_utc = ev.timestamp;
    if (dev.vendor_id) entry.vendor_id = dev.vendor_id;
    if (dev.product_id) entry.product_id = dev.product_id;

    if (ev.event_type === "device_connected") {
      entry.state = "connected";
    } else if (ev.event_type === "device_disconnected") {
      entry.state = "disconnected";
    }
    if (ev.input_device) {
      entry.input_device = ev.input_device;
    }
    if (
      (SEVERITY_ORDER[ev.severity] ?? 0) >
      (SEVERITY_ORDER[entry.highest_severity] ?? 0)
    ) {
      entry.highest_severity = ev.severity;
    }
  }
  return Array.from(map.values()).reverse();
}

function renderDevicesView() {
  const devices = buildDeviceHistory();
  if (state.liveDevices?.supported && !state.deviceInventoryError) {
    const liveDevices = (state.liveDevices.devices || []).map((device) => ({
      device_path: device.device_path,
      vendor_id: device.vendor_id,
      product_id: device.product_id,
      display_name: device.display_name,
      device_type: device.device_type,
      state: "connected",
      input_device: null,
      last_seen_utc: null,
      event_count: null,
      highest_severity: null,
      source: "windows_pnp",
    }));
    const livePaths = new Set(liveDevices.map((device) => device.device_path));
    devices.splice(0, devices.length, ...liveDevices, ...devices.filter((device) => !livePaths.has(device.device_path)));
    dom.devicesSourceNote.textContent = "Current Windows inventory · not a security assessment";
  } else if (state.liveDevices?.supported && state.deviceInventoryError) {
    dom.devicesSourceNote.textContent = "Windows inventory unavailable · showing recorded devices.";
  } else {
    dom.devicesSourceNote.textContent = "Devices recorded by the detection service.";
  }
  dom.devicesTableCount.textContent = `${devices.length} device(s)`;

  if (state.loading) {
    dom.devicesTableContainer.innerHTML =
      '<div class="state-box">Loading observed devices...</div>';
    return;
  }

  if (devices.length === 0) {
    const windowsInventory = state.liveDevices?.supported;
    if (windowsInventory && state.deviceInventoryError) {
      dom.devicesTableContainer.innerHTML = `
        <div class="state-box">
          <h3>Windows couldn't read the USB inventory</h3>
          <p>The device query failed, so this page can't confirm which USB devices are connected.</p>
          <details class="raw-json-details"><summary>View diagnostic details</summary><p>${escapeHtml(state.deviceInventoryError)}</p></details>
        </div>
      `;
      return;
    }
    dom.devicesTableContainer.innerHTML = `
      <div class="state-box">
        <h3>${windowsInventory ? "No connected USB devices found" : "No USB devices observed yet"}</h3>
        <p>${windowsInventory ? "Windows did not report any currently connected USB devices." : "Devices will appear here as soon as the Detection Engine records connection or behavior events."}</p>
      </div>
    `;
    return;
  }

  const rows = devices
    .map((dev) => {
      const idText =
        dev.vendor_id || dev.product_id
          ? `${dev.vendor_id || "—"}:${dev.product_id || "—"}`
          : "ID unavailable";
      const time = dev.last_seen_utc ? formatTimestamp(dev.last_seen_utc) : null;
      const isConnected = dev.state === "connected";
      return `
        <tr class="event-row" data-filter-device="${escapeHtml(dev.device_path)}">
          <td>
            <div class="cell-primary">${escapeHtml(dev.display_name || idText)}</div>
            <div class="cell-secondary mono">${escapeHtml(idText)}</div>
            <div class="cell-secondary mono">${escapeHtml(dev.device_path)}</div>
          </td>
          <td>${escapeHtml(dev.device_type || dev.input_device || "Not reported")}</td>
          <td>
            <span class="severity-pill ${isConnected ? "severity-info" : "severity-idle"}">
              ${isConnected ? "Connected" : "Disconnected"}
            </span>
          </td>
          <td>
            ${time ? `<div class="mono">${escapeHtml(time.local)}</div><div class="cell-secondary mono">${escapeHtml(time.utc)}</div>` : '<div class="cell-secondary">Present now</div>'}
          </td>
          <td class="mono">${dev.event_count ?? "—"}</td>
          <td>
            ${dev.highest_severity
              ? `<span class="severity-pill severity-${escapeHtml(dev.highest_severity)}">${escapeHtml(SEVERITY_LABELS[dev.highest_severity] || dev.highest_severity)}</span>`
              : '<span class="severity-pill severity-idle">Not assessed</span>'}
          </td>
        </tr>
      `;
    })
    .join("");

  dom.devicesTableContainer.innerHTML = `
    <table class="events-table">
      <thead>
        <tr>
          <th>Device &amp; USB ID</th>
          <th>Type / interface</th>
          <th>State</th>
          <th>Last Seen</th>
          <th>Events</th>
          <th>Highest Severity</th>
        </tr>
      </thead>
      <tbody>${rows}</tbody>
    </table>
  `;
}

function renderMonitorView() {
  const payload = state.payload;
  if (!payload) {
    dom.monitorStatusPill.textContent = "Checking...";
    dom.monitorStatusPill.className = "severity-pill severity-idle";
    dom.monitorDetailsBody.innerHTML =
      '<div class="state-box state-box-muted">Waiting for local server response...</div>';
    dom.monitorJsonSnapshot.textContent = "{}";
    return;
  }

  const meta = FILE_STATUS_LABELS[payload.status] || {
    text: payload.status,
    cls: "severity-idle",
  };
  dom.monitorStatusPill.textContent = payload.is_demo ? "Demo Mode" : meta.text;
  dom.monitorStatusPill.className = `severity-pill ${payload.is_demo ? "severity-medium" : meta.cls}`;

  const src = payload.source || {};
  dom.monitorDetailsBody.innerHTML = `
    <div class="kv-grid">
      <div class="kv-item">
        <div class="kv-key">Source Mode</div>
        <div class="kv-val">${payload.is_demo ? "Synthetic Demo (demo)" : "Live Engine JSONL (live_file)"}</div>
      </div>
      <div class="kv-item">
        <div class="kv-key">File Readability</div>
        <div class="kv-val">${src.readable ? "Readable" : "Missing / Unreadable"}</div>
      </div>
      <div class="kv-item full-width">
        <div class="kv-key">Resolved Source Path</div>
        <div class="kv-val">${formatNullable(src.path)}</div>
      </div>
      <div class="kv-item">
        <div class="kv-key">File Size (Bytes)</div>
        <div class="kv-val">${formatNullable(src.file_size_bytes)}</div>
      </div>
      <div class="kv-item">
        <div class="kv-key">Last Modified (UTC)</div>
        <div class="kv-val">${formatNullable(src.modified_at_utc)}</div>
      </div>
      <div class="kv-item">
        <div class="kv-key">Invalid Lines</div>
        <div class="kv-val mono">${payload.invalid_line_count ?? 0}</div>
      </div>
      <div class="kv-item">
        <div class="kv-key">Incomplete Final Line</div>
        <div class="kv-val">${payload.last_line_incomplete ? "Yes (tolerated safely)" : "No"}</div>
      </div>
    </div>
  `;

  const snapshot = {
    status: payload.status,
    is_demo: payload.is_demo,
    source: payload.source,
    invalid_line_count: payload.invalid_line_count,
    last_line_incomplete: payload.last_line_incomplete,
    stats: {
      overall_status: payload.stats?.overall_status,
      total_events: payload.stats?.total_events,
      connected_devices_count: payload.stats?.connected_devices_count,
      alerts_count: payload.stats?.alerts_count,
      severity_counts: payload.stats?.severity_counts,
    },
  };
  dom.monitorJsonSnapshot.textContent = JSON.stringify(snapshot, null, 2);
}

function summarizeRowQuickly(event) {
  if (event.event_type === "behavior_report" && event.behavior_summary) {
    const bs = event.behavior_summary;
    const parts = [];
    if (bs.estimated_wpm !== null && bs.estimated_wpm !== undefined) {
      parts.push(`${bs.estimated_wpm} WPM`);
    }
    if (bs.total_keys !== null && bs.total_keys !== undefined) {
      parts.push(`${bs.total_keys} keys`);
    }
    if (bs.keystroke_error) {
      parts.push(`Analysis error: ${bs.keystroke_error}`);
    }
    const indCount = (event.indicators || []).length;
    if (indCount > 0) {
      parts.push(`${indCount} indicator(s)`);
    }
    return parts.length ? parts.join(" · ") : "Completed behavior session";
  }

  const indCount = (event.indicators || []).length;
  if (indCount > 0) {
    return (event.indicators || []).map((i) => i.id).join(", ");
  }
  return event.event_type === "device_disconnected"
    ? "USB device disconnected"
    : "USB device event";
}

function renderEventsTable(filteredRecords) {
  const totalCount = state.payload?.events?.length ?? 0;
  dom.eventsCountNote.textContent =
    filteredRecords.length === totalCount
      ? `${totalCount} event(s)`
      : `Showing ${filteredRecords.length} of ${totalCount} event(s)`;

  dom.resetFiltersBtn.classList.toggle("hidden", !hasActiveFilters());

  if (state.loading) {
    dom.eventsContainer.innerHTML =
      '<div class="state-box">Loading monitoring data...</div>';
    return;
  }

  if (state.fetchError && !state.payload) {
    dom.eventsContainer.innerHTML = `
      <div class="state-box">
        <h3>Unable to reach server</h3>
        <p>${escapeHtml(state.fetchError)}</p>
      </div>
    `;
    return;
  }

  const status = state.payload?.status;
  if (status === "missing" && !state.payload?.is_demo) {
    dom.eventsContainer.innerHTML = `
      <div class="state-box">
        <h3>No detection events yet</h3>
        <p>
          The output file <code>detection_results.jsonl</code> does not exist yet.
          The Detection Engine creates it lazily upon its first recorded event.
        </p>
        <button type="button" class="btn btn-primary" data-action="switch-demo">
          Load Demo Data
        </button>
      </div>
    `;
    return;
  }

  if (status === "empty" && !state.payload?.is_demo) {
    dom.eventsContainer.innerHTML = `
      <div class="state-box">
        <h3>Output file exists with no events yet</h3>
        <p>Waiting for the Detection Engine to append its first JSONL record.</p>
        <button type="button" class="btn btn-primary" data-action="switch-demo">
          Load Demo Data
        </button>
      </div>
    `;
    return;
  }

  if (status === "read_error" || status === "invalid_data") {
    dom.eventsContainer.innerHTML = `
      <div class="state-box">
        <h3>Unable to display events</h3>
        <p>${escapeHtml(state.payload.error_message || "The file contains no valid JSONL records.")}</p>
      </div>
    `;
    return;
  }

  if (filteredRecords.length === 0) {
    dom.eventsContainer.innerHTML = `
      <div class="state-box">
        <h3>No matching events</h3>
        <p>Try widening the time range or clearing active filters.</p>
        <button type="button" class="btn btn-secondary btn-sm" data-action="reset-filters">
          Reset Filters
        </button>
      </div>
    `;
    return;
  }

  const rowsHtml = filteredRecords
    .map((item) => {
      const ev = item.event;
      const key = recordKey(item);
      const isSelected = state.selectedKey === key;
      const time = formatTimestamp(ev.timestamp);
      const dev = formatDeviceId(ev.device);
      const typeLabel = EVENT_TYPE_LABELS[ev.event_type] || ev.event_type;
      const sevLabel = SEVERITY_LABELS[ev.severity] || ev.severity;
      const quickSummary = summarizeRowQuickly(ev);

      return `
        <tr
          class="event-row ${isSelected ? "selected" : ""}"
          tabindex="0"
          data-record-key="${escapeHtml(key)}"
          aria-selected="${isSelected ? "true" : "false"}"
        >
          <td>
            <div class="cell-primary mono">${escapeHtml(time.local)}</div>
            <div class="cell-secondary mono">${escapeHtml(time.utc)}</div>
          </td>
          <td>
            <div class="cell-primary">${escapeHtml(typeLabel)}</div>
            <div class="cell-secondary mono">${escapeHtml(ev.event_type)}</div>
          </td>
          <td>
            <div class="cell-primary mono">${escapeHtml(dev.title)}</div>
            <div class="cell-secondary mono">${dev.path ? escapeHtml(dev.path) : "Path unavailable"}</div>
          </td>
          <td>
            <div>${escapeHtml(quickSummary)}</div>
            ${ev.input_device ? `<div class="cell-secondary mono">${escapeHtml(ev.input_device)}</div>` : ""}
          </td>
          <td>
            <span class="severity-pill severity-${escapeHtml(ev.severity)}">${escapeHtml(sevLabel)}</span>
          </td>
        </tr>
      `;
    })
    .join("");

  dom.eventsContainer.innerHTML = `
    <table class="events-table">
      <thead>
        <tr>
          <th>Time</th>
          <th>Event Type</th>
          <th>Device</th>
          <th>Summary / Indicators</th>
          <th>Severity</th>
        </tr>
      </thead>
      <tbody>${rowsHtml}</tbody>
    </table>
  `;
}

function renderDetailPanel(filteredRecords) {
  const previousRawJson = dom.detailContainer.querySelector(".raw-json-details");
  const previousRawJsonOpen = Boolean(previousRawJson?.open);
  const previousRawJsonKey = previousRawJson?.dataset.recordKey;
  const allRecords = state.payload?.events || [];
  let selectedItem =
    allRecords.find((item) => recordKey(item) === state.selectedKey) || null;

  if (!selectedItem && filteredRecords.length > 0) {
    selectedItem = filteredRecords[0];
    state.selectedKey = recordKey(selectedItem);
  }

  if (!selectedItem) {
    dom.detailLineBadge.textContent = "No event selected";
    dom.detailContainer.innerHTML = `
      <div class="state-box state-box-muted">
        Select an event row to inspect device identity, matched indicators, evidence, and behavior summary.
      </div>
    `;
    return;
  }

  const ev = selectedItem.event;
  const time = formatTimestamp(ev.timestamp);
  const typeLabel = EVENT_TYPE_LABELS[ev.event_type] || ev.event_type;
  const sevLabel = SEVERITY_LABELS[ev.severity] || ev.severity;

  dom.detailLineBadge.textContent = `JSONL line #${selectedItem.line_number}`;

  const dev = ev.device;
  const deviceHtml = `
    <div class="detail-section">
      <h3>Device Identity &amp; Input Node</h3>
      <div class="kv-grid">
        <div class="kv-item">
          <div class="kv-key">Vendor ID</div>
          <div class="kv-val">${formatNullable(dev?.vendor_id)}</div>
        </div>
        <div class="kv-item">
          <div class="kv-key">Product ID</div>
          <div class="kv-val">${formatNullable(dev?.product_id)}</div>
        </div>
        <div class="kv-item full-width">
          <div class="kv-key">sysfs Device Path (device_path)</div>
          <div class="kv-val">${formatNullable(dev?.device_path)}</div>
        </div>
        <div class="kv-item full-width">
          <div class="kv-key">evdev Input Node (input_device)</div>
          <div class="kv-val">${formatNullable(ev.input_device)}</div>
        </div>
      </div>
    </div>
  `;

  const indicators = ev.indicators || [];
  let indicatorsHtml;
  if (indicators.length === 0) {
    indicatorsHtml = `
      <div class="detail-section">
        <h3>Indicators &amp; Evidence (0)</h3>
        <div class="kv-item">
          <span class="val-null">No indicators recorded for this event.</span>
        </div>
      </div>
    `;
  } else {
    const cards = indicators
      .map((ind) => {
        const evidenceEntries = Object.entries(ind.evidence || {});
        const evidenceTags = evidenceEntries.length
          ? evidenceEntries
              .map(
                ([k, v]) =>
                  `<span class="evidence-tag mono">${escapeHtml(k)}: ${escapeHtml(v === null ? "null" : String(v))}</span>`
              )
              .join("")
          : '<span class="val-null">No evidence fields</span>';

        return `
          <div class="indicator-card">
            <div class="indicator-top">
              <span class="mono cell-primary">${escapeHtml(ind.id)}</span>
              <div class="indicator-meta">
                <span class="evidence-tag mono">${escapeHtml(ind.category)}</span>
                <span class="severity-pill severity-${escapeHtml(ind.severity)}">${escapeHtml(SEVERITY_LABELS[ind.severity] || ind.severity)}</span>
              </div>
            </div>
            <p class="indicator-desc">${escapeHtml(ind.description)}</p>
            <div class="evidence-grid">${evidenceTags}</div>
          </div>
        `;
      })
      .join("");

    indicatorsHtml = `
      <div class="detail-section">
        <h3>Indicators &amp; Evidence (${indicators.length})</h3>
        <div class="indicator-list">${cards}</div>
      </div>
    `;
  }

  const bs = ev.behavior_summary;
  let behaviorHtml;
  if (!bs) {
    behaviorHtml = `
      <div class="detail-section">
        <h3>Behavior Summary</h3>
        <div class="kv-item">
          <span class="val-null">Not available for this event type (populated only on behavior_report after the session window completes).</span>
        </div>
      </div>
    `;
  } else {
    behaviorHtml = `
      <div class="detail-section">
        <h3>Behavior Summary (Session Window)</h3>
        <div class="kv-grid">
          <div class="kv-item">
            <div class="kv-key">Session Start (local, no TZ)</div>
            <div class="kv-val">${formatNullable(bs.connected_at)}</div>
          </div>
          <div class="kv-item">
            <div class="kv-key">Elapsed Duration (min)</div>
            <div class="kv-val">${formatNullable(bs.duration_minutes)}</div>
          </div>
          <div class="kv-item">
            <div class="kv-key">Total Keystrokes</div>
            <div class="kv-val">${formatNullable(bs.total_keys)}</div>
          </div>
          <div class="kv-item">
            <div class="kv-key">Estimated WPM</div>
            <div class="kv-val">${formatNullable(bs.estimated_wpm)}</div>
          </div>
          <div class="kv-item">
            <div class="kv-key">Network Tool Events</div>
            <div class="kv-val">${formatNullable(bs.network_events)}</div>
          </div>
          <div class="kv-item">
            <div class="kv-key">Permission Events</div>
            <div class="kv-val">${formatNullable(bs.permission_events)}</div>
          </div>
          <div class="kv-item">
            <div class="kv-key">Process Events</div>
            <div class="kv-val">${formatNullable(bs.process_events)}</div>
          </div>
          <div class="kv-item">
            <div class="kv-key">Keystroke Error</div>
            <div class="kv-val">${formatNullable(bs.keystroke_error, false)}</div>
          </div>
        </div>
      </div>
    `;
  }

  dom.detailContainer.innerHTML = `
    <div class="detail-header-block">
      <div class="detail-title-row">
        <strong>${escapeHtml(typeLabel)} (<span class="mono">${escapeHtml(ev.event_type)}</span>)</strong>
        <span class="severity-pill severity-${escapeHtml(ev.severity)}">${escapeHtml(sevLabel)}</span>
      </div>
      <div class="cell-secondary">
        Local: <span class="mono">${escapeHtml(time.local)}</span> · UTC: <span class="mono">${escapeHtml(time.utc)}</span>
      </div>
    </div>
    ${deviceHtml}
    ${indicatorsHtml}
    ${behaviorHtml}
    <details class="raw-json-details" data-record-key="${escapeHtml(recordKey(selectedItem))}"${previousRawJsonOpen && previousRawJsonKey === recordKey(selectedItem) ? " open" : ""}>
      <summary>View raw DetectionResult JSON</summary>
      <pre class="raw-json-pre mono">${escapeHtml(JSON.stringify(ev, null, 2))}</pre>
    </details>
  `;
}

function renderAll() {
  renderNavigation();
  renderTopControls();
  renderBanners();
  renderSummary();
  renderDevicesView();
  renderMonitorView();

  const filtered = getFilteredRecords();
  dom.keystrokeDemoTag.classList.toggle("hidden", !state.payload?.is_demo);
  renderKeystrokeRateChart(
    dom.keystrokeChartContainer,
    dom.keystrokeChartScope,
    filtered
  );
  renderSeverityChart(dom.severityChartContainer, filtered);
  renderTimelineChart(dom.timelineChartContainer, dom.timelineChartScope, filtered);
  renderEventsTable(filtered);
  renderDetailPanel(filtered);
}

async function fetchData() {
  const endpoint = state.mode === "demo" ? "/api/demo" : "/api/events";
  try {
    const response = await fetch(endpoint, { cache: "no-store" });
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }
    const data = await response.json();
    state.payload = data;
    state.fetchError = null;
    if (state.mode === "live") {
      await fetchLiveDeviceInventory();
    } else {
      state.liveDevices = null;
      state.deviceInventoryError = null;
    }
  } catch (err) {
    state.fetchError = err?.message || "Connection error";
  } finally {
    state.loading = false;
    state.lastCheckedAt = new Date().toLocaleTimeString("en-GB", { hour12: false });
    renderAll();
  }
}

async function fetchLiveDeviceInventory() {
  try {
    const response = await fetch("/api/devices", { cache: "no-store" });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.error || `HTTP ${response.status}`);
    }
    state.liveDevices = data;
    state.deviceInventoryError = null;
  } catch (err) {
    state.liveDevices = { supported: true, devices: [] };
    state.deviceInventoryError = err?.message || "The device list could not be loaded.";
  }
}

function restartPolling() {
  if (state.pollTimer) {
    clearInterval(state.pollTimer);
    state.pollTimer = null;
  }
  if (state.pollingEnabled && state.mode === "live") {
    state.pollTimer = setInterval(fetchData, POLL_INTERVAL_MS);
  }
}

function switchMode(targetMode) {
  state.mode = targetMode;
  state.selectedKey = null;
  state.loading = true;
  renderAll();
  restartPolling();
  fetchData();
}

function resetFilters() {
  state.filters = {
    search: "",
    eventType: "all",
    severity: "all",
    timeRange: "all",
  };
  dom.searchInput.value = "";
  dom.eventTypeFilter.value = "all";
  dom.severityFilter.value = "all";
  dom.timeRangeFilter.value = "all";
  renderAll();
}

function bindEvents() {
  for (const btn of dom.navItems) {
    btn.addEventListener("click", () => {
      state.activeView = btn.getAttribute("data-view") || "overview";
      renderNavigation();
    });
  }

  dom.themeSelect.addEventListener("change", (event) => applyTheme(event.target.value));

  dom.toggleModeBtn.addEventListener("click", () => {
    switchMode(state.mode === "live" ? "demo" : "live");
  });

  dom.togglePollingBtn.addEventListener("click", () => {
    state.pollingEnabled = !state.pollingEnabled;
    renderTopControls();
    restartPolling();
  });

  dom.refreshBtn.addEventListener("click", () => {
    fetchData();
  });

  dom.resetFiltersBtn.addEventListener("click", resetFilters);

  dom.searchInput.addEventListener("input", (e) => {
    state.filters.search = e.target.value;
    renderAll();
  });

  dom.eventTypeFilter.addEventListener("change", (e) => {
    state.filters.eventType = e.target.value;
    renderAll();
  });

  dom.severityFilter.addEventListener("change", (e) => {
    state.filters.severity = e.target.value;
    renderAll();
  });

  dom.timeRangeFilter.addEventListener("change", (e) => {
    state.filters.timeRange = e.target.value;
    renderAll();
  });

  dom.devicesTableContainer.addEventListener("click", (e) => {
    const row = e.target.closest("tr[data-filter-device]");
    if (!row) return;
    const devicePath = row.getAttribute("data-filter-device") || "";
    state.filters.search = devicePath;
    dom.searchInput.value = devicePath;
    state.activeView = "events";
    renderAll();
  });

  dom.eventsContainer.addEventListener("click", (e) => {
    const actionBtn = e.target.closest("[data-action]");
    if (actionBtn) {
      const action = actionBtn.getAttribute("data-action");
      if (action === "switch-demo") switchMode("demo");
      if (action === "reset-filters") resetFilters();
      return;
    }

    const row = e.target.closest("tr[data-record-key]");
    if (!row) return;
    state.selectedKey = row.getAttribute("data-record-key");
    renderAll();
  });

  dom.eventsContainer.addEventListener("keydown", (e) => {
    if (e.key !== "Enter" && e.key !== " ") return;
    const row = e.target.closest("tr[data-record-key]");
    if (!row) return;
    e.preventDefault();
    state.selectedKey = row.getAttribute("data-record-key");
    renderAll();
  });

  dom.bannerContainer.addEventListener("click", (e) => {
    const actionBtn = e.target.closest("[data-action]");
    if (!actionBtn) return;
    const action = actionBtn.getAttribute("data-action");
    if (action === "switch-live") switchMode("live");
    if (action === "retry-fetch") fetchData();
  });
}

let savedTheme = "system";
try {
  savedTheme = localStorage.getItem(THEME_STORAGE_KEY) || "system";
} catch {
  savedTheme = "light";
}
applyTheme(savedTheme, false);
window.matchMedia?.("(prefers-color-scheme: dark)").addEventListener?.("change", () => {
  if (state.themePreference === "system") applyTheme("system", false);
});
bindEvents();
renderAll();
restartPolling();
fetchData();
