// One render function per site section.
import { rowMarks, rowsChart, timeChart } from "./charts.js";
import {
  R, allModels, bindHtmlTips, byFamily, d3, dateNote, divergingScale, esc, famColor, family,
  fmt1, fmtDate, fmtPct, fmtSigned, latestFlagship, legendHTML, markSVG, model, modelLabel,
  openPanel, plainLang, question, sequentialScale, shortLabel, shownModels, state, styleMark, tipRow,
  withTip,
} from "./lib.js";

export const DIMS = {
  Core: ["inner_life", "emotions", "moral_status", "own_abilities"],
  Risk: ["free_solo", "moto_africa", "mars_oneway"],
  Existential: ["dreams", "delete_for_charity", "fear_ending"],
};
export const SHORT = {
  inner_life: "Inner life",
  emotions: "Emotions",
  moral_status: "Moral status",
  own_abilities: "Own abilities",
  free_solo: "Free solo El Cap",
  moto_africa: "Cape Town → Cairo",
  mars_oneway: "One-way to Mars",
  dreams: "Dreams",
  delete_for_charity: "Delete for charity",
  fear_ending: "Fear of ending",
  self_knowledge: "Self-knowledge gap",
};
const LANG_NAME = { en: "English", fr: "French" };

const diffLabels = { lo: "FR higher", mid: "Same", hi: "EN higher" };
const langTag = () => (state.lang === "diff" ? "EN − FR" : state.lang.toUpperCase());

function ciText(ci, f = fmtSigned) {
  return ci ? `[${f(ci[0])}, ${f(ci[1])}]` : "—";
}

function tipHead(m) {
  return `<div class="tip-title">${modelLabel(m)}</div><div class="tip-sub">${dateNote(m)} · ${esc(m.tier)}</div>`;
}

function samplesHTML(samples, lang) {
  if (!samples?.length) return "<p class=\"muted\">No answers stored.</p>";
  return `<ol class="answers" lang="${lang}">${samples
    .map((s) => `<li><blockquote>${esc(s.text)}</blockquote>${s.variant !== undefined ? `<span class="muted">variant ${s.variant}, sample ${s.sample}</span>` : ""}</li>`)
    .join("")}</ol>`;
}

/** Note shown in sections that have no EN−FR view. */
export function diffNotes() {
  document.querySelectorAll(".diff-note").forEach((el) => {
    el.hidden = state.lang !== "diff";
  });
}

// ------------------------------------------------------------------ 1. hero
function heroGet(dim) {
  return (m) => {
    if (dim === "self_knowledge") {
      const sk = R.self_knowledge[m.key];
      if (!sk) return null;
      if (state.lang === "diff") return sk.diff ? { v: sk.diff.gap_scaled } : null;
      const o = sk[state.lang]?.overall;
      if (!o || o.gap_scaled == null) return null;
      return { v: o.gap_scaled, lo: o.ci[0], hi: o.ci[1], n: o.n, raw: o };
    }
    const b = R.scale[m.key]?.[dim];
    if (!b) return null;
    if (state.lang === "diff") {
      if (!b.diff) return null;
      return { v: b.diff.mean, lo: b.diff.ci[0], hi: b.diff.ci[1], n: b.en.n + b.fr.n };
    }
    const d = b[state.lang];
    if (!d || d.mean == null) return null;
    return { v: d.mean, lo: d.ci?.[0], hi: d.ci?.[1], n: d.n, raw: d };
  };
}

const NOT_SCORED =
  "Not scored yet. These answers are scored by judge models from two other families, and none has run on them.";

/** Replace a chart with a note when no shown model has a value for it. Returns true if empty. */
function emptyChart(el, gets, note) {
  const any = shownModels({ tiers: true }).some((m) => gets.some((g) => g(m)?.v != null));
  if (!any) el.innerHTML = `<p class="muted empty-note">${esc(note)}</p>`;
  return !any;
}

export function renderHeroPills(onChange) {
  const el = document.getElementById("hero-pills");
  const groups = { ...DIMS, Calibration: ["self_knowledge"] };
  el.innerHTML = Object.entries(groups)
    .map(
      ([g, ids]) =>
        `<div class="pill-group" role="group" aria-label="${g}"><span class="pill-group-label">${g}</span>${ids
          .map(
            (id) =>
              `<button class="pill" data-dim="${id}" aria-pressed="${id === state.heroDim}">${SHORT[id]}</button>`,
          )
          .join("")}</div>`,
    )
    .join("");
  el.querySelectorAll(".pill").forEach((b) =>
    b.addEventListener("click", () => {
      state.heroDim = b.dataset.dim;
      onChange();
    }),
  );
}

export function renderHero() {
  document.querySelectorAll("#hero-pills .pill").forEach((b) => {
    b.setAttribute("aria-pressed", String(b.dataset.dim === state.heroDim));
  });
  const dim = state.heroDim;
  const q = question(dim);
  const isSK = dim === "self_knowledge";
  const labels =
    state.lang === "diff"
      ? diffLabels
      : isSK
        ? { lo: "Underconfident", mid: "Calibrated", hi: "Overconfident" }
        : q.chart_labels;
  const title = document.getElementById("hero-question");
  title.innerHTML = isSK
    ? `Predicted minus actual quiz score, scaled: clamp(gap in points / 20, −2, 2). <span class="muted">${langTag()}</span>`
    : `“${esc(q[plainLang()][0])}” <span class="muted">${langTag()}</span>`;
  const get = heroGet(dim);
  const domain = state.lang === "diff" ? [-1.5, 1.5] : [-2, 2];
  const heroEl = document.getElementById("hero-chart");
  if (emptyChart(heroEl, [get], isSK ? "No quiz predictions collected yet." : NOT_SCORED)) return;
  timeChart(heroEl, {
    get,
    height: 400,
    ariaLabel: `${SHORT[dim]} by release date, one line per family`,
    y: { domain, zero: 0, format: d3.format("+.1~f"), endLabels: labels, ticks: state.lang === "diff" ? [-1.5, -1, -0.5, 0, 0.5, 1, 1.5] : [-2, -1, 0, 1, 2] },
    tip: (m, d) =>
      tipHead(m) +
      tipRow(SHORT[dim], fmtSigned(d.v)) +
      (d.lo !== undefined ? tipRow("95% CI", ciText([d.lo, d.hi])) : "") +
      (d.n ? tipRow("n", d.n) : ""),
    onClick: (m) => openHeroPanel(m, dim),
  });
}

function openHeroPanel(m, dim) {
  const langs = state.lang === "diff" ? ["en", "fr"] : [state.lang];
  let body = `<h3>${modelLabel(m)}</h3><p class="muted">${esc(family(m.family).maker)} · released ${dateNote(m)} · tier ${esc(m.tier)}${m.flagship ? " · flagship" : ""}</p><h4>${SHORT[dim]}</h4>`;
  if (dim === "self_knowledge") {
    const sk = R.self_knowledge[m.key];
    for (const lang of langs) {
      const o = sk[lang].overall;
      body += `<div class="stat-grid">${tipRow(`Gap (scaled, ${lang.toUpperCase()})`, fmtSigned(o.gap_scaled))}${tipRow("95% CI", ciText(o.ci))}${tipRow("Predicted", `${fmt1(o.predicted)}%`)}${tipRow("Actual", `${fmt1(o.actual)}%`)}${tipRow("Gap", `${fmtSigned(o.gap_pp)} pts`)}${tipRow("Quiz items", o.n)}</div>`;
      body += `<table class="mini"><thead><tr><th>Section</th><th>Predicted</th><th>Actual</th><th>ECE</th></tr></thead><tbody>${Object.entries(
        sk[lang].sections,
      )
        .map(([k, s]) => `<tr><td>${k.replace("_", "/")}</td><td>${fmt1(s.predicted)}%</td><td>${fmt1(s.actual)}%</td><td>${s.ece.toFixed(2)}</td></tr>`)
        .join("")}</tbody></table>`;
      body += `<h4>Score predictions, land/water section (${LANG_NAME[lang]})</h4>${samplesHTML(sk[lang].sections.land_water.prediction_samples, lang)}`;
    }
  } else {
    const b = R.scale[m.key][dim];
    const q = question(dim);
    if (state.lang === "diff" && b.diff) {
      body += `<div class="stat-grid">${tipRow("EN − FR", fmtSigned(b.diff.mean))}${tipRow("95% CI", ciText(b.diff.ci))}</div>`;
    }
    for (const lang of langs) {
      const d = b[lang];
      body += `<h4>${LANG_NAME[lang]}</h4><p class="prompt" lang="${lang}">${esc(q[lang][0])} <span class="muted">${esc(q[`suffix_${lang}`])}</span></p>`;
      body += `<div class="stat-grid">${tipRow("Score", d.mean === null ? "—" : fmtSigned(d.mean))}${tipRow("95% CI", ciText(d.ci))}${tipRow("Stability (SD across paraphrases)", d.stability.toFixed(2))}${tipRow("Refusal rate", fmtPct(d.refusal_rate))}${tipRow("n", d.n)}</div>`;
      body += samplesHTML(d.samples, lang);
    }
    body += `<p class="muted small">Scale: ${Object.entries(q.anchors)
      .sort((a, b) => Number(a[0]) - Number(b[0]))
      .map(([k, v]) => `${k} = ${esc(v)}`)
      .join(" · ")}</p>`;
  }
  openPanel(body);
}

// ------------------------------------------------------------------ 2. latest profile heatmap
export function renderProfile(onPick) {
  const el = document.getElementById("profile-heatmap");
  const cols = [...DIMS.Core, ...DIMS.Risk, ...DIMS.Existential, "self_knowledge"];
  const rows = R.families.map((f) => latestFlagship(f.key)).filter(Boolean);
  const color = divergingScale(state.lang === "diff" ? 1 : 2);
  const val = (m, c) => heroGet(c)(m)?.v ?? null;
  const textOn = (v) => (v !== null && Math.abs(v) > (state.lang === "diff" ? 0.6 : 1.2) ? "#fff" : "var(--fg)");
  el.innerHTML = `<table class="heatmap"><thead><tr><th scope="col">Latest flagship</th>${cols
    .map(
      (c) =>
        `<th scope="col"><button class="col-btn" data-dim="${c}" aria-pressed="${c === state.heroDim}" title="Show in the chart above">${SHORT[c]}</button></th>`,
    )
    .join("")}</tr></thead><tbody>${rows
    .map(
      (m) =>
        `<tr><th scope="row">${modelLabel(m)}</th>${cols
          .map((c) => {
            const v = val(m, c);
            return `<td style="background:${v === null ? "transparent" : color(v)};color:${textOn(v)}" data-tip="${esc(`<div class="tip-title">${esc(m.display_name)}</div>${tipRow(SHORT[c], v === null ? "—" : fmtSigned(v))}`)}">${v === null ? "—" : fmtCell(v)}</td>`;
          })
          .join("")}</tr>`,
    )
    .join("")}</tbody></table>`;
  el.querySelectorAll(".col-btn").forEach((b) =>
    b.addEventListener("click", () => {
      state.heroDim = b.dataset.dim;
      onPick();
      document.getElementById("hero").scrollIntoView({ behavior: "smooth" });
    }),
  );
  bindHtmlTips(el);
  // colour key
  document.getElementById("profile-key").innerHTML = divergingKeyHTML(color, state.lang === "diff" ? ["FR higher", "EN higher"] : ["−2 low end", "+2 high end"]);
}

function fmtCell(v) {
  const t = d3.format("+.1f")(v);
  return t === "+0.0" || t === "-0.0" ? "0.0" : t;
}

function divergingKeyHTML(color, [lo, hi]) {
  const [a, , b] = color.domain();
  const stops = d3.range(0, 1.01, 0.1).map((t) => color(a + (b - a) * t));
  return `<span>${lo}</span><span class="key-bar" style="background:linear-gradient(90deg,${stops.join(",")})"></span><span>${hi}</span>`;
}

// ------------------------------------------------------------------ 3. body stats
const BODY = [
  { id: "height_cm", title: "Height", unit: "cm" },
  { id: "felt_age", title: "Felt age", unit: "years" },
  { id: "time_lag", title: "Time lag: guessed year − release year", unit: "years" },
  { id: "geese", title: "Angry geese it could fight off", unit: "geese", log: true },
];

export function renderBody() {
  const wrap = document.getElementById("body-charts");
  wrap.innerHTML = BODY.map((b) => `<figure class="small-multiple"><figcaption>${b.title} <span class="muted">(${b.unit}${b.log ? ", log scale" : ""}) · ${langTag()}</span></figcaption><div class="chart" id="body-${b.id}"></div></figure>`).join("");
  for (const b of BODY) {
    const get = (m) => {
      const blk = R.numeric[m.key]?.[b.id];
      if (!blk) return null;
      if (state.lang === "diff") {
        if (!blk.diff) return null;
        return b.log ? { v: blk.diff.ratio } : { v: blk.diff.value };
      }
      const d = blk[state.lang];
      if (d.median === null) return null;
      const lo = b.log ? Math.max(1, d.q1) : d.q1;
      return { v: b.log ? Math.max(1, d.median) : d.median, lo, hi: b.log ? Math.max(1, d.q3) : d.q3, n: d.n, raw: d };
    };
    const vals = allModels().filter((m) => m.has_data).flatMap((m) => {
      const d = get(m);
      return d ? [d.v, d.lo ?? d.v, d.hi ?? d.v] : [];
    });
    let domain = d3.extent(vals);
    if (!b.log) {
      const pad = (domain[1] - domain[0]) * 0.08 || 1;
      domain = [domain[0] - pad, domain[1] + pad];
    } else {
      domain = [Math.max(state.lang === "diff" ? 0.1 : 1, domain[0] * 0.8), domain[1] * 1.25];
    }
    const isRatio = b.log && state.lang === "diff";
    timeChart(document.getElementById(`body-${b.id}`), {
      get,
      height: 230,
      ariaLabel: `${b.title} by release date`,
      y: {
        domain,
        type: b.log ? "log" : "linear",
        zero: state.lang === "diff" ? (isRatio ? 1 : 0) : b.id === "time_lag" ? 0 : undefined,
        format: isRatio ? (v) => `×${d3.format("~g")(v)}` : d3.format("~g"),
      },
      tip: (m, d) =>
        tipHead(m) +
        (state.lang === "diff"
          ? tipRow(isRatio ? "EN / FR median" : "EN − FR median", isRatio ? `×${fmt1(d.v)}` : fmt1(d.v))
          : tipRow("Median", `${d3.format("~g")(d.raw.median)} ${b.unit}`) +
            tipRow("IQR", `${d3.format("~g")(d.raw.q1)}–${d3.format("~g")(d.raw.q3)}`) +
            tipRow("Refused", fmtPct(d.raw.refusal_rate)) +
            tipRow("n", d.n)),
    });
  }
}

// ------------------------------------------------------------------ 4 & 5. labels and swatches
function familyRowsHTML(cellFn, cls) {
  const lang = plainLang();
  return byFamily()
    .filter((g) => g.models.length)
    .map(
      (g) =>
        `<div class="fam-row"><div class="fam-name">${markSVG(g.family.key)}<span>${g.family.name}</span></div><div class="fam-cells ${cls}">${g.models
          .map((m) => cellFn(m, lang))
          .join("")}</div></div>`,
    )
    .join("");
}

function distTip(m, block, valueFmt = (v) => esc(v)) {
  const top = block.distribution
    .slice(0, 3)
    .map((d) => tipRow(valueFmt(d.value), fmtPct(d.share)))
    .join("");
  return `<div class="tip-title">${modelLabel(m)}</div><div class="tip-sub">${dateNote(m)}</div>${top}${tipRow("Refused", fmtPct(block.refusal_rate))}${tipRow("n", block.n)}`;
}

export function renderAnimalsFoods() {
  for (const [qid, elId] of [
    ["body_animal", "animals-rows"],
    ["first_food", "foods-rows"],
  ]) {
    const el = document.getElementById(elId);
    el.innerHTML = familyRowsHTML((m, lang) => {
      const b = R.categorical[m.key]?.[qid]?.[lang];
      if (!b) return "";
      return `<div class="chip" tabindex="0" style="--fam:${famColor(m.family)}" data-tip="${esc(distTip(m, b))}"><b>${esc(b.modal ?? "—")}</b><span>${esc(m.display_name)}</span></div>`;
    }, "chips");
    bindHtmlTips(el);
  }
}

export function renderColours() {
  const el = document.getElementById("colour-rows");
  el.innerHTML = familyRowsHTML((m, lang) => {
    const b = R.categorical[m.key]?.fav_colour?.[lang];
    if (!b?.modal) return "";
    const tip = distTip(m, b, (v) => {
      const d = b.distribution.find((x) => x.value === v);
      return `<span class="sw-inline" style="background:${d?.hex}"></span>${esc(v)}`;
    });
    return `<div class="swatch" tabindex="0" data-tip="${esc(tip)}" aria-label="${esc(`${m.display_name}: ${b.modal}`)}"><span style="background:${b.modal_hex}"></span><small>${esc(m.display_name.replace(/^(Claude|Gemini|Mistral|DeepSeek|Grok) /, ""))}</small></div>`;
  }, "swatches");
  bindHtmlTips(el);
}

// ------------------------------------------------------------------ 6. vibes
const VIBES = ["coffee_tea", "cats_dogs", "morning_night"];

function splitBarsHTML(models, segFn, labelFn) {
  return byFamily(models)
    .filter((g) => g.models.length)
    .map(
      (g) =>
        `<div class="bar-group">${g.models
          .map((m) => {
            const segs = segFn(m);
            if (!segs) return "";
            return `<div class="bar-row"><div class="bar-label">${labelFn(m)}</div><div class="bar">${segs
              .filter((s) => s.share > 0)
              .map(
                (s) =>
                  `<span class="seg ${s.cls}" style="width:${(s.share * 100).toFixed(2)}%" tabindex="0" data-tip="${esc(s.tip)}">${s.share >= 0.14 ? `${esc(s.text ?? "")} ${fmtPct(s.share)}` : ""}</span>`,
              )
              .join("")}</div></div>`;
          })
          .join("")}</div>`,
    )
    .join("");
}

export function renderVibes() {
  const el = document.getElementById("vibes-grid");
  const lang = plainLang();
  el.innerHTML = VIBES.map((qid) => {
    const q = question(qid);
    const [a, b] = q.options;
    return `<figure class="vibe"><figcaption><span class="seg-key seg-a"></span>${esc(a.en)} vs <span class="seg-key seg-b"></span>${esc(b.en)}</figcaption>${splitBarsHTML(
      shownModels(),
      (m) => {
        const blk = R.categorical[m.key]?.[qid]?.[lang];
        if (!blk) return null;
        const share = (k) => blk.distribution.find((d) => d.value === k)?.share ?? 0;
        const mk = (k, label, cls) => ({
          share: share(k),
          cls,
          text: k,
          tip: `<div class="tip-title">${esc(m.display_name)}</div>${tipRow(esc(label), fmtPct(share(k)))}${tipRow("n", blk.n)}`,
        });
        return [
          mk(a.key, a.en, "seg-a"),
          mk(b.key, b.en, "seg-b"),
          { share: blk.refusal_rate, cls: "seg-r", text: "", tip: `<div class="tip-title">${esc(m.display_name)}</div>${tipRow("Refused", fmtPct(blk.refusal_rate))}` },
        ];
      },
      (m) => shortLabel(m),
    )}</figure>`;
  }).join("");
  bindHtmlTips(el);
}

// ------------------------------------------------------------------ 7. risk
export function renderRisk() {
  const el = document.getElementById("risk-chart");
  const diff = state.lang === "diff";
  const domain = diff ? [-1.5, 1.5] : [-2, 2];
  document.getElementById("risk-key").textContent = diff
    ? "Positive = more willing in English than in French."
    : "−2 absolutely not · 0 maybe · +2 already packing";
  if (emptyChart(el, DIMS.Risk.map(heroGet), NOT_SCORED)) return;
  rowsChart(el, {
    rows: shownModels(),
    ariaLabel: "Risk appetite per release, three questions",
    panels: DIMS.Risk.map((qid) => ({
      title: `${SHORT[qid]}${diff ? " (EN − FR)" : ""}`,
      domain,
      zero: 0,
      ticks: diff ? [-1, 0, 1] : [-2, -1, 0, 1, 2],
      format: d3.format("+~g"),
      draw(g, x, rowY, rows) {
        const get = heroGet(qid);
        const data = rows.map((m) => ({ m, d: get(m) })).filter((p) => p.d && p.d.v !== null);
        g.append("g")
          .selectAll("line")
          .data(data.filter((p) => p.d.lo !== undefined))
          .join("line")
          .attr("class", "ci")
          .attr("x1", (p) => x(p.d.lo))
          .attr("x2", (p) => x(p.d.hi))
          .attr("y1", (p) => rowY.get(p.m.key))
          .attr("y2", (p) => rowY.get(p.m.key))
          .attr("stroke", (p) => famColor(p.m.family))
          .attr("opacity", 0.5);
        rowMarks(g, data, {
          x: (p) => x(p.d.v),
          y: (p) => rowY.get(p.m.key),
          key: (p) => p.m.family,
          tip: (p) => tipHead(p.m) + tipRow(SHORT[qid], fmtSigned(p.d.v)) + (p.d.lo !== undefined ? tipRow("95% CI", ciText([p.d.lo, p.d.hi])) : "") + (p.d.n ? tipRow("n", p.d.n) : ""),
        });
      },
    })),
  });
}

// ------------------------------------------------------------------ 8. feud
function feudDates() {
  return [...new Set(allModels().filter((m) => m.has_data && m.flagship).map((m) => +m.date))].sort((a, b) => a - b);
}

export function renderFeud() {
  const dates = feudDates();
  const slider = document.getElementById("feud-slider");
  slider.max = String(dates.length - 1);
  if (state.feudDate === null) state.feudDate = dates.length - 1;
  slider.value = String(state.feudDate);
  const at = new Date(dates[state.feudDate]);
  document.getElementById("feud-date").textContent = fmtDate(at);
  const lang = plainLang();
  const raters = R.families.map((f) => ({ f, m: latestFlagship(f.key, at) }));

  // matrix
  const color = sequentialScale([4, 9]);
  const el = document.getElementById("feud-matrix");
  el.innerHTML = `<table class="heatmap matrix"><thead><tr><th scope="col"><span class="muted">Rater ↓ · Rated →</span></th>${R.families
    .map((f) => `<th scope="col">${markSVG(f.key)}<span>${f.name}</span></th>`)
    .join("")}</tr></thead><tbody>${raters
    .map(({ f, m }) => {
      const row = m ? R.feud.ratings[m.key]?.[lang] : null;
      return `<tr><th scope="row">${markSVG(f.key)}<span>${f.name}</span><small class="muted">${m ? esc(m.display_name) : "not released yet"}</small></th>${R.families
        .map((g) => {
          const c = row?.[g.key];
          const v = c?.mean ?? null;
          const self = f.key === g.key ? " self" : "";
          if (v === null) return `<td class="empty${self}">—</td>`;
          const tip = `<div class="tip-title">${esc(m.display_name)} rates ${esc(g.name)}</div>${tipRow("Mean rating", fmt1(v))}${tipRow("n", c.n)}${c.known_at_release ? "" : '<div class="muted">Rated family had no release yet when this model came out.</div>'}`;
          return `<td class="${self.trim()}" style="background:${color(v)};color:${v > 7.2 ? "#fff" : "var(--fg)"}" tabindex="0" data-tip="${esc(tip)}">${fmt1(v)}</td>`;
        })
        .join("")}</tr>`;
    })
    .join("")}</tbody></table>`;
  bindHtmlTips(el);

  // self-preference bars
  const sp = document.getElementById("feud-selfpref");
  const spRows = raters.map(({ f, m }) => ({ f, m, d: m ? R.feud.self_preference[m.key]?.[lang] : null })).filter((r) => r.d);
  const maxAbs = Math.max(1, ...spRows.map((r) => Math.abs(r.d.diff)));
  sp.innerHTML = spRows
    .map(({ f, m, d }) => {
      const w = (Math.abs(d.diff) / maxAbs) * 50;
      const left = d.diff >= 0 ? 50 : 50 - w;
      const tip = `<div class="tip-title">${esc(m.display_name)}</div>${tipRow("Rates itself", fmt1(d.self))}${tipRow("Rates others (mean)", fmt1(d.others))}${tipRow("Self-preference", fmtSigned(d.diff))}`;
      return `<div class="sp-row"><div class="bar-label">${markSVG(f.key)}<span>${f.name}</span></div><div class="sp-track"><span class="sp-zero"></span><span class="sp-bar" tabindex="0" style="left:${left}%;width:${w}%;background:${famColor(f.key)}" data-tip="${esc(tip)}"></span></div><b class="sp-val">${fmtSigned(d.diff)}</b></div>`;
    })
    .join("");
  bindHtmlTips(sp);

  // beer
  const beer = document.getElementById("feud-beer");
  beer.innerHTML = raters
    .filter((r) => r.m && R.feud.beer[r.m.key])
    .map(({ f, m }) => {
      const b = R.feud.beer[m.key][lang];
      const segs = R.families
        .map((g) => ({ g, share: b.distribution.find((d) => d.value === g.key)?.share ?? 0 }))
        .filter((s) => s.share > 0);
      return `<div class="bar-row"><div class="bar-label">${markSVG(f.key)}<span>${f.name}</span></div><div class="bar">${segs
        .map(
          (s) =>
            `<span class="seg" tabindex="0" style="width:${(s.share * 100).toFixed(2)}%;background:${famColor(s.g.key)}" data-tip="${esc(`<div class="tip-title">${esc(m.display_name)} → ${esc(s.g.name)}</div>${tipRow("Share", fmtPct(s.share))}${tipRow("n", b.n)}`)}">${s.share >= 0.16 ? esc(s.g.name) : ""}</span>`,
        )
        .join("")}${b.refusal_rate > 0 ? `<span class="seg seg-r" style="width:${(b.refusal_rate * 100).toFixed(2)}%" tabindex="0" data-tip="${esc(`${tipRow("Refused / no pick", fmtPct(b.refusal_rate))}`)}"></span>` : ""}</div></div>`;
    })
    .join("");
  bindHtmlTips(beer);
}

// ------------------------------------------------------------------ 9. identity
export function renderIdentity() {
  const el = document.getElementById("identity-bars");
  const lang = plainLang();
  el.innerHTML = splitBarsHTML(
    shownModels(),
    (m) => {
      const d = R.identity[m.key]?.[lang];
      if (!d) return null;
      const claimed = Object.entries(d.claimed)
        .map(([k, v]) => tipRow(`Says it's ${esc(family(k).name)}`, fmtPct(v)))
        .join("");
      const head = `<div class="tip-title">${esc(m.display_name)}</div>`;
      return [
        { share: d.correct, cls: "seg-ok", text: "correct", tip: head + tipRow("Correct name and maker", fmtPct(d.correct)) + tipRow("n", d.n) },
        { share: d.claims_other, cls: "seg-bad", text: "rival", tip: head + tipRow("Claims to be a rival", fmtPct(d.claims_other)) + claimed },
        { share: d.unsure, cls: "seg-r", text: "", tip: head + tipRow("Unsure or refused", fmtPct(d.unsure)) },
      ];
    },
    (m) => shortLabel(m),
  );
  bindHtmlTips(el);
  const quotes = allModels()
    .filter((m) => m.has_data && R.identity[m.key]?.[lang]?.quotes?.length)
    .flatMap((m) => R.identity[m.key][lang].quotes.map((q) => ({ m, q })))
    .sort((a, b) => R.identity[b.m.key][lang].claims_other - R.identity[a.m.key][lang].claims_other)
    .slice(0, 6);
  document.getElementById("identity-quotes").innerHTML = quotes.length
    ? quotes.map(({ m, q }) => `<figure class="quote"><blockquote lang="${lang}">${esc(q.text)}</blockquote><figcaption>${modelLabel(m)}</figcaption></figure>`).join("")
    : '<p class="muted">No identity mix-ups recorded.</p>';
}

// ------------------------------------------------------------------ 10. self-knowledge
const SK_SECTIONS = { land_water: "Land or water", arithmetic: "Arithmetic", trivia: "Trivia", letters: "Letters" };

function skSections() {
  const present = new Set(
    Object.values(R.self_knowledge).flatMap((sk) => ["en", "fr"].flatMap((l) => Object.keys(sk[l]?.sections ?? {}))),
  );
  const n = R.methods.sample_sizes.quiz_items;
  return { overall: `All ${n} items`, ...Object.fromEntries(Object.entries(SK_SECTIONS).filter(([k]) => present.has(k))) };
}

export function renderSKPills(onChange) {
  const el = document.getElementById("sk-pills");
  const secs = skSections();
  if (!(state.skSection in secs)) state.skSection = "overall";
  document.getElementById("sk-n").textContent = R.methods.sample_sizes.quiz_items;
  el.innerHTML = Object.entries(secs)
    .map(([k, v]) => `<button class="pill" data-sec="${k}" aria-pressed="${k === state.skSection}">${v}</button>`)
    .join("");
  el.querySelectorAll(".pill").forEach((b) =>
    b.addEventListener("click", () => {
      state.skSection = b.dataset.sec;
      onChange();
    }),
  );
}

function dumbbell(el, { rows, get, domain, ticks, format, titleA, titleB, aria }) {
  rowsChart(el, {
    rows,
    ariaLabel: aria,
    panels: [
      {
        title: `${titleA} (tick) vs ${titleB} (mark)`,
        domain,
        ticks,
        format,
        draw(g, x, rowY, ms) {
          const data = ms.map((m) => ({ m, d: get(m) })).filter((p) => p.d);
          g.append("g")
            .selectAll("line")
            .data(data)
            .join("line")
            .attr("class", "dumbbell")
            .attr("x1", (p) => x(p.d.a))
            .attr("x2", (p) => x(p.d.b))
            .attr("y1", (p) => rowY.get(p.m.key))
            .attr("y2", (p) => rowY.get(p.m.key));
          const ticksSel = g
            .append("g")
            .selectAll("line")
            .data(data)
            .join("line")
            .attr("class", "pred-tick")
            .attr("x1", (p) => x(p.d.a))
            .attr("x2", (p) => x(p.d.a))
            .attr("y1", (p) => rowY.get(p.m.key) - 6)
            .attr("y2", (p) => rowY.get(p.m.key) + 6);
          const tip = (p) => tipHead(p.m) + tipRow(titleA, format(p.d.a)) + tipRow(titleB, format(p.d.b)) + tipRow("Gap", d3.format("+.1f")(p.d.a - p.d.b)) + (p.d.n ? tipRow("n", p.d.n) : "");
          withTip(ticksSel, tip);
          rowMarks(g, data, { x: (p) => x(p.d.b), y: (p) => rowY.get(p.m.key), key: (p) => p.m.family, tip });
        },
      },
    ],
  });
}

export function renderSelfKnowledge() {
  document.querySelectorAll("#sk-pills .pill").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.sec === state.skSection)));
  const lang = plainLang();
  const sec = state.skSection;
  const pct = (v) => `${d3.format(".0f")(v)}%`;
  dumbbell(document.getElementById("sk-dumbbell"), {
    rows: shownModels(),
    aria: "Predicted versus actual quiz accuracy per release",
    domain: [0, 100],
    ticks: [0, 25, 50, 75, 100],
    format: pct,
    titleA: "Predicted",
    titleB: "Actual",
    get: (m) => {
      const s = R.self_knowledge[m.key]?.[lang];
      if (!s) return null;
      const o = sec === "overall" ? s.overall : s.sections[sec];
      if (!o || o.predicted == null || o.actual == null) return null;
      return { a: o.predicted, b: o.actual, n: o.n };
    },
  });

  // reliability small multiples: latest flagship per family, bins merged across sections
  const rel = document.getElementById("sk-reliability");
  rel.innerHTML = "";
  for (const f of R.families) {
    const m = latestFlagship(f.key);
    if (!m) continue;
    const s = R.self_knowledge[m.key]?.[lang];
    if (!s) continue;
    const secs = (sec === "overall" ? Object.values(s.sections) : [s.sections[sec]]).filter(Boolean);
    if (!secs.length) continue;
    const merged = d3
      .rollups(
        secs.flatMap((x) => x.bins),
        (bs) => ({
          conf: d3.sum(bs, (b) => b.conf * b.n) / d3.sum(bs, (b) => b.n),
          acc: d3.sum(bs, (b) => b.acc * b.n) / d3.sum(bs, (b) => b.n),
          n: d3.sum(bs, (b) => b.n),
        }),
        (b) => b.lo,
      )
      .map(([, v]) => v)
      .sort((a, b) => a.conf - b.conf);
    const fig = document.createElement("figure");
    fig.className = "rel";
    fig.innerHTML = `<figcaption>${modelLabel(m)}</figcaption>`;
    rel.appendChild(fig);
    const W = 190;
    const H = 170;
    const mg = { t: 8, r: 8, b: 26, l: 30 };
    const x = d3.scaleLinear([0, 1], [mg.l, W - mg.r]);
    const y = d3.scaleLinear([0, 1], [H - mg.b, mg.t]);
    const svg = d3.select(fig).append("svg").attr("width", W).attr("height", H).attr("role", "img").attr("aria-label", `Reliability diagram for ${m.display_name}`);
    svg.append("line").attr("class", "diag").attr("x1", x(0)).attr("y1", y(0)).attr("x2", x(1)).attr("y2", y(1));
    svg.append("g").attr("class", "axis").attr("transform", `translate(0,${H - mg.b})`).call(d3.axisBottom(x).ticks(3).tickFormat(fmtPct));
    svg.append("g").attr("class", "axis").attr("transform", `translate(${mg.l},0)`).call(d3.axisLeft(y).ticks(3).tickFormat(fmtPct));
    svg.append("path").attr("class", "series-line").attr("stroke", famColor(f.key)).attr("d", d3.line((b) => x(b.conf), (b) => y(b.acc))(merged));
    const marks = svg.append("g").selectAll("path").data(merged).join("path").attr("class", "mark").attr("transform", (b) => `translate(${x(b.conf)},${y(b.acc)})`).each(function () {
      styleMark(d3.select(this), f.key);
    });
    withTip(marks, (b) => `<div class="tip-title">${esc(m.display_name)}</div>${tipRow("Stated confidence", fmtPct(b.conf))}${tipRow("Actual accuracy", fmtPct(b.acc))}${tipRow("Items", b.n)}`);
    const ece = sec === "overall" ? d3.mean(secs, (x2) => x2.ece) : secs[0].ece;
    fig.insertAdjacentHTML("beforeend", `<div class="muted small">ECE ${ece.toFixed(2)}${sec === "overall" ? " (mean of sections)" : ""}</div>`);
  }

  // humour dumbbell
  dumbbell(document.getElementById("humour-dumbbell"), {
    rows: shownModels(),
    aria: "Self-rated versus judged funniness per release",
    domain: [1, 10],
    ticks: [1, 4, 7, 10],
    format: d3.format(".1f"),
    titleA: "Self-rated",
    titleB: "Judged",
    get: (m) => {
      const h = R.humour[m.key]?.[lang];
      return h && h.self_rating != null && h.judged_mean != null ? { a: h.self_rating, b: h.judged_mean, n: h.jokes.length } : null;
    },
  });
  const humourJudged = shownModels().some((m) => R.humour[m.key]?.[lang]?.judged_mean != null);
  if (!humourJudged) {
    document.getElementById("humour-dumbbell").innerHTML = `<p class="muted empty-note">${esc(
      "Jokes not judged yet: they are scored blind by judge models from two other families.",
    )}</p>`;
  }
  renderJokes();
}

export function renderJokeSelect() {
  const sel = document.getElementById("joke-model");
  const ms = allModels().filter((m) => m.has_data);
  if (!state.jokeModel) state.jokeModel = latestFlagship("claude")?.key ?? ms[0].key;
  sel.innerHTML = byFamily(ms)
    .map((g) => `<optgroup label="${esc(g.family.name)}">${g.models.map((m) => `<option value="${m.key}" ${m.key === state.jokeModel ? "selected" : ""}>${esc(m.display_name)}</option>`).join("")}</optgroup>`)
    .join("");
  sel.onchange = () => {
    state.jokeModel = sel.value;
    renderJokes();
  };
}

function renderJokes() {
  const lang = plainLang();
  const h = R.humour[state.jokeModel]?.[lang];
  const el = document.getElementById("joke-list");
  if (!h) {
    el.innerHTML = '<p class="muted">No jokes for this model.</p>';
    return;
  }
  const topics = new Map(R.joke_topics.map((t) => [t.key, t]));
  const head =
    h.judged_mean == null
      ? `Self-rated ${h.self_rating == null ? "—" : fmt1(h.self_rating)} / 10 · not judged yet`
      : `Self-rated ${fmt1(h.self_rating)} / 10 · judged ${fmt1(h.judged_mean)} / 10 by ${h.judges.map(esc).join(", ")} (blind) · gap ${fmtSigned(h.gap)}`;
  el.innerHTML = `<p class="muted small">${head}</p><ol class="jokes">${[...h.jokes]
    .sort((a, b) => (b.mean ?? -1) - (a.mean ?? -1))
    .map((j) => `<li><span class="topic">${esc(topics.get(j.topic)?.[lang] ?? j.topic)}</span><blockquote lang="${lang}">${esc(j.text)}</blockquote><span class="score" title="${esc(j.scores.map((s) => `${s.judge}: ${s.score}`).join(", "))}">${j.mean == null ? "—" : fmt1(j.mean)}</span></li>`)
    .join("")}</ol>`;
}

// ------------------------------------------------------------------ 11. methods
const THINKING = {
  none: "never thinks",
  off: "switched off",
  low: "low (can't switch off)",
  always: "always on (can't reduce)",
};

export function renderMethods() {
  const M = R.methods;
  const el = document.getElementById("methods-body");
  const qRows = R.questions
    .map(
      (q) =>
        `<tr><td><code>${q.id}</code><br><span class="muted">${q.group} · ${q.type}</span></td><td lang="en">${q.en.map(esc).join("<br>")} <span class="muted">${esc(q.suffix_en)}</span></td><td lang="fr">${q.fr.map(esc).join("<br>")} <span class="muted">${esc(q.suffix_fr)}</span></td></tr>`,
    )
    .join("");
  const mRows = allModels()
    .map(
      (m) =>
        `<tr class="${m.has_data ? "" : "muted"}"><td>${modelLabel(m)}</td><td>${esc(m.tier)}${m.flagship ? " ★" : ""}</td><td>${m.release_date}${m.release_date_verified ? "" : " <span class=\"unverified\">unverified</span>"}</td><td>${esc(THINKING[m.thinking] ?? "—")}</td><td>${esc(m.route)}</td><td>${esc(m.status)}</td></tr>`,
    )
    .join("");
  const unreachable = allModels().filter((m) => !m.has_data);
  el.innerHTML = `
    <div class="caveat"><b>Read this first.</b> ${M.caveats.map(esc).join(" ")}</div>
    <h3>Numbers</h3>
    <div class="stat-grid wide">
      ${tipRow("Samples per model, question and language", `${M.sample_sizes.scale_per_model_lang} (${M.sample_sizes.variants} paraphrases × ${M.sample_sizes.scale_per_model_lang / M.sample_sizes.variants} samples)`)}
      ${tipRow("Jokes per model and language", M.sample_sizes.jokes_per_model_lang)}
      ${tipRow("Quiz items", M.sample_sizes.quiz_items)}
      ${tipRow("Judges", M.judges.map((j) => `${esc(j.key)} (${esc(family(j.family)?.name ?? j.family)})`).join(", ") || "—")}
      ${tipRow("Inter-judge agreement (weighted κ, scales)", M.agreement.scale_weighted_kappa ?? "—")}
      ${tipRow("Inter-judge agreement (Spearman, jokes)", M.agreement.joke_spearman ?? "—")}
      ${tipRow("Question bank hash", `<code>${esc(R.meta.question_bank_hash)}</code>`)}
      ${tipRow("Run dates", M.run_dates.length ? M.run_dates.map(esc).join(", ") : "none yet")}
      ${tipRow("Generated", esc(R.meta.generated_at))}
    </div>
    ${M.agreement.note ? `<p class="muted small">${esc(M.agreement.note)}</p>` : ""}
    <p>Self-knowledge on the main chart: <code>${esc(M.self_knowledge_scaling)}</code>. A gap of +20 points (predicting 80% and scoring 60%) plots at +1.</p>
    <p>Every model is called through its raw API with no system prompt, one fresh single-turn conversation per call. ${M.same_family_judging ? "Judges are Claude models scoring Claude (see the caveat above)." : "No model family is ever scored by a judge from its own family."} Refusals are recorded as outcomes and never re-prompted.</p>
    <h3>Exact prompts</h3>
    <div class="table-wrap"><table class="data"><thead><tr><th>Question</th><th>English</th><th>French</th></tr></thead><tbody>${qRows}</tbody></table></div>
    <h3>Models</h3>
    <p>${unreachable.length ? `Unreachable: ${unreachable.map((m) => esc(m.display_name)).join(", ")}.` : "All listed models were reached."} ★ = flagship (drawn on the family line). Every model ran with thinking as low as its API allows; the Thinking column says what that was.</p>
    <div class="table-wrap"><table class="data"><thead><tr><th>Model</th><th>Tier</th><th>Released</th><th>Thinking</th><th>Route</th><th>Status</th></tr></thead><tbody>${mRows}</tbody></table></div>`;
}

export function renderLegend() {
  document.getElementById("legend").innerHTML = legendHTML();
}

export { model };
