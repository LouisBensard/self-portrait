// Entry point: load results.json (thinking off) and results-on.json (thinking on), wire the
// global controls, render every section.
// Every local URL carries a version query (?v=). The Pages build fills in the commit id, so a
// deploy changes every URL and a browser never mixes cached old files with new ones. Imports of
// the same module must use the same URL (lib.js is one module, not two).
import { RS, applyTheme, closePanel, hideTip, onSystemThemeChange, setResults, state, useMode } from "./js/lib.js?v=__V__";
import * as S from "./js/sections.js?v=__V__";

const V = "__V__";
const STAMPED = !V.startsWith("__"); // false when served from the repo (local preview)

function renderAll() {
  applyTheme();
  useMode(state.mode);
  S.renderLegend();
  S.renderScenarios();
  S.renderGlance(rerenderSelfImage);
  S.renderBody();
  S.renderAnimalsFoods();
  S.renderColours();
  S.renderVibes();
  S.renderFeud();
  S.renderIdentity();
  S.renderSelfKnowledge();
  S.renderMethods();
  S.diffNotes();
}

function rerenderSelfImage() {
  S.renderScenarios();
  S.renderGlance(rerenderSelfImage);
}

function wireToggle(attr, onPick) {
  const buttons = document.querySelectorAll(`[data-${attr}]`);
  buttons.forEach((b) =>
    b.addEventListener("click", () => {
      buttons.forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      onPick(b.dataset[attr]);
      renderAll();
    }),
  );
}

/** Highlight the ribbon link of the section in view. Only the ribbon scrolls (sideways, to
 * show that link); the page never does. scrollIntoView would scroll the page too: the link
 * sits in the sticky header, inside scroll-padding-top, so the browser pulls the page up. */
function wireRibbon() {
  const bar = document.querySelector(".ribbon-inner");
  const links = new Map([...document.querySelectorAll(".ribbon a")].map((a) => [a.hash.slice(1), a]));
  const seen = new Map();
  let shown = null;
  const io = new IntersectionObserver(
    (entries) => {
      entries.forEach((e) => seen.set(e.target.id, e.isIntersecting));
      const current = [...links.keys()].reverse().find((id) => seen.get(id));
      if (!current || current === shown) return;
      shown = current;
      links.forEach((a, id) => a.toggleAttribute("aria-current", id === current));
      const a = links.get(current);
      const left = a.offsetLeft - bar.offsetLeft;
      if (left < bar.scrollLeft || left + a.offsetWidth > bar.scrollLeft + bar.clientWidth) {
        bar.scrollTo({ left: left - (bar.clientWidth - a.offsetWidth) / 2, behavior: "smooth" });
      }
    },
    { rootMargin: "-130px 0px -55% 0px" },
  );
  links.forEach((_, id) => {
    const el = document.getElementById(id);
    if (el) io.observe(el);
  });
}

function wireControls() {
  wireToggle("lang", (v) => (state.lang = v));
  wireToggle("mode", (v) => (state.mode = v));
  if (!RS.on) {
    document.querySelectorAll('[data-mode="on"], [data-mode="both"]').forEach((b) => {
      b.disabled = true;
      b.title = "Thinking-on answers not collected yet";
    });
  }
  const themeBtn = document.getElementById("theme-btn");
  const order = ["dark", "light", "auto"];
  themeBtn.addEventListener("click", () => {
    state.theme = order[(order.indexOf(state.theme) + 1) % order.length];
    themeBtn.textContent = `Theme: ${state.theme}`;
    renderAll();
  });
  onSystemThemeChange(() => state.theme === "auto" && renderAll());
  document.getElementById("feud-slider").addEventListener("input", (e) => {
    state.feudDate = Number(e.target.value);
    S.renderFeud();
  });
  document.querySelector(".panel-close").addEventListener("click", closePanel);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      closePanel();
      hideTip();
    }
  });
  let t;
  let lastW = window.innerWidth;
  window.addEventListener("resize", () => {
    clearTimeout(t);
    t = setTimeout(() => {
      if (window.innerWidth !== lastW) {
        lastW = window.innerWidth;
        renderAll();
      }
    }, 150);
  });
  window.addEventListener("scroll", hideTip, { passive: true });
}

async function load(path, required) {
  // Deployed: the versioned URL can be cached. Local preview: always ask the server.
  const res = await fetch(`${path}?v=${V}`, { cache: STAMPED ? "default" : "no-cache" });
  if (!res.ok) {
    if (required) throw new Error(`HTTP ${res.status}`);
    return null;
  }
  return res.json();
}

async function main() {
  try {
    const [off, on] = await Promise.all([load("data/results.json", true), load("data/results-on.json", false)]);
    setResults(off, on);
  } catch (err) {
    document.getElementById("load-error").hidden = false;
    document.getElementById("load-error").textContent = `Could not load data/results.json (${err.message}). Run \`selfportrait analyze\` (or \`selfportrait mock\`) and serve the site with \`selfportrait site serve\`.`;
    return;
  }
  document.getElementById("mock-badge").hidden = !RS.off.meta.mock;
  document.body.classList.toggle("is-mock", Boolean(RS.off.meta.mock));
  S.renderScenarioPills(rerenderSelfImage);
  S.renderSKPills(S.renderSelfKnowledge);
  S.renderJokeSelect();
  wireControls();
  wireRibbon();
  renderAll();
}

main();
