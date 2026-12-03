/**
 * Lightweight SVG & HTML chart renderers driven strictly by observed events.
 */

const SEVERITY_META = [
  { key: "high", label: "High", color: "var(--color-danger)", fillClass: "sev-fill-high" },
  { key: "medium", label: "Medium", color: "var(--color-warning)", fillClass: "sev-fill-medium" },
  { key: "low", label: "Low", color: "var(--color-information)", fillClass: "sev-fill-low" },
  { key: "info", label: "Info", color: "var(--color-success)", fillClass: "sev-fill-info" },
];

function escapeHtml(text) {
  return String(text)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

/**
 * Render proportional severity distribution bars for the active event list.
 */
export function renderSeverityChart(container, records) {
  if (!records || records.length === 0) {
    container.innerHTML =
      '<div class="state-box state-box-muted">No events available to display severity distribution.</div>';
    return;
  }

  const counts = { high: 0, medium: 0, low: 0, info: 0 };
  for (const item of records) {
    const sev = item?.event?.severity;
    if (Object.prototype.hasOwnProperty.call(counts, sev)) {
      counts[sev] += 1;
    }
  }

  const total = records.length;
  const rowsHtml = SEVERITY_META.map((meta) => {
    const count = counts[meta.key];
    const pct = total > 0 ? Math.round((count / total) * 100) : 0;
    return `
      <div class="sev-bar-row">
        <div>
          <span class="severity-pill severity-${meta.key}">${meta.label}</span>
        </div>
        <div class="sev-bar-track" title="${meta.label}: ${count} (${pct}%)">
          <div class="sev-bar-fill ${meta.fillClass}" style="width: ${pct}%"></div>
        </div>
        <div class="sev-bar-stat mono">${count} (${pct}%)</div>
      </div>
    `;
  }).join("");

  container.innerHTML = `<div class="sev-bars">${rowsHtml}</div>`;
}

function chooseBucketConfig(spanMs) {
  const MINUTE = 60 * 1000;
  const HOUR = 60 * MINUTE;
  const DAY = 24 * HOUR;

  if (spanMs <= 20 * MINUTE) {
    return { sizeMs: MINUTE, label: "1-minute buckets (UTC)" };
  }
  if (spanMs <= 2 * HOUR) {
    return { sizeMs: 5 * MINUTE, label: "5-minute buckets (UTC)" };
  }
  if (spanMs <= 48 * HOUR) {
    return { sizeMs: HOUR, label: "Hourly buckets (UTC)" };
  }
  return { sizeMs: DAY, label: "Daily buckets (UTC)" };
}

function formatBucketLabel(ms, sizeMs) {
  const d = new Date(ms);
  const pad = (n) => String(n).padStart(2, "0");
  const datePart = `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`;
  const timePart = `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}`;
  if (sizeMs >= 24 * 60 * 60 * 1000) {
    return datePart;
  }
  return `${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())} ${timePart}`;
}

/**
 * Render an SVG stacked bar timeline chart grouped across the actual event span.
 */
export function renderTimelineChart(container, scopeLabelEl, records) {
  const timestamped = [];
  for (const item of records || []) {
    const ts = Date.parse(item?.event?.timestamp ?? "");
    if (!Number.isNaN(ts)) {
      timestamped.push({ ms: ts, severity: item.event.severity || "info" });
    }
  }

  if (timestamped.length === 0) {
    if (scopeLabelEl) {
      scopeLabelEl.textContent = "No valid timestamps";
    }
    container.innerHTML =
      '<div class="state-box state-box-muted">No events with valid timestamps to plot.</div>';
    return;
  }

  let minMs = timestamped[0].ms;
  let maxMs = timestamped[0].ms;
  for (const entry of timestamped) {
    if (entry.ms < minMs) minMs = entry.ms;
    if (entry.ms > maxMs) maxMs = entry.ms;
  }

  const { sizeMs, label } = chooseBucketConfig(maxMs - minMs);
  if (scopeLabelEl) {
    scopeLabelEl.textContent = label;
  }

  const startBucket = Math.floor(minMs / sizeMs) * sizeMs;
  const endBucket = Math.floor(maxMs / sizeMs) * sizeMs;

  const bucketsMap = new Map();
  const maxBuckets = 36;
  const totalSpanBuckets = Math.floor((endBucket - startBucket) / sizeMs) + 1;

  if (totalSpanBuckets <= maxBuckets) {
    for (let t = startBucket; t <= endBucket; t += sizeMs) {
      bucketsMap.set(t, { ts: t, info: 0, low: 0, medium: 0, high: 0, total: 0 });
    }
  }

  for (const entry of timestamped) {
    const b = Math.floor(entry.ms / sizeMs) * sizeMs;
    if (!bucketsMap.has(b)) {
      bucketsMap.set(b, { ts: b, info: 0, low: 0, medium: 0, high: 0, total: 0 });
    }
    const bucket = bucketsMap.get(b);
    if (Object.prototype.hasOwnProperty.call(bucket, entry.severity)) {
      bucket[entry.severity] += 1;
    }
    bucket.total += 1;
  }

  const buckets = Array.from(bucketsMap.values()).sort((a, b) => a.ts - b.ts);
  const maxCount = Math.max(1, ...buckets.map((b) => b.total));

  const svgWidth = 640;
  const svgHeight = 145;
  const padLeft = 32;
  const padRight = 12;
  const padTop = 10;
  const padBottom = 26;
  const plotWidth = svgWidth - padLeft - padRight;
  const plotHeight = svgHeight - padTop - padBottom;

  const slotWidth = plotWidth / buckets.length;
  const barWidth = Math.max(4, Math.min(28, slotWidth * 0.68));

  const gridLines = [0, 0.5, 1].map((ratio) => {
    const y = padTop + plotHeight * (1 - ratio);
    const val = Math.round(maxCount * ratio);
    return `
      <line x1="${padLeft}" y1="${y.toFixed(1)}" x2="${svgWidth - padRight}" y2="${y.toFixed(1)}"
            stroke="var(--chart-grid)" stroke-width="1" />
      <text x="${padLeft - 6}" y="${(y + 3).toFixed(1)}" text-anchor="end"
            font-size="10" fill="var(--chart-tick)" font-family="monospace">${val}</text>
    `;
  }).join("");

  const stackOrder = [
    { key: "info", color: "var(--color-success)", label: "info" },
    { key: "low", color: "var(--color-information)", label: "low" },
    { key: "medium", color: "var(--color-warning)", label: "medium" },
    { key: "high", color: "var(--color-danger)", label: "high" },
  ];

  const barsSvg = buckets.map((bucket, idx) => {
    const x = padLeft + idx * slotWidth + (slotWidth - barWidth) / 2;
    let currentBottom = padTop + plotHeight;
    const segments = [];

    for (const part of stackOrder) {
      const count = bucket[part.key];
      if (!count) continue;
      const segHeight = (count / maxCount) * plotHeight;
      const y = currentBottom - segHeight;
      segments.push(
        `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${barWidth.toFixed(1)}" height="${Math.max(1.5, segHeight).toFixed(1)}" fill="${part.color}" rx="3" />`
      );
      currentBottom = y;
    }

    const bucketLabel = escapeHtml(formatBucketLabel(bucket.ts, sizeMs));
    const tooltip = `${bucketLabel} UTC | Total: ${bucket.total} (high: ${bucket.high}, medium: ${bucket.medium}, low: ${bucket.low}, info: ${bucket.info})`;
    return `<g><title>${escapeHtml(tooltip)}</title>${segments.join("")}</g>`;
  }).join("");

  const firstLabel = formatBucketLabel(buckets[0].ts, sizeMs);
  const lastLabel = formatBucketLabel(buckets[buckets.length - 1].ts, sizeMs);
  const midLabel = buckets.length > 2
    ? formatBucketLabel(buckets[Math.floor(buckets.length / 2)].ts, sizeMs)
    : null;

  const axisLabels = [
    `<text x="${padLeft}" y="${svgHeight - 6}" text-anchor="start" font-size="10" fill="var(--chart-tick)" font-family="monospace">${escapeHtml(firstLabel)}</text>`,
    midLabel
      ? `<text x="${(padLeft + plotWidth / 2).toFixed(1)}" y="${svgHeight - 6}" text-anchor="middle" font-size="10" fill="var(--chart-tick)" font-family="monospace">${escapeHtml(midLabel)}</text>`
      : "",
    buckets.length > 1
      ? `<text x="${svgWidth - padRight}" y="${svgHeight - 6}" text-anchor="end" font-size="10" fill="var(--chart-tick)" font-family="monospace">${escapeHtml(lastLabel)}</text>`
      : "",
  ].join("");

  const legendHtml = SEVERITY_META.map(
    (m) => `<span class="legend-item"><span class="legend-swatch" style="background:${m.color}"></span>${m.label}</span>`
  ).join("");

  container.innerHTML = `
    <svg class="timeline-svg" viewBox="0 0 ${svgWidth} ${svgHeight}" role="img" aria-label="Event timeline">
      ${gridLines}
      ${barsSvg}
      ${axisLabels}
    </svg>
    <div class="timeline-legend">${legendHtml}</div>
  `;
}

function formatUtcHhMm(ms) {
  const d = new Date(ms);
  const pad = (n) => String(n).padStart(2, "0");
  return `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}`;
}

/**
 * Render an SVG Keystroke Rate Timeline (KPS derived from behavior_summary.estimated_wpm)
 * with the 60 WPM (5.0 KPS) baseline reference and shaded highlight bands for
 * elevated/correlated sessions.
 */
export function renderKeystrokeRateChart(container, scopeLabelEl, records) {
  const points = [];
  for (const item of records || []) {
    const ev = item?.event;
    if (!ev || ev.event_type !== "behavior_report") continue;
    const wpm = ev.behavior_summary?.estimated_wpm;
    const ms = Date.parse(ev.timestamp ?? "");
    if (typeof wpm !== "number" || Number.isNaN(wpm) || Number.isNaN(ms)) {
      continue;
    }
    const kps = Number((wpm / 12).toFixed(2));
    const elevated = wpm >= 60.0 || ev.severity === "high" || ev.severity === "medium";
    points.push({
      ms,
      wpm,
      kps,
      severity: ev.severity || "info",
      elevated,
      deviceLabel:
        ev.device?.vendor_id && ev.device?.product_id
          ? `${ev.device.vendor_id}:${ev.device.product_id}`
          : ev.input_device || "USB HID",
    });
  }

  points.sort((a, b) => a.ms - b.ms);

  if (points.length === 0) {
    if (scopeLabelEl) {
      scopeLabelEl.textContent = "Derived from behavior_summary.estimated_wpm (WPM / 12)";
    }
    container.innerHTML =
      '<div class="state-box state-box-muted">No behavior_report keystroke rate measurements available yet.</div>';
    return;
  }

  if (scopeLabelEl) {
    scopeLabelEl.textContent =
      `Derived from ${points.length} behavior_report session(s) · 60 WPM = 5.0 KPS baseline`;
  }

  const BASELINE_KPS = 5.0; // 60 WPM ≈ 300 keystrokes/min = 5.0 KPS
  const peakKps = Math.max(BASELINE_KPS * 1.5, ...points.map((p) => p.kps));
  const yMax = Math.max(8, Math.ceil(peakKps / 4) * 4);

  const svgWidth = 920;
  const svgHeight = 195;
  const padLeft = 42;
  const padRight = 24;
  const padTop = 20;
  const padBottom = 28;
  const plotWidth = svgWidth - padLeft - padRight;
  const plotHeight = svgHeight - padTop - padBottom;

  const yFor = (val) => padTop + plotHeight * (1 - Math.min(val, yMax) / yMax);
  const xFor = (idx) => {
    if (points.length === 1) return padLeft + plotWidth / 2;
    return padLeft + (idx / (points.length - 1)) * plotWidth;
  };

  // Horizontal Y-axis gridlines (4 steps)
  const gridSvg = [0, 0.25, 0.5, 0.75, 1]
    .map((ratio) => {
      const val = Math.round(yMax * ratio);
      const y = yFor(val);
      return `
        <line x1="${padLeft}" y1="${y.toFixed(1)}" x2="${svgWidth - padRight}" y2="${y.toFixed(1)}"
              stroke="var(--chart-grid)" stroke-width="1" />
        <text x="${padLeft - 8}" y="${(y + 3).toFixed(1)}" text-anchor="end"
              font-size="10.5" fill="var(--chart-tick)" font-family="monospace">${val}</text>
      `;
    })
    .join("");

  // Y-axis unit label
  const unitLabel = `<text x="${padLeft}" y="12" text-anchor="start" font-size="10.5" font-weight="600" fill="var(--chart-tick)" font-family="monospace">KPS</text>`;

  // Highlight bands around elevated sessions
  const bandHalfWidth =
    points.length > 1
      ? Math.max(18, Math.min(48, plotWidth / (points.length * 2)))
      : 38;
  const bandsSvg = points
    .map((pt, idx) => {
      if (!pt.elevated) return "";
      const cx = xFor(idx);
      const bx = Math.max(padLeft, cx - bandHalfWidth);
      const bw = Math.min(svgWidth - padRight - bx, bandHalfWidth * 2);
      return `<rect x="${bx.toFixed(1)}" y="${padTop}" width="${bw.toFixed(1)}" height="${plotHeight}" fill="var(--ks-band)" />`;
    })
    .join("");

  // Baseline dashed threshold line (5.0 KPS = 60 WPM)
  const refY = yFor(BASELINE_KPS);
  const refLineSvg = `
    <line x1="${padLeft}" y1="${refY.toFixed(1)}" x2="${svgWidth - padRight}" y2="${refY.toFixed(1)}"
          stroke="var(--ks-ref)" stroke-width="1.6" stroke-dasharray="5 4" />
  `;

  // Polyline & soft area fill
  const coords = points.map((pt, idx) => ({
    x: xFor(idx),
    y: yFor(pt.kps),
    pt,
  }));

  let areaSvg = "";
  let lineSvg = "";
  if (coords.length > 1) {
    const linePts = coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(" ");
    const baselineY = (padTop + plotHeight).toFixed(1);
    const areaPts = `${coords[0].x.toFixed(1)},${baselineY} ${linePts} ${coords[coords.length - 1].x.toFixed(1)},${baselineY}`;
    areaSvg = `<polygon points="${areaPts}" fill="url(#keystrokeAreaGradient)" />`;
    lineSvg = `<polyline points="${linePts}" fill="none" stroke="var(--ks-line)" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" />`;
  }

  // Data dots & tooltips
  const dotsSvg = coords
    .map(({ x, y, pt }) => {
      const fill = pt.elevated ? "var(--color-danger)" : "var(--ks-line)";
      const timeText = `${formatUtcHhMm(pt.ms)} UTC`;
      const tooltip = `${timeText} | ${pt.kps} KPS (${pt.wpm} WPM) | ${pt.deviceLabel} | severity: ${pt.severity}`;
      return `
        <g>
          <title>${escapeHtml(tooltip)}</title>
          <circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="4.2" fill="${fill}" stroke="var(--bg-surface)" stroke-width="1.6" />
        </g>
      `;
    })
    .join("");

  // X-axis time labels (cap at ~8 labels to prevent overlap)
  const labelStep = Math.max(1, Math.ceil(coords.length / 8));
  const xLabelsSvg = coords
    .map(({ x, pt }, idx) => {
      if (idx % labelStep !== 0 && idx !== coords.length - 1) return "";
      return `<text x="${x.toFixed(1)}" y="${svgHeight - 7}" text-anchor="middle" font-size="10.5" fill="var(--chart-tick)" font-family="monospace">${escapeHtml(formatUtcHhMm(pt.ms))}</text>`;
    })
    .join("");

  container.innerHTML = `
    <svg class="keystroke-svg" viewBox="0 0 ${svgWidth} ${svgHeight}" role="img" aria-label="Keystroke rate timeline">
      <defs>
        <linearGradient id="keystrokeAreaGradient" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="var(--ks-line)" stop-opacity="0.28" />
          <stop offset="100%" stop-color="var(--ks-line)" stop-opacity="0.015" />
        </linearGradient>
      </defs>
      ${gridSvg}
      ${unitLabel}
      ${bandsSvg}
      ${refLineSvg}
      ${areaSvg}
      ${lineSvg}
      ${dotsSvg}
      ${xLabelsSvg}
    </svg>
    <div class="chart-legend-box">
      <span class="legend-item"><span class="legend-dash"></span>Rule baseline: 60 WPM (≈ 300 keystrokes/min = 5.0 KPS)</span>
      <span class="legend-item"><span class="legend-band"></span>Session &ge; 60 WPM or elevated severity (correlated with USB HID attach)</span>
    </div>
  `;
}
