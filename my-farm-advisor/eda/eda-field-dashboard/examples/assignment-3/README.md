# Assignment 3 — `osm-1499317763`, five seasons

Curated, reviewable slice of the runtime for one field across 2021-2025. Raw
boundaries, rasters and the full weather series stay in the runtime; only the
small inputs, the event tables and the rendered figures are published here.

## Selected field

| Item | Value |
| --- | --- |
| Field | **`osm-1499317763`** |
| Grower / farm | `il-grower` / `illinois-farm` (Illinois) |
| Area | 259.5 acres (105.0 ha) |
| Seasons | **2021, 2022, 2023, 2024, 2025** |
| Crops | Corn, Soybeans, Corn, Soybeans, Corn (USDA CDL) |
| CDL purity | 74.7 %, 74.3 %, 76.4 %, 75.7 %, **91.6 %** |

In one line: **field `osm-1499317763` (Illinois, 259.5 ac), five consecutive
seasons, alternating corn and soybean, worst-case NDVI gaps of 28-48 days.**

## Why this field

- **Five complete seasons.** Every year has 183/183 Apr-Sep weather days and at
  least 8 retained NDVI scenes, so the four-panel view is comparable across
  years.
- **Both crops in one field.** 2021/2023/2025 are corn, 2022/2024 are soybean,
  which makes the phenology panel meaningful rather than a repeat.
- **Largest field with NDVI.** 259.5 ac gives ~1,148 CDL pixels and 11k+
  Sentinel pixels, so zonal means are stable rather than pixel noise.
- **Clean 2025 label.** Corn at 91.6 % is the purest year; 2021-2024 sit at
  74-76 %, which is why every year carries a purity flag.
- **A real dry-spell contrast.** 2024 is the only ETCCDI dry spell (19 days,
  Sep 1-19); 2021 and 2025 have only the looser `< 2 mm` 14-day flag.

## Layout

```
eda-field-dashboard/
├── GUIDE.md
├── AGENTS.md
├── scripts/
│   ├── build_inputs.py          # runtime -> inputs/<field>/<year>/
│   ├── detect_events.py         # inputs -> output/tables/
│   ├── render_year_panels.py    # inputs + tables -> output/figures/ (PNG + PDF)
│   └── render_dashboard.py      # everything -> output/dashboard.html
└── examples/assignment-3/
    ├── README.md                # this file
    ├── inputs/osm-1499317763/<year>/
    │   ├── field_year.json
    │   ├── cdl_<year>_osm-1499317763.csv
    │   ├── ndvi_seasonal_<year>.csv
    │   └── weather_seasonal_<year>.csv
    └── output/
        ├── dashboard.html
        ├── figures/
        │   └── osm-1499317763_<year>_four_panel.{png,pdf}
        └── tables/
            ├── events_osm-1499317763.csv
            └── year_summary_osm-1499317763.csv
```

## Season summary

| Year | CDL crop | CDL % | GDD (uncapped) | GDD (capped) | Precip mm | NDVI scenes | Max gap d | CDD d | Usable |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 2021 | Corn | 74.7 | 1,819 | 1,796 | 620 | 5S / 3L | 41 | 8 | yes |
| 2022 | Soybeans | 74.3 | 1,830 | 1,786 | 468 | 5S / 3L | 40 | 11 | yes |
| 2023 | Corn | 76.4 | 1,828 | 1,773 | 417 | 6S / 3L | 35 | 11 | yes |
| 2024 | Soybeans | 75.7 | 1,916 | 1,869 | 632 | 5S / 4L | 28 | **19** | yes |
| 2025 | Corn | 91.6 | 1,902 | 1,842 | 552 | 5S / 3L | 48 | 11 | yes |

`S` = Sentinel-2, `L` = Landsat. CDD is the longest run with `< 1 mm/day`
(ETCCDI definition), not a thresholded event.

## Figures

One PNG (200 dpi) and one vector PDF per season, four panels on a shared
April 1 - September 30 axis:

| Season | Figure | Crop |
| --- | --- | --- |
| 2021 | [`output/figures/osm-1499317763_2021_four_panel.png`](output/figures/osm-1499317763_2021_four_panel.png) · [PDF](output/figures/osm-1499317763_2021_four_panel.pdf) | Corn |
| 2022 | [`output/figures/osm-1499317763_2022_four_panel.png`](output/figures/osm-1499317763_2022_four_panel.png) · [PDF](output/figures/osm-1499317763_2022_four_panel.pdf) | Soybeans |
| 2023 | [`output/figures/osm-1499317763_2023_four_panel.png`](output/figures/osm-1499317763_2023_four_panel.png) · [PDF](output/figures/osm-1499317763_2023_four_panel.pdf) | Corn |
| 2024 | [`output/figures/osm-1499317763_2024_four_panel.png`](output/figures/osm-1499317763_2024_four_panel.png) · [PDF](output/figures/osm-1499317763_2024_four_panel.pdf) | Soybeans |
| 2025 | [`output/figures/osm-1499317763_2025_four_panel.png`](output/figures/osm-1499317763_2025_four_panel.png) · [PDF](output/figures/osm-1499317763_2025_four_panel.pdf) | Corn |

Panels: (1) NDVI by sensor with amplitude-relative green-up/peak/senescence,
(2) daily precipitation with heavy/extreme rain and dry spells, (3) Tmin/Tmax
with heat and frost runs shaded, (4) cumulative GDD uncapped and capped.

[`output/dashboard.html`](output/dashboard.html) is the multi-year index; it
embeds these figures, a per-year key-event list and collapsible full tables.

## Notable events

| Year | Heat | Water | NDVI | Data flag |
| --- | --- | --- | --- | --- |
| 2021 | 13-day run Aug 18-30, peak 33.7 C | 43 mm Jun 25; 14 d `< 2 mm` Jul 26-Aug 8 | peak 0.89 Aug 2; green-up 0.71 Jun 22 | 41 d gap after Aug 2 |
| 2022 | 55 days >= 30 C, none >= 35; 7-day run Jul 18-24 | 25 mm Aug 29; no dry spell | peak 0.69 Jul 3; late green-up Jun 19 | 40 d gap after Aug 18 |
| 2023 | 36.6 C Jul 27-28 (2 d >= 35) | 51 mm Aug 5; no dry spell | peak 0.89 Aug 16; sustained decline from Aug 28 | cross-sensor offset 0.30 |
| 2024 | 36.1 C Aug 26; 11-day run | 56 mm Jul 9; **CDD 19 d Sep 1-19** | peak 0.92 Aug 10; decline from Sep 11 | best cadence (28 d gap) |
| 2025 | 55 days >= 30 C, none >= 35 | 55 mm Jun 4; 14 d `< 2 mm` Aug 20-Sep 2 | peak 0.85 Jul 3; senescence 0.13 Sep 26 | 48 d gap; offset 0.24 |

Full rows, including confidence and an evidence string per event, are in
[`output/tables/events_osm-1499317763.csv`](output/tables/events_osm-1499317763.csv)
(140 events). Season totals are in
[`output/tables/year_summary_osm-1499317763.csv`](output/tables/year_summary_osm-1499317763.csv).

## Method and thresholds

| Item | Setting |
| --- | --- |
| Season | April 1 - September 30 |
| GDD | base 10 C, `max((Tmax+Tmin)/2 - 10, 0)`; capped variant caps Tmax at 30 C |
| Heat | `Tmax >= 30 C`, >= 3 consecutive days; extreme `>= 35 C` |
| Cool | `Tmin <= 10 C` / `<= 4 C`, >= 3 days; frost `<= 0 C` any day |
| Heavy rain | `>= 25 mm/day`; extreme `>= 50 mm/day` |
| Dry spell | ETCCDI CDD `>= 14 d < 1 mm/day`; secondary `>= 14 d < 2 mm/day` |
| NDVI green-up | first scene after the seasonal minimum `>= base + 20 %` of amplitude |
| NDVI senescence | first sustained scene `>= 21 d` after peak `<= peak_ref - 30 %` of amplitude |

Threshold rationale and citations are in [`GUIDE.md`](../../GUIDE.md).

## Uncertainty

1. **Sensor mixing is the largest error source.** Near-coincident retained
   scenes disagree by up to 0.31 NDVI (2024-06-13 Sentinel 0.18 vs 2024-06-14
   Landsat 0.49), and Landsat zonal means rest on ~1,355 px vs ~11,391 for
   Sentinel. The figure never fits one smooth line across sensors: segments
   that cross a sensor change are dotted.
2. **Late-season gaps of 40-48 days** in 2021, 2022 and 2025 make senescence
   timing weak; those events are `low` confidence.
3. **CDL purity is 74-76 %** in 2021-2024, so the year label is "dominant
   crop", not a pure stand. 2025 is the only clean label.
4. **Dropped scenes:** 14 candidate scenes are dropped across the five years —
   10 Landsat scenes superseded by a Sentinel-2 scene within ±3 days, and 4
   below 500 valid pixels (including 2025-05-09 Sentinel at 20 px and
   2025-08-29 Landsat at 13 px). All remain in the CSV with `retained=no` and a
   note, so the quality gate is auditable.
5. **Weather is grid-cell data.** NASA POWER at ~0.5 degree, not an on-farm
   station; heavy-rain annotations say "grid-cell".
6. **NDVI peak baseline.** `peak_ref` (mean of the two highest values) is used
   for thresholds to damp a single cross-sensor outlier; the raw maximum is
   reported separately.

## Figure review

All five PNGs were inspected at page size after the final render. Fixes made
during review: peak-baseline labels moved off the panel edge, frost and extreme
heat labels repositioned to avoid the temperature line and panel titles, GDD
end labels separated, and the secondary dry-spell span hatched instead of
solid so it cannot be mistaken for an ETCCDI event. No panel is empty; sparse
areas (dropped scenes, long gaps) are labelled with counts or dates.

## Inputs

Per year: 4 files, 199-201 rows total. The whole `inputs/` tree is 148 KB.

| File | Rows | Contents |
| --- | ---: | --- |
| `field_year.json` | — | field, crop, area, season, scene counts, season totals |
| `cdl_<year>_<field>.csv` | 2 | crop composition for the field-year |
| `ndvi_seasonal_<year>.csv` | 10-12 | all candidate scenes; `retained` marks the used ones |
| `weather_seasonal_<year>.csv` | 183 | daily Apr-Sep weather with cumulative GDD and precipitation |

Reproducibility bundles (first 16 hex of the SHA-256 over the three CSVs
concatenated in CDL → NDVI → weather order, on an LF checkout):

```bash
cd examples/assignment-3/inputs/osm-1499317763/2025
cat cdl_2025_osm-1499317763.csv ndvi_seasonal_2025.csv weather_seasonal_2025.csv | sha256sum
```

| Year | Rows | Bundle |
| --- | ---: | --- |
| 2021 | 200 | `1e0a4861869c9616` |
| 2022 | 199 | `4aad6861762522b2` |
| 2023 | 201 | `7402c4d992425132` |
| 2024 | 199 | `f914571302072206` |
| 2025 | 200 | `c310625aa212df98` |

## Provenance

Runtime source: `$DATA_PIPELINE_DATA_ROOT` = `/home/coder/my-farm-advisor-runtime`.

- Field boundary: `growers/il-grower/farms/illinois-farm/fields/osm-1499317763/boundary/field_boundary.geojson`
- CDL tables: `growers/il-grower/farms/illinois-farm/derived/tables/illinois_<year>_cdl.csv`
- NDVI rasters: `growers/il-grower/farms/illinois-farm/fields/osm-1499317763/satellite/{sentinel,landsat}/`
- Weather: `growers/il-grower/farms/illinois-farm/fields/osm-1499317763/weather/daily_weather.csv`

## Regenerate

```bash
export DATA_PIPELINE_DATA_ROOT=/home/coder/my-farm-advisor-runtime
cd my-farm-advisor/eda/eda-field-dashboard

"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" scripts/build_inputs.py \
  --field osm-1499317763 --years 2021 2022 2023 2024 2025
python3 scripts/detect_events.py --field osm-1499317763
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" scripts/render_year_panels.py \
  --field osm-1499317763
python3 scripts/render_dashboard.py --field osm-1499317763
```

`build_inputs.py` reads only runtime artifacts; `detect_events.py` and
`render_dashboard.py` read only committed inputs and tables, so the page and
tables rebuild without the runtime.
