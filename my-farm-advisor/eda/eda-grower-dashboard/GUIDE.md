---
name: eda-grower-dashboard
description: >
  Grower-level historical dashboard for Iowa demo fields. Builds a
  self-contained offline HTML page for all fields using read-only runtime
  inputs: validated soil structure, 2021–2025 CDL-mapped crop history,
  full-footprint NDVI comparisons, grid-cell weather context and terrain
  metadata. Shows missing or insufficient observations explicitly instead of
  ranking or filling them.
license: Apache-2.0
metadata:
  author: My Farm Advisor assignment-3 (therachelfoley-maker fork)
  version: "0.1.0"
  skill-author: My Farm Advisor assignment-3 (therachelfoley-maker fork)
  skill-version: "0.1.0"
tags: [eda, dashboard, grower, ndvi, weather, soil, terrain, html, self-contained]
---

# Workflow: eda-grower-dashboard

## Description

Builds one grower/farm historical dashboard across all fields. The build is
three deterministic stages and never writes to the runtime inputs:

1. **`scripts/build_dashboard.py`** (runtime venv: geopandas, rasterio, numpy,
   pandas when present) — reads the farm boundary, CDL, daily weather, NDVI
   scene manifests/rasters, soil packages, and terrain metadata from
   `$DATA_PIPELINE_DATA_ROOT`, then writes
   `<out-dir>/data/dashboard.json` and `<out-dir>/manifests/checks.json`.
   Diagnostics targets/normals are read from `scripts/diagnostics_targets.json`
   (or `--diagnostics-targets`), hashed into provenance and recorded in
   `field_diagnostics.targets_file`.
2. **`scripts/fetch_aerial_context.py`** (runtime venv with network access at
   build time: requests, Pillow, pyproj) — fetches and caches the approved
   USDA NAIP 2025 dated landscape-context overview and ten selected-field
   close-ups from the USDA FPAC `conus_naip` ImageServer, verifies 2025 Iowa
   60 cm tile metadata and actual acquisition dates (including mosaic seams),
   writes cached JPEG + WebP q80 files under `<out-dir>/assets/aerial/` and
   writes `<out-dir>/data/aerial_context.json`. This is the only stage that uses
   the network; it does not alter `dashboard.json`.
3. **`scripts/render_dashboard.py`** (standard library only) — reads
   `dashboard.json`, the local aerial manifest and the cached local WebP files,
   verifies their hashes, and renders `<out-dir>/dashboard.html` with all CSS,
   JavaScript, the field map and every figure inline. No network requests are
   made at render time or view time. Render checks are merged into
   `<out-dir>/manifests/checks.json` and the aerial verification summary is
   stored under `checks["aerial_context"]`.

The rendered page opens with a compact **Key indicators at a glance** summary section directly below the hero and above the field map: fields (eligible/suppressed counts), total mapped boundary area (ac + ha), average NDVI (mean of matched-scene field means across eligible fields, current vs comparison year), growing-season rainfall (area-weighted Apr 1 – Sep 30 across fields sharing weather series), area-weighted SSURGO surface-horizon organic matter and pH estimates, and CDL crop diversity (mean distinct mapped crops per field over the CDL history years, fields with ≥2 crops). Every card is computed from `dashboard.json`; soil cards state they are SSURGO surface-horizon estimates, not soil tests; crop diversity states CDL-mapped crops, not confirmed grower records; and the section states that no single soil-health score or sustainability index is calculated because management records are not inputs. A `Summary` anchor is added to the in-page nav.

Below the summary sits the **What stands out** decision-support section (`id="insights"`, nav anchor "What stands out"), also computed from `dashboard.json`: patterns/trends (all eligible NDVI medians negative, rainfall/GDD comparison, five-year weather extremes); fields to watch and relative standouts (largest matched declines, steepest terrain, lowest organic matter and target status, suppressed fields as data gaps); how conditions vary (area, terrain including fallback warning, SSURGO soil ranges, weather series sharing, CDL crop history); possible next steps (lab-test lowest-OM fields first, walk steepest fields, investigate image/rainfall timing for largest declines, fill imagery gaps, re-run with new seasons); and which variables stand out (slope vs organic matter spread vs near-uniform within-year rainfall, season-wide signal, small-sample correlation hint clearly marked descriptive/n=6, and limits). It keeps the same descriptive, non-causal, not-a-verified-single-farm framing and adds the same warning footer. Do not add yield, growth-stage, causal, management-effect or pooled multi-year rank claims to it.

### Optional hosted app distribution (offline-first PWA shell)

`scripts/publish_web_app.py` (stdlib only) wraps the finished output directory as an installable, offline-first static app **without modifying `dashboard.html`**:

- `index.html` — stable app shell (status bar, `Check now`, `Restart to update`, `Use previous version`, full-page frame for the active release);
- `sw.js` — stable service worker that serves the cached shell and immutable release snapshots when offline;
- `manifest.webmanifest` + `icons/` — install metadata and icons;
- `version.json` — release descriptor (`release_id`, `release_url`, `dashboard_bytes`, `dashboard_sha256`, `build_utc`, `data_snapshot_utc`);
- `releases/<release-id>/dashboard.html` — immutable release copy. Release ids reuse a content-matching snapshot, otherwise take the next sequence for the data date (e.g. `2026.12.23-1`).

On launch (and when the device returns online, or via **Check now**) the shell fetches `version.json` with caching bypassed and a short timeout, compares release id + SHA-256, downloads any new release into Cache Storage, verifies byte size and SHA-256 before storing, then shows **Restart to update**; it activates on next launch or via that button. Failed downloads or checksum mismatches leave the active release untouched; a release that fails its first health check after activation rolls back to the previous working release, which is retained in cache (**Use previous version** switches back manually). The shell shows the app release and last successful update separately from the data snapshot/build time. Updates ship complete pre-built dashboard releases — they do not fetch new weather/imagery/soil at runtime; rebuild and re-publish to publish newer data. Serve the output directory over HTTPS (or localhost for development) for the service worker, manifest and storage to work; the standalone `dashboard.html` still opens offline directly from `file://`.

Helper modules keep the renderer split and reviewable:
`scripts/soil_sources.py` (read-only soil loader and staged-manifest hash
verification), `scripts/render_charts.py` (field map with dated aerial overview,
separate imagery-free comparison map, observation strip, matched-pair difference
chart), `scripts/render_weather.py` (server-rendered default interactive
monthly weather figure and inline CSS), `scripts/weather_figure.js` (vanilla JS
inline SVG weather renderer), `scripts/render_layers.py` (inline SVG wrappers
for field-clipped greenness single/pair maps, soil, terrain and dated aerial
close-up images), and `scripts/render_sections.py` (plain-language sections,
selected-field cards, technical detail sections and the optional collapsed
details wrapper).

## When to Use This Workflow

- A grower/farm with several fields needs one historical overview for a current
  year compared with one earlier year (default 2025 vs 2021).
- Some fields lack enough comparable NDVI observations and must be shown as
  suppressed rather than silently dropped or ranked.
- Soil inputs include staged, verified-but-not-promoted packages that must stay
  read-only and must never leak unvalidated legacy summary values.
- You need a single offline HTML artifact that can be opened or reviewed with no
  server dependency.

Do not use it for:

- A single field, multi-year seasonal events and PNG/PDF panels
  (`../eda-field-dashboard/GUIDE.md`).
- Cross-grower boundary/CDL/weather comparison (`../eda-field-level/GUIDE.md`).
- Yield forecasting, growth-stage classification or causal attribution. This
  dashboard reports descriptive NDVI scene comparisons only.

## Inputs and Provenance

All inputs are read-only under `$DATA_PIPELINE_DATA_ROOT`:

- Farm boundary:
  `data-pipeline/growers/<grower>/farms/<farm>/boundary/field_boundaries.geojson`
- CDL tables: the approved per-year CDL CSVs (2021–2025 for the crop history,
  default `--history-start-year 2021 --history-end-year 2025`) under the shared
  data pipeline tables directory.
- Daily weather: the approved pipeline weather table.
- NDVI: per-field `satellite/{sentinel,landsat}/manifest.json` and rasters under
  the grower's imagery tree, plus the full-footprint coverage audit CSV
  (`coverage_full_footprint_audit.csv`) for cross-checking.
- Soil: staged packages for `ia-r1`…`ia-r7` under
  `data-pipeline/final-project/staging/ia-grower/soil/` (verified against
  `staging_manifest.json`; 53/53 files hash-match; `promotion_status:
  not_promoted`), and the three live read-only soil packages for
  `osm-1360316041`, `osm-1360330526`, `osm-1360336640`. Surface-horizon
  diagnostics and soil-context values come from the non-legacy
  `ssurgo_full.csv` (`om_r`, `ph1to1h2o_r`, `cec7_r`, `awc_r`, `claytotal_r`,
  `sandtotal_r`, `silttotal_r`, `dbthirdbar_r`, `ksat_cm_hr`);
  `ssurgo_summary.csv` is hashed only and never parsed.
- Terrain: per-field terrain source reference and summary JSON, plus
  `derived/terrain/previews/slope_percent.png` for the slope layer preview.
- Field layer inputs: per-field `derived/features/ndvi_year_2021_composite.tif`
  and `derived/features/ndvi_year_2025_composite.tif` for the field-clipped
  annual greenness composite map previews (scene counts/dates and usable
  observation metadata are read from the per-field `sentinel`/`landsat`
  manifests and NDVI rasters), and the soil package's
  `ssurgo_soil_types.geojson` polygons with dominant mapped component names and
  `comppct_r` and `drainagecl` from `ssurgo_full.csv` for the dominant mapped
  soil components layer, the per-field drainage-class view and the
  largest-single-map-unit metric. The build hashes/protects these read-only
  inputs and records layer provenance in `dashboard.json`.
- Dated landscape-context imagery (approved Option B): USDA NAIP 2025 through
  the USDA FPAC `conus_naip` ImageServer. FSA Notice AP-26 states NAIP imagery
  is in the public domain allowing unrestricted use and sharing; attribution is
  requested to USDA Farm Service Agency, National Agricultural Imagery Program
  (NAIP). The fetch stage requested 2025 Iowa 60 cm tiles (`_060_`), exported
  JPEG and transcoded locally to WebP q80, and recorded actual source
  acquisition dates (2025-08-13 and 2025-09-08, including mosaic seams). No
  network request occurs in the renderer or in the saved HTML.

The build records input paths and SHA-256 hashes in `dashboard.json`, hashes
every protected input before and after building, and records both hashes in
`checks.json`. Inputs are never modified, promoted, replaced or regenerated.

## Demo Framing and Crop History

The dashboard describes its inputs as **Iowa demo fields**, not fields belonging
to a verified single farm. The main page includes a compact 2021–2025 overview
table and each field card (including optional technical cards) shows the field's
2021–2025 crop history as tinted year cells with full crop names — pale gold for
Corn, pale green for Soybeans and a neutral fallback for unknown crops — rather
than an arrow sequence. Crop histories are built from the dominant crop in each
read-only per-year CDL table and are explicitly labelled **CDL-mapped crops, not
confirmed grower records**. The build check `cdl_crop_history_complete` verifies
that every field has a labelled crop row for every history year. In each
selected-field focus card the crop history shows a static active **This field**
label with the compact tinted year grid and a **Whole farm** button that opens,
focuses and scrolls to the single bottom **Crop overview** table. It never
clones the table or creates a hidden field-local panel. Focus-card summaries
and technical field facts no longer repeat a
"Same mapped crop in {comparison year} and {current year}" line (`crop_match`
stays in `dashboard.json` for build checks); instead the crop-type limitation is
stated once under **Limits and missing data**: “CDL-mapped crops can differ
between the comparison years; NDVI comparisons are descriptive and are not
adjusted for crop type.”

## NDVI Rules

### Full-footprint coverage

For every in-season (Apr 1 – Sep 30) scene the scene-aligned grid is extended to
the full field bounding box. Coverage is:

```
coverage_pct = 100 * valid_in_range_cells_inside_raster_extent
               / field_touched_cells_on_full_footprint_grid
```

A retained scene is **coverage-qualified** only with `coverage_pct >= 80%`,
`valid_cells >= 500`, and no Landsat scene within ±3 days of a valid Sentinel-2
scene (Landsat superseded). Below-80% retained scenes stay visible in the
exploratory strip as × marks but are not eligible inputs to matching. The build
cross-checks computed coverage/means against the audit CSV and records any
mismatch in `checks.json`.

### Pairing and eligibility

- Match scenes across years on **year-neutral month/day** (fixed leap-year
  ordinal) within ±10 days, same sensor only.
- Greedy deterministic one-to-one matching sorted by
  `(abs_day_diff, date_2025, date_2021, scene_id_2025, scene_id_2021)`.
- Each year needs **≥ 6** coverage-qualified retained scenes.
- A field needs **≥ 4** matched pairs spanning **≥ 3 distinct calendar months**
  (2025 scene dates).
- Both years must have the **same mapped CDL crop**.
- Eligibility statuses for the Iowa demo: 6 eligible (`ia-r1`, `ia-r2`, `ia-r3`,
  `ia-r5`, `ia-r7`, `osm-1360316041`) and 4 suppressed with explicit reasons
  (`ia-r4`, `ia-r6`, `osm-1360330526`, `osm-1360336640`).

### Field-intelligence metric

For each eligible field and each matched pair compute the difference
`field_mean_NDVI(2025) − field_mean_NDVI(2021)` using full-precision means; the
reported metric is the **median matched-pair difference** plus higher/lower/equal
pair counts, pair count and distinct-month count. A negative value means 2025
matched scenes had lower field-mean NDVI than 2021 matched scenes. This is a
descriptive small-sample scene comparison — it is **not** a yield, growth-stage
or causal measure, and no pooled year rank is computed.

Suppressed fields have `metric = null`, `pairs = []`, and an explicit
insufficient-observation reason list.

## Soil Display Policy

Structural, validated facts only:

- package path, status, validation status and promotion status;
- field coverage %, gap %, map-unit / component / polygon-feature / horizon
  counts and restriction-row counts;
- missingness of `ph_cacl2` and `base_sat_pct`, plus validation warnings
  (including repaired/flagged raw invalid geometries);
- every input file path, byte count and SHA-256, with staged-manifest hash
  verification status.

Each selected-field card shows relevant soil-data gaps in plain language and
states that missing-value counts refer to SSURGO survey-table rows, **not field
samples and not percentages of the field**.

`ssurgo_summary.csv` is **unvalidated legacy content**: its bytes are hashed for
provenance only and it is never parsed, decoded or displayed. No legacy summary
keys or values appear in the JSON or HTML. Staged soil packages are verified
read-only and are not promoted into farm tables.

The selected-field layer keeps **dominant mapped soil components** (rather than
"soil types") as the unchanged default view, colored by dominant component names
from `ssurgo_full.csv` (the non-legacy table) and clipped to the field boundary.
The card explains that a soil map unit can contain several components. Each
field card also has a **Drainage class** selector whose view label is exactly
**SSURGO-reported drainage class for the dominant mapped component**. Each
map-unit polygon inherits `drainagecl` from `ssurgo_full.csv` for the same
`mukey` dominant component (highest `comppct_r`); the legacy summary is never
parsed for it. The drainage view uses one fixed seven-class wet-to-dry palette
(Very poorly drained → Excessively drained), shows only classes present in that
field with area-share percentages, and keeps shared soil package details below.
It is a descriptive SSURGO soil-survey attribute only — not measured leaching
risk, permeability, field performance or a field ranking; no Ksat-based
drainage/permeability map is built (`ksat_cm_hr` appears only as a farm-median
soil-context variable with no target). Staged packages (`ia-r1`…`ia-r7`)
are labelled **Validated read-only soil map**; existing live packages
(`osm-1360316041`, `osm-1360330526`, `osm-1360336640`) are labelled
**Existing soil map — not validation-gated** and carry a visible warning that
they have not passed the staging validation. Every field card also carries the
legacy-summary withholding note.

The largest single mapped soil map-unit metric (**Largest single mapped soil
map unit: X% of field**, with the `mukey` and dominant component/`comppct_r`
label) is demoted out of the main selected-field soil card and kept only as
map-composition context in optional technical field records and the soil
validation table. The definition is the share of field boundary area covered by
the single largest SSURGO `mukey` map-unit polygon group (polygons clipped in
EPSG:5070; denominator = field boundary area, not summed soil mapped area).
Expandable details record the calculation, union coverage/gap, outside-field
and overlap-excess areas, polygon-to-table join checks (missing/extra mukeys
and blank keys), and the distinction from the map legend, which aggregates
polygons by dominant component name. In the Iowa demo the aggregated legend
differs from the largest single `mukey` metric in 6 of 10 fields (`ia-r2`,
`ia-r4`, `ia-r5`, `ia-r6`, `osm-1360316041`, `osm-1360330526`). Component
names and `comppct_r` are descriptive labels from the non-legacy table; no
official `muname` is available. The metric is not a soil-test measurement and
carries no yield, management or causal interpretation.

The main soil card also displays two surface-horizon SSURGO survey estimates:
organic matter (`om_r`, %) and pH (`ph1to1h2o_r`, 1:1 water). For each mapped
map unit (`mukey`), the calculation selects the dominant component (highest
`comppct_r`) and its shallowest horizon (`hzdept_r`), then area-weights values
across clipped map-unit polygons inside the field boundary in EPSG:5070.
Columns come only from non-legacy `ssurgo_full.csv`; `ssurgo_summary.csv` is
never read for them. They are labelled **SSURGO soil-survey estimates, not
field soil tests** in tiles, expandable calculation details, technical field
records and the soil validation table, with source columns, horizon depth,
map-unit/data coverage and limitations (descriptive context only, not yield,
management or causal interpretation). In the Iowa demo all ten fields have
100% mapped-area coverage for both indicators. `ph_cacl2` and `base_sat_pct`
missingness remains documented separately as survey-table row counts; both
stay out of the main visual diagnostics/context and remain in soil-data-gap
notes and technical details.

Seven additional SSURGO surface-horizon soil-context indicators are computed
from the same non-legacy `ssurgo_full.csv` table: CEC at pH 7 (`cec7_r`),
available water capacity (`awc_r`), clay / sand / silt (`claytotal_r`,
`sandtotal_r`, `silttotal_r`), bulk density (`dbthirdbar_r`) and Ksat
(`ksat_cm_hr`), using the same shallowest-horizon dominant-component and
clipped-area weighting. They are stored under
`field_diagnostics.soil_context.indicators` and summarized under top-level
`field_diagnostics.soil_context`, benchmarked against the farm median only,
with `target: null`, `target_status: "no_target_set"` and
`target_status_label: "No target set"` for every context indicator. They are
labelled SSURGO survey estimates, not field soil tests, and carry no
management threshold or nutrient-supply inference. Ksat is null and
`not_compared` for the three live OSM fields (`osm-1360316041`,
`osm-1360330526`, `osm-1360336640`), which have no Ksat source value.

## Field Diagnostics (soil and weather)

Approved diagnostics scope is `["soil", "weather"]` with four approved
indicators per field: `surface_organic_matter_pct`, `surface_ph_water`,
`weather_precip_mm` and `weather_gdd_base10`. The data shape is top-level
`field_diagnostics` metadata (scope, target-file provenance, benchmark
methods, target semantics, status counts and `soil_context` summary) plus
per-field `field_diagnostics.indicators` and
`field_diagnostics.soil_context.indicators`. Each approved indicator carries
its value, benchmark, target, comparability, visual scale and separate
statuses; each context indicator carries its benchmark, `target: null`,
`target_status: "no_target_set"`, coverage and source column.

Two comparisons are always kept separate: **Farm benchmark** (this field vs
the farm median or shared-series 5-year average; statuses `above_median` /
`below_median` / `at_median`, `above_average` / `below_average` /
`at_average`, or `not_compared`) and **Target / climate normal** (this field
vs the supplied target or climate normal; statuses `meets_target` /
`below_target`, `above_normal` / `below_normal` / `at_normal`, or
`no_target_set`). A field can therefore be below the farm median while still
meeting a target, or below the 5-year weather average while above the 30-year
normal; neither status hides the other. Expected approved status counts in the
Iowa demo: benchmark `above_median:10, below_median:10, above_average:10,
below_average:10`; target `meets_target:19, below_target:1, above_normal:20`.

Approved targets in `scripts/diagnostics_targets.json`:

- Surface organic matter **≥ 4.6%** — ISU soil-test interpretation class
  “High” (`Low 0–3`, `Medium 3.1–4.5`, `High 4.6–19`, `Organic ≥ 19.1`). This
  is an interpretation class for lab organic-matter tests, not a yield-optimum
  target; dashboard values are area-weighted SSURGO surface-horizon estimates,
  not field soil tests.
- Surface pH **≥ 6.0** — ISU PM 1688; pH 6.0 is sufficient for corn/soybean in
  areas with high-pH/calcareous subsoil. Kossuth County is in the
  Clarion–Nicollet–Webster association, which PM 1688 lists as high-pH
  subsoil; do not make lime recommendations from SSURGO pH.
- April–September precipitation and GDD base 10 °C (uncapped): 1991–2020
  NASA POWER same-grid climate normals — Series A 606.3 mm / 1,491.3
  degree-days and Series B 616.1 mm / 1,546.8 degree-days. These are climate
  references, not management targets, and are rendered with neutral
  **Above / Below / At 30-yr normal** labels rather than meets/misses target.
  The weather benchmark remains the assigned shared series **5-year average
  (2021–2025)** and is labelled not a long-term normal. NOAA Algona 3 W
  1991–2020 cross-checks (641.1 mm; ~1,398 GDD) differ because source/grid
  differ; same-source NASA POWER normals are used.

Terrain slope is not a field diagnostic indicator and has no target entry;
slope values remain in the terrain map, technical metadata and soil/terrain
validation table. The coarse DSM fallback `ia-r1` keeps its **Coarse fallback
terrain model — not directly comparable to the 1 m fields** warning.

Soil and weather benchmarks use farm medians: all 10 fields for surface
organic matter, pH and soil-context variables; weather uses the shared NASA
POWER grid-cell series so fields in a series share identical benchmarks and
normals. Series A has 9 fields and Series B has `osm-1360316041`. If the
target file is absent or omits an indicator (or a weather series), that
indicator keeps `target: null` and `target_status: "no_target_set"`; labels
are never invented.

### Soil context variables

Seven additional SSURGO surface-horizon context indicators are computed from
non-legacy `ssurgo_full.csv`: `soil_cec7` (`cec7_r`), `soil_awc` (`awc_r`),
`soil_clay_pct` (`claytotal_r`), `soil_sand_pct` (`sandtotal_r`),
`soil_silt_pct` (`silttotal_r`), `soil_bulk_density_g_cm3` (`dbthirdbar_r`)
and `soil_ksat_cm_hr` (`ksat_cm_hr`). For each mapped `mukey` they take the
shallowest horizon of the dominant component (highest `comppct_r`) and
area-weight by clipped map-unit polygon area inside the field boundary. They
are stored per field under `field_diagnostics.soil_context.indicators` and
summarized under top-level `field_diagnostics.soil_context`.

Context indicators have a **farm median** benchmark only: expected status
counts `above_median:28, at_median:13, below_median:26, not_compared:3` (Ksat
is null and `not_compared` for the three live OSM fields `osm-1360316041`,
`osm-1360330526`, `osm-1360336640`). Every context indicator keeps
`target: null`, `target_status: "no_target_set"` and
`target_status_label: "No target set"` (70 context rows). They are labelled
SSURGO surface-horizon estimates, not field soil tests, with no management
threshold or nutrient-supply inference.

A **Farm-wide diagnostics overview** sits below the selected-field cards with
two separate matrices: the four approved indicators (Farm benchmark chip and
Target/Normal chip in every cell) and the seven soil-context variables
(farm-median chip only, texture shown as clay/sand/silt). Each matrix has a
field-name button and selectable row per field (`farm-diag-select` /
`farm-diag-row`); selecting one selects the field and focuses/scrolls its field
card (`id="field-focus-{fid}" tabindex="-1"`).

Per selected-field card: the field diagnostics section shows the four approved
indicators (soil gauge bars with value bar, farm-median marker, target line and
separate status chips; weather three-bar panels for 2025 vs 5-year average vs
30-yr normal with neutral wording and cautious context sentences) followed by a
soil-context subsection with bars (value bar, farm-median marker, Farm median
chip, No target set chip, coverage) and a stacked clay/sand/silt texture bar.
`base_sat_pct` (0% populated) and `ph_cacl2` (~68% populated) stay out of the
main visual diagnostics/context and remain in soil-data-gap notes and technical
details. No field N/P/K or lab soil-test data exist and nutrient supply is not
inferred from SSURGO; the **N/P/K field data unavailable** note appears only in
the per-field technical records inside collapsed `details#details`, never in
the main selected-field diagnostics or farm overview.

## Weather Context

April 1 – September 30 daily grid-cell weather (NASA POWER ~0.5°), grouped into
identical-series sets rather than duplicated per field. In the Iowa demo two
series exist: Series A shared by 9 fields and Series B for `osm-1360316041`.
Seasonal and monthly detail reports precipitation, GDD base 10 °C
(`sum(max((Tmax + Tmin)/2 − 10, 0))`), hot days (`Tmax >= 30 °C` and `>= 35 °C`),
mean Tmax and mean Tmin. Each selected-field card includes a compact **Weather
over the years** block for that field's assigned series: five-year seasonal
rainfall/GDD bars, mean daily Tmax circle and Tmin diamond lines, a readable
seasonal table and an explicit note that fields share grid-cell series (9 of 10
for Series A). The field weather chart and table use a fluid full-width layout
with no horizontal scrollbar (covering the full chart/table information) and
stack into one column below 980 px. Its **View monthly weather** button opens
the bottom Weather overview and selects the matching series. The bottom **Weather overview** toggle
keeps the seasonal summary cards, collapsed seasonal summary tables and source
context, and embeds an interactive monthly figure ported from the approved
review using existing monthly values and inline SVG/vanilla JS (no D3, packages
or external assets). It offers Series A/B, years 2021–2025, default 2025 vs 2021
and a **No comparison** option, with rainfall/GDD bars, mean daily Tmax circle
and Tmin diamond lines in aligned panels, a shared April–September axis, month
buttons/readout, keyboard and touch SVG month targets, and an always-visible
monthly table. The main page states that April–September 2025 had more total
rainfall than 2021 and that, for the six eligible fields, the median difference
across the matched NDVI image pairs was lower in 2025. It explicitly notes that
this descriptive comparison does not prove rainfall caused the greenness
difference and does not rule out shorter dry periods between image dates. Weather
is grid-cell context, not an on-farm station and not a causal attribution. The
same section shows the 1991–2020 same-grid climate normals as separate
Above/Below/At 30-yr normal diagnostics alongside the 5-year-average benchmark.

## Terrain Display Policy

Terrain metadata distinguishes source adapters and analysis resolutions. In the
Iowa demo `ia-r1` uses a Copernicus GLO-30 DSM fallback (~25.8 m analysis grid;
nominal 30 m) while the other nine fields use 1 m USGS 3DEP DEM. The selected
field card shows a terrain slope preview and, for `ia-r1`, the explicit warning
**Coarse fallback terrain model — not directly comparable to the 1 m fields**.
The dashboard warns that slope/elevation must not be compared directly between
the fallback field and the 1 m DEM fields. Slope is not a field diagnostic
indicator or target; slope values remain in the terrain map, technical metadata
and validation table, where `ia-r1` stays flagged **Not directly comparable**
to the 1 m fields. Conditioning status is `skipped_backend_unavailable`;
hydrology products are advisory proxies, not engineered drainage design.

## Field Layer Maps and Overlap Callout

The selected field starts with its static **This field** compact tinted crop
year cells and **Whole farm** button (opens, focuses and scrolls to the single
bottom **Crop overview** table without cloning) plus dated NAIP
close-up as landscape context, then displays a single **field-clipped 2025
annual greenness composite map** with the field boundary outline and
less-green-to-more-green color scale, a dominant mapped soil components map
(default view; staged/live label as above) with a per-field drainage-class
selector and surface-horizon organic matter and pH survey estimates, and a
terrain slope map. The largest-single-map-unit metric is kept in optional
technical records and the soil validation table, not the main soil card. The map is clipped to cells whose
centres fall inside the field boundary (`all_touched=False`); halo pixels
outside the boundary are excluded. The card states that edge pixels and uneven
observations can still affect the clipped map and that it should prompt field
questions rather than identify problem areas or causes. Expandable observation
details list retained scene counts by sensor, scene dates, usable observations
per field pixel (min/median/max), partial/under-80% scenes, cloud/QA masking,
bilinear resampling to the first Sentinel grid, clipping and halo exclusion. The
card clearly distinguishes the annual composite map inputs from the matched-pair
comparison inputs: the map is an existing per-field annual composite raster
shown as visual context, while the matched-pair NDVI comparison uses
individual same-sensor scene rasters matched within ±10 days. The matched-year
comparison, including the clipped 2021 and 2025 pair map, pair values/table and
metric definition, lives in the collapsed optional details. Layer previews are
built offline from read-only inputs and embedded as percent-encoded PNG data
URIs inside inline SVG `<image>` elements; the HTML contains no `<img>` tags,
external files or network requests. A visible callout states that overlap
between greenness, dominant mapped soil components and terrain patterns **is a
reason to investigate, not proof of a cause**, so the page never presents
spatial overlap as causal evidence.

## Dated Aerial Context Imagery

The approved Option B imagery adds one overview beneath all ten field
boundaries on the main map and one selected-field close-up per field card. It is
always labelled as **dated landscape context only — not evidence of yield, not
a cause of greenness differences and not a spray restriction**, with actual
acquisition dates, mosaic-seam notes where the export crosses a date boundary,
and USDA Farm Service Agency NAIP attribution.

- Overview: `1520×1320` export matching the `760×660` landscape main-map
  viewport, displayed beneath the main field boundaries, where the selected
  field uses an amber core outline and wash over a dark casing and unselected
  fields use indigo outlines over a dark casing with no fill; every field stays
  selectable.
- Close-ups: `900×900` centered on each field bounding box with a 500 m buffer
  (`side = max(field_width, field_height) + 1000 m`), with the field boundary
  overlaid in pixel coordinates for orientation.
- Actual source dates: `ia-r1`, `ia-r3`, `ia-r5`, `ia-r6`, `ia-r7` =
  2025-08-13; `osm-1360316041`, `osm-1360330526`, `osm-1360336640` =
  2025-09-08; `ia-r2` and `ia-r4` cross a mosaic seam containing both
  2025-08-13 and 2025-09-08. The overview also spans both dates and notes the
  date seam in its caption.
- Encoding and offline use: cached local JPEG + WebP files under
  `<out-dir>/assets/aerial/`; the renderer hash-verifies them and embeds each
  as a base64 WebP data URI inside an inline SVG `<image>` element. The HTML
  contains no external URLs, `<img>` tags or network calls. The separate
  `#greenness-comparison` map and all existing comparison controls remain
  imagery-free and unchanged; NDVI values, pairing rules and `dashboard.json`
  are unchanged by this step.

## Output Contract

Generated outputs live in the workspace under `final-project-output/<grower>/`,
which is ignored by Git (the scripts accept any `--out-dir`):

| Output | Content |
| --- | --- |
| `dashboard.html` | Self-contained offline HTML dashboard (~3.2 MB with inline layer maps and embedded dated NAIP WebP imagery) |
| `index.html`, `sw.js`, `manifest.webmanifest`, `version.json`, `icons/` | Optional hosted offline-first app shell published by `publish_web_app.py` (update checks when online, cached last release offline; standalone `dashboard.html` untouched) |
| `releases/<release-id>/dashboard.html` | Immutable release snapshots served/cached by the app shell |
| `data/dashboard.json` | Structured data bundle (`schema_version` 1.0) |
| `data/aerial_context.json` | Dated NAIP overview/close-up manifest: source dates and seams, extents, boundary paths, licence/attribution and file hashes |
| `assets/aerial/` | Cached local JPEG exports and WebP q80 images for the overview and ten close-ups |
| `manifests/checks.json` | Build + render checks, protected-input hashes, aerial verification summary, hashes of both outputs |

The title, meta description, hero and main headings frame the page around
soil, weather and terrain context and descriptive diagnostics; greenness maps
and the matched-image comparison stay as secondary descriptive context. The
main page follows the approved order: (1) a main field map of all ten Iowa
demo fields over a dated USDA NAIP 2025 aerial overview, with amber selected and
indigo unselected styling over dark casings, selection buttons, the overlap
callout and the map key as an HTML block in the map side panel beside **Choose
a field** (never inside the map SVG, so it cannot cover fields; the separate
comparison map keeps its own in-SVG key); (2) the selected-field cards, each
starting with static compact tinted **This field** crop-year cells and a
**Whole farm** button that opens, focuses and scrolls to the single bottom
**Crop overview** table (no clone or hidden field-local panel) plus a dated
2025 NAIP aerial close-up (context-only label, boundary overlay), then the
clipped 2025 annual greenness map with legend, edge/uneven-observation
limitation and expandable observation details, the dominant mapped soil
components map (default) with a per-field drainage-class selector, surface
organic-matter and pH survey-estimate tiles plus expandable
calculation/coverage/limitations, terrain, a compact **Weather over the years**
block for the field's assigned shared grid-cell series (2021–2025 seasonal
rainfall/GDD bars, mean daily Tmax/Tmin lines, readable table, explicit sharing
note and a button that opens the bottom Weather overview with that series
selected; fluid no-horizontal-scrollbar layout that stacks below 980 px), and
a **Field diagnostics: soil and weather** section with the four approved
indicators arranged as a two-column grid (two soil blocks above two weather
blocks; soil gauge bars with value bar, farm-median marker, target line and
separate status chips; weather three-bar panels for 2025 vs 5-year average vs
30-yr normal with neutral wording and cautious context sentences), a
soil-context subsection (bars with value bar, farm-median marker, Farm median
chip, No target set chip and coverage; stacked clay/sand/silt texture bar;
cautious context sentences), and separate Farm benchmark and Target / climate
normal statuses; (3) the **Farm-wide diagnostics overview** below the
selected-field cards, with two separate matrices — four approved indicators
(Farm benchmark chip and Target/Normal chip per cell) and seven soil-context
variables (farm-median chip only) — plus field-name buttons and selectable rows
(`farm-diag-select` / `farm-diag-row`) that select the field and focus/scroll
its card (`id="field-focus-{fid}" tabindex="-1"`); (4) a visible "Good to know" limitations and missing-data
section including the rainfall/greenness caveat, the crop-type caveat
(“CDL-mapped crops can differ between the comparison years; NDVI comparisons
are descriptive and are not adjusted for crop type.”), clipped-map and
soil-metric limitations, and overlap callout; (5) a bottom **Crop & weather
overview** bar with two closed-by-default, mutually exclusive toggles: **Crop
overview** (the compact 2021–2025 tinted CDL-mapped crop table that
selected-field **Whole farm** opens, focuses and scrolls to) and **Weather overview**
(summary cards, the interactive monthly figure with always-visible table,
collapsed seasonal summary tables and source context); and (6) a collapsed
`<details id="details">` optional-details section holding, in order, the
separate imagery-free interactive 2021–2025 greenness comparison map (eligible
fields teal/selectable; ineligible fields faded grey with keyboard/live-status
reasons), the matched-pair method definition, full per-field technical records
(including tinted crop grids, clipped 2021/2025 pair maps, soil-context values,
slope metadata and the per-field **N/P/K field data unavailable** note — never
shown in main selected-field diagnostics or the farm overview), exploratory
SVGs (observation strip small multiples and matched-pair difference dot plot),
soil and terrain validation tables (retaining slope p50/p95 columns), file
paths, provenance and checks. Focus-card summaries and technical field facts
omit the redundant per-field "Same mapped crop" line. With JavaScript disabled,
every field focus card, comparison detail, technical field detail and the
default weather figure and monthly table remain in the HTML, but the two bottom
overview panels stay closed because their toggle buttons and the field weather
links require JavaScript.

## Run It

```bash
ROOT="/home/coder/workspace/my-farm-advisor-skills-final-project"
export DATA_PIPELINE_DATA_ROOT="$ROOT/local-runtime"
cd "$ROOT/my-farm-advisor/eda/eda-grower-dashboard"

OUT="$ROOT/final-project-output/ia-grower"
PY="$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python"

# 1. build dashboard.json + checks.json from read-only runtime inputs
"$PY" scripts/build_dashboard.py \
  --data-root "$DATA_PIPELINE_DATA_ROOT" \
  --grower ia-grower --farm iowa-farm \
  --current-year 2025 --comparison-year 2021 \
  --out-dir "$OUT"

# 2. fetch/cache approved 2025 USDA NAIP dated aerial context (build-time network)
"$PY" scripts/fetch_aerial_context.py --out-dir "$OUT"

# 3. render self-contained dashboard.html (stdlib only; reads local files, no network)
"$PY" scripts/render_dashboard.py --out-dir "$OUT"

# 4. (optional) publish the offline-first hosted app shell beside dashboard.html
python3 scripts/publish_web_app.py --out-dir "$OUT"
```

The renderer only needs `python3`; it has no third-party imports.

## Validation

```bash
ROOT="/home/coder/workspace/my-farm-advisor-skills-final-project"
export DATA_PIPELINE_DATA_ROOT="$ROOT/local-runtime"
cd "$ROOT/my-farm-advisor/eda/eda-grower-dashboard"
OUT="$ROOT/final-project-output/ia-grower"
PY="$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python"

# integration/content/layout tests (read the generated output)
"$PY" -m unittest discover -s tests -v

# dependency-free JS interaction smoke test
node tests/interaction_smoke.mjs "$OUT/dashboard.html"

# hosted app shell update/offline/rollback smoke test (after publish_web_app.py)
node tests/web_app_smoke.mjs "$OUT/index.html"

# repository validator from the repo root
cd "$ROOT"
./scripts/validate.sh
```

The integration tests default to the runtime output path above and honor
`DASHBOARD_OUT_DIR` to point at another generated dashboard. They also verify
`checks.json` reports `all_passed: true`, protected inputs are unchanged, the
staged soil manifest verifies, NDVI audit cross-check mismatches are zero, and
inline SVGs are well-formed with non-overlapping in-bounds text.

## Caveats

- These are Iowa demo fields, not fields belonging to a verified single farm.
- Crop histories are CDL-mapped classifications, not confirmed grower records.
- SSURGO-reported drainage class is a descriptive soil-survey attribute for the
  dominant mapped component only; it is not measured leaching risk, permeability,
  field performance or a field ranking.
- NDVI comparisons are descriptive scene-level field means against one earlier
  year; paired samples are small (4–5 pairs for eligible fields).
- Annual greenness composite maps are visual context and use different inputs
  from the matched-pair NDVI comparison.
- The clipped annual greenness maps exclude cells outside the field boundary
  but edge pixels and uneven scene observations can still affect them; treat
  them as prompts for questions, not as identification of problem areas or
  causes. The largest single mapped soil map unit is one SSURGO `mukey` polygon
  group as a share of field boundary area, not an official soil name, and its
  dominant component/`comppct_r` label is descriptive.
- USDA NAIP 2025 aerial imagery is dated landscape context only — not evidence
  of yield, not a cause of greenness differences and not a spray restriction.
  Actual acquisition dates (including mosaic seams) are shown with each image.
- A field with insufficient comparable observations is suppressed and labelled
  on the map and tables; it is never ranked or filled.
- Soil legacy summary values are unvalidated and withheld; `ph_cacl2` and
  `base_sat_pct` have missingness documented per field as survey-table row
  counts, not field samples or field-area percentages. Surface organic matter
  and pH are area-weighted surface-horizon SSURGO survey estimates from
  non-legacy `om_r`/`ph1to1h2o_r`, not field soil tests.
- Grid-cell weather is shared context, not an on-farm weather station; seasonal
  rainfall totals do not prove cause or rule out shorter dry periods.
- Terrain resolution and surface type differ across fields; do not compare DSM
  fallback slopes with 1 m DEM slopes. Slope is not a field diagnostic or
  target entry and remains in the terrain map, technical metadata and
  validation table only; `ia-r1` keeps its not-directly-comparable warning.
- Field diagnostics targets are interpretation thresholds or climate
  references, not yield goals, prescriptions or management targets: organic
  matter ≥ 4.6% is the ISU soil-test “High” class boundary and pH ≥ 6.0 is the
  ISU PM 1688 high-pH-subsoil sufficiency threshold (both for lab soil tests;
  dashboard values are SSURGO estimates), and weather normals are 1991–2020
  same-grid climate references shown as Above/Below/At 30-yr normal.
  Farm-benchmark and target/normal statuses are reported separately; absent
  targets remain `target: null` / `no_target_set`, and the target file is
  hashed in provenance.
- Soil context variables (CEC, AWC, clay/sand/silt, bulk density, Ksat) are
  SSURGO surface-horizon estimates compared with the farm median only; every
  one keeps No target set and no management threshold is created. Ksat is not
  compared for the three live OSM fields.
- No field N/P/K or lab soil-test data are available, and nutrient supply is
  not inferred from SSURGO; the N/P/K-unavailable note appears only in
  technical details. `base_sat_pct` and `ph_cacl2` remain in soil-data-gap
  notes and technical details, not the main visual context.
- Raw runtime data and generated dashboard outputs stay in the runtime tree and
  are not committed to Git.

## Related

- `../eda-field-dashboard/GUIDE.md` — single-field multi-year seasonal dashboard.
- `../eda-field-level/GUIDE.md` — cross-grower field-level comparison.
- `../INDEX.md` — EDA workflow index.
