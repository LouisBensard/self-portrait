// Reusable chart builders.
import {
  allModels, byFamily, cssVar, d3, famColor, family, hideTip, markPath, shownModels, state,
  styleMark, withTip,
} from "./lib.js";

const xDomain = () => {
  const ms = allModels().filter((m) => m.has_data);
  const [a, b] = d3.extent(ms, (m) => m.date);
  return [d3.utcDay.offset(a, -60), d3.utcDay.offset(b, 75)];
};

/**
 * Time chart: x = release date, one line per family through flagships (or all releases when
 * "show all tiers" is on), non-flagship releases as faint points.
 *
 * cfg.get(m) -> {v, lo?, hi?, ...} | null
 * cfg.y = {domain, type: "linear" | "log", format, endLabels?: {lo, mid, hi}, zero?: number}
 */
export function timeChart(el, cfg) {
  el.innerHTML = "";
  const width = Math.max(320, el.clientWidth);
  const height = cfg.height ?? 380;
  const compact = width < 560;
  const m = {
    top: 14,
    right: compact ? 64 : 96,
    bottom: 28,
    left: cfg.y.endLabels ? (compact ? 76 : 108) : 46,
  };
  const svg = d3
    .select(el)
    .append("svg")
    .attr("width", width)
    .attr("height", height)
    .attr("role", "img")
    .attr("aria-label", cfg.ariaLabel ?? "Chart over release date");

  const x = d3.scaleUtc().domain(xDomain()).range([m.left, width - m.right]);
  const y = (cfg.y.type === "log" ? d3.scaleLog() : d3.scaleLinear())
    .domain(cfg.y.domain)
    .range([height - m.bottom, m.top])
    .clamp(true);
  if (cfg.y.type !== "log") y.nice();

  // grid + axes
  const yTicks =
    cfg.y.ticks ??
    (cfg.y.type === "log"
      ? y.ticks().filter((t) => {
          const mantissa = t / 10 ** Math.floor(Math.log10(t));
          return [1, 2, 5].some((k) => Math.abs(mantissa - k) < 1e-9);
        })
      : y.ticks(5));
  svg
    .append("g")
    .attr("class", "grid")
    .selectAll("line")
    .data(yTicks)
    .join("line")
    .attr("x1", m.left)
    .attr("x2", width - m.right)
    .attr("y1", (d) => y(d))
    .attr("y2", (d) => y(d));
  if (cfg.y.zero !== undefined) {
    svg
      .append("line")
      .attr("class", "zero")
      .attr("x1", m.left)
      .attr("x2", width - m.right)
      .attr("y1", y(cfg.y.zero))
      .attr("y2", y(cfg.y.zero));
  }
  svg
    .append("g")
    .attr("class", "axis")
    .attr("transform", `translate(0,${height - m.bottom})`)
    .call(d3.axisBottom(x).ticks(d3.utcYear.every(1)).tickSizeOuter(0));
  svg
    .append("g")
    .attr("class", "axis axis-y")
    .attr("transform", `translate(${m.left},0)`)
    .call(
      d3
        .axisLeft(y)
        .tickValues(yTicks)
        .tickFormat(cfg.y.format ?? d3.format("~g"))
        .tickSize(0),
    )
    .call((g) => g.select(".domain").remove());
  if (cfg.y.endLabels) {
    const L = cfg.y.endLabels;
    const [lo, hi] = y.domain();
    const labels = [
      [lo, L.lo],
      [cfg.y.zero ?? 0, L.mid],
      [hi, L.hi],
    ];
    svg
      .append("g")
      .attr("class", "end-labels")
      .selectAll("text")
      .data(labels)
      .join("text")
      .attr("x", m.left - 26)
      .attr("y", (d) => y(d[0]))
      .attr("dy", "0.32em")
      .attr("text-anchor", "end")
      .text((d) => d[1]);
  }

  // data
  const shown = new Set(shownModels({ tiers: true }).map((d) => d.key));
  const series = byFamily(allModels().filter((d) => shown.has(d.key)))
    .map(({ family: f, models }) => ({
      f,
      pts: models
        .map((mm) => ({ m: mm, d: cfg.get(mm) }))
        .filter((p) => p.d && p.d.v !== null && p.d.v !== undefined && Number.isFinite(p.d.v)),
    }))
    .filter((s) => s.pts.length);

  const onLine = (p) => state.allTiers || p.m.flagship;
  const line = d3
    .line()
    .x((p) => x(p.m.date))
    .y((p) => y(p.d.v));

  const g = svg.append("g");
  for (const s of series) {
    const color = famColor(s.f.key);
    const linePts = s.pts.filter(onLine);
    g.append("path")
      .attr("class", "series-line")
      .attr("d", line(linePts))
      .attr("stroke", color);
    // CI bars
    g.append("g")
      .selectAll("line")
      .data(s.pts.filter((p) => p.d.lo !== undefined && p.d.lo !== null))
      .join("line")
      .attr("class", "ci")
      .attr("x1", (p) => x(p.m.date))
      .attr("x2", (p) => x(p.m.date))
      .attr("y1", (p) => y(p.d.lo))
      .attr("y2", (p) => y(p.d.hi))
      .attr("stroke", color)
      .attr("opacity", (p) => (onLine(p) ? 0.45 : 0.15));
  }
  // marks on top of all lines
  for (const s of series) {
    const marks = g
      .append("g")
      .selectAll("path")
      .data(s.pts)
      .join("path")
      .attr("class", "mark")
      .attr("transform", (p) => `translate(${x(p.m.date)},${y(p.d.v)})`)
      .attr("tabindex", cfg.onClick ? 0 : null)
      .attr("role", cfg.onClick ? "button" : null)
      .attr("aria-label", (p) => `${p.m.display_name}: ${cfg.y.format ? cfg.y.format(p.d.v) : p.d.v}`)
      .each(function (p) {
        styleMark(d3.select(this), s.f.key, { opacity: onLine(p) ? 1 : 0.35 });
      });
    withTip(marks, (p) => cfg.tip(p.m, p.d));
    if (cfg.onClick) {
      marks
        .on("click", (event, p) => {
          hideTip();
          cfg.onClick(p.m, p.d);
        })
        .on("keydown", (event, p) => {
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            cfg.onClick(p.m, p.d);
          }
        });
    }
  }

  // direct labels at the end of each line, nudged apart
  const ends = series
    .map((s) => {
      const lp = s.pts.filter(onLine);
      const last = lp[lp.length - 1];
      return last ? { f: s.f, x: x(last.m.date), y: y(last.d.v) } : null;
    })
    .filter(Boolean)
    .sort((a, b) => a.y - b.y);
  const gap = 13;
  for (let i = 1; i < ends.length; i++) ends[i].ly = Math.max(ends[i].y, (ends[i - 1].ly ?? ends[i - 1].y) + gap);
  if (ends.length) ends[0].ly = ends[0].y;
  const overflow = ends.length ? ends[ends.length - 1].ly - (height - m.bottom) : 0;
  if (overflow > 0) ends.forEach((e) => (e.ly -= overflow));
  const lx = width - m.right + 8;
  const lab = svg.append("g").attr("class", "direct-labels");
  lab
    .selectAll("line")
    .data(ends)
    .join("line")
    .attr("x1", (e) => e.x + 6)
    .attr("x2", lx - 2)
    .attr("y1", (e) => e.y)
    .attr("y2", (e) => e.ly)
    .attr("stroke", (e) => famColor(e.f.key))
    .attr("stroke-opacity", 0.4);
  lab
    .selectAll("text")
    .data(ends)
    .join("text")
    .attr("x", lx)
    .attr("y", (e) => e.ly)
    .attr("dy", "0.32em")
    .attr("fill", (e) => famColor(e.f.key))
    .text((e) => e.f.name);

  return svg;
}

/**
 * Release rows: one row per shown release, grouped by family, with an x scale shared by panels.
 * panels: [{title, domain, ticks?, format?, zero?, draw(g, x, rowY, rows)}]
 */
export function rowsChart(el, { panels, rows, rowH = 20, labelW = 168, ariaLabel }) {
  el.innerHTML = "";
  const width = Math.max(340, el.clientWidth);
  const compact = width < 600;
  const lw = compact ? 118 : labelW;
  const top = 40;
  const groups = byFamily(rows).filter((g) => g.models.length);
  // y positions with a gap between families
  const rowY = new Map();
  let yy = top;
  const famBands = [];
  for (const g of groups) {
    const start = yy;
    for (const mm of g.models) {
      rowY.set(mm.key, yy + rowH / 2);
      yy += rowH;
    }
    famBands.push({ f: g.family, y0: start, y1: yy });
    yy += 10;
  }
  const height = yy + 22;
  const svg = d3
    .select(el)
    .append("svg")
    .attr("width", width)
    .attr("height", height)
    .attr("role", "img")
    .attr("aria-label", ariaLabel ?? "Chart by release");

  // family bands + row labels
  svg
    .append("g")
    .selectAll("rect")
    .data(famBands)
    .join("rect")
    .attr("class", "band")
    .attr("x", 0)
    .attr("width", width)
    .attr("y", (b) => b.y0 - 2)
    .attr("height", (b) => b.y1 - b.y0 + 4);
  const labels = svg
    .append("g")
    .attr("class", "row-labels")
    .selectAll("g")
    .data(groups.flatMap((g) => g.models))
    .join("g")
    .attr("transform", (mm) => `translate(0,${rowY.get(mm.key)})`);
  labels
    .append("path")
    .attr("transform", "translate(8,0) scale(0.8)")
    .each(function (mm) {
      styleMark(d3.select(this), mm.family);
    });
  labels
    .append("text")
    .attr("x", 18)
    .attr("dy", "0.32em")
    .attr("class", (mm) => (mm.flagship ? "" : "muted"))
    .text((mm) => mm.display_name.replace(/^(Claude|Gemini|Mistral|DeepSeek) /, compact ? "" : "$1 "));

  const gapW = 16;
  const pw = (width - lw - gapW * (panels.length - 1)) / panels.length;
  panels.forEach((p, i) => {
    const x0 = lw + i * (pw + gapW);
    const x = d3.scaleLinear().domain(p.domain).range([x0 + 6, x0 + pw - 6]);
    const pg = svg.append("g");
    pg.append("text").attr("class", "panel-title").attr("x", x0 + 6).attr("y", 10).text(p.title);
    const ticks = p.ticks ?? x.ticks(5);
    pg.append("g")
      .attr("class", "grid")
      .selectAll("line")
      .data(ticks)
      .join("line")
      .attr("x1", (d) => x(d))
      .attr("x2", (d) => x(d))
      .attr("y1", top - 6)
      .attr("y2", height - 22);
    if (p.zero !== undefined) {
      pg.append("line")
        .attr("class", "zero")
        .attr("x1", x(p.zero))
        .attr("x2", x(p.zero))
        .attr("y1", top - 6)
        .attr("y2", height - 22);
    }
    pg.append("g")
      .attr("class", "axis")
      .attr("transform", `translate(0,${top - 6})`)
      .call(d3.axisTop(x).tickValues(ticks).tickFormat(p.format ?? d3.format("~g")).tickSize(3).tickSizeOuter(0))
      .call((ax) => ax.select(".domain").remove());
    pg.append("g")
      .attr("class", "axis")
      .attr("transform", `translate(0,${height - 22})`)
      .call(d3.axisBottom(x).tickValues(ticks).tickFormat(p.format ?? d3.format("~g")).tickSizeOuter(0));
    p.draw(pg, x, rowY, groups.flatMap((g) => g.models));
  });
  return svg;
}

/** Draw family marks at (x, rowY) for a rows chart. */
export function rowMarks(g, data, { x, y, key, tip, opacity }) {
  const sel = g
    .append("g")
    .selectAll("path")
    .data(data)
    .join("path")
    .attr("class", "mark")
    .attr("transform", (d) => `translate(${x(d)},${y(d)})`)
    .each(function (d) {
      styleMark(d3.select(this), key(d), { opacity: opacity ? opacity(d) : 1 });
    });
  withTip(sel, tip);
  return sel;
}

export { cssVar, markPath, family };
