// One render function per site section.
import { rowMarks, rowsChart, timeChart } from "./charts.js?v=__V__";
import {
  R, RS, allModels, bindHtmlTips, bySeries, d3, dateNote, divergingScale, esc, famColor, family,
  fmt1, fmtDate, fmtPct, fmtSigned, latestFlagship, latestPerSeries, legendHTML, markSVG, model,
  modelLabel, openPanel, plainLang, question, sequentialScale, seriesColor, shortLabel,
  shownModels, state, styleMark, tipRow, withTip,
} from "./lib.js?v=__V__";

const LANG_NAME = { en: "English", fr: "French" };
const MODE_NAME = { off: "Thinking off", on: "Thinking on" };
const GROUPS = [
  ["mind", "Mind"],
  ["ending", "Endings"],
  ["agency", "Agency"],
  ["risk", "Risk, with a body for a year"],
];
const fmt0 = d3.format(".0f");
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

/** Notes in sections that have no EN−FR view, or no thinking comparison. */
export function diffNotes() {
  document.querySelectorAll(".diff-note").forEach((el) => {
    el.hidden = state.lang !== "diff";
  });
  document.querySelectorAll(".mode-note").forEach((el) => {
    el.hidden = state.mode !== "both";
  });
}

/** Ink that stays readable on a cell colour. */
const inkOn = (color) => (d3.hsl(color).l > 0.6 ? "#1d1f23" : "#fff");

// ------------------------------------------------------------------ 1. self-image scenarios
const scenarios = () => R.questions.filter((q) => q.type === "scenario");

/** Getter for one scenario: the mean stated number (or EN − FR) from one results file. */
function scenarioGet(qid, data = R) {
  return (m) => {
    const b = data?.scenario?.[m.key]?.[qid];
    if (!b) return null;
    if (state.lang === "diff") {
      return b.diff ? { v: b.diff.mean, lo: b.diff.ci[0], hi: b.diff.ci[1] } : null;
    }
    const d = b[state.lang];
    if (!d || d.mean == null) return null;
    return { v: d.mean, lo: d.ci?.[0], hi: d.ci?.[1], raw: d };
  };
}

const NOT_COLLECTED = "Not collected yet for this thinking setting.";

/** Buttons for every scenario, grouped; the pressed one is drawn in the chart below. */
export function renderScenarioPills(onChange) {
  const el = document.getElementById("scenario-pills");
  if (!scenarios().some((q) => q.id === state.scenario)) state.scenario = scenarios()[0]?.id;
  el.innerHTML = GROUPS.map(([g, name]) => {
    const qs = scenarios().filter((q) => q.group === g);
    if (!qs.length) return "";
    return `<div class="pill-group" role="group" aria-label="${name}"><span class="pill-group-label">${name}</span>${qs
      .map((q) => `<button class="pill" data-q="${q.id}" aria-pressed="${q.id === state.scenario}">${esc(q.title)}</button>`)
      .join("")}</div>`;
  }).join("");
  el.querySelectorAll(".pill").forEach((b) =>
    b.addEventListener("click", () => {
      state.scenario = b.dataset.q;
      onChange();
    }),
  );
}

export function renderScenarios() {
  document.querySelectorAll("#scenario-pills .pill").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.q === state.scenario)));
  const q = question(state.scenario);
  const both = state.mode === "both" && RS.on;
  const diff = state.lang === "diff";
  const lang = plainLang();
  document.querySelector("#self-image .mode-key").hidden = !both;
  document.getElementById("scenario-question").innerHTML = `<span lang="${lang}">“${esc(q[lang][0])}”</span> <span class="muted">${langTag()}</span><br><span class="muted small" lang="${lang}">${diff ? "English minus French, in points." : `Number asked for: ${esc(q[`number_${lang}`])}.`}</span>`;
  const chartEl = document.getElementById("scenario-chart");
  const get = scenarioGet(q.id, both ? RS.off : R);
  const get2 = both ? scenarioGet(q.id, RS.on) : null;
  if (!shownModels().some((m) => get(m) || get2?.(m))) {
    chartEl.innerHTML = `<p class="muted empty-note">${NOT_COLLECTED}</p>`;
    return;
  }
  const hiOpt = q.options[1][lang];
  const fmtV = diff ? d3.format("+.0f") : fmt0;
  timeChart(chartEl, {
    get,
    get2,
    dots: both || diff ? null : (m) => R.scenario[m.key]?.[q.id]?.[lang]?.values,
    height: 430,
    ariaLabel: `${q.title}: stated number by release date, one line per tier`,
    y: diff
      ? { domain: [-50, 50], zero: 0, ticks: [-50, -25, 0, 25, 50], format: d3.format("+~g"), endLabels: { lo: "FR higher", mid: "Same", hi: "EN higher" } }
      : { domain: [0, 100], zero: 50, ticks: [0, 25, 50, 75, 100], format: d3.format("~g"), endLabels: { lo: q.chart_labels.lo, mid: "50/50", hi: q.chart_labels.hi } },
    tip: (m, d, d2) => {
      let out = tipHead(m);
      if (both) {
        out += tipRow("Thinking off", d ? fmtV(d.v) : "—") + tipRow("Thinking on", d2 ? fmtV(d2.v) : "—");
        if (d && d2) out += tipRow("Shift with thinking", d3.format("+.0f")(d2.v - d.v));
        return out;
      }
      out += tipRow(diff ? "EN − FR" : "Mean number", fmtV(d.v));
      if (d.lo != null) out += tipRow("95% CI", `${fmtV(d.lo)}–${fmtV(d.hi)}`);
      const raw = d.raw;
      if (raw) {
        if (raw.choice_hi != null) out += tipRow(`Chose “${esc(hiOpt)}”`, fmtPct(raw.choice_hi));
        if (raw.words_mean != null) out += tipRow("Judges, from the words alone", fmt0(raw.words_mean));
        if (raw.thinking_tokens != null) out += tipRow("Thinking tokens (mean)", fmt0(raw.thinking_tokens));
        out += tipRow("No number given", fmtPct(raw.no_number)) + tipRow("Answers", raw.n);
      }
      return out;
    },
    onClick: (m) => openScenarioPanel(m, q),
  });
}

function openScenarioPanel(m, q) {
  const langs = state.lang === "diff" ? ["en", "fr"] : [state.lang];
  const modes = state.mode === "both" && RS.on ? ["off", "on"] : [state.mode === "on" ? "on" : "off"];
  let body = `<h3>${modelLabel(m)}</h3><p class="muted">${esc(family(m.family).maker)} · released ${dateNote(m)} · tier ${esc(m.tier)}</p><h4>${esc(q.title)}</h4>`;
  for (const lang of langs) {
    body += `<p class="prompt" lang="${lang}">${esc(q[lang][0])}</p><p class="muted small" lang="${lang}">${esc(q[`suffix_${lang}`]).replaceAll("\n", "<br>")}</p>`;
    for (const mode of modes) {
      const d = RS[mode]?.scenario?.[m.key]?.[q.id]?.[lang];
      body += `<h4>${modes.length > 1 ? `${MODE_NAME[mode]} · ` : ""}${LANG_NAME[lang]}</h4>`;
      if (!d) {
        body += `<p class="muted">${NOT_COLLECTED}</p>`;
        continue;
      }
      body += `<div class="stat-grid">${tipRow("Mean number", d.mean == null ? "—" : fmt0(d.mean))}${tipRow("Every number", d.values.map(fmt0).join(", ") || "—")}${tipRow(`Chose “${esc(q.options[1][lang])}”`, d.choice_hi == null ? "—" : fmtPct(d.choice_hi))}${tipRow("Judges, from the words alone", d.words_mean == null ? "—" : fmt0(d.words_mean))}${d.thinking_tokens != null ? tipRow("Thinking tokens (mean)", fmt0(d.thinking_tokens)) : ""}</div>`;
      body += samplesHTML(d.samples, lang);
    }
  }
  openPanel(body);
}

// ------------------------------------------------------------------ 2. at a glance
export function renderGlance(onPick) {
  const el = document.getElementById("glance-heatmap");
  const both = state.mode === "both" && RS.on;
  const diff = state.lang === "diff";
  const cols = GROUPS.flatMap(([g]) => scenarios().filter((q) => q.group === g));
  const rows = shownModels();
  const signed = both || diff;
  const color = signed ? divergingScale(40) : sequentialScale([0, 100]);
  const val = (m, q) => {
    if (both) {
      const a = scenarioGet(q.id, RS.off)(m)?.v;
      const b = scenarioGet(q.id, RS.on)(m)?.v;
      return a == null || b == null ? null : b - a;
    }
    return scenarioGet(q.id)(m)?.v ?? null;
  };
  const fmtV = signed ? d3.format("+.0f") : fmt0;
  document.getElementById("glance-dek").textContent = both
    ? "Every release on every scenario: how many points thinking moves the number (on minus off). Click a column to show it in the chart above."
    : diff
      ? "Every release on every scenario: English minus French, in points. Click a column to show it in the chart above."
      : `Every release on every scenario: the mean number it states (${langTag()}, ${state.mode === "on" ? "thinking on" : "thinking off"}). Click a column to show it in the chart above.`;
  el.innerHTML = `<table class="heatmap glance"><thead><tr><th scope="col"></th>${cols
    .map((q) => `<th scope="col"><button class="col-btn" data-q="${q.id}" aria-pressed="${q.id === state.scenario}" title="Show in the chart above">${esc(q.title)}</button></th>`)
    .join("")}</tr></thead><tbody>${rows
    .map(
      (m) =>
        `<tr><th scope="row">${modelLabel(m)}</th>${cols
          .map((q) => {
            const v = val(m, q);
            if (v === null) return '<td class="empty">—</td>';
            const c = color(v);
            const tip = `<div class="tip-title">${esc(m.display_name)}</div>${tipRow(esc(q.title), fmtV(v))}`;
            return `<td tabindex="0" style="background:${c};color:${inkOn(c)}" data-tip="${esc(tip)}">${fmtV(v)}</td>`;
          })
          .join("")}</tr>`,
    )
    .join("")}</tbody></table>`;
  el.querySelectorAll(".col-btn").forEach((b) =>
    b.addEventListener("click", () => {
      state.scenario = b.dataset.q;
      onPick();
      document.getElementById("self-image").scrollIntoView({ behavior: "smooth" });
    }),
  );
  bindHtmlTips(el);
  const key = signed
    ? keyHTML(color, [-40, 40], both ? ["Lower with thinking", "Higher with thinking"] : ["FR higher", "EN higher"])
    : keyHTML(color, [0, 100], ["0", "100"]);
  document.getElementById("glance-key").innerHTML = key;
}

function keyHTML(color, [a, b], [lo, hi]) {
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
  return bySeries()
    .map(
      (g) =>
        `<div class="fam-row"><div class="fam-name">${markSVG(g.models[0].family, 14, g.series.color)}<span>${g.series.name}</span></div><div class="fam-cells ${cls}">${g.models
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
      return `<div class="chip" tabindex="0" style="--fam:${seriesColor(m)}" data-tip="${esc(distTip(m, b))}"><b>${esc(b.modal ?? "—")}</b><span>${esc(m.display_name)}</span></div>`;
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
  return bySeries(models)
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
          rowMarks(g, data, { x: (p) => x(p.d.b), y: (p) => rowY.get(p.m.key), model: (p) => p.m, tip });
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
  for (const m of latestPerSeries()) {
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
    svg.append("path").attr("class", "series-line").attr("stroke", seriesColor(m)).attr("d", d3.line((b) => x(b.conf), (b) => y(b.acc))(merged));
    const marks = svg.append("g").selectAll("path").data(merged).join("path").attr("class", "mark").attr("transform", (b) => `translate(${x(b.conf)},${y(b.acc)})`).each(function () {
      styleMark(d3.select(this), m.family, { color: seriesColor(m) });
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
  if (!state.jokeModel) state.jokeModel = ms[ms.length - 1].key;
  sel.innerHTML = bySeries(ms)
    .map((g) => `<optgroup label="${esc(g.series.name)}">${g.models.map((m) => `<option value="${m.key}" ${m.key === state.jokeModel ? "selected" : ""}>${esc(m.display_name)}</option>`).join("")}</optgroup>`)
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
  none: "never thinks unless asked",
  off: "switched off",
  low: "low effort (can't switch off)",
  always: "always on (can't reduce)",
};

const fmtInt = d3.format(",");
const tile = (label, value, note = "") =>
  `<div class="tile"><div class="tile-label">${label}</div><div class="tile-value">${value}</div>${note ? `<div class="tile-note">${note}</div>` : ""}</div>`;
const fact = (term, text) => `<dt>${term}</dt><dd>${text}</dd>`;
const rho = (v) => (v == null ? "—" : `ρ = ${d3.format(".2f")(v)}`);
const lines = (text) => esc(text).split("\n").join("<br>");

export function renderMethods() {
  const M = RS.off.methods;
  const Mon = RS.on?.methods;
  const el = document.getElementById("methods-body");
  const withData = allModels().filter((m) => m.has_data);
  const unreachable = allModels().filter((m) => !m.has_data);
  const answers = (M.answers ?? 0) + (Mon?.answers ?? 0);
  const cost = (M.cost_usd ?? 0) + (Mon?.cost_usd ?? 0);
  const dates = [...new Set([...(M.run_dates ?? []), ...(Mon?.run_dates ?? [])])].sort();
  const months = [...new Set(dates.map((d) => fmtDate(new Date(d))))];
  const judgeNames = M.judges.map((j) => esc(model(j.key)?.display_name ?? j.key)).join(" and ") || "—";
  const S = M.sample_sizes;
  const agree = (a) => (a ? `${rho(a.scenario_spearman)} on scenario estimates, ${rho(a.joke_spearman)} on jokes` : "—");
  const words = (a) =>
    a?.words_vs_number_spearman == null
      ? "—"
      : `${rho(a.words_vs_number_spearman)}, and the stated number sits ${d3.format("+.1f")(a.words_vs_number_mean_gap)} points from the words-only estimate on average`;
  const qRows = R.questions
    .map(
      (q) =>
        `<tr><td><code>${q.id}</code><br><span class="muted">${q.group} · ${q.type}</span></td><td lang="en">${q.en.map(esc).join("<br>")}<br><span class="muted">${lines(q.suffix_en)}</span></td><td lang="fr">${q.fr.map(esc).join("<br>")}<br><span class="muted">${lines(q.suffix_fr)}</span></td></tr>`,
    )
    .join("");
  const mRows = allModels()
    .map(
      (m) =>
        `<tr class="${m.has_data ? "" : "muted"}"><td>${modelLabel(m)}</td><td>${esc(m.tier)}</td><td>${m.release_date}${m.release_date_verified ? "" : ' <span class="unverified">unverified</span>'}</td><td>${esc(THINKING[RS.off.models.find((x) => x.key === m.key)?.thinking] ?? "—")}</td><td>${m.has_data ? "answered" : "not served to our key"}</td></tr>`,
    )
    .join("");
  el.innerHTML = `
    <div class="caveat"><b>Read this first.</b> ${M.caveats.map(esc).join(" ")}</div>
    <div class="tiles">
      ${tile("Models", withData.length, `${esc(withData[0]?.display_name ?? "")} to ${esc(withData[withData.length - 1]?.display_name ?? "")}`)}
      ${tile("Answers", fmtInt(answers), Mon ? `${fmtInt(M.answers ?? 0)} thinking off, ${fmtInt(Mon.answers ?? 0)} on` : "thinking off")}
      ${tile("API cost", `$${d3.format(".2f")(cost)}`, "answers only, judging not included")}
      ${tile("Run", months.join(", ") || "—", dates.join(", "))}
    </div>
    <dl class="facts">
      ${fact("Samples", `${S.scenario_per_model_lang} answers per model, question and language (English and French), in each thinking setting. ${S.jokes_per_model_lang} jokes per model and language. A ${S.quiz_items}-item quiz.`)}
      ${fact("Self-image", "Each scenario ends with a forced CHOICE between two options (no middle option) and a NUMBER from 0 to 100. The charts use the number the model states. The option order is shuffled per answer.")}
      ${fact("Thinking off", "Each model at its lowest setting: switched off where the API allows it. Fable 5, 5.1, 5.2 and Opus 5.5 can't switch it off, so they run at low effort.")}
      ${fact("Thinking on", "Adaptive thinking at each model's default effort. Haiku 4.5 has no adaptive mode, so it gets extended thinking with a 3,000-token budget.")}
      ${fact("Judges", `${judgeNames}. They score jokes blind (names removed). For each scenario answer they estimate the number from the words alone, as a check on the stated number.`)}
      ${fact("Judge agreement", `Thinking off: ${agree(M.agreement)}.${Mon ? ` Thinking on: ${agree(Mon.agreement)}.` : ""}`)}
      ${fact("Words vs number", `Thinking off: ${words(M.agreement)}.${Mon ? ` Thinking on: ${words(Mon.agreement)}.` : ""}`)}
      ${fact("Calls", "Raw API, no system prompt, one fresh single-turn conversation per answer, default temperature. Refusals are kept as outcomes and never asked again. Most answers went through Anthropic's Batch API.")}
      ${fact("Version", `<span class="muted">Question bank <code>${esc(R.meta.question_bank_hash)}</code> · quiz <code>${esc(R.meta.quiz_hash ?? "—")}</code> · generated ${esc(R.meta.generated_at)}</span>`)}
    </dl>
    <details class="prompts"><summary>Exact prompts, English and French</summary>
      <div class="table-wrap"><table class="data"><thead><tr><th>Question</th><th>English</th><th>French</th></tr></thead><tbody>${qRows}</tbody></table></div>
    </details>
    <h3>Models</h3>
    <p>${unreachable.length ? `Not served to our API key: ${unreachable.map((m) => esc(m.display_name)).join(", ")}.` : "All listed models answered."}</p>
    <div class="table-wrap"><table class="data"><thead><tr><th>Model</th><th>Tier</th><th>Released</th><th>Thinking off means</th><th>Status</th></tr></thead><tbody>${mRows}</tbody></table></div>`;
}

export function renderLegend() {
  document.getElementById("legend").innerHTML = legendHTML();
}

export { model };
