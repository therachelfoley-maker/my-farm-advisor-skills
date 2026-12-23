# Supplementary Dashboard Information

**Row Crop Intelligence Data Dashboard — Iowa demo field group (`ia-grower` / `iowa-farm`)**
Final-project deliverable · build snapshot 2026-12-23 · app release `2026.12.23-3`

- **Hosted dashboard:** <https://my-farm-advisor-ia.the-rachel-foley.workers.dev/>
- **Standalone offline file (generated locally):** `final-project-output/ia-grower/dashboard.html`
- **Skill source / run instructions:** [`my-farm-advisor/eda/eda-grower-dashboard/README.md`](my-farm-advisor/eda/eda-grower-dashboard/README.md)
- **AI usage disclosure:** [`AI_USAGE.md`](AI_USAGE.md)
- **Pull request:** see the GitHub PR for branch `final-project` in `therachelfoley-maker/my-farm-advisor-skills` *(link added on PR creation)*

## Project overview

This project turns read-only field records into a decision-support dashboard for
the Iowa demo grower (`ia-grower` / `iowa-farm`, Kossuth County, IA). The
dashboard covers all ten fields, combines a current growing season (**2025**)
with one earlier comparison year (**2021**), and draws on a self-contained
offline HTML page plus an optional installable, offline-first web app wrapper.

The deliverable is organised around questions a grower or adviser can act on:
what changed, which fields deserve a closer look, how conditions differ across
the field group, and what to verify next. It is explicitly **descriptive**:
these are demo field groupings, not a verified single owner's farm; soil numbers
are SSURGO survey estimates, not lab soil tests; crop histories are CDL-mapped,
not confirmed grower records; and the page makes no yield, growth-stage, causal
or pooled multi-year rank claims.

Core pieces delivered:

1. **Data build** (`build_dashboard.py`) — reads runtime boundaries, CDL, daily
   weather, NDVI scenes/composites, soil packages and terrain summaries; computes
   full-footprint NDVI eligibility/matching, weather groups, soil indicators and
   diagnostics; writes `data/dashboard.json` and build hashes/checks.
2. **Aerial context** (`fetch_aerial_context.py`) — caches verified 2025 USDA
   NAIP overview + ten close-ups at build time (no network at view time).
3. **Render** (`render_dashboard.py`) — produces one self-contained
   `dashboard.html` (all CSS, JS, SVG, images inline; zero network requests).
4. **Hosted app shell** (`publish_web_app.py`) — stable `index.html` + service
   worker + immutable content-addressed releases + `version.json`, with
   verified downloads, a **Restart to update** flow, **Use previous version**
   and rollback support.
5. **Documentation and tests** — README, GUIDE, AGENTS, this supplement,
   `AI_USAGE.md`, Python unittest suite plus Node fake-DOM/app-shell smoke tests.

## Dataset description

All inputs live in a read-only runtime tree. The repository carries a
self-contained copy under `local-runtime/data-pipeline/`; path details are
listed in the skill README ("Runtime dataset — where to look").

| Dataset | Coverage in this build | Source / notes | Runtime location (under `data-pipeline/`) |
| --- | --- | --- | --- |
| Field boundaries | 10 fields, **3,509.6 ac / 1,420.3 ha**; sizes 68.5–873.0 ac | Demo grower/farm boundary GeoJSON; 3 OSM fields + 7 CSB placeholders | `growers/ia-grower/farms/iowa-farm/boundary/field_boundaries.geojson` + per-field `fields/<id>/boundary/field_boundary.geojson` |
| Crop history / CDL | 2021–2025, 10 fields | Read-only per-year CDL tables with dominant crop composition; **CDL-mapped, not confirmed grower records** | `growers/ia-grower/farms/iowa-farm/derived/tables/iowa_2021_cdl.csv` … `iowa_2025_cdl.csv`, `iowa_crop_rotation.csv` |
| NDVI imagery | Apr 1–Sep 30 scenes, comparison years 2021 and 2025; annual composite rasters for both years | Sentinel-2 + Landsat L2A scenes per field; 617 dated NDVI scenes in the grower inventory; 6 fields pass eligibility, 4 suppressed for insufficient scenes/pairs | `fields/<id>/satellite/{sentinel,landsat}/<year>/<scene>/` + `manifest.json`; composites at `fields/<id>/derived/features/ndvi_year_<year>_composite.tif` |
| Weather | 2021–2025 daily records; Apr 1–Sep 30 seasonal summaries (183 days expected); 2 grid-cell series (9 fields share Series A; `osm-1360316041` is Series B) | NASA POWER daily grid-cell weather (~0.5°), **not on-farm stations**; GDD base 10 °C; precipitation in mm; 1991–2020 same-grid normals included in diagnostics targets | `fields/<id>/weather/daily_weather.csv` + `metadata.json`; farm table `derived/tables/iowa_weather_2021_2025.csv` |
| Soil (SSURGO) | 10 fields; 3 live OSM packages + 7 staged read-only packages (manifest hash-verified, `promotion_status: not_promoted`) | Surface-horizon organic matter (`om_r`), pH 1:1 water (`ph1to1h2o_r`) and 7 soil-context variables (`cec7`, `awc`, clay/sand/silt, bulk density, Ksat) from `ssurgo_full.csv`; `ssurgo_summary.csv` legacy content hashed only, never parsed/displayed; **no lab soil tests or N/P/K data** | `fields/<id>/soil/` for live fields; `final-project/staging/ia-grower/soil/<id>/` for staged packages |
| Terrain | 10 fields; 9 at 1 m USGS 3DEP DEM, `ia-r1` at Copernicus GLO-30 DSM fallback (~25.8 m analysis grid, warned as not directly comparable) | Slope median/95th percentile, elevation range, slope preview PNG; terrain derivatives advisory only | `fields/<id>/terrain/dem/dem_source_reference.json`, `derived/tables/dem_terrain_summary.json`, `derived/terrain/previews/slope_percent.png` |
| Dated aerial context | 2025 NAIP overview + 10 field close-ups, acquisition dates 2025-08-13 and 2025-09-08 | USDA FPAC `conus_naip`, public domain; cached build-time, embedded inline | build outputs under `<out-dir>/assets/aerial/` + `data/aerial_context.json` |
| Diagnostics targets / normals | 4 approved indicators × 10 fields; 7 soil-context variables | `scripts/diagnostics_targets.json` (hashed): OM ≥ 4.6% (ISU “High” class boundary), pH ≥ 6.0, and 1991–2020 precipitation/GDD climate normals per weather series | `my-farm-advisor/eda/eda-grower-dashboard/scripts/diagnostics_targets.json` |

Data-quality/provenance facts: inputs are never modified or promoted; protected
inputs are SHA-256 hashed before and after the build and recorded in
`manifests/checks.json`; the NDVI full-footprint audit is cross-checked; the
dashboard's `data/dashboard.json` records source paths, hashes and field-level
diagnostics. Data snapshot date: **2026-12-23T00:53:06Z**; build/render UTC:
**2026-12-23T07:43:46Z**.

## Dashboard explanation

The dashboard is single-file HTML (about 3.86 MB) that works offline from disk
and is also published as an installable app shell.

### Page structure (top to bottom)

1. **Hero and framing badges** — title, demo-field disclaimer, limits (one
   earlier year, no pooled multi-year rank, staged soil not promoted, overlap
   is not proof of cause) and four summary cards (fields, years compared, CDL
   crop history span, matched image pairs, weather groups).
2. **Key indicators at a glance** — seven farm-level KPI cards: fields (10; 6
   eligible / 4 suppressed), total boundary area (3,509.6 ac; 1,420.3 ha),
   average NDVI (0.38 in 2025 vs 0.50 in 2021), growing-season rainfall
   (684 mm in 2025 vs 460 mm, area-weighted), surface organic matter average
   (6.3%, area-weighted SSURGO estimate), surface pH average (6.76) and CDL
   crop diversity (1.9 crops/field average; 9 of 10 fields with ≥2 mapped
   crops). A footnote states what is **not** scored (no soil-health score or
   sustainability index; no lab/management inputs).
3. **What stands out** — decision-support interpretation in five cards:
   patterns and trends; fields to watch and relative standouts; how conditions
   vary across fields; what could be done next; and which variables stand out.
4. **Field map** — all ten field boundaries selectable over a dated 2025 NAIP
   aerial overview (amber core outline and 22% wash for the selected field;
   indigo outline for unselected fields; keyboard focusable; map key in the
   side panel). Selecting a field updates the selected-field section. A
   separate comparison map lives in optional details.
5. **Selected field** — one card per field with: dated NAIP close-up; clipped
   2025 annual greenness map (plus 2021/2025 pair maps in optional details);
   dominant mapped soil components with a **Drainage class** toggle
   (SSURGO-reported, dominant mapped component); SSURGO surface organic matter
   and pH estimates (explicitly not soil tests); terrain map and warnings;
   crop-history year cells (CDL-mapped) with a **Whole farm** link; weather
   over the years (five-year seasonal chart/table for the assigned shared
   series); and field diagnostics (SSURGO gauge bars, weather bars vs 5-year
   average and 1991–2020 normals, farm-median and target/climate-normal chips)
   plus a soil-context block (CEC, AWC, clay/sand/silt, bulk density, Ksat).
   A **Farm-wide diagnostics overview** below the cards compares all fields in
   selectable matrices.
6. **Good to know** — "What this page can and cannot tell you": comparison
   definitions, eligibility gates, weather context and explicit limits
   (small sample, no yield/growth-stage/causal claims, annual composites vs
   matched-scene comparison).
7. **Crop & weather overview** (closed-by-default mutually exclusive toggles) —
   the compact 2021–2025 crop table; and the weather overview with summary
   cards plus an interactive monthly figure (Series A/B, 2021–2025 selectors,
   default 2025 vs 2021, optional **No comparison**, rainfall/GDD bars,
   Tmax/Tmin lines, month readout, keyboard/touch month targets, always-visible
   monthly table).
8. **Optional details** — separate 2021–2025 matched greenness comparison map;
   method definition; per-field technical records; soil validation; provenance
   and check manifest; file hashes.

### Deliverable checklist mapping

| Requirement | Where it is in the dashboard / repo |
| --- | --- |
| **≥ 2 exploratory visualizations** | (1) Matched-pair NDVI difference chart/rows (`matched-pair-diff-svg`) in the optional greenness comparison; (2) field observation coverage strip (`observation-strip-svg`) showing per-field scene coverage; plus annual greenness composite maps, soil-context bars/gauges, soil-context texture bar, per-field terrain preview, and the 2021–2025 diagnostic matrices |
| **≥ 1 geospatial map** | Interactive **Field map** (10 selectable field boundaries + 2025 NAIP aerial overview), separate **comparison map** (`comparison-map-svg`), clipped per-field greenness, soil and terrain maps |
| **≥ 1 weather/climate visualization** | "Weather over the years" per-field chart/table plus the **interactive monthly weather figure** (`weather-figure`, rainfall bars, GDD panels, mean daily Tmax/Tmin, 2021–2025 + 1991–2020 normals in diagnostics) |
| **≥ 1 soil health or sustainability metric** | **Surface organic matter 6.3%** area-weighted average and **surface pH 6.76** (SSURGO surface-horizon estimates, per-field gauge bars and ≥4.6% OM / ≥6.0 pH targets; `osm-1360316041` OM 4.54% below target); **CDL crop diversity 1.9 crops/field** (9 of 10 fields with ≥2 mapped crops 2021–2025). No composite soil-health or sustainability score is invented because lab soil tests and management records are absent |
| **Functional dashboard file or hosted link** | Hosted app shell: <https://my-farm-advisor-ia.the-rachel-foley.workers.dev/> ; standalone file: `final-project-output/ia-grower/dashboard.html` (also copied into the deploy package) |
| **Updated README** | Skill README: `my-farm-advisor/eda/eda-grower-dashboard/README.md` — quick-start run commands, **Requirements and dependencies**, **Runtime dataset — where to look**, scripts/tests, data rules |
| **Supplementary Dashboard Info .md** | This file (`SUPPLEMENTARY_DASHBOARD_INFO.md`) |

### Hosted app shell (optional online layer)

The hosted version wraps the same `dashboard.html` in a stable `index.html`
shell + service worker (`sw.js`) + `manifest.webmanifest` + `version.json` +
`icons/` + immutable `releases/<release-id>/dashboard.html`. When online it
checks `version.json` on launch, on `online` and via **Check now**, downloads
any newer release into Cache Storage only after checking byte length and
SHA-256, then offers **Restart to update**; next launch activates it. Offline it
serves the last cached release and shows the offline pill. A candidate that
fails checksum or first health check is rejected and the prior release remains
available (**Use previous version**, manual rollback). The standalone
`dashboard.html` is never modified by publishing and still opens directly from
disk. Cloudflare `_headers` set `version.json` to `no-store`, `sw.js` and
`index.html` to revalidate, and immutable release paths to long-lived caching.

### Output files

- `final-project-output/ia-grower/dashboard.html` — standalone offline dashboard
- `final-project-output/ia-grower/data/dashboard.json` + `data/aerial_context.json`
- `final-project-output/ia-grower/assets/aerial/` — cached NAIP JPEG/WebP context
- `final-project-output/ia-grower/manifests/checks.json` — build/render checks + hashes
- `final-project-output/ia-grower/index.html`, `sw.js`, `manifest.webmanifest`, `version.json`, `_headers`, `icons/`, `releases/<id>/dashboard.html` — app shell
- `final-project-output/deploy/ia-grower/` and `ia-grower-cloudflare-pages.zip` — HTTPS upload package (includes releases `2026.12.23-1`, `-2`, `-3`)

## Analytical interpretation

Descriptive for the ten Iowa demo fields; compares 2025 with 2021 unless noted;
all claims below are visible in the dashboard's **Key indicators** and **What
stands out** sections and in the skill README's "Insights" section.

- **Patterns and trends observed.** Greenness was lower in 2025 than 2021 in
  **every comparable field**: all six eligible-field median matched-pair NDVI
  differences were negative (−0.16 to −0.04), 25 of 27 matched pairs were
  lower in 2025, and mean NDVI fell from 0.50 (2021) to 0.38 (2025). The four
  suppressed fields (`ia-r4`, `ia-r6`, `osm-1360330526`, `osm-1360336640`)
  lack enough qualified scenes/matched pairs and are not ranked. Growing-season
  rainfall moved the opposite way: 684 mm (area-weighted) in 2025 vs 460 mm in
  2021, both weather series above their 1991–2020 normals, while GDD was lower
  (1,610 vs 1,791). Five-year seasonal precipitation ranged 405–801 mm (driest
  2023, wettest 2024) and GDD 1,557–1,886, so year-to-year weather swings are
  much larger than between-field differences.
- **Which fields appear healthier or more at risk.** No field is scored, ranked
  or verified problem-free; relative lenses for scouting:
  - Watch / more at risk: `ia-r5` (−0.16) and `ia-r1` (−0.15) have the largest
    matched NDVI declines, followed by `ia-r7` (−0.11). The steepest mapped
    terrain is `ia-r2` (3.14% median slope; 11.8% p95), `osm-1360316041`
    (2.94%; 9.7%) and `ia-r4` (2.83%; 10.1%). `osm-1360316041` also has the
    lowest organic-matter estimate (4.54%, below the ≥4.6% survey target;
    `ia-r2` is next at 4.63%). `ia-r4`, `ia-r6`, `osm-1360330526` and
    `osm-1360336640` have no comparable NDVI evidence (data gap, not a clean
    bill).
  - Relative standout: `ia-r2` had the smallest matched decline (−0.04) and
    highest 2025 matched-scene mean NDVI (0.49), though it is the steepest
    field. `ia-r3` had the lowest 2025 matched-scene mean NDVI (0.29) with a
    moderate decline (−0.09). All 10 fields meet the ≥6.0 pH survey target.
- **How environmental and soil conditions vary across fields.** Field size
  spans 68.5–873.0 ac. Terrain slopes are gently rolling: median 1.41–3.14%,
  95th percentile 4.0–11.8%, elevation range 7.2–18.5 m; `ia-r1` uses a
  coarser Copernicus GLO-30 DSM fallback and is not directly comparable. Soil
  organic matter spans 4.5–17.5%, pH 6.45–7.16, clay 26.5–32.4%, sand
  24.6–36.7%, silt 36.9–43.0%, CEC 22.4–44.8 cmol(+)/kg, AWC 0.18–0.23 cm/cm
  (SSURGO estimates, not tests). Weather is represented by only two grid-cell
  series for ten fields (`osm-1360316041` is the lone Series B field): 2025
  rainfall was 682.9 vs 712.8 mm (~4% apart) — a farm-wide factor, not a
  field-to-field separator. Nine of ten fields carry at least two CDL-mapped
  crops over 2021–2025; `osm-1360330526` is mapped corn every year; 2025 is
  mapped soybean on 8 of 10 fields.
- **What decisions or actions the analysis can inform.** Use as triage and
  verification support, not a prescription: collect lab soil tests on the
  lowest-OM fields (`osm-1360316041`, `ia-r2`) before fertility/amendment
  decisions; scout steepest fields (`ia-r2`, `osm-1360316041`, `ia-r4`) for
  erosion, ponding or waterway signs; re-map `ia-r1` at 1 m before fine-scale
  terrain decisions; for largest declines (`ia-r5`, `ia-r1`, `ia-r7`) check
  2025 rainfall timing between image dates, crop stage and field operations
  before drawing conclusions; collect more usable satellite dates for the four
  suppressed fields; re-run as new seasons/imagery/lab data arrive.
- **Which variables appear most important.** Across fields, terrain slope and
  organic matter discriminate most strongly, while within-year rainfall is
  nearly uniform. All six eligible fields declined together despite a wetter
  seasonal total, pointing to a shared seasonal/timing factor at least as
  plausible as field-specific soil differences; seasonal rainfall totals alone
  do not capture it. Within the six eligible fields, 2025 field-mean NDVI
  co-varied positively with median slope (r = +0.78) and negatively with
  organic matter (r = −0.86) — descriptive small-sample co-variation (n=6),
  not a cause or prediction.
- **Limits.** One earlier comparison year; 6 eligible fields and 27 matched
  pairs; soil and weather are survey/grid-cell context, not on-farm
  measurements; no yield, growth-stage, causal or management-effect
  conclusions; CDL crops are not grower records; annual composite maps are
  visual context separate from the matched-pair calculation.

## AI usage documentation

An AI coding assistant (Hermes Agent, an LLM agent in the workspace) was used
as a pair programmer and reviewer: explaining geospatial/data-pipeline
workflows (SSURGO, CDL, NASA POWER, NDVI eligibility, county/FIPS); debugging
Python/JS test failures and the hosted app shell; proposing and helping
implement the KPI summary strip, "What stands out" decision-support section and
figure-label/layout improvements; generating alternative analytical ideas; and
drafting docs/tests/packaging. All numbers are computed by the build/render
scripts from read-only inputs, not generated by the assistant. AI output was
treated as a draft and verified by running render checks (41/41), the unittest
suite (36 tests), Node interaction/app-shell smoke tests, `scripts/validate.sh`
(44 passes), local HTTP serving checks, and the author's Chrome online/offline
update test on the deployed app. Full disclosure:
[`AI_USAGE.md`](AI_USAGE.md).
