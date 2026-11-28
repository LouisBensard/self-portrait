// Entry point: load results.json, wire global controls, render every section.
import { applyTheme, closePanel, hideTip, onSystemThemeChange, setResults, state, R } from "./js/lib.js";
import * as S from "./js/sections.js";

function renderAll() {
  applyTheme();
  S.renderLegend();
  S.renderHero();
  S.renderProfile(rerenderHeroAndProfile);
  S.renderBody();
  S.renderAnimalsFoods();
  S.renderColours();
  S.renderVibes();
  S.renderRisk();
  S.renderFeud();
  S.renderIdentity();
  S.renderSelfKnowledge();
  S.renderMethods();
  S.diffNotes();
}

function rerenderHeroAndProfile() {
  S.renderHero();
  S.renderProfile(rerenderHeroAndProfile);
}

function wireControls() {
  document.querySelectorAll("[data-lang]").forEach((b) =>
    b.addEventListener("click", () => {
      state.lang = b.dataset.lang;
      document.querySelectorAll("[data-lang]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      renderAll();
    }),
  );
  document.getElementById("all-tiers").addEventListener("change", (e) => {
    state.allTiers = e.target.checked;
    renderAll();
  });
  const themeBtn = document.getElementById("theme-btn");
  const order = ["auto", "light", "dark"];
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

async function main() {
  try {
    const res = await fetch("data/results.json", { cache: "no-cache" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    setResults(await res.json());
  } catch (err) {
    document.getElementById("load-error").hidden = false;
    document.getElementById("load-error").textContent = `Could not load data/results.json (${err.message}). Run \`selfportrait mock\` and serve the site with \`selfportrait site serve\`.`;
    return;
  }
  document.getElementById("mock-badge").hidden = !R.meta.mock;
  document.body.classList.toggle("is-mock", Boolean(R.meta.mock));
  S.renderHeroPills(rerenderHeroAndProfile);
  S.renderSKPills(S.renderSelfKnowledge);
  S.renderJokeSelect();
  wireControls();
  renderAll();
}

main();
