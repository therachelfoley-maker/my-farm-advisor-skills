#!/usr/bin/env node
/*
 * Dependency-free interaction smoke test for the generated dashboard HTML.
 *
 * Usage: node tests/interaction_smoke.mjs /path/to/dashboard.html
 *
 * Builds a tiny fake DOM from the real interactive elements in the page, runs
 * the page's own inline interaction scripts, and simulates main-field
 * selection, comparison-map selection, keyboard access to grey-field reasons,
 * soil-view switching, the bottom crop/weather overview toggles and field
 * weather links, the farm-wide diagnostics overview selection (button/row
 * clicks select the field and focus/scroll its field card), and the interactive
 * weather figure (series, year comparison, month buttons and keyboard/touch
 * month targets). Static diagnostics/render checks are verified by the Python
 * integration tests.
 */

import fs from "node:fs";
import vm from "node:vm";

const htmlPath = process.argv[2];
if (!htmlPath) {
  console.error("usage: node interaction_smoke.mjs <dashboard.html>");
  process.exit(2);
}
const html = fs.readFileSync(htmlPath, "utf8");
const failures = [];
const check = (condition, message) => {
  if (!condition) failures.push(message);
};

class ClassList {
  constructor(initial = "") {
    this.set = new Set(initial.split(/\s+/).filter(Boolean));
  }
  add(...names) { names.forEach((n) => this.set.add(n)); }
  remove(...names) { names.forEach((n) => this.set.delete(n)); }
  contains(name) { return this.set.has(name); }
  toggle(name, force) {
    if (force === undefined) {
      if (this.set.has(name)) { this.set.delete(name); return false; }
      this.set.add(name); return true;
    }
    if (force) { this.set.add(name); return true; }
    this.set.delete(name); return false;
  }
  toArray() { return [...this.set]; }
}

class Element {
  constructor(attrs = {}) {
    this.attrs = { ...attrs };
    this.classList = new ClassList(attrs.class || "");
    this.listeners = {};
    this.textContent = "";
    this.innerHTML = "";
    this.value = attrs.value || "";
    this.hidden = Object.prototype.hasOwnProperty.call(attrs, "hidden");
    this.focused = false;
    this.scrolledIntoView = false;
  }
  getAttribute(name) {
    const value = this.attrs[name];
    return value === undefined || value === null ? null : String(value);
  }
  setAttribute(name, value) { this.attrs[name] = String(value); }
  removeAttribute(name) { delete this.attrs[name]; }
  appendChild(child) { (this.children ||= []).push(child); this.lastChild = child; return child; }
  cloneNode(deep) {
    const copy = new Element({ ...this.attrs });
    if (deep) copy.innerHTML = this.innerHTML;
    return copy;
  }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  dispatch(type, event = {}) {
    const payload = { preventDefault() {}, ...event };
    for (const fn of this.listeners[type] || []) fn(payload);
  }
  click() { this.dispatch("click"); }
  focus() { this.focused = true; }
  scrollIntoView() { this.scrolledIntoView = true; }
  closest(selector) {
    if (selector.startsWith(".")) return this.classList.contains(selector.slice(1)) ? this : null;
    return null;
  }
}

const decode = (s) => s
  .replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">")
  .replace(/&quot;/g, '"').replace(/&#x27;|&#39;/g, "'");

const parseOneTag = (tag) => {
  const attrs = {};
  for (const a of tag.matchAll(/([a-zA-Z_:][-a-zA-Z0-9_:.]*)="([^"]*)"/g)) {
    attrs[a[1]] = decode(a[2]);
  }
  if (/\shidden(?:\s|>|=)/.test(tag)) attrs.hidden = "";
  return new Element(attrs);
};

const parseTagsIn = (source, regex) => [...source.matchAll(regex)].map((m) => parseOneTag(m[0]));
const parseTags = (regex) => parseTagsIn(html, regex);

const mapFields = parseTags(/<g class="[^"]*map-field[^"]*"[^>]*>/g);
const selectButtons = parseTags(/<button type="button" class="[^"]*field-select-btn[^"]*"[^>]*>/g);
const detailCards = parseTags(/<article class="[^"]*field-detail[^"]*"[^>]*>/g);
const focusCards = parseTags(/<article class="[^"]*field-focus[^"]*"[^>]*>/g);
const comparisonFields = parseTags(/<g class="[^"]*comparison-field[^"]*"[^>]*>/g);
const comparisonButtons = parseTags(/<button type="button" class="[^"]*comparison-select-btn[^"]*"[^>]*>/g);
const comparisonDetails = parseTags(/<article class="[^"]*comparison-detail[^"]*"[^>]*>/g);
const comparisonReasons = parseTags(/<li class="[^"]*comparison-reason-item[^"]*"[^>]*>/g);
const overviewButtons = parseTags(/<button type="button" class="[^"]*overview-toggle-btn[^"]*"[^>]*>/g);
const overviewPanels = parseTags(/<div class="[^"]*overview-panel[^"]*"[^>]*>/g);
const fieldWeatherLinks = parseTags(/<button type="button" class="[^"]*field-weather-link[^"]*"[^>]*>/g);
const cropOverviewLinks = parseTags(/<button type="button" class="[^"]*field-crop-overview-link[^"]*"[^>]*>/g);
const farmDiagButtons = parseTags(/<button type="button" class="[^"]*farm-diag-select[^"]*"[^>]*>/g);
const farmDiagRows = parseTags(/<tr class="[^"]*farm-diag-row[^"]*"[^>]*>/g);
const focusCardById = Object.fromEntries(focusCards.map((card) => [card.getAttribute("id"), card]));
const overviewPanelById = Object.fromEntries(overviewPanels.map((panel) => [panel.getAttribute("id"), panel]));
const cropPanel = overviewPanelById["overview-panel-crop"] || null;
const weatherPanel = overviewPanelById["overview-panel-weather"] || null;
const weatherHeading = new Element({ id: "weather-figure-heading" });
const cropOverviewHeading = new Element({ id: "crop-overview-heading" });
const weatherControllerCalls = [];
const weatherControllerStub = {
  setSeries(series) { weatherControllerCalls.push(series); return true; },
};
const fakeWindow = { WeatherFigureController: weatherControllerStub };

// Build fake soil-view objects from the real focus cards: one inline SVG with
// component/drainage image hrefs, two toggle buttons, two panels, two labels.
const soilViews = [];
const soilViewsByField = {};
for (const match of html.matchAll(/<article class="field-focus[^"]*"[^>]*data-field-id="([^"]+)"[^>]*>([\s\S]*?)<\/article>/g)) {
  const fid = match[1];
  const article = match[2];
  const viewStart = article.indexOf('<div class="soil-view"');
  const detailsStart = article.indexOf('<details class="soil-legend-details"', viewStart);
  if (viewStart < 0 || detailsStart < 0) continue;
  const soilHtml = article.slice(viewStart, detailsStart);
  const viewEl = new Element({ class: "soil-view", "data-soil-view": "component" });
  const buttons = parseTagsIn(soilHtml, /<button type="button" class="[^"]*soil-view-btn[^"]*"[^>]*>/g);
  const panels = parseTagsIn(soilHtml, /<div class="[^"]*soil-view-panel[^"]*"[^>]*>/g);
  const labels = parseTagsIn(soilHtml, /<p class="[^"]*soil-view-label[^"]*"[^>]*>/g);
  const svgStart = soilHtml.indexOf('<svg id="layer-soil-');
  const svgEnd = soilHtml.indexOf("</svg>", svgStart);
  const svgHtml = soilHtml.slice(svgStart, svgEnd + "</svg>".length);
  const svgTag = svgHtml.match(/<svg\b[^>]*>/)[0];
  const svgEl = parseOneTag(svgTag);
  const imgTag = svgHtml.match(/<image\b[^>]*>/)[0];
  const imgEl = parseOneTag(imgTag);
  const titleMatch = svgHtml.match(/<title>([\s\S]*?)<\/title>/);
  const titleEl = new Element({});
  titleEl.textContent = titleMatch ? decode(titleMatch[1]) : "";
  svgEl.querySelector = (selector) => {
    if (selector === "image") return imgEl;
    if (selector === "title") return titleEl;
    return null;
  };
  viewEl.querySelector = (selector) => (selector === ".layer-svg" ? svgEl : null);
  viewEl.querySelectorAll = (selector) => {
    if (selector === ".soil-view-btn") return buttons;
    if (selector === ".soil-view-panel") return panels;
    if (selector === ".soil-view-label") return labels;
    return [];
  };
  soilViews.push(viewEl);
  soilViewsByField[fid] = { viewEl, svgEl, imgEl, titleEl, buttons, panels, labels };
}

const mapSvg = new Element({ id: "field-map-svg", class: "map-svg" });
mapSvg.querySelectorAll = (selector) => (selector === ".map-field" ? mapFields : []);
const comparisonSvg = new Element({ id: "comparison-map-svg", class: "map-svg comparison-map-svg" });
comparisonSvg.querySelectorAll = (selector) => (selector === ".comparison-field" ? comparisonFields : []);
const comparisonStatus = new Element({ id: "comparison-status" });

// The single bottom crop-overview section is the only crop table; the
// selected-field Whole farm control is a link/jump button, not a clone target.
const cropOverview = new Element({ id: "crop-overview" });
const cropHistoryMarkupByField = {};
for (const match of html.matchAll(/<article class="field-focus[^"]*"[^>]*data-field-id="([^"]+)"[^>]*>([\s\S]*?)<\/article>/g)) {
  const fid = match[1];
  const article = match[2];
  const historyStart = article.indexOf('<div class="field-crop-history"');
  if (historyStart < 0) continue;
  cropHistoryMarkupByField[fid] = article.slice(historyStart);
}

const allGroups = {
  ".map-field": mapFields,
  ".field-select-btn": selectButtons,
  ".field-detail": detailCards,
  ".field-focus": focusCards,
  ".soil-view": soilViews,
  ".comparison-field": comparisonFields,
  ".comparison-select-btn": comparisonButtons,
  ".comparison-detail": comparisonDetails,
  ".comparison-reason-item": comparisonReasons,
  ".overview-toggle-btn": overviewButtons,
  ".overview-panel": overviewPanels,
  ".field-weather-link": fieldWeatherLinks,
  ".field-crop-overview-link": cropOverviewLinks,
  ".farm-diag-select": farmDiagButtons,
  ".farm-diag-row": farmDiagRows,
};

const document = {
  documentElement: { classList: new ClassList() },
  getElementById(id) {
    if (focusCardById[id]) return focusCardById[id];
    if (id === "field-map-svg") return mapSvg;
    if (id === "comparison-map-svg") return comparisonSvg;
    if (id === "comparison-status") return comparisonStatus;
    if (id === "overview-panel-crop") return cropPanel;
    if (id === "overview-panel-weather") return weatherPanel;
    if (id === "weather-figure-heading") return weatherHeading;
    if (id === "crop-overview-heading") return cropOverviewHeading;
    if (id === "crop-overview") return cropOverview;
    return null;
  },
  querySelectorAll(selector) { return allGroups[selector] || []; },
  querySelector(selector) {
    if (selector.endsWith(".is-active")) {
      const base = selector.slice(0, selector.lastIndexOf(".is-active"));
      return (allGroups[base] || []).find((el) => el.classList.contains("is-active")) || null;
    }
    return null;
  },
};

const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map((m) => m[1]);
const interactionScript = scripts.find(
  (s) => s.includes("function selectField") && s.includes("selectComparisonField"),
);
check(Boolean(interactionScript), "inline interaction script not found");
if (interactionScript) {
  vm.runInNewContext(interactionScript, { document, window: fakeWindow });
}

const byField = (list, fid) => list.find((el) => el.getAttribute("data-field-id") === fid);
const fieldIds = mapFields.map((el) => el.getAttribute("data-field-id"));
check(fieldIds.length === 10, `expected 10 map fields, got ${fieldIds.length}`);
check(selectButtons.length === 10, `expected 10 field buttons, got ${selectButtons.length}`);
check(detailCards.length === 10, `expected 10 detail cards, got ${detailCards.length}`);
check(focusCards.length === 10, `expected 10 focus cards, got ${focusCards.length}`);
check(farmDiagButtons.length === 20, `expected 20 farm diagnostics select buttons, got ${farmDiagButtons.length}`);
check(farmDiagRows.length === 20, `expected 20 farm diagnostics rows, got ${farmDiagRows.length}`);
check(focusCards.every((card) => /^field-focus-/.test(card.getAttribute("id") || "")), "focus cards must have field-focus-* ids");
check(comparisonFields.length === 10, `expected 10 comparison map fields, got ${comparisonFields.length}`);
check(comparisonButtons.length === 6, `expected 6 eligible comparison buttons, got ${comparisonButtons.length}`);
check(comparisonDetails.length === 10, `expected 10 comparison detail panels, got ${comparisonDetails.length}`);
check(comparisonReasons.length === 4, `expected 4 grey-field reason items, got ${comparisonReasons.length}`);
check(soilViews.length === 10, `expected 10 soil views, got ${soilViews.length}`);
check(!html.includes('class="weather-tab'), "old weather tabs should not be present");
check(!html.includes('<article class="weather-panel'), "old weather panels should not be present");
check(!html.includes('class="filter-btn'), "main field view should not have eligibility filter buttons");

// Soil views start on the component map and swap to drainage on request.
for (const fid of fieldIds) {
  const soil = soilViewsByField[fid];
  check(Boolean(soil), `soil view missing for ${fid}`);
  if (!soil) continue;
  const componentBtn = soil.buttons.find((b) => b.getAttribute("data-soil-view-target") === "component");
  const drainageBtn = soil.buttons.find((b) => b.getAttribute("data-soil-view-target") === "drainage");
  const componentPanel = soil.panels.find((p) => p.getAttribute("data-soil-view-panel") === "component");
  const drainagePanel = soil.panels.find((p) => p.getAttribute("data-soil-view-panel") === "drainage");
  const componentLabel = soil.labels.find((l) => l.getAttribute("data-soil-view-label") === "component");
  const drainageLabel = soil.labels.find((l) => l.getAttribute("data-soil-view-label") === "drainage");
  check(soil.viewEl.getAttribute("data-soil-view") === "component", `${fid} soil view should default to component`);
  check(componentBtn && componentBtn.classList.contains("is-active"), `${fid} component button should be active`);
  check(componentBtn && componentBtn.getAttribute("aria-pressed") === "true", `${fid} component button aria-pressed not true`);
  check(drainageBtn && !drainageBtn.classList.contains("is-active"), `${fid} drainage button should not be active`);
  check(drainageBtn && drainageBtn.getAttribute("aria-pressed") === "false", `${fid} drainage button aria-pressed not false`);
  check(componentPanel && !componentPanel.hidden, `${fid} component panel should be visible`);
  check(drainagePanel && drainagePanel.hidden, `${fid} drainage panel should start hidden`);
  check(componentLabel && !componentLabel.hidden, `${fid} component label should be visible`);
  check(drainageLabel && drainageLabel.hidden, `${fid} drainage label should start hidden`);
  check(soil.imgEl.getAttribute("href").startsWith("data:image/png,"), `${fid} soil image href should be PNG data URI`);
  check(
    soil.imgEl.getAttribute("href") !== soil.svgEl.getAttribute("data-drainage-src"),
    `${fid} default soil image should be the component map`,
  );
}

const soilFid = "ia-r1";
const soil = soilViewsByField[soilFid];
const componentSrc = soil.imgEl.getAttribute("href");
const drainageSrc = soil.svgEl.getAttribute("data-drainage-src");
const componentLabelText = soil.svgEl.getAttribute("data-component-label");
const drainageLabelText = soil.svgEl.getAttribute("data-drainage-label");
const componentBtn = soil.buttons.find((b) => b.getAttribute("data-soil-view-target") === "component");
const drainageBtn = soil.buttons.find((b) => b.getAttribute("data-soil-view-target") === "drainage");
check(soilFid && drainageSrc && drainageSrc.startsWith("data:image/png,"), "drainage image data URI missing");
check(drainageLabelText.includes("SSURGO-reported drainage class for the dominant mapped component"), "drainage label missing");
drainageBtn.click();
check(soil.viewEl.getAttribute("data-soil-view") === "drainage", "drainage toggle did not update wrapper state");
check(drainageBtn.classList.contains("is-active"), "drainage button not active after click");
check(drainageBtn.getAttribute("aria-pressed") === "true", "drainage button aria-pressed not true");
check(componentBtn.getAttribute("aria-pressed") === "false", "component button aria-pressed not false");
check(soil.panels.find((p) => p.getAttribute("data-soil-view-panel") === "drainage").hidden === false, "drainage panel still hidden");
check(soil.panels.find((p) => p.getAttribute("data-soil-view-panel") === "component").hidden === true, "component panel should hide");
check(soil.labels.find((l) => l.getAttribute("data-soil-view-label") === "drainage").hidden === false, "drainage label still hidden");
check(soil.labels.find((l) => l.getAttribute("data-soil-view-label") === "component").hidden === true, "component label should hide");
check(soil.imgEl.getAttribute("href") === drainageSrc, "drainage image href was not swapped in");
check(soil.svgEl.getAttribute("aria-label") === drainageLabelText, "drainage svg aria-label not updated");
check(soil.titleEl.textContent === drainageLabelText, "drainage svg title not updated");
componentBtn.click();
check(soil.viewEl.getAttribute("data-soil-view") === "component", "component toggle did not restore wrapper state");
check(componentBtn.classList.contains("is-active"), "component button not active after restore");
check(componentBtn.getAttribute("aria-pressed") === "true", "component button aria-pressed not restored");
check(drainageBtn.getAttribute("aria-pressed") === "false", "drainage button aria-pressed not cleared");
check(soil.panels.find((p) => p.getAttribute("data-soil-view-panel") === "component").hidden === false, "component panel not restored");
check(soil.panels.find((p) => p.getAttribute("data-soil-view-panel") === "drainage").hidden === true, "drainage panel should hide on restore");
check(soil.labels.find((l) => l.getAttribute("data-soil-view-label") === "component").hidden === false, "component label not restored");
check(soil.labels.find((l) => l.getAttribute("data-soil-view-label") === "drainage").hidden === true, "drainage label should hide on restore");
check(soil.imgEl.getAttribute("href") === componentSrc, "component image href was not restored");
check(soil.svgEl.getAttribute("aria-label") === componentLabelText, "component svg aria-label not restored");
check(soil.titleEl.textContent === componentLabelText, "component svg title not restored");

// Selected-field crop history: This field is a static active label and
// Whole farm is a jump link to the single bottom Crop overview.
check(
  cropOverviewLinks.length === 10,
  `expected 10 Whole farm crop overview links, got ${cropOverviewLinks.length}`,
);
check(
  (html.match(/<span class="field-crop-toggle-btn is-active" aria-current="true">This field<\/span>/g) || []).length === 10,
  "expected 10 static active This field crop labels",
);
check(
  !html.includes('data-crop-view-target="whole-farm"'),
  "old Whole farm crop toggle should not be present",
);
check(!html.includes('field-crop-whole-table'), "old whole-farm crop table placeholder should not be present");
check(!html.includes('id="field-crop-whole-'), "old hidden whole-farm crop panel should not be present");
check(
  html.includes('id="crop-overview-heading" tabindex="-1"'),
  "bottom crop overview heading should be focusable",
);
for (const fid of fieldIds) {
  const markup = cropHistoryMarkupByField[fid] || "";
  check(
    markup.includes('<span class="field-crop-toggle-btn is-active" aria-current="true">This field</span>'),
    `${fid} static This field crop label missing`,
  );
  check(
    markup.includes(
      'class="field-crop-toggle-btn field-crop-overview-link" '
      + 'data-crop-overview-target="crop-overview" '
      + 'aria-controls="overview-panel-crop">Whole farm</button>',
    ),
    `${fid} Whole farm crop overview link/button missing`,
  );
  check(
    /class="field-crop-panel field-crop-this"/.test(markup),
    `${fid} This field crop grid panel missing`,
  );
}

// Bottom overview bar: closed by default, one panel at a time, reopen/close works.
const cropToggle = overviewButtons.find((b) => b.getAttribute("data-overview-target") === "crop-overview");
const weatherToggle = overviewButtons.find((b) => b.getAttribute("data-overview-target") === "weather");
check(overviewButtons.length === 2, `expected 2 overview toggles, got ${overviewButtons.length}`);
check(overviewPanels.length === 2, `expected 2 overview panels, got ${overviewPanels.length}`);
check(Boolean(cropPanel && weatherPanel), "overview panel elements missing");
check(fieldWeatherLinks.length === 10, `expected 10 field weather links, got ${fieldWeatherLinks.length}`);
check(fieldWeatherLinks.filter((l) => l.getAttribute("data-weather-series") === "A").length === 9, "expected 9 series A field weather links");
check(fieldWeatherLinks.filter((l) => l.getAttribute("data-weather-series") === "B").length === 1, "expected 1 series B field weather link");
check(Boolean(cropToggle && weatherToggle), "overview toggle buttons missing");
if (cropToggle && weatherToggle && cropPanel && weatherPanel) {
  check(cropPanel.hidden && weatherPanel.hidden, "both overview panels should start hidden");
  check(cropToggle.getAttribute("aria-expanded") === "false", "crop toggle should start collapsed");
  check(weatherToggle.getAttribute("aria-expanded") === "false", "weather toggle should start collapsed");
  cropToggle.click();
  check(!cropPanel.hidden && weatherPanel.hidden, "crop overview should open alone");
  check(cropToggle.getAttribute("aria-expanded") === "true" && cropToggle.classList.contains("is-active"), "crop toggle open state missing");
  check(weatherToggle.getAttribute("aria-expanded") === "false", "weather toggle should remain collapsed");
  weatherToggle.click();
  check(cropPanel.hidden && !weatherPanel.hidden, "weather overview should replace the crop overview");
  check(weatherToggle.getAttribute("aria-expanded") === "true" && !cropToggle.classList.contains("is-active"), "weather toggle state missing");
  check(cropToggle.getAttribute("aria-expanded") === "false", "crop toggle should collapse when weather opens");
  weatherToggle.click();
  check(cropPanel.hidden && weatherPanel.hidden, "clicking active weather toggle should close it");
  check(weatherToggle.getAttribute("aria-expanded") === "false" && !weatherToggle.classList.contains("is-active"), "closed weather toggle state missing");
  const seriesBLink = fieldWeatherLinks.find((l) => l.getAttribute("data-weather-series") === "B");
  check(Boolean(seriesBLink), "series B field weather link missing");
  if (seriesBLink) {
    check(seriesBLink.getAttribute("aria-controls") === "overview-panel-weather", "field weather link should control weather panel");
    seriesBLink.click();
    check(cropPanel.hidden && !weatherPanel.hidden, "field weather link should open weather overview");
    check(weatherToggle.getAttribute("aria-expanded") === "true", "weather toggle should be expanded from field link");
    check(weatherControllerCalls[weatherControllerCalls.length - 1] === "B", `field weather link did not select series B: ${weatherControllerCalls}`);
    check(weatherHeading.focused, "field weather link should focus the weather heading");
    check(weatherPanel.scrolledIntoView, "field weather link should bring the weather panel into view");
  }
}

// Selected-field Whole farm opens and focuses the single bottom Crop overview
// (never clones or toggles a field-local table).
if (cropPanel && cropToggle && weatherToggle && cropOverviewLinks.length) {
  cropOverviewHeading.focused = false;
  cropPanel.scrolledIntoView = false;
  cropOverviewLinks[0].click();
  check(!cropPanel.hidden && weatherPanel.hidden, "Whole farm should open the bottom Crop overview and close Weather overview");
  check(cropToggle.getAttribute("aria-expanded") === "true" && cropToggle.classList.contains("is-active"), "Whole farm should expand the Crop overview toggle");
  check(weatherToggle.getAttribute("aria-expanded") === "false" && !weatherToggle.classList.contains("is-active"), "Whole farm should collapse the Weather overview toggle");
  check(cropOverviewHeading.focused, "Whole farm should focus the Crop overview heading");
  check(cropPanel.scrolledIntoView, "Whole farm should scroll the Crop overview panel into view");
  check(!html.includes('data-crop-filled="true"'), "Whole farm should not clone or fill a field-local crop table");
  cropOverviewHeading.focused = false;
  cropPanel.scrolledIntoView = false;
  cropOverviewLinks[1].click();
  check(!cropPanel.hidden && cropPanel.scrolledIntoView, "Whole farm should always open/scroll Crop overview when already open");
  check(cropOverviewHeading.focused, "Whole farm should focus Crop overview heading on repeat activation");
}

const activeDetails = () => detailCards.filter((d) => d.classList.contains("is-active")).map((d) => d.getAttribute("data-field-id"));
const activeFocus = () => focusCards.filter((d) => d.classList.contains("is-active")).map((d) => d.getAttribute("data-field-id"));
const selectedGroups = () => mapFields.filter((g) => g.classList.contains("is-selected")).map((g) => g.getAttribute("data-field-id"));
const activeButtons = () => selectButtons.filter((b) => b.classList.contains("is-active")).map((b) => b.getAttribute("data-field-id"));
const selectedComparison = () => comparisonFields.filter((g) => g.classList.contains("is-selected")).map((g) => g.getAttribute("data-field-id"));
const reasonFocusedComparison = () => comparisonFields.filter((g) => g.classList.contains("is-reason-focus")).map((g) => g.getAttribute("data-field-id"));
const activeComparisonDetails = () => comparisonDetails.filter((d) => d.classList.contains("is-active")).map((d) => d.getAttribute("data-field-id"));
const activeComparisonButtons = () => comparisonButtons.filter((b) => b.classList.contains("is-active")).map((b) => b.getAttribute("data-field-id"));
const focusedReasons = () => comparisonReasons.filter((r) => r.classList.contains("is-reason-focus")).map((r) => r.getAttribute("data-reason-field"));

// Initial state from the server-rendered active button (ia-r1).
check(JSON.stringify(selectedGroups()) === JSON.stringify(["ia-r1"]), `initial map selection: ${selectedGroups()}`);
check(JSON.stringify(activeButtons()) === JSON.stringify(["ia-r1"]), `initial button selection: ${activeButtons()}`);
check(JSON.stringify(activeDetails()) === JSON.stringify(["ia-r1"]), `initial detail card: ${activeDetails()}`);
check(JSON.stringify(activeFocus()) === JSON.stringify(["ia-r1"]), `initial focus card: ${activeFocus()}`);
check(byField(mapFields, "ia-r1").getAttribute("aria-pressed") === "true", "initial map aria-pressed not true");
check(JSON.stringify(selectedComparison()) === JSON.stringify(["ia-r1"]), `initial comparison selection: ${selectedComparison()}`);
check(JSON.stringify(activeComparisonButtons()) === JSON.stringify(["ia-r1"]), `initial comparison buttons: ${activeComparisonButtons()}`);
check(JSON.stringify(activeComparisonDetails()) === JSON.stringify(["ia-r1"]), `initial comparison detail: ${activeComparisonDetails()}`);
check(comparisonStatus.textContent.includes("ia-r1"), `initial comparison status: ${comparisonStatus.textContent}`);

// Simulate clicking a field button in the main view.
byField(selectButtons, "ia-r4").click();
check(JSON.stringify(selectedGroups()) === JSON.stringify(["ia-r4"]), `button click map selection: ${selectedGroups()}`);
check(JSON.stringify(activeDetails()) === JSON.stringify(["ia-r4"]), `button click detail: ${activeDetails()}`);
check(JSON.stringify(activeFocus()) === JSON.stringify(["ia-r4"]), `button click focus: ${activeFocus()}`);
check(byField(selectButtons, "ia-r4").getAttribute("aria-pressed") === "true", "button aria-pressed not updated");
check(byField(mapFields, "ia-r1").getAttribute("aria-pressed") === "false", "old map aria-pressed not cleared");

// Simulate clicking a map field.
byField(mapFields, "osm-1360316041").click();
check(JSON.stringify(selectedGroups()) === JSON.stringify(["osm-1360316041"]), `map click selection: ${selectedGroups()}`);
check(JSON.stringify(activeDetails()) === JSON.stringify(["osm-1360316041"]), `map click detail: ${activeDetails()}`);
check(JSON.stringify(activeFocus()) === JSON.stringify(["osm-1360316041"]), `map click focus: ${activeFocus()}`);

// Simulate keyboard Enter selection on a field that is suppressed for the comparison.
byField(mapFields, "ia-r6").dispatch("keydown", { key: "Enter" });
check(JSON.stringify(activeDetails()) === JSON.stringify(["ia-r6"]), `keyboard selection: ${activeDetails()}`);
check(JSON.stringify(activeFocus()) === JSON.stringify(["ia-r6"]), `keyboard focus: ${activeFocus()}`);

// Farm-wide diagnostics overview: buttons and rows select the field and
// focus/scroll the matching selected-field card.
const farmButtonFid = "ia-r7";
const farmButton = farmDiagButtons.find((b) => b.getAttribute("data-field-id") === farmButtonFid);
const farmButtonCard = focusCardById[`field-focus-${farmButtonFid}`];
check(Boolean(farmButton), `farm-wide button for ${farmButtonFid} missing`);
check(Boolean(farmButtonCard), `focus card for ${farmButtonFid} missing`);
if (farmButton && farmButtonCard) {
  farmButtonCard.focused = false;
  farmButtonCard.scrolledIntoView = false;
  farmButton.click();
  check(JSON.stringify(selectedGroups()) === JSON.stringify([farmButtonFid]), `farm button map selection: ${selectedGroups()}`);
  check(JSON.stringify(activeDetails()) === JSON.stringify([farmButtonFid]), `farm button detail: ${activeDetails()}`);
  check(JSON.stringify(activeFocus()) === JSON.stringify([farmButtonFid]), `farm button focus card: ${activeFocus()}`);
  check(farmButtonCard.focused, "farm button should focus the selected field card");
  check(farmButtonCard.scrolledIntoView, "farm button should scroll the selected field card into view");
}
const farmRowFid = "osm-1360336640";
const farmRow = farmDiagRows.filter((row) => row.getAttribute("data-field-id") === farmRowFid)[1]
  || farmDiagRows.find((row) => row.getAttribute("data-field-id") === farmRowFid);
const farmRowCard = focusCardById[`field-focus-${farmRowFid}`];
check(Boolean(farmRow), `farm-wide row for ${farmRowFid} missing`);
check(Boolean(farmRowCard), `focus card for ${farmRowFid} missing`);
if (farmRow && farmRowCard) {
  farmRowCard.focused = false;
  farmRowCard.scrolledIntoView = false;
  farmRow.click();
  check(JSON.stringify(selectedGroups()) === JSON.stringify([farmRowFid]), `farm row map selection: ${selectedGroups()}`);
  check(JSON.stringify(activeDetails()) === JSON.stringify([farmRowFid]), `farm row detail: ${activeDetails()}`);
  check(JSON.stringify(activeFocus()) === JSON.stringify([farmRowFid]), `farm row focus card: ${activeFocus()}`);
  check(farmRowCard.focused, "farm row should focus the selected field card");
  check(farmRowCard.scrolledIntoView, "farm row should scroll the selected field card into view");
}

// Comparison map: eligible buttons and map groups are selectable.
byField(comparisonButtons, "ia-r2").click();
check(JSON.stringify(selectedComparison()) === JSON.stringify(["ia-r2"]), `comparison button selection: ${selectedComparison()}`);
check(JSON.stringify(activeComparisonDetails()) === JSON.stringify(["ia-r2"]), `comparison button detail: ${activeComparisonDetails()}`);
check(byField(comparisonFields, "ia-r2").getAttribute("aria-pressed") === "true", "comparison map aria-pressed not updated");
check(comparisonStatus.textContent.includes("ia-r2"), `comparison status not updated: ${comparisonStatus.textContent}`);
byField(comparisonFields, "ia-r3").click();
check(JSON.stringify(selectedComparison()) === JSON.stringify(["ia-r3"]), `comparison map click selection: ${selectedComparison()}`);
check(JSON.stringify(activeComparisonDetails()) === JSON.stringify(["ia-r3"]), `comparison map click detail: ${activeComparisonDetails()}`);
byField(comparisonFields, "ia-r5").dispatch("keydown", { key: "Enter" });
check(JSON.stringify(selectedComparison()) === JSON.stringify(["ia-r5"]), `comparison keyboard selection: ${selectedComparison()}`);
check(JSON.stringify(activeComparisonDetails()) === JSON.stringify(["ia-r5"]), `comparison keyboard detail: ${activeComparisonDetails()}`);
check(JSON.stringify(activeComparisonButtons()) === JSON.stringify(["ia-r5"]), `comparison keyboard buttons: ${activeComparisonButtons()}`);

// Comparison map: grey fields expose reasons on keyboard focus and activation.
byField(comparisonFields, "ia-r4").dispatch("focus");
check(JSON.stringify(reasonFocusedComparison()) === JSON.stringify(["ia-r4"]), `grey focus field: ${reasonFocusedComparison()}`);
check(JSON.stringify(activeComparisonDetails()) === JSON.stringify(["ia-r4"]), `grey focus detail: ${activeComparisonDetails()}`);
check(JSON.stringify(focusedReasons()) === JSON.stringify(["ia-r4"]), `grey focus reason item: ${focusedReasons()}`);
check(comparisonStatus.textContent.includes("ia-r4 cannot be compared"), `grey focus status: ${comparisonStatus.textContent}`);
check(comparisonStatus.textContent.includes("2021 has 5 coverage-qualified retained scene(s)"), `grey focus reason text: ${comparisonStatus.textContent}`);
check(JSON.stringify(selectedComparison()) === JSON.stringify([]), `grey focus should not select a comparison: ${selectedComparison()}`);
byField(comparisonFields, "osm-1360330526").dispatch("keydown", { key: "Enter" });
check(JSON.stringify(reasonFocusedComparison()) === JSON.stringify(["osm-1360330526"]), `grey keyboard field: ${reasonFocusedComparison()}`);
check(JSON.stringify(activeComparisonDetails()) === JSON.stringify(["osm-1360330526"]), `grey keyboard detail: ${activeComparisonDetails()}`);
check(comparisonStatus.textContent.includes("2025 has 3 coverage-qualified retained scene(s)"), `grey keyboard status: ${comparisonStatus.textContent}`);
byField(comparisonButtons, "ia-r1").click();
check(JSON.stringify(selectedComparison()) === JSON.stringify(["ia-r1"]), `comparison restore selection: ${selectedComparison()}`);
check(JSON.stringify(reasonFocusedComparison()) === JSON.stringify([]), `grey focus not cleared: ${reasonFocusedComparison()}`);
check(JSON.stringify(focusedReasons()) === JSON.stringify([]), `grey reason item not cleared: ${focusedReasons()}`);

// ---------------------------------------------------------------------------
// Interactive weather figure: run the real weather renderer/init scripts
// against a small fake DOM.
// ---------------------------------------------------------------------------
const weatherScript = scripts.find(
  (s) => s.includes("function chartSvg") && s.includes("WeatherFigure"),
);
const weatherInitScript = scripts.find(
  (s) => s.includes("weather-data") && s.includes("WeatherFigure.init"),
);
const weatherPayloadMatch = html.match(
  /<script type="application\/json" id="weather-data">([\s\S]*?)<\/script>/,
);
check(Boolean(weatherScript), "weather figure renderer script not found");
check(Boolean(weatherInitScript), "weather figure init script not found");
check(Boolean(weatherPayloadMatch), "weather-data payload not found");
if (weatherScript && weatherInitScript && weatherPayloadMatch) {
  const weatherHtmlMatch = html.match(/<section id="weather"[\s\S]*?<\/section>/);
  const weatherHtml = weatherHtmlMatch ? weatherHtmlMatch[0] : "";
  const seriesButtons = parseTagsIn(weatherHtml, /<button type="button" class="[^"]*series-btn[^"]*"[^>]*>/g);
  const monthButtons = parseTagsIn(weatherHtml, /<button type="button" class="[^"]*month-btn[^"]*"[^>]*>/g);
  check(seriesButtons.length === 2, `expected 2 weather series buttons, got ${seriesButtons.length}`);
  check(monthButtons.length === 6, `expected 6 weather month buttons, got ${monthButtons.length}`);
  const weatherIds = [
    "weather-svg", "monthly-table", "month-readout", "year-legend",
    "series-label", "series-fields", "year-primary", "year-compare",
    "month-picker", "weather-data",
  ];
  const weatherEls = {};
  for (const id of weatherIds) weatherEls[id] = new Element({ id });
  weatherEls["weather-data"].textContent = weatherPayloadMatch[1];
  let focusedMonth = null;
  weatherEls["weather-svg"].querySelector = (selector) => {
    const match = selector.match(/\.month-hit\[data-month="(\d+)"\]/);
    if (!match) return null;
    const hit = new Element({ class: "month-hit", "data-month": match[1] });
    hit.parentNode = weatherEls["weather-svg"];
    hit.focus = () => { focusedMonth = Number(match[1]); };
    return hit;
  };
  const weatherDocument = {
    getElementById(id) { return weatherEls[id] || null; },
    querySelectorAll(selector) {
      if (selector === ".series-btn") return seriesButtons;
      if (selector === ".month-btn") return monthButtons;
      return [];
    },
  };
  const weatherContext = { document: weatherDocument };
  weatherContext.window = weatherContext;
  try {
    vm.runInNewContext(weatherScript, weatherContext);
    if (!weatherContext.WeatherFigure) weatherContext.window = weatherContext;
    const weatherRunner = vm.createContext(weatherContext);
    vm.runInContext(weatherInitScript, weatherRunner);
  } catch (error) {
    check(false, `weather figure scripts threw: ${error && error.message}`);
  }
  const seriesLabel = weatherEls["series-label"];
  const seriesFields = weatherEls["series-fields"];
  const weatherSvg = weatherEls["weather-svg"];
  const weatherTable = weatherEls["monthly-table"];
  const weatherReadout = weatherEls["month-readout"];
  const yearLegend = weatherEls["year-legend"];
  const primarySelect = weatherEls["year-primary"];
  const compareSelect = weatherEls["year-compare"];
  const monthPicker = weatherEls["month-picker"];
  const monthBtn = (n) => monthButtons.find((b) => b.getAttribute("data-month") === String(n));
  const seriesBtn = (key) => seriesButtons.find((b) => b.getAttribute("data-series") === key);

  check(seriesLabel.textContent.includes("Series A — 9 fields"), `initial weather series label: ${seriesLabel.textContent}`);
  check(seriesFields.textContent.includes("ia-r1"), `initial weather fields: ${seriesFields.textContent}`);
  check(weatherSvg.innerHTML.includes("Series A weather for 2025 compared with 2021, April to September"), "initial weather chart title wrong");
  check(weatherSvg.innerHTML.includes("bar bar-primary rain"), "initial rainfall bars missing");
  check(weatherSvg.innerHTML.includes("bar bar-primary gdd"), "initial GDD bars missing");
  check(weatherSvg.innerHTML.includes("temp-point primary tmax"), "initial Tmax circle points missing");
  check(weatherSvg.innerHTML.includes("temp-point primary tmin"), "initial Tmin diamond points missing");
  check(weatherReadout.innerHTML.includes("April 2025") && weatherReadout.innerHTML.includes("vs 2021"), `initial weather readout: ${weatherReadout.innerHTML.slice(0, 160)}`);
  check(weatherTable.innerHTML.includes("Monthly weather values for series A (9 fields), 2025 compared with 2021"), "initial monthly table caption wrong");
  check(yearLegend.innerHTML.includes("2025 (selected year") && yearLegend.innerHTML.includes("2021 (comparison year"), "initial year legend incomplete");
  check(primarySelect.value === "2025", `initial selected year: ${primarySelect.value}`);
  check(compareSelect.value === "2021", `initial comparison year: ${compareSelect.value}`);
  check(monthBtn(4).getAttribute("aria-pressed") === "true", "April button should start active");

  // Series B uses the one-field series and updates the chart, table, readout and labels.
  seriesBtn("B").click();
  check(seriesLabel.textContent.includes("Series B — 1 field"), `series B label: ${seriesLabel.textContent}`);
  check(seriesFields.textContent.includes("osm-1360316041"), `series B fields: ${seriesFields.textContent}`);
  check(weatherSvg.innerHTML.includes("Series B weather for 2025 compared with 2021, April to September"), "series B chart title wrong");
  check(weatherTable.innerHTML.includes("series B (1 field)"), "series B table caption wrong");
  check(weatherReadout.innerHTML.includes("Series B · 1 field"), `series B readout: ${weatherReadout.innerHTML.slice(0, 160)}`);
  check(seriesBtn("B").getAttribute("aria-pressed") === "true", "series B button aria-pressed not true");
  check(seriesBtn("A").getAttribute("aria-pressed") === "false", "series A button aria-pressed not false");

  // "No comparison" removes the comparison bars/lines and comparison-of-year text.
  compareSelect.value = "none";
  compareSelect.dispatch("change");
  check(weatherSvg.innerHTML.includes("Series B weather for 2025, April to September"), "no-comparison chart title wrong");
  check(!weatherSvg.innerHTML.includes("bar-compare"), "comparison bars should be absent with no comparison");
  check(!weatherReadout.innerHTML.includes("vs 2021"), "comparison chip should be absent with no comparison");
  check(weatherTable.innerHTML.includes("series B (1 field), 2025; April to September"), "no-comparison table caption wrong");
  check(!yearLegend.innerHTML.includes("2021 (comparison year"), "comparison legend should be absent with no comparison");

  // Month buttons update the always-visible readout and inspected table row.
  monthPicker.dispatch("click", { target: monthBtn(7) });
  check(weatherReadout.innerHTML.includes("July 2025"), `month button readout: ${weatherReadout.innerHTML.slice(0, 120)}`);
  check(monthBtn(7).getAttribute("aria-pressed") === "true", "July button aria-pressed not true");
  check(monthBtn(4).getAttribute("aria-pressed") === "false", "April button aria-pressed not false");
  check(weatherTable.innerHTML.includes("is-inspected"), "selected month table row not marked");
  check(weatherTable.innerHTML.includes("<th scope=\"row\">July</th>"), "monthly table row missing July");

  // Keyboard month-picker navigation moves to the next month and focuses its button.
  monthPicker.dispatch("keydown", { target: monthBtn(7), key: "ArrowRight" });
  check(weatherReadout.innerHTML.includes("August 2025"), `keyboard picker readout: ${weatherReadout.innerHTML.slice(0, 120)}`);
  check(monthBtn(8).focused, "keyboard month navigation should focus the new month button");

  // SVG month targets are clickable and respond to keyboard arrows.
  const hit9 = new Element({ class: "month-hit", "data-month": "9" });
  hit9.parentNode = weatherSvg;
  weatherSvg.dispatch("click", { target: hit9 });
  check(weatherReadout.innerHTML.includes("September 2025"), `SVG month click readout: ${weatherReadout.innerHTML.slice(0, 120)}`);
  const hit9Again = new Element({ class: "month-hit", "data-month": "9" });
  hit9Again.parentNode = weatherSvg;
  focusedMonth = null;
  weatherSvg.dispatch("keydown", { target: hit9Again, key: "ArrowLeft" });
  check(weatherReadout.innerHTML.includes("August 2025"), `SVG month key readout: ${weatherReadout.innerHTML.slice(0, 120)}`);
  check(focusedMonth === 8, `SVG keyboard month navigation focus: ${focusedMonth}`);

  // Year selector updates the selected year while keeping the active series.
  primarySelect.value = "2024";
  primarySelect.dispatch("change");
  check(weatherSvg.innerHTML.includes("Series B weather for 2024, April to September"), "year selector did not update chart");
  check(weatherReadout.innerHTML.includes("April 2024") || weatherReadout.innerHTML.includes("August 2024"), `year selector readout: ${weatherReadout.innerHTML.slice(0, 120)}`);

  // The controller returned by WeatherFigure.init lets a per-field link select its series.
  const controller = weatherContext.WeatherFigureController || (weatherContext.window && weatherContext.window.WeatherFigureController);
  check(Boolean(controller), "weather figure controller not exposed");
  if (controller) {
    check(typeof controller.setSeries === "function", "weather controller setSeries missing");
    check(controller.getState().series === "B", `weather controller initial series: ${controller.getState().series}`);
    check(controller.setSeries("A") === true, "weather controller setSeries('A') should succeed");
    check(seriesLabel.textContent.includes("Series A — 9 fields"), `controller series A label: ${seriesLabel.textContent}`);
    check(weatherSvg.innerHTML.includes("Series A weather for 2024"), "controller setSeries did not redraw chart");
    check(controller.getState().series === "A", `weather controller state after setSeries: ${controller.getState().series}`);
    check(controller.setSeries("missing") === false, "weather controller should reject an unknown series");
    check(controller.getState().series === "A", "unknown series should not change controller state");
  }
}

if (failures.length) {
  console.error(`JS interaction smoke test FAILED (${failures.length}):`);
  for (const f of failures) console.error(` - ${f}`);
  process.exit(1);
}
console.log(JSON.stringify({
  ok: true,
  checks: [
    "initial main selection ia-r1",
    "main field button click selects ia-r4",
    "main map polygon click selects osm-1360316041",
    "main map keyboard Enter selects suppressed ia-r6",
    "main field view has no eligibility filters",
    "farm-wide diagnostics button selects ia-r7 and focuses/scrolls its field card",
    "farm-wide diagnostics row selects osm-1360336640 and focuses/scrolls its field card",
    "comparison map button click selects ia-r2",
    "comparison map click selects ia-r3",
    "comparison map keyboard Enter selects ia-r5",
    "grey field keyboard focus exposes ia-r4 reason",
    "grey field keyboard Enter exposes osm-1360330526 reason",
    "comparison restore selection clears grey reason focus",
    "soil views default to component map for all fields",
    "soil toggle swaps image href, panels, labels and aria/title; restore works",
    "selected-field crop history shows static This field grid labels; no hidden whole-farm panels",
    "Whole farm opens, focuses and scrolls the single bottom Crop overview without cloning",
    "bottom overviews start closed and toggle one at a time",
    "field weather link opens weather overview and selects its series",
    "weather figure defaults to Series A 2025 vs 2021 April",
    "weather figure series B swap updates chart/table/readout",
    "weather figure No comparison removes comparison series",
    "weather figure month buttons and keyboard picker update readout",
    "weather figure SVG month click and keyboard arrow targets",
    "weather figure selected-year selector updates active series",
    "weather controller setSeries API selects a series",
  ],
}));
