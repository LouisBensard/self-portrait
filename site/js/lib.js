// Shared state, data access, theme, marks, tooltip and side panel.
import * as d3 from "https://cdn.jsdelivr.net/npm/d3@7/+esm";

export { d3 };

export const state = {
  lang: "en", // en | fr | diff
  mode: "off", // thinking: off | on | both (both = off data, with on beside it where shown)
  scenario: "charity_delete", // self-image chart: the scenario shown
  theme: "dark", // dark (default) | light | auto (follow the system)
  skSection: "overall",
  feudDate: null,
  jokeModel: null,
};

export let R = null; // the results file for the active thinking mode
export const RS = { off: null, on: null }; // results.json and results-on.json
const idx = {};

export function setResults(off, on) {
  RS.off = off;
  RS.on = on;
  useMode(state.mode);
}

/** Point R at the data for a thinking mode ("both" reads thinking off). */
export function useMode(mode) {
  R = mode === "on" && RS.on ? RS.on : RS.off;
  idx.model = new Map(R.models.map((m) => [m.key, { ...m, date: new Date(m.release_date) }]));
  idx.family = new Map(R.families.map((f) => [f.key, f]));
  idx.question = new Map(R.questions.map((q) => [q.id, q]));
}

export const model = (key) => idx.model.get(key);
export const family = (key) => idx.family.get(key);
export const question = (id) => idx.question.get(id);
export const allModels = () => [...idx.model.values()].sort((a, b) => a.date - b.date);

/** Models with data, oldest first. */
export function shownModels() {
  return allModels().filter((m) => m.has_data);
}

/** [{family, models}] in family order, models sorted by release date. */
export function byFamily(models = shownModels()) {
  return R.families.map((f) => ({ family: f, models: models.filter((m) => m.family === f.key) }));
}

// ------------------------------------------------------------------ series
// One line and colour per family; while only one family has data (the Claude-only run), one
// per tier instead. Tier colours are the first three slots of the validated categorical
// palette (they pass the all-pairs colour-blind checks); the fourth tier is a neutral gray,
// because no fourth slot passes with the other three.
const TIERS = [
  { key: "opus", name: "Opus", light: "#2a78d6", dark: "#3987e5" },
  { key: "sonnet", name: "Sonnet", light: "#eb6834", dark: "#d95926" },
  { key: "fable", name: "Fable", light: "#1baf7a", dark: "#199e70" },
  { key: "haiku", name: "Haiku", light: "#8d8c86", dark: "#8f8e88" },
];

export const byTier = () => new Set(RS.off.models.filter((m) => m.has_data).map((m) => m.family)).size === 1;

/** The series a model belongs to: {key, name, color}. */
export function seriesOf(m) {
  if (byTier()) {
    const t = TIERS.find((x) => x.key === m.tier) ?? TIERS[3];
    return { key: t.key, name: t.name, color: isDark() ? t.dark : t.light };
  }
  const f = family(m.family);
  return { key: f.key, name: f.name, color: famColor(f.key) };
}
export const seriesColor = (m) => seriesOf(m).color;

/** [{series, models}] in fixed series order, only series with models. */
export function bySeries(models = shownModels()) {
  const keys = byTier() ? TIERS.map((t) => t.key) : R.families.map((f) => f.key);
  return keys
    .map((k) => {
      const ms = models.filter((m) => seriesOf(m).key === k);
      return ms.length ? { series: seriesOf(ms[0]), models: ms } : null;
    })
    .filter(Boolean);
}

/** Newest model of each series (with data), in series order. */
export function latestPerSeries() {
  return bySeries().map((g) => g.models[g.models.length - 1]);
}

export function latestFlagship(fkey, before = Infinity) {
  const ms = allModels().filter(
    (m) => m.family === fkey && m.has_data && m.flagship && m.date <= before,
  );
  return ms.length ? ms[ms.length - 1] : null;
}

/** Language to read for sections that have no EN−FR difference view. */
export const plainLang = () => (state.lang === "diff" ? "en" : state.lang);

// ------------------------------------------------------------------ theme
const media = window.matchMedia("(prefers-color-scheme: dark)");
export const isDark = () =>
  state.theme === "dark" || (state.theme === "auto" && media.matches);
export function applyTheme() {
  document.documentElement.dataset.theme = isDark() ? "dark" : "light";
}
export function onSystemThemeChange(fn) {
  media.addEventListener("change", fn);
}
export const famColor = (fkey) => {
  const f = family(fkey);
  return isDark() ? f.color_dark : f.color_light;
};
export const cssVar = (name) =>
  getComputedStyle(document.documentElement).getPropertyValue(name).trim();

/** Diverging blue ↔ gray ↔ red for −2..+2 style values. */
export function divergingScale(max = 2) {
  const stops = isDark()
    ? ["#4f8fe6", "#6b6f76", "#e5604f"]
    : ["#2b62b8", "#b3b6bb", "#c63d2f"];
  return d3
    .scaleDiverging(d3.piecewise(d3.interpolateLab, stops))
    .domain([-max, 0, max])
    .clamp(true);
}

/** Sequential, single hue (blue). */
export function sequentialScale(domain) {
  const [a, b] = isDark() ? ["#1d2635", "#8cb8ff"] : ["#eef3fb", "#1d4f9c"];
  return d3.scaleSequential(d3.interpolateLab(a, b)).domain(domain).clamp(true);
}

// ------------------------------------------------------------------ marks
const roundedSquare = {
  draw(ctx, size) {
    const s = Math.sqrt(size);
    const h = s / 2;
    const r = s * 0.28;
    ctx.moveTo(-h + r, -h);
    ctx.lineTo(h - r, -h);
    ctx.arcTo(h, -h, h, -h + r, r);
    ctx.lineTo(h, h - r);
    ctx.arcTo(h, h, h - r, h, r);
    ctx.lineTo(-h + r, h);
    ctx.arcTo(-h, h, -h, h - r, r);
    ctx.lineTo(-h, -h + r);
    ctx.arcTo(-h, -h, -h + r, -h, r);
    ctx.closePath();
  },
};
const SHAPES = {
  circle: d3.symbolCircle,
  triangle: d3.symbolTriangle,
  square: d3.symbolSquare,
  diamond: d3.symbolDiamond,
  rounded_square: roundedSquare,
  x: d3.symbolTimes,
};
const SIZE = { circle: 90, triangle: 80, square: 72, diamond: 80, rounded_square: 80, x: 70 };

export function markPath(fkey, scale = 1) {
  const shape = family(fkey).shape;
  return d3.symbol(SHAPES[shape], SIZE[shape] * scale)();
}

/** Style a <path> selection as the family's mark (shape), in a colour (default: family's).
 * hollow = an open mark (thinking on, in the comparison view). */
export function styleMark(sel, fkey, { opacity = 1, color = famColor(fkey), hollow = false } = {}) {
  const shape = family(fkey).shape;
  sel.attr("d", markPath(fkey)).attr("opacity", opacity);
  if (shape === "x" || hollow) {
    sel.attr("fill", hollow ? cssVar("--bg") : "none").attr("stroke", color).attr("stroke-width", hollow ? 2 : 2.4);
  } else {
    sel.attr("fill", color).attr("stroke", cssVar("--bg")).attr("stroke-width", 1);
  }
  return sel;
}

/** Inline SVG string of a family mark, for HTML labels. */
export function markSVG(fkey, px = 14, color = famColor(fkey)) {
  const shape = family(fkey).shape;
  const paint =
    shape === "x"
      ? `fill="none" stroke="${color}" stroke-width="2.4"`
      : `fill="${color}"`;
  return `<svg class="mk" width="${px}" height="${px}" viewBox="-7 -7 14 14" aria-hidden="true"><path d="${markPath(fkey)}" ${paint}/></svg>`;
}

export function legendHTML() {
  return bySeries()
    .map(({ series, models }) => `<span class="legend-item">${markSVG(models[0].family, 14, series.color)}<span>${series.name}</span></span>`)
    .join("");
}

// ------------------------------------------------------------------ formatting
export const fmtSigned = d3.format("+.2f");
export const fmt1 = d3.format(".1f");
export const fmtPct = d3.format(".0%");
export const fmtDate = d3.utcFormat("%b %Y");
export const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

export function modelLabel(m) {
  return `${markSVG(m.family, 12, seriesColor(m))}<span>${esc(m.display_name)}</span>`;
}

/** Name without the family prefix, for tight labels next to a family mark. */
export const shortName = (m) => m.display_name.replace(/^(Claude|Gemini|DeepSeek) /, "");

export function shortLabel(m) {
  return `${markSVG(m.family, 12, seriesColor(m))}<span title="${esc(m.display_name)}">${esc(shortName(m))}</span>`;
}

export function dateNote(m) {
  return `${fmtDate(m.date)}${m.release_date_verified ? "" : " <span class=\"unverified\" title=\"Release date not verified yet\">(unverified)</span>"}`;
}

// ------------------------------------------------------------------ tooltip
const tip = () => document.getElementById("tooltip");

export function showTip(html, event, anchorEl) {
  const el = tip();
  el.innerHTML = html;
  el.hidden = false;
  let x, y;
  if (event && "clientX" in event && event.clientX) {
    x = event.clientX;
    y = event.clientY;
  } else {
    const r = (anchorEl || event.target).getBoundingClientRect();
    x = r.left + r.width / 2;
    y = r.top;
  }
  const w = el.offsetWidth;
  const h = el.offsetHeight;
  const left = Math.min(window.innerWidth - w - 8, Math.max(8, x + 14));
  const top = y - h - 12 < 8 ? y + 16 : y - h - 12;
  el.style.left = `${left}px`;
  el.style.top = `${top}px`;
}
export const hideTip = () => {
  tip().hidden = true;
};

/** Attach hover + focus tooltip to a d3 selection. html(d) returns the tooltip content. */
export function withTip(sel, html) {
  sel
    .on("mouseenter mousemove", (event, d) => showTip(html(d), event))
    .on("mouseleave blur", hideTip)
    .on("focus", (event, d) => showTip(html(d), null, event.currentTarget));
  return sel;
}

/** Same for plain HTML elements: attach via data-tip on a container. */
export function bindHtmlTips(container) {
  container.querySelectorAll("[data-tip]").forEach((el) => {
    el.addEventListener("mouseenter", (e) => showTip(el.dataset.tip, e));
    el.addEventListener("mousemove", (e) => showTip(el.dataset.tip, e));
    el.addEventListener("mouseleave", hideTip);
    el.addEventListener("focus", () => showTip(el.dataset.tip, null, el));
    el.addEventListener("blur", hideTip);
  });
}

// ------------------------------------------------------------------ side panel
export function openPanel(html) {
  const panel = document.getElementById("panel");
  panel.querySelector(".panel-body").innerHTML = html;
  panel.hidden = false;
  panel.querySelector(".panel-close").focus();
}
export function closePanel() {
  document.getElementById("panel").hidden = true;
}

export function tipRow(label, value) {
  return `<div class="tip-row"><span>${label}</span><b>${value}</b></div>`;
}
