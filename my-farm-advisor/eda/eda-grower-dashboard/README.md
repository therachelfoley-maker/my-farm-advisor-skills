# eda-grower-dashboard

Grower-level historical field dashboard. Reads read-only runtime inputs for one
farm, compares a current year against one earlier year with descriptive
full-footprint NDVI scene matching, and renders a self-contained offline HTML
dashboard covering every field on the farm.

Start with [`GUIDE.md`](GUIDE.md) for the full workflow, eligibility rules,
soil/terrain policy and validation commands. Local agent guardrails are in
[`AGENTS.md`](AGENTS.md). Project-wide AI usage and verification notes are in
[`AI_USAGE.md`](../../../AI_USAGE.md). The submission overview, dataset description, dashboard guide and
analytical interpretation are collected in
[`SUPPLEMENTARY_DASHBOARD_INFO.md`](../../../SUPPLEMENTARY_DASHBOARD_INFO.md).

## What it produces

Under `final-project-output/<grower>/` in the workspace (ignored by Git; any
`--out-dir` can be passed):

- `dashboard.html` — single-file HTML with a top **Key indicators at a glance**
  KPI summary (fields, total boundary acres/ha, average NDVI, growing-season
  rainfall, SSURGO surface organic-matter & pH averages, CDL crop diversity),
  inline CSS, JS, field map SVG,
  inline field layer maps (a field-clipped 2025 annual greenness map, dominant
  mapped soil components with a separate per-field SSURGO drainage-class view,
  and terrain, plus clipped 2021/2025 pair maps in optional details), the
  largest single mapped soil map-unit metric, area-weighted surface-horizon
  SSURGO organic-matter and pH estimates, an approved USDA NAIP 2025 dated
  aerial overview and ten selected-field aerial close-ups, exploratory SVGs,
  responsive per-field five-year weather charts with no horizontal scrollbar,
  a farm-wide diagnostics overview below the selected-field cards, per-field
  soil/weather diagnostics with seven SSURGO soil-context variables and
  separate farm-benchmark vs target/climate-normal comparisons, and an
  interactive monthly weather figure inside a bottom crop/weather overview
  toggle; no network requests at view time.
- `data/dashboard.json` — structured data bundle with provenance and checks
  (unchanged by the aerial-context step).
- `data/aerial_context.json` — local manifest for the dated NAIP overview and
  close-ups: source service, public-domain licence references, actual 2025
  acquisition dates including mosaic seams, export extents, pixel boundary
  paths, attribution and file hashes.
- `assets/aerial/` — cached local JPEG exports and WebP files for the overview
  and ten close-ups (base64 WebP data URIs are embedded in the HTML at render
  time).
- `manifests/checks.json` — build and render checks, input/output hashes and
  aerial-context verification summary.
- `index.html`, `sw.js`, `manifest.webmanifest`, `version.json`, `icons/` —
  optional hosted offline-first app shell (update checks when online, cached
  last release when offline; standalone `dashboard.html` stays untouched).
- `releases/<release-id>/dashboard.html` — immutable release snapshots for
  the app shell.

The main page describes these as **Iowa demo fields**, not fields belonging to a
verified single farm. The title, meta description and hero frame the page as
soil, weather and terrain context with descriptive diagnostics; greenness maps
and the matched-image comparison remain available as optional descriptive
context rather than the organizing theme. It leads with a main field map where all ten fields are
selectable: the selected field uses an amber core outline and 22% wash over a
dark casing, while unselected fields use indigo outlines over a dark casing with
no fill. The main-map key is a normal HTML block in the map side panel beside
**Choose a field**, so it never covers field shapes in the SVG; the separate
comparison map keeps its own in-SVG key. Each field's crop history appears as
tinted, full-name year cells (pale gold for Corn, pale green for Soybeans,
neutral fallback for unknown crops), labelled as CDL-mapped crops rather than
confirmed grower records. The selected-field section follows, where each card
starts with a static active **This field** label showing the compact tinted
field cells beside a **Whole farm** button that opens, focuses and scrolls to
the single bottom **Crop overview** table (no field-local clone, hidden panel
or duplicated table). Each card then
shows a dated USDA NAIP
2025 aerial close-up as landscape context, followed by the **field-clipped 2025
annual greenness map** with field outline and color legend, expandable
observation details (sensor scene counts/dates, usable per-pixel observation
range, partial footprints, cloud masking, clipping and bilinear resampling) and
an explicit note that edge pixels and uneven observations can still affect the
map and should prompt questions rather than identify problem areas or causes.
The soil card keeps **dominant mapped soil components** as the unchanged default
view (with a note that a map unit can contain several components) and adds a
per-field **Drainage class** selector. Its view label is exactly
**SSURGO-reported drainage class for the dominant mapped component**. Only the
drainage classes present in that field are listed, in fixed wet-to-dry order
with area-share percentages; the view is a descriptive SSURGO soil-survey
attribute only, not measured leaching risk, permeability, field performance or a
field ranking. The largest single mapped soil map-unit metric (share of field
boundary covered by the largest single SSURGO `mukey` polygon group, with
dominant component/`comppct_r` label and expandable calculation, coverage,
joins and limitations) is demoted out of the main selected-field soil card and
kept as map-composition context in the optional technical field records and
soil validation table. The card shows surface-horizon organic-matter (`om_r`,
%) and pH (`ph1to1h2o_r`, 1:1 water) SSURGO survey estimates. They are area-weighted means of the shallowest horizon for each
mapped map unit's dominant component, weighted by clipped map-unit polygon
area; they are survey estimates, **not field soil tests**, and are clearly
labelled alongside plain-language soil-data gaps whose missing-value counts
refer to survey-table rows rather than field samples or field-area
percentages. Terrain follows, then a compact **Weather over the years** block
for that field's assigned shared grid-cell series, showing 2021–2025 seasonal
rainfall and GDD bars, mean daily Tmax/Tmin lines, a readable seasonal table,
an explicit sharing note and a button that opens the matching monthly weather
series. Its chart and table use a fluid full-width layout with no horizontal
scrollbar and stack on narrow screens. A **Farm-wide diagnostics overview** sits below the selected-field cards with
two matrices: four approved indicators (surface organic matter, surface pH,
April–September precipitation, GDD base 10) and seven SSURGO soil-context
variables (CEC, AWC, texture fractions, bulk density, Ksat). Selecting a field
name or row selects that field and focuses/scrolls its card
(`id="field-focus-{fid}" tabindex="-1"`). Each selected-field card also has a
**Field diagnostics: soil and weather** section with the four approved
indicators and two independent comparisons: **Farm benchmark** (farm median
for soil; shared-series 5-year average for weather) and **Target / climate
normal** (approved target or same-grid 1991–2020 climate normal). Statuses stay
separate — for example below median vs meets target, or below 5-yr average vs
above 30-yr normal. Soil indicators use gauge bars with a value bar, farm
median marker, target line and separate status chips; weather uses three-bar
panels (2025 vs 5-year average vs 30-yr normal) with neutral wording and
cautious context sentences. A **Soil context** subsection adds seven
surface-horizon SSURGO variables (`cec7_r`, `awc_r`, `claytotal_r`,
`sandtotal_r`, `silttotal_r`, `dbthirdbar_r`, `ksat_cm_hr`) as bars plus a
stacked texture bar; each is farm-median comparison only and keeps **No target
set** (`target: null`, `target_status: "no_target_set"`), and Ksat is
**Not compared** for the three live OSM fields with no context value. Terrain
slope is no longer a diagnostic indicator or target; audit slopes remain in the
terrain map, technical metadata and validation table (`ia-r1` keeps its coarse
DSM fallback warning). `base_sat_pct` and `ph_cacl2` stay out of main visual
context and remain in soil-data-gap notes and technical details, and the
N/P/K-unavailable note appears only in technical details, never in the main
selected-field diagnostics or farm overview. After the "Good to know"
interpretation, a bottom **Crop & weather overview** bar keeps two
closed-by-default, mutually exclusive toggles: **Crop overview** (the compact
2021–2025 tinted crop table) and **Weather overview** (summary cards and the
approved interactive monthly figure ported from the existing monthly values:
Series A/B; years 2021–2025; default 2025 vs 2021; optional **No comparison**;
rainfall and GDD bars; mean daily Tmax circle and Tmin diamond lines; an aligned
GDD panel on a shared April–September axis; month buttons, readout and
keyboard/touch SVG month targets; and an always-visible monthly table, with
seasonal summary tables and source context below). It notes that
April–September 2025 had more total rainfall than 2021 and that the six eligible
fields had lower median matched-pair NDVI differences in 2025, without implying
cause or ruling out shorter dry periods. Staged soil maps carry
**Validated read-only soil map**; existing live soil maps carry **Existing soil
map — not validation-gated** plus a visible warning that the package has not
passed staging validation; `ia-r1` carries the **Coarse fallback terrain model —
not directly comparable to the 1 m fields** warning. An explicit callout states
that overlap is a reason to investigate, not proof of a cause. The collapsed
optional-details section holds the separate imagery-free interactive 2021–2025
greenness comparison map (eligible fields teal/selectable; ineligible fields
faded grey with keyboard/live-status reasons), matched-pair method definition,
full per-field technical records with clipped 2021/2025 pair maps, exploratory
charts, validation records, file paths and checks. The dashboard shows all
fields, suppresses comparisons with insufficient observations using explicit
reasons, and makes no yield, growth-stage, causal or pooled-year-rank claims.
The main field map sits over a dated USDA NAIP 2025 aerial overview, and each
selected-field card includes a dated 2025 aerial close-up with its field
boundary overlaid. Imagery is labelled **dated landscape context only — not
evidence of yield, not a cause of greenness differences and not a spray
restriction**, with actual acquisition dates (2025-08-13 / 2025-09-08),
mosaic-seam notes where applicable, and USDA Farm Service Agency NAIP
attribution. The `#greenness-comparison` map remains imagery-free.

## Insights — Iowa demo fields (2026-12-23 build)

The page now opens with a **Farm summary** KPI strip and a **What stands out**
decision-support section (patterns, fields to watch/standouts, cross-field
variation, next steps, variables that stand out). This section records the
narrative behind those numbers. Everything is **descriptive for the ten Iowa
demo fields** (not a verified single farm), compares 2025 with 2021, and uses
SSURGO surface-horizon survey estimates and NASA POWER grid-cell weather unless
stated otherwise.

### Patterns and trends observed
- **Greenness was lower in 2025 than 2021 in every comparable field.** Among the
  six eligible fields (`ia-r1`, `ia-r2`, `ia-r3`, `ia-r5`, `ia-r7`,
  `osm-1360316041`), all median matched-pair NDVI differences were negative
  (-0.16 to -0.04), **25 of 27 matched pairs were lower** in 2025, and the
  eligible-field mean NDVI fell from 0.50 (2021) to 0.38 (2025). The other four
  fields (`ia-r4`, `ia-r6`, `osm-1360330526`, `osm-1360336640`) lack enough
  qualified scenes/matched pairs; their comparisons are suppressed with explicit
  reasons, not ranked — a data gap, not a clean bill.
- **Seasonal rainfall moved the opposite way to greenness.** Area-weighted
  April–September rainfall was **685 mm in 2025 vs 460 mm in 2021**, and both
  weather series were above their 30-year precipitation normals (606.3 and
  616.1 mm); GDD was lower (1,610 vs 1,791). Total seasonal rainfall therefore
  did not track the lower 2025 NDVI. These totals cannot show rainfall timing
  between image dates, crop stage or other factors — this is a descriptive
  comparison, not a cause.
- **Year-to-year weather swings are much larger than between-field weather.**
  Across the five-year series, April–September precipitation ranged 405–801 mm
  (driest 2023, wettest 2024) and GDD ranged 1,557–1,886.
- **Soil pH meets the survey target almost everywhere; organic matter is the
  outlier.** pH 6.45–7.16 with all 10 fields meeting the ≥6.0 target. Organic
  matter spans 4.5–17.5% (area-weighted mean 6.3%); `osm-1360316041` is lowest
  at 4.54% (below the ≥4.6% survey target) and `ia-r2` next at 4.63% (just
  above it). These are SSURGO survey estimates, not lab soil tests.
- **Crop history is mostly a corn–soybean rotation.** 9 of 10 fields carry at
  least two CDL-mapped crops over 2021–2025; `osm-1360330526` is mapped to corn
  every year. In 2025 the CDL maps 8 of 10 fields to soybean. These are
  CDL-mapped crops, not confirmed grower records.

### Which fields appear healthier or more at risk
No field is scored or ranked, and none is verified problem-free; these are
relative lenses for scouting, taken from the dashboard data:

- **Watch / more at risk:** `ia-r5` (-0.16) and `ia-r1` (-0.15) have the largest
  matched NDVI declines, followed by `ia-r7` (-0.11). The steepest mapped
  terrain is `ia-r2` (3.14% median slope; 11.8% 95th percentile),
  `osm-1360316041` (2.94%; 9.7%) and `ia-r4` (2.83%; 10.1%).
  `osm-1360316041` combines steep terrain with the lowest organic matter
  (4.54%, below target). `ia-r4`, `ia-r6`, `osm-1360330526` and
  `osm-1360336640` have no comparable NDVI evidence because of insufficient
  scenes.
- **Relative standouts:** `ia-r2` had the smallest matched-pair decline
  (-0.04) and the highest 2025 matched-scene mean NDVI (0.49) among eligible
  fields, though it is also the steepest field. `ia-r3` had the lowest 2025
  matched-scene mean NDVI (0.29) with a moderate decline (-0.09). All 10 fields
  meet the pH survey target. Treat these as relative wording only, not a score.

### How environmental and soil conditions vary across fields
- **Size:** mapped boundaries span 68.5 ac (`osm-1360330526`) to 873.0 ac
  (`ia-r1`); total 3,509.6 ac / 1,420.3 ha.
- **Terrain:** median slope spans 1.41–3.14% (95th percentile 4.0–11.8%) and
  elevation range 7.2–18.5 m — gently rolling, not level. `ia-r1` uses a
  coarser Copernicus GLO-30 DSM fallback (~25.8 m analysis grid), while the
  other nine use 1 m USGS 3DEP, so its slopes are not directly comparable.
- **Soil:** organic matter 4.5–17.5%, pH 6.45–7.16; surface texture clay
  26.5–32.4%, sand 24.6–36.7%, silt 36.9–43.0%; CEC 22.4–44.8 cmol(+)/kg;
  available water capacity 0.18–0.23 cm/cm (SSURGO surface-horizon estimates,
  not tests).
- **Weather:** 10 fields share only 2 grid-cell series — Series A (9 fields)
  and Series B (`osm-1360316041`); 2025 rainfall was 682.9 vs 712.8 mm (~4%
  apart), small next to the 405–801 mm five-year range. Within a year weather
  is mostly a farm-wide factor here, not a field-to-field separator.
- **Crop history:** 9 of 10 fields have two CDL-mapped crops over 2021–2025;
  `osm-1360330526` is continuous mapped corn; 2025 is mapped soybean on 8 of
  10 fields.

### Decisions or actions the analysis can inform
Use the dashboard as triage and verification support, not a prescription:
- **Ground-truth soil first:** take lab soil tests on `osm-1360316041` (lowest
  organic matter, below target) and `ia-r2` (next lowest, just above target)
  before fertility or amendment decisions; substitute real tests for the
  SSURGO survey estimates where decisions depend on them.
- **Walk the steepest fields:** scout `ia-r2`, `osm-1360316041` and `ia-r4` for
  erosion, ponding or waterway signs before operations; re-map `ia-r1` at 1 m
  before fine-scale terrain decisions; check whether slope patterns justify
  site-specific conservation or traffic planning.
- **Investigate the largest declines before acting:** for `ia-r5`, `ia-r1` and
  `ia-r7`, check 2025 rainfall timing between image dates, crop stage and field
  operations. The analysis shows a difference, not its cause or yield impact.
- **Fill evidence gaps:** assemble more usable satellite dates, or leave them
  out of comparisons, for `ia-r4`, `ia-r6`, `osm-1360330526` and
  `osm-1360336640`.
- **Repeat with new seasons:** re-run the dashboard when new imagery, weather
  and lab/field records arrive; multiple comparison years and on-farm evidence
  are the next validation step before management changes.

### Which variables appear most important
- **Most discriminating across fields:** terrain slope (median 1.41–3.14%) and
  organic matter (4.5–17.5%) vary strongly between fields, while
  growing-season rainfall differs only slightly across the two weather series.
- **Season-wide signal:** all six eligible fields declined together and the
  farm-mean NDVI was lower in 2025, even though 2025 was wetter in seasonal
  total. A shared seasonal/timing factor is at least as plausible as
  field-specific soil differences, and seasonal rainfall totals alone do not
  capture it. Within the six eligible fields, 2025 field-mean NDVI was higher
  on steeper fields (Pearson r = +0.78) and lower on higher-organic-matter
  fields (r = -0.86); with n=6 this is descriptive co-variation only, not a
  cause or prediction.
- **Evidence limits:** one earlier comparison year, 27 matched pairs across 6
  eligible fields, and soil/weather are survey/grid-cell context rather than
  on-farm measurements. Treat these variables as questions to verify, not
  drivers.

## Requirements and dependencies

| Need | Used for | Notes |
| --- | --- | --- |
| Bash shell | Quick-start commands below | On Windows use WSL or translate paths |
| Runtime Python venv | `scripts/build_dashboard.py`, `scripts/fetch_aerial_context.py`, `tests/test_dashboard.py`, `tests/test_web_app.py` | Created from `local-runtime/requirements.txt` at `$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python`. Core packages: `geopandas`, `rasterio`, `numpy`, `pandas`, `pyproj`, `Pillow`, `requests`, `matplotlib`, `beautifulsoup4` (exact pinned versions in `local-runtime/requirements.txt`) |
| Plain `python3` (stdlib only) | `scripts/render_dashboard.py`, `scripts/publish_web_app.py`, `scripts/soil_sources.py` and the render helper modules | No third-party packages needed for rendering/publishing |
| Node.js | `tests/interaction_smoke.mjs`, `tests/web_app_smoke.mjs` | Vanilla JS harnesses; no npm packages to install |
| Network (build time only) | `scripts/fetch_aerial_context.py` (USDA FPAC NAIP image service, already cached under `<out-dir>/assets/aerial/`) and initial runtime data acquisition | The rendered `dashboard.html` makes **zero** network requests; the optional hosted app shell contacts only its own `version.json` and release files |
| Modern browser | Viewing the dashboard; installing/using the hosted app shell | Service worker, Cache Storage and install require HTTPS (or `http://localhost`); `dashboard.html` itself also opens from `file://` |
| Optional HTTPS static host | Offline-first app shell (Cloudflare Workers static assets / Pages, Netlify, or any HTTPS static host) | Upload the `final-project-output/deploy/ia-grower*` package; no server-side runtime is needed |

## Runtime dataset — where to look for the dashboard

`--data-root` / `DATA_PIPELINE_DATA_ROOT` points to a runtime root that contains a
`data-pipeline/` directory. The repository carries a self-contained copy at
`<repo>/local-runtime/` (used by the quick start); the full shared runtime used
for development is `/home/coder/my-farm-advisor-runtime` (also contains shared
caches such as CDL/geoadmin). Inputs are **read-only**: protected files are
hashed before and after the build and both hashes are recorded in
`<out-dir>/manifests/checks.json`.

| Path under `$DATA_PIPELINE_DATA_ROOT/data-pipeline/` | What the dashboard reads |
| --- | --- |
| `growers/<grower>/farms/<farm>/boundary/field_boundaries.geojson` | All field boundaries for the farm map, comparison map and area totals |
| `growers/<grower>/farms/<farm>/fields/<field_id>/boundary/field_boundary.geojson` | Per-field boundary (selection, clipping, area) |
| `growers/<grower>/farms/<farm>/fields/<field_id>/derived/features/ndvi_year_<year>_composite.tif` | Annual greenness composite maps for the comparison years (e.g. `ndvi_year_2021_composite.tif`, `ndvi_year_2025_composite.tif`) |
| `growers/<grower>/farms/<farm>/fields/<field_id>/satellite/{sentinel,landsat}/<year>/<scene>/` + `manifest.json` | Individual scene rasters/metadata used for full-footprint coverage, scene retention and same-sensor matched pairs |
| `growers/<grower>/farms/<farm>/fields/<field_id>/soil/` | `ssurgo_full.csv` (surface OM, pH and context indicators), `ssurgo_soil_types.geojson` (mapped soil polygons/components), `ssurgo_restrictions.csv`, `metadata.json`; `ssurgo_summary.csv` is hashed only and never parsed/displayed |
| `growers/<grower>/farms/<farm>/fields/<field_id>/terrain/dem/dem_source_reference.json` and `fields/<field_id>/derived/tables/dem_terrain_summary.json` | Terrain source, resolution/fallback record and slope/elevation summary |
| `growers/<grower>/farms/<farm>/fields/<field_id>/derived/terrain/previews/slope_percent.png` | Per-field slope preview layer map |
| `growers/<grower>/farms/<farm>/fields/<field_id>/weather/daily_weather.csv` + `metadata.json` | Daily NASA POWER grid-cell weather used for April–September seasonal precipitation, GDD and temperature summaries |
| `growers/<grower>/farms/<farm>/derived/tables/` | Farm tables: per-year CDL tables (`iowa_2021_cdl.csv` … `iowa_2025_cdl.csv`), `iowa_cdl_2021_2025_full_composition.csv`, `iowa_crop_rotation.csv`, `iowa_weather_2021_2025.csv`, `iowa_dem_summary.csv`, `iowa_full_ssurgo.csv`, FIPS mapping files |
| `final-project/staging/<grower>/soil/<field_id>/` | Staged SSURGO packages for fields whose live soil folders are placeholders (`ia-r1`…`ia-r7` in Iowa); manifest hash-verified, read-only, `promotion_status: not_promoted` |
| `final-project/staging/<grower>/ndvi/coverage_full_footprint_audit.csv` | Full-footprint NDVI coverage audit cross-checked at build time |
| `my-farm-advisor/eda/eda-grower-dashboard/scripts/diagnostics_targets.json` | Approved farm-benchmark targets, soil thresholds and 1991–2020 climate normals (hashed into provenance; override with `--diagnostics-targets`) |

Build outputs (never written back to the runtime tree): `<out-dir>/data/dashboard.json` and `data/aerial_context.json`, `assets/aerial/`, `manifests/checks.json`, `dashboard.html`, plus the optional app-shell files `index.html`, `sw.js`, `manifest.webmanifest`, `version.json`, `_headers`, `icons/` and `releases/<release-id>/dashboard.html`. For the Iowa submission `<out-dir>` is `final-project-output/ia-grower/` and the Cloudflare upload package is `final-project-output/deploy/ia-grower/` (+ `ia-grower-cloudflare-pages.zip`).

## Quick start

```bash
ROOT="/home/coder/workspace/my-farm-advisor-skills-final-project"
export DATA_PIPELINE_DATA_ROOT="$ROOT/local-runtime"
cd "$ROOT/my-farm-advisor/eda/eda-grower-dashboard"
OUT="$ROOT/final-project-output/ia-grower"
PY="$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python"

"$PY" scripts/build_dashboard.py \
  --data-root "$DATA_PIPELINE_DATA_ROOT" \
  --grower ia-grower --farm iowa-farm \
  --current-year 2025 --comparison-year 2021 \
  --out-dir "$OUT"

# build-time network step: fetch/cache approved USDA NAIP 2025 aerial context
# (overview + ten close-ups, verified 2025 catalog dates, JPEG -> WebP q80)
"$PY" scripts/fetch_aerial_context.py --out-dir "$OUT"

"$PY" scripts/render_dashboard.py --out-dir "$OUT"

# optional: publish the offline-first hosted app shell (index.html + sw.js + releases/)
python3 scripts/publish_web_app.py --out-dir "$OUT"

"$PY" -m unittest discover -s tests -v
node tests/interaction_smoke.mjs "$OUT/dashboard.html"
node tests/web_app_smoke.mjs "$OUT/index.html"
```

## Scripts

| Script | Needs | Role |
| --- | --- | --- |
| `scripts/build_dashboard.py` | runtime venv | Read runtime inputs, compute full-footprint NDVI, matching, weather grouping, soil/terrain records, checks; write JSON + checks |
| `scripts/soil_sources.py` | stdlib | Read-only staged/live soil loader with manifest hash verification and legacy summary withholding |
| `scripts/fetch_aerial_context.py` | runtime venv + network at build time | Fetch/cache approved 2025 USDA NAIP overview + ten close-ups from FPAC `conus_naip`, verify 2025 Iowa 60 cm tiles, record acquisition dates/seams, transcode JPEG to WebP q80 and write `data/aerial_context.json` |
| `scripts/render_dashboard.py` | stdlib | Assemble HTML, inline CSS/JS, load/hash-verify local aerial manifest + WebP files (no network), merge render checks into `checks.json` |
| `scripts/publish_web_app.py` | stdlib | Publish the optional hosted app shell (`index.html`, `sw.js`, `manifest.webmanifest`, `version.json`, `icons/`, immutable `releases/<id>/dashboard.html`); verifies checksums, leaves `dashboard.html` untouched |
| `scripts/render_sections.py` | stdlib | Plain-language sections, selected-field cards, technical details and optional details wrapper |
| `scripts/render_layers.py` | stdlib | Inline SVG wrappers for offline greenness, soil and terrain layer images |
| `scripts/render_charts.py` | stdlib | Inline SVG field map, separate interactive comparison map, observation strip and matched-pair difference chart |
| `scripts/render_weather.py` | stdlib | Server-render the default interactive monthly weather figure with inline CSS, JSON payload and renderer/init scripts |
| `scripts/weather_figure.js` | vanilla JS (browser/Node, no packages) | Inline SVG weather renderer embedded verbatim into the dashboard by `render_weather.py` |
| `tests/test_dashboard.py` | runtime venv | Integration, content, provenance, layout and JS tests |
| `tests/interaction_smoke.mjs` | Node | Dependency-free fake-DOM interaction smoke test |
| `tests/test_web_app.py` | runtime venv / stdlib | Publisher tests: files, checksums, idempotent release ids, offline-safe shell, Node smoke |
| `tests/web_app_smoke.mjs` | Node | Fake-DOM/Cache/fetch smoke test for first install, offline fallback, update, checksum rejection and rollback |

## Data rules at a glance

- Eligible NDVI comparison requires, per year, ≥ 6 coverage-qualified retained
  scenes (≥ 80% full-footprint coverage, ≥ 500 valid pixels, Landsat within ±3
  days of Sentinel-2 dropped), ≥ 4 same-sensor matched pairs within ±10 days on
  year-neutral month/day spanning ≥ 3 distinct 2025 calendar months, and the
  same mapped CDL crop in both years.
- Crop history: per-field 2021–2025 crop cells come from the read-only per-year
  CDL tables (`iowa_2021_cdl.csv` … `iowa_2025_cdl.csv`) and are labelled
  CDL-mapped crops, not confirmed grower records. The compact overview, each
  field focus card and optional technical cards show tinted year cells with full
  crop names (no arrow-sequence presentation or separate sequence column).
  Per-field summaries and technical facts no longer repeat a "Same mapped crop"
  line (`crop_match` stays in `dashboard.json` for build checks); the crop-type
  limitation appears once under **Limits and missing data**: “CDL-mapped crops
  can differ between the comparison years; NDVI comparisons are descriptive and
  are not adjusted for crop type.”
- Selected-field crop history: each focus card shows a static active
  **This field** label with the compact tinted year grid and a **Whole farm**
  button (`aria-controls="overview-panel-crop"`) that opens, focuses and scrolls
  to the single bottom **Crop overview** table. It never clones the table or
  creates a hidden field-local panel; the bottom **Crop overview** / **Weather
  overview** toggles remain closed by default and mutually exclusive.
- Suppressed fields (`ia-r4`, `ia-r6`, `osm-1360330526`, `osm-1360336640` in
  the Iowa demo) are shown with explicit insufficient-observation reasons.
- Soil: staged `ia-r1`…`ia-r7` packages are hash-verified read-only and not
  promoted; the three live OSM packages are existing read-only inputs that have
  not passed staging validation and carry a visible not-validation-gated
  warning; unvalidated `ssurgo_summary.csv` is hashed only and never
  parsed/displayed. Layer maps use read-only soil polygons
  (`ssurgo_soil_types.geojson`) coloured by **dominant mapped soil components**
  from `ssurgo_full.csv`; a map unit can contain several components. A separate
  per-field drainage-class view inherits each polygon's `drainagecl` from
  `ssurgo_full.csv` via the same `mukey` dominant component (highest
  `comppct_r`), uses a fixed 7-class wet-to-dry palette, shows only classes
  present with area shares, and is labelled **SSURGO-reported drainage class for
  the dominant mapped component**. `ssurgo_summary.csv` is never parsed for it,
  and no Ksat drainage/permeability map is built; `ksat_cm_hr` appears only as
  a farm-median soil-context variable with no target. Surface-horizon
  organic matter, pH and soil-context values are computed from the non-legacy
  `ssurgo_full.csv` columns `om_r`, `ph1to1h2o_r` and the context columns
  `cec7_r`, `awc_r`, `claytotal_r`, `sandtotal_r`, `silttotal_r`,
  `dbthirdbar_r` and `ksat_cm_hr`: for each mapped map unit, take the
  shallowest horizon of the dominant component (highest `comppct_r`) and
  area-weight across clipped map-unit polygons inside the field boundary.
  They are labelled SSURGO soil-survey estimates, not field soil tests, and
  appear in selected-field tiles/context bars, expandable calculation details,
  technical records and the soil validation table. `base_sat_pct` and
  `ph_cacl2` remain in soil-data-gap notes and technical details, not in the
  main visual diagnostics/context. The largest
  single mapped soil map unit (share of field boundary area covered by the
  single largest SSURGO `mukey` map-unit polygon group; clipped in EPSG:5070,
  denominator = field boundary area) is demoted out of the main selected-field
  soil card and kept as map-composition context in optional technical field
  records and the soil validation table. Polygon-to-table joins and union
  coverage are checked, and `comppct_r`/dominant component are descriptive
  labels because no official `muname` is available. The map legend aggregates
  polygons by dominant component name, so it differs from the largest single
  `mukey` metric in 6 of 10 fields (`ia-r2`, `ia-r4`, `ia-r5`, `ia-r6`,
  `osm-1360316041`, `osm-1360330526`). Each field card states soil-data gaps
  in plain language and clarifies that missing-value counts are survey-table
  rows, not field samples or percentages of field area.
- Field diagnostics (soil, weather): approved scope is `["soil","weather"]`
  with four approved indicators per field — `surface_organic_matter_pct`,
  `surface_ph_water`, `weather_precip_mm`, `weather_gdd_base10` — and two
  separate comparison cells/statuses (**Farm benchmark** and **Target /
  climate normal**) so a below-benchmark average cannot be hidden by a target
  status. Expected status counts: benchmark `above_median 10`,
  `below_median 10`, `above_average 10`, `below_average 10`; target
  `meets_target 19`, `below_target 1` (`osm-1360316041` organic matter),
  `above_normal 20`. Approved targets come from
  `scripts/diagnostics_targets.json` (hashed and recorded in provenance):
  surface organic matter ≥ 4.6% (ISU soil-test “High” interpretation class
  boundary; not a yield-optimum target), surface pH ≥ 6.0 (ISU PM 1688
  sufficiency for high-pH/calcareous subsoil; Kossuth County is in the
  Clarion–Nicollet–Webster association), and April–September precipitation/GDD
  climate normals from the same NASA POWER grid cells for 1991–2020 (Series A
  606.3 mm / 1,491.3 GDD; Series B 616.1 mm / 1,546.8 GDD), shown as
  Above/Below/At 30-yr normal rather than meets/misses target. Weather
  benchmark remains the assigned shared series 5-year average (2021–2025),
  labelled not a long-term normal. Terrain slope is not a diagnostic indicator
  or target entry and remains only in the terrain map, technical metadata and
  validation table. Missing/absent target entries keep `target: null`,
  `target_status: "no_target_set"`.
- Soil context (SSURGO surface-horizon estimates): seven variables —
  `soil_cec7`, `soil_awc`, `soil_clay_pct`, `soil_sand_pct`, `soil_silt_pct`,
  `soil_bulk_density_g_cm3`, `soil_ksat_cm_hr` — from `ssurgo_full.csv`
  columns `cec7_r`, `awc_r`, `claytotal_r`, `sandtotal_r`, `silttotal_r`,
  `dbthirdbar_r`, `ksat_cm_hr`, area-weighted by clipped map-unit area. Stored
  per field under `field_diagnostics.soil_context.indicators` with summary
  metadata under top-level `field_diagnostics.soil_context`; farm-median
  benchmark only, every indicator keeps `target: null`,
  `target_status: "no_target_set"`, `target_status_label: "No target set"`.
  Expected context status counts: benchmark `above_median 28`, `at_median 13`,
  `below_median 26`, `not_compared 3` (Ksat null for the three live OSM fields
  `osm-1360316041`, `osm-1360330526`, `osm-1360336640`); context target
  `no_target_set 70`. Rendered as a farm-overview matrix plus per-field bars,
  stacked texture bar and short cautious context sentences.
- N/P/K and lab data: no runtime N/P/K or field lab soil-test data exist and
  nutrient supply is not inferred from SSURGO. The N/P/K-unavailable note
  appears only in technical details (`details#details` per-field technical
  records), never in main selected-field diagnostics or the farm overview.
  `base_sat_pct` (0% populated) and `ph_cacl2` (~68% populated) remain in
  soil-data-gap notes and technical details, not the main visual context.
- Terrain: `ia-r1` uses a Copernicus GLO-30 DSM fallback (~25.8 m analysis grid)
  and is warned as not directly comparable with the 1 m USGS 3DEP DEM on the
  other nine fields. Layer maps use per-field `derived/terrain/previews/slope_percent.png`.
- Field layer maps: read-only `derived/features/ndvi_year_2021_composite.tif`
  and `ndvi_year_2025_composite.tif` previews are shown as **annual greenness
  composite maps** clipped to the field boundary (center-in-field cells;
  `all_touched=False`; halo excluded) with the field outline overlaid, and
  clearly distinguished from the individual matched-scene rasters used for the
  matched-pair NDVI comparison. The main selected-field card shows the clipped
  2025 map; two clipped maps on the same color scale appear in optional
  per-field technical details. Embedded as percent-encoded inline PNG data URIs
  inside SVG (no `<img>` tags or network requests).
- Dated aerial context (approved Option B): USDA NAIP 2025 public-domain imagery
  from the USDA FPAC `conus_naip` ImageServer. One overview beneath all ten main
  map boundaries (`1520×1320` export at the `760×660` viewport aspect) and ten
  `900×900` selected-field close-ups centered on each field bbox with a 500 m
  buffer, overlaid with the field boundary. Cached locally as JPEG and WebP q80;
  embedded in HTML as base64 WebP data URIs inside inline SVG `<image>` elements.
  Actual source dates: `ia-r1`, `ia-r3`, `ia-r5`, `ia-r6`, `ia-r7` = 2025-08-13;
  `osm-1360316041`, `osm-1360330526`, `osm-1360336640` = 2025-09-08; `ia-r2`
  and `ia-r4` cross a mosaic seam with both 2025-08-13 and 2025-09-08; the
  overview also spans both dates. Every image is labelled dated landscape
  context only — not evidence of yield, not a cause of greenness differences and
  not a spray restriction — with NAIP attribution. The separate comparison map
  and `dashboard.json` are unchanged by this step.
- Weather: Apr 1 – Sep 30 grid-cell context grouped by identical daily series
  (Series A = 9 fields, Series B = `osm-1360316041`). The interactive figure
  uses existing monthly values in inline SVG and vanilla JS (no D3, packages or
  external assets): Series A/B, years 2021–2025, default 2025 vs 2021, a
  **No comparison** option, rainfall/GDD bars, mean daily Tmax circle and Tmin
  diamond lines, an aligned GDD panel, a shared April–September axis, month
  buttons/readout and keyboard/touch SVG month targets, plus an always-visible
  monthly table. Selected-field weather charts and tables are fluid full-width
  with no horizontal scrollbar and stack below 980 px. Seasonal summaries and
  source context remain below. Weather diagnostics compare the 2025 series
  against its 5-year benchmark and separately against the approved 1991–2020
  same-grid climate normal (climate reference, not a management target).
  April–September 2025 had
  more total rainfall than 2021; the page notes that this descriptive comparison
  does not prove cause and does not rule out shorter dry periods between images.

See [`GUIDE.md`](GUIDE.md) for details.
