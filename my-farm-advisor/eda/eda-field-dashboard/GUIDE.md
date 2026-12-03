---
name: eda-field-dashboard
description: >
  Single-field, multi-year seasonal dashboard. Loads CDL, NDVI and daily weather
  from the approved data pipeline, aligns them on a shared Apr 1 - Sep 30 axis,
  detects weather and phenology events with documented thresholds, renders one
  four-panel PNG+PDF per usable year, and builds a multi-year HTML summary.
license: Apache-2.0
metadata:
  author: My Farm Advisor assignment-3 (therachelfoley-maker fork)
  version: "0.2.0"
  skill-author: My Farm Advisor assignment-3 (therachelfoley-maker fork)
  skill-version: "0.2.0"
tags: [eda, dashboard, ndvi, weather, cdl, field-year, events, four-panel, html]
---

# Workflow: eda-field-dashboard

## Description

Builds a seasonal story for one field across several growing seasons. Four
deterministic stages:

1. **`scripts/build_inputs.py`** — reads the runtime tree (`DATA_PIPELINE_DATA_ROOT`)
   and writes small, committed inputs under `examples/<assignment>/inputs/<field>/<year>/`.
2. **`scripts/detect_events.py`** — reads only those inputs and writes
   `output/tables/events_<field>.csv` and `output/tables/year_summary_<field>.csv`.
3. **`scripts/render_year_panels.py`** — reads inputs plus the event table and
   writes one four-panel `PNG` (200 dpi) and `PDF` (vector) per usable year.
4. **`scripts/render_dashboard.py`** — reads inputs, tables and figure paths and
   writes `output/dashboard.html`.

Stages 2 and 4 are standard-library only. Stage 1 needs the runtime venv
(rasterio, geopandas). Stage 3 needs matplotlib. The dashboard can therefore be
rebuilt on a machine with the committed inputs and figures but no runtime.

## When to Use This Workflow

- One field, several years, one comparable seasonal view.
- You need annotated weather and phenology events, not just raw lines.
- You need a shareable PNG/PDF per season plus one HTML index.

Do not use it for:

- Cross-field or cross-grower comparison (`../eda-field-level`).
- Ad-hoc distributions or correlations (`../eda-explore`, `../eda-correlate`).
- Committing raw boundaries, rasters or full weather tables.

## Field-Year Selection

Check gates in order; every year in the example must pass or be flagged.

| Gate | Requirement | Why |
| --- | --- | --- |
| CDL | Dominant class present, share reported | A weak label is qualified, not hidden |
| NDVI | >= 6 retained scenes across Apr 1 - Sep 30 | Enough points for shape and phenology |
| Scene quality | >= 500 valid pixels inside the boundary | Smaller counts are nodata/cloud artifacts |
| Coverage | >= 1 retained scene before Jun 15 and >= 1 after Aug 15 | Green-up and senescence must be observable |
| Gap | Longest retained-scene gap <= 50 days | Beyond that, phenology is interpolation |
| Weather | 183 / 183 Apr-Sep days, no nulls | A partial season is not comparable |

`usable=yes` in the summary means the quantitative gates pass. CDL purity below
80 %, a gap above 40 days and a cross-sensor NDVI offset above 0.20 are
**flags, not exclusions** — they change how a number should be read, not whether
it exists.

## Season Window

**April 1 - September 30** for every year, for both corn and soybean.

- **Corn.** Planting mid-April to early May; emergence ~10-14 days later; R1
  silking early-to-mid July (the window where 30/35 C heat matters); grain fill
  through August; physiological maturity mid-to-late September. A full-season
  hybrid needs roughly 2,700 GDD in Fahrenheit units, about 1,500 in Celsius
  degree-days; 1,820-1,916 here is consistent with a full season.
- **Soybean.** Planting late April-May; flowering late June-July; R7
  physiological maturity mid-September, R8 by late September. September 30
  captures the end of grain fill.
- **Why not October.** October scenes exist for 2022-2025 (e.g. 2025-10-23
  Landsat, 2025-10-31 Sentinel) but by then the crop is mature and being
  harvested. October NDVI is driven by harvest timing, bare soil and residue,
  so including it would mix an operational signal into a phenology panel and
  make years incomparable because harvest dates differ.
- **Caveat.** In the coolest year (2021, 1,819 GDD) maturity may slip into early
  October, so the window can clip the last week of grain fill. Flag 2021; do not
  widen the window.

## Thresholds

All temperatures in degrees Celsius, precipitation in millimetres per day, GDD
in degree-days. Thresholds live at the top of `scripts/detect_events.py` and
`scripts/build_inputs.py`; change them there, not in the renderer.

| Event | Rule | Source / rationale |
| --- | --- | --- |
| Heat | `Tmax >= 30 C`, run >= 3 consecutive days | Repo `HEAT_THRESHOLD_C = 30`; Schlenker & Roberts (2009) corn ~29 C; Lobell et al. (2013) maize 30 C |
| Extreme heat | `Tmax >= 35 C`, every occurrence | Pollination-risk tier above the 30 C damage knot |
| Cool | `Tmin <= 10 C`, run >= 3 days | Cool night; slows development |
| Chilling | `Tmin <= 4 C`, run >= 3 days | Chilling stress tier |
| Frost | `Tmin <= 0 C`, every occurrence | Single-day frost is always flagged |
| Heavy rain | `PRECTOTCORR >= 25 mm/day` | ETCCDI `Rnnmm` with nn = 25 (~1 inch), the common runoff/erosion threshold |
| Extreme rain | `PRECTOTCORR >= 50 mm/day` | ~2 inch tier |
| Dry spell (primary) | >= 14 consecutive days with `< 1 mm/day` | ETCCDI CDD parameter is 1 mm; 14 days is the agronomic cut |
| Dry spell (secondary) | >= 14 consecutive days with `< 2 mm/day` | Local agronomic convention, reported separately |
| GDD primary | `max((Tmax + Tmin)/2 - 10, 0)`, uncapped | Repo reporting convention |
| GDD capped | `max((min(Tmax, 30) + Tmin)/2 - 10, 0)` | McMaster & Wilhelm (1997) upper-cutoff sensitivity |
| NDVI green-up | first retained NDVI after the seasonal minimum `>= base + 0.20 * (peak_ref - base)` | Amplitude-relative, robust to residue floor and sensor offset |
| NDVI senescence | first sustained NDVI `>= 21 d` after peak `<= peak_ref - 0.30 * (peak_ref - base)` | Requires the next scene to confirm; avoids a one-scene sensor step |
| NDVI peak | maximum retained NDVI | Reported with `peak_ref` = mean of the two highest |

Heat and cool events need a 3-day run so a single hot afternoon is not labelled
a stress period. Rain and frost are single-day events by nature and are never
run-filtered.

### Why the NDVI thresholds are relative

Fixed crossings are fragile in this data:

- Early-season NDVI is already 0.10-0.30 from residue, soil and 30 m edge
  mixing, so a fixed 0.30 green-up fires in late June or July, long after
  emergence.
- Near-coincident scenes from different sensors disagree by up to 0.31 NDVI
  (2024-06-13 Sentinel 0.18 vs 2024-06-14 Landsat 0.49), so a fixed threshold
  can be crossed by a sensor change rather than by the crop.

The relative rule asks when the field reached 20 % of its own amplitude and
lost 30 % of it, which is stable under both effects. `peak_ref` is the mean of
the two highest retained values, which damps a single cross-sensor outlier
(2025: Landsat 0.85 vs Sentinel 0.61); the raw maximum is still reported. Fixed
0.30 / 0.50 crossings are emitted as `*_fixed` events for transparency.

### Confidence labels

| Label | Meaning |
| --- | --- |
| `high` | Bracketing gap <= 14 days and same sensor; or a directly observed weather day |
| `medium` | Gap <= 30 days same sensor, or gap <= 14 days across a sensor change |
| `low` | Gap > 30 days, or gap > 14 days across a sensor change, or the final scene of the season |
| `n/a` | Data-gap marker, not an event |

## Input Contract

Per field-year: `examples/<assignment>/inputs/<field>/<year>/`

| File | Schema |
| --- | --- |
| `field_year.json` | field/grower/farm, area, crop, season, weather-day count, NDVI scene counts, season GDD and precipitation |
| `cdl_<year>_<field>.csv` | `field_id, year, crop_code, crop_name, pixel_count, pct, crop_source` |
| `ndvi_seasonal_<year>.csv` | `date, sensor, platform, ndvi_mean, valid_px, cloud_cover_pct, retained, note, scene_id` |
| `weather_seasonal_<year>.csv` | `date, T2M_MAX_C, T2M_MIN_C, PRECTOTCORR_mm, gdd_base10, gdd_capped_base10, cum_gdd_base10, cum_gdd_capped_base10, cum_precip_mm` |

`retained=yes` marks the scenes used. Dropped scenes stay in the file with a
`note` explaining why, so the quality gate is auditable.

## Output Contract

- `output/figures/<field>_<year>_four_panel.png` — 200 dpi, four panels, shared
  date axis: NDVI, daily precipitation, Tmin/Tmax, cumulative GDD.
- `output/figures/<field>_<year>_four_panel.pdf` — same figure, vector.
- `output/tables/events_<field>.csv` — one row per event with dates, days,
  value, threshold, unit, confidence and a short evidence string.
- `output/tables/year_summary_<field>.csv` — one row per field-year with season
  totals, phenology thresholds, gaps and flags.
- `output/dashboard.html` — multi-year index with the four-panel figures, key
  events and collapsible full event/NDVI tables.

## Data Quality Rules

1. **NDVI zonal mean.** Clip each per-scene `ndvi_tif` to the field boundary;
   discard nodata and values outside -1...1.
2. **Minimum pixels.** Retain only with >= 500 valid pixels inside the boundary.
3. **Sensor dedupe.** Drop a Landsat scene within +/-3 days of a valid
   Sentinel-2 scene in favour of Sentinel-2.
4. **No smoothing across sensors.** In the figures, consecutive retained scenes
   are joined; segments that cross a sensor change are dotted, because the step
   is an acquisition difference.
5. **Gaps are stated, not hidden.** The longest gap is written to the summary and
   annotated on the NDVI panel.

## Run It

```bash
export DATA_PIPELINE_DATA_ROOT="$HOME/my-farm-advisor-runtime"
cd my-farm-advisor/eda/eda-field-dashboard

# 1. runtime -> committed inputs
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" scripts/build_inputs.py \
  --field osm-1499317763 --years 2021 2022 2023 2024 2025

# 2. inputs -> event and summary tables (stdlib)
python3 scripts/detect_events.py --field osm-1499317763

# 3. inputs + events -> PNG/PDF per usable year (matplotlib)
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" scripts/render_year_panels.py \
  --field osm-1499317763

# 4. everything -> dashboard (stdlib)
python3 scripts/render_dashboard.py --field osm-1499317763
```

`--all-years` on stage 3 renders flagged years too. `--out` on stage 1 writes to
a different example directory.

## Validation

```bash
cd my-farm-advisor/eda/eda-field-dashboard
python3 - <<'EOF'
import csv, json, os
field = "osm-1499317763"
base = f"examples/assignment-3"
years = sorted(int(y) for y in os.listdir(f"{base}/inputs/{field}") if y.isdigit())
assert years == [2021, 2022, 2023, 2024, 2025]
for y in years:
    d = f"{base}/inputs/{field}/{y}"
    m = json.load(open(f"{d}/field_year.json"))
    w = list(csv.DictReader(open(f"{d}/weather_seasonal_{y}.csv")))
    n = list(csv.DictReader(open(f"{d}/ndvi_seasonal_{y}.csv")))
    kept = [r for r in n if r["retained"] == "yes"]
    assert len(w) == 183 and m["weather_days"] == 183
    assert not any(v == "" for r in w for v in r.values())
    assert m["ndvi_scenes_kept"] == len(kept) >= 6
    assert all("04-01" <= r["date"][5:] <= "09-30" for r in kept)
    assert os.path.exists(f"{base}/output/figures/{field}_{y}_four_panel.png")
    assert os.path.exists(f"{base}/output/figures/{field}_{y}_four_panel.pdf")
ev = list(csv.DictReader(open(f"{base}/output/tables/events_{field}.csv")))
assert ev and all(r["evidence"] for r in ev)
assert {r["event_type"] for r in ev} >= {"heat", "frost", "heavy_rain", "ndvi_peak", "ndvi_greenup"}
print("ok:", len(years), "years,", len(ev), "events")
EOF
```

Then open `output/dashboard.html` and each PNG. Check: no empty panel, every
annotation legible at page size, heat/frost bands aligned with the temperature
line, and numbers matching `year_summary_<field>.csv`.

## Caveats

- CDL is a 30 m modelled label, not ground truth; 74-76 % purity in 2021-2024
  means roughly a quarter of the field carries the other crop.
- NASA POWER is grid-cell weather (~0.5 degree), not an on-farm station. A
  25 mm "heavy rain" day is a grid-cell estimate.
- Landsat zonal means rest on ~1,355 pixels vs ~11,391 for Sentinel-2, and the
  sensors disagree systematically. Never fit one smooth line across them.
- Late-season gaps of 40-48 days (2021, 2022, 2025) make senescence timing weak;
  those events are labelled `low` confidence.
- This workflow publishes curated inputs and generated output, never raw
  runtime payloads.

## Related

- `../eda-field-level/GUIDE.md` — cross-grower boundary/CDL/weather comparison.
- `../../weather/nasa-power-weather/GUIDE.md` — weather reporting helpers.
- `../../soil/cdl-cropland/GUIDE.md` — how the CDL tables are produced.
