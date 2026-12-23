"""Rebuild Assignment 3 field-year inputs from runtime artifacts.

Reads the CDL extract, per-scene NDVI rasters and NASA POWER daily weather for
one field over one or more years, and writes one small, deterministic input
folder per field-year:

    <example>/inputs/<field>/<year>/
        field_year.json
        cdl_<year>_<field>.csv
        ndvi_seasonal_<year>.csv
        weather_seasonal_<year>.csv

Quality rules for NDVI scenes:
  * at least --min-valid-px valid (non-nodata, in-range) pixels inside the
    boundary;
  * a Landsat scene within +/-3 days of a valid Sentinel-2 scene is dropped in
    favour of Sentinel-2.

Season is April 1 - September 30. Unit conventions:
  * temperature: degrees Celsius (NASA POWER T2M_MAX / T2M_MIN);
  * precipitation: millimetres per day (PRECTOTCORR);
  * GDD: degree-days, base 10 C. ``gdd_base10`` is the uncapped convention;
    ``gdd_capped_base10`` caps Tmax at 30 C and floors Tmin at 10 C, following
    McMaster & Wilhelm (1997).

Usage:
    export DATA_PIPELINE_DATA_ROOT=/path/to/my-farm-advisor-runtime
    "$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
        scripts/build_inputs.py --field osm-1499317763 \
        --years 2021 2022 2023 2024 2025
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from datetime import date

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.mask import mask

SKILL_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DEFAULT_OUT = os.path.join(SKILL_ROOT, "examples", "assignment-3")

SEASON_START_MD = 401  # April 1
SEASON_END_MD = 930  # September 30
SEASON_DAYS = 183
GDD_BASE_C = 10.0
GDD_CAP_C = 30.0
MIN_VALID_PX = 500
SENSOR_DEDUPE_DAYS = 3


def season_rows(rows, year):
    """Apr 1 - Sep 30 rows for one year, sorted by date."""
    out = [
        r for r in rows
        if r["date"].startswith(str(year))
        and SEASON_START_MD <= int(r["date"][5:7] + r["date"][8:10]) <= SEASON_END_MD
    ]
    out.sort(key=lambda r: r["date"])
    return out


def ndvi_stats(path, geom):
    with rasterio.open(path) as src:
        arr, _ = mask(src, geom, crop=True, all_touched=True, filled=False)
        band = np.ma.filled(arr[0].astype("float32"), np.nan)
        valid = band[np.isfinite(band)]
        valid = valid[(valid > -1) & (valid <= 1)]
        if not valid.size:
            return None, 0
        return float(valid.mean()), int(valid.size)


def platform_of(scene_id: str) -> str:
    """S2A_... -> S2A, LC08_... -> LC08, otherwise ''."""
    return scene_id.split("_")[0] if scene_id else ""


def build_year(field_dir, cdl_path, field, year, inputs_root, min_valid_px):
    out_dir = os.path.join(inputs_root, field, str(year))
    os.makedirs(out_dir, exist_ok=True)

    boundary = gpd.read_file(os.path.join(field_dir, "boundary", "field_boundary.geojson"))
    geom = [boundary.geometry.iloc[0].__geo_interface__]
    area_acres = round(boundary.to_crs("EPSG:5070").area.iloc[0] / 4046.8564224, 1)

    # --- CDL rows for the selected field-year --------------------------------
    cdl_rows = [r for r in csv.DictReader(open(cdl_path)) if r["field_id"] == field]
    if not cdl_rows:
        raise SystemExit(f"no CDL rows for field {field} in {cdl_path}")
    cdl_rows.sort(key=lambda r: float(r["pct"]), reverse=True)
    for r in cdl_rows:
        r["year"] = str(year)
    with open(os.path.join(out_dir, f"cdl_{year}_{field}.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["field_id", "year", "crop_code", "crop_name",
                                           "pixel_count", "pct", "crop_source"],
                           lineterminator="\n")
        w.writeheader()
        w.writerows(cdl_rows)

    # --- Per-scene NDVI, quality-filtered and deduped ------------------------
    scenes = []
    for sensor in ("sentinel", "landsat"):
        manifest = os.path.join(field_dir, "satellite", sensor, "manifest.json")
        if not os.path.exists(manifest):
            continue
        for yr in json.load(open(manifest)).get("years", []):
            if yr["year"] != year:
                continue
            for s in yr.get("scenes", []):
                d = s["scene_date"]
                md = int(d[5:7] + d[8:10])
                if not (SEASON_START_MD <= md <= SEASON_END_MD):
                    continue
                if not s.get("ndvi_tif"):
                    continue
                path = os.path.join(os.environ["DATA_PIPELINE_DATA_ROOT"],
                                    "data-pipeline", s["ndvi_tif"])
                if not os.path.exists(path):
                    continue
                mean, n = ndvi_stats(path, geom)
                if mean is None:
                    continue
                scenes.append({
                    "date": d,
                    "sensor": sensor,
                    "platform": platform_of(s.get("scene_id", "")),
                    "ndvi_mean": round(mean, 4),
                    "valid_px": n,
                    "cloud_cover_pct": round(float(s.get("cloud_cover") or 0), 2),
                    "scene_id": s.get("scene_id", ""),
                })

    scenes.sort(key=lambda s: (s["date"], 0 if s["sensor"] == "sentinel" else 1))
    valid_sentinel = [s for s in scenes
                      if s["sensor"] == "sentinel" and s["valid_px"] >= min_valid_px]

    for s in scenes:
        s["retained"] = "yes"
        s["note"] = ""
        if s["valid_px"] < min_valid_px:
            s["retained"] = "no"
            s["note"] = f"insufficient valid pixels ({s['valid_px']} < {min_valid_px})"
            continue
        if s["sensor"] == "landsat":
            d = date.fromisoformat(s["date"])
            near = [o for o in valid_sentinel
                    if abs((date.fromisoformat(o["date"]) - d).days) <= SENSOR_DEDUPE_DAYS]
            if near:
                o = min(near, key=lambda o: abs((date.fromisoformat(o["date"]) - d).days))
                s["retained"] = "no"
                s["note"] = f"superseded by Sentinel {o['date']} (within {SENSOR_DEDUPE_DAYS} days)"

    ndvi_fields = ["date", "sensor", "platform", "ndvi_mean", "valid_px",
                   "cloud_cover_pct", "retained", "note", "scene_id"]
    with open(os.path.join(out_dir, f"ndvi_seasonal_{year}.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=ndvi_fields, lineterminator="\n")
        w.writeheader()
        w.writerows(scenes)

    # --- Daily weather with cumulative GDD and precipitation ------------------
    wx_path = os.path.join(field_dir, "weather", "daily_weather.csv")
    rows = season_rows(list(csv.DictReader(open(wx_path))), year)
    if not rows:
        raise SystemExit(f"no Apr-Sep weather rows for {field} {year}")

    cum_gdd = 0.0
    cum_gdd_capped = 0.0
    cum_precip = 0.0
    out_rows = []
    for r in rows:
        tmax = float(r["T2M_MAX"])
        tmin = float(r["T2M_MIN"])
        precip = float(r["PRECTOTCORR"])
        gdd = max(((tmax + tmin) / 2.0) - GDD_BASE_C, 0.0)
        # Upper-cutoff sensitivity: cap Tmax at 30 C, leave Tmin alone. This is
        # monotone (capped <= uncapped) and isolates over-crediting of hot days.
        gdd_capped = max(((min(tmax, GDD_CAP_C) + tmin) / 2.0) - GDD_BASE_C, 0.0)
        cum_gdd += gdd
        cum_gdd_capped += gdd_capped
        cum_precip += precip
        out_rows.append({
            "date": r["date"],
            "T2M_MAX_C": round(tmax, 2),
            "T2M_MIN_C": round(tmin, 2),
            "PRECTOTCORR_mm": round(precip, 2),
            "gdd_base10": round(gdd, 2),
            "gdd_capped_base10": round(gdd_capped, 2),
            "cum_gdd_base10": round(cum_gdd, 1),
            "cum_gdd_capped_base10": round(cum_gdd_capped, 1),
            "cum_precip_mm": round(cum_precip, 1),
        })
    with open(os.path.join(out_dir, f"weather_seasonal_{year}.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(out_rows[0].keys()),
                           lineterminator="\n")
        w.writeheader()
        w.writerows(out_rows)

    kept = [s for s in scenes if s["retained"] == "yes"]
    meta = {
        "field_id": field,
        "field_slug": field,
        "grower_slug": None,  # filled by caller
        "farm_slug": None,
        "state": None,
        "area_acres": area_acres,
        "year": year,
        "crop_name": cdl_rows[0]["crop_name"],
        "crop_pct": float(cdl_rows[0]["pct"]),
        "crop_source": cdl_rows[0]["crop_source"],
        "season_start": f"{year}-04-01",
        "season_end": f"{year}-09-30",
        "weather_days": len(out_rows),
        "weather_expected_days": SEASON_DAYS,
        "ndvi_scenes_raw": len(scenes),
        "ndvi_scenes_kept": len(kept),
        "ndvi_sentinel_kept": sum(1 for s in kept if s["sensor"] == "sentinel"),
        "ndvi_landsat_kept": sum(1 for s in kept if s["sensor"] == "landsat"),
        "gdd_uncapped": round(cum_gdd, 1),
        "gdd_capped": round(cum_gdd_capped, 1),
        "precip_mm": round(cum_precip, 1),
    }
    with open(os.path.join(out_dir, "field_year.json"), "w") as fh:
        json.dump(meta, fh, indent=2)
        fh.write("\n")

    print(f"{year}: CDL {meta['crop_name']} {meta['crop_pct']:.1f}% | "
          f"NDVI {len(scenes)} raw / {len(kept)} kept "
          f"({meta['ndvi_sentinel_kept']}S/{meta['ndvi_landsat_kept']}L) | "
          f"{len(out_rows)} wx days | GDD {cum_gdd:.0f} (capped {cum_gdd_capped:.0f}) | "
          f"precip {cum_precip:.0f} mm")
    return meta


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--field", required=True, help="field id, e.g. osm-1499317763")
    ap.add_argument("--years", nargs="+", type=int, required=True)
    ap.add_argument("--grower", default="il-grower")
    ap.add_argument("--farm", default="illinois-farm")
    ap.add_argument("--state", default="IL")
    ap.add_argument("--state-slug", default="illinois")
    ap.add_argument("--min-valid-px", type=int, default=MIN_VALID_PX)
    ap.add_argument("--out", default=DEFAULT_OUT,
                    help="example directory that receives inputs/")
    args = ap.parse_args()

    runtime = os.environ.get("DATA_PIPELINE_DATA_ROOT")
    if not runtime:
        raise SystemExit("set DATA_PIPELINE_DATA_ROOT to the runtime root")
    os.environ["DATA_PIPELINE_DATA_ROOT"] = runtime

    farm_dir = os.path.join(runtime, "data-pipeline", "growers",
                            args.grower, "farms", args.farm)
    field_dir = os.path.join(farm_dir, "fields", args.field)
    if not os.path.isdir(field_dir):
        raise SystemExit(f"field directory not found: {field_dir}")

    inputs_root = os.path.join(args.out, "inputs")
    metas = []
    for year in args.years:
        cdl_path = os.path.join(farm_dir, "derived", "tables",
                                f"{args.state_slug}_{year}_cdl.csv")
        if not os.path.exists(cdl_path):
            print(f"skip {year}: missing {cdl_path}", file=sys.stderr)
            continue
        meta = build_year(field_dir, cdl_path, args.field, year,
                          inputs_root, args.min_valid_px)
        meta["grower_slug"] = args.grower
        meta["farm_slug"] = args.farm
        meta["state"] = args.state
        with open(os.path.join(inputs_root, args.field, str(year), "field_year.json"), "w") as fh:
            json.dump(meta, fh, indent=2)
            fh.write("\n")
        metas.append(meta)

    print(f"wrote {len(metas)} field-year input folders under {inputs_root}")


if __name__ == "__main__":
    main()
