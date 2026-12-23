#!/usr/bin/env python3
"""Build the data bundle and checks manifest for a grower-level dashboard.

The script is read-only with respect to the farm and staging runtime trees.  It
writes only ``<out-dir>/data/dashboard.json`` and
``<out-dir>/manifests/checks.json``.  Rendering the self-contained HTML page is
handled by ``render_dashboard.py``.

Usage:
    export DATA_PIPELINE_DATA_ROOT=/path/to/workspace/local-runtime
    "$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" scripts/build_dashboard.py \
      --data-root "$DATA_PIPELINE_DATA_ROOT" \
      --grower ia-grower --farm iowa-farm --state-slug iowa \
      --current-year 2025 --comparison-year 2021 \
      --out-dir /path/to/workspace/final-project-output/ia-grower
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import os
import statistics
import sys
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import rasterio
from PIL import Image, ImageDraw
from affine import Affine
from rasterio.features import geometry_mask
from rasterio.warp import Resampling, reproject, transform_geom
from rasterio.windows import Window
from shapely import union_all
from shapely.geometry import shape

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from soil_sources import FORBIDDEN_LEGACY_SUMMARY_KEYS, load_soil_packages, sha256_file  # noqa: E402

SEASON_START_MD = 401
SEASON_END_MD = 930
SEASON_DAYS = 183
MIN_VALID_PX = 500
SENSOR_DEDUPE_DAYS = 3
COVERAGE_MIN_PCT = 80.0
MATCH_WINDOW_DAYS = 10
MIN_QUALIFIED_SCENES_PER_YEAR = 6
MIN_MATCHED_PAIRS = 4
MIN_DISTINCT_MONTHS = 3
GDD_BASE_C = 10.0
HOT_DAY_C = 30.0
GDD_CAP_C = 30.0
MONTH_NAMES = {
    1: "Jan", 2: "Feb", 3: "Mar", 4: "Apr", 5: "May", 6: "Jun",
    7: "Jul", 8: "Aug", 9: "Sep", 10: "Oct", 11: "Nov", 12: "Dec",
}
OUTPUT_SCHEMA_VERSION = "1.0"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def session_round(value: float | None, digits: int) -> float | None:
    if value is None:
        return None
    return round(float(value), digits)


def md_number(date_str: str) -> int:
    return int(date_str[5:7] + date_str[8:10])


def is_in_season(date_str: str) -> bool:
    md = md_number(date_str)
    return SEASON_START_MD <= md <= SEASON_END_MD


def year_neutral_day_of_year(date_str: str) -> int:
    """Ordinal day in a fixed leap year so matching is year-neutral."""
    d = date.fromisoformat(date_str)
    return date(2000, d.month, d.day).timetuple().tm_yday


def find_cdl_table(tables_dir: Path, year: int, state_slug: str | None) -> Path:
    candidates: list[Path] = []
    if state_slug:
        candidate = tables_dir / f"{state_slug}_{year}_cdl.csv"
        if candidate.is_file():
            candidates = [candidate]
    if not candidates:
        candidates = sorted(tables_dir.glob(f"*_{year}_cdl.csv"))
    if not candidates:
        raise SystemExit(f"CDL table not found for year {year} under {tables_dir}")
    if len(candidates) > 1:
        raise SystemExit(
            f"multiple CDL tables for {year} under {tables_dir}: {[p.name for p in candidates]}; "
            "pass --state-slug"
        )
    return candidates[0]


def find_weather_table(
    tables_dir: Path,
    state_slug: str | None,
    explicit: str | None,
    data_root: Path,
) -> Path:
    if explicit:
        path = Path(explicit)
        if not path.is_absolute():
            path = data_root / path
        if not path.is_file():
            raise SystemExit(f"weather table not found: {path}")
        return path
    patterns: list[str] = []
    if state_slug:
        patterns.append(f"{state_slug}_weather_*.csv")
    patterns.append("*_weather_*.csv")
    for pattern in patterns:
        matches = sorted(tables_dir.glob(pattern))
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise SystemExit(
                f"multiple weather tables match {pattern}: {[p.name for p in matches]}; pass --weather-table"
            )
    raise SystemExit(f"weather table not found under {tables_dir}")


def load_cdl_tables(
    tables_dir: Path,
    state_slug: str | None,
    years: list[int],
) -> tuple[dict[int, dict[str, list[dict[str, Any]]]], dict[str, Any]]:
    by_year: dict[int, dict[str, list[dict[str, Any]]]] = {}
    provenance: dict[str, Any] = {}
    for year in years:
        path = find_cdl_table(tables_dir, year, state_slug)
        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        with open(path, newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                fid = (row.get("field_id") or "").strip()
                if not fid:
                    continue
                try:
                    pct = float(row.get("pct") or "nan")
                except ValueError:
                    pct = float("nan")
                grouped[fid].append({
                    "crop_code": (row.get("crop_code") or "").strip(),
                    "crop_name": (row.get("crop_name") or "").strip(),
                    "pct": pct,
                    "pixel_count": int(float(row.get("pixel_count") or 0)),
                    "crop_source": (row.get("crop_source") or "").strip(),
                })
        for rows in grouped.values():
            rows.sort(key=lambda r: (-(r["pct"] if math.isfinite(r["pct"]) else -1.0), r["crop_name"], r["crop_code"]))
        by_year[year] = dict(grouped)
        provenance[str(year)] = {
            "path": str(path),
            "sha256": sha256_file(path),
            "field_rows": sum(len(v) for v in grouped.values()),
        }
    return by_year, provenance


def dominant_cdl_row(by_year: dict[str, list[dict[str, Any]]], field_id: str, year: int) -> dict[str, Any] | None:
    rows = by_year.get(field_id) or []
    if not rows:
        return None
    row = rows[0]
    return {
        "year": year,
        "crop_name": row["crop_name"],
        "crop_code": row["crop_code"],
        "pct": session_round(row["pct"], 2),
        "crop_source": row["crop_source"],
        "secondary": (
            {
                "crop_name": rows[1]["crop_name"],
                "pct": session_round(rows[1]["pct"], 2),
            }
            if len(rows) > 1
            else None
        ),
    }


def load_weather(
    weather_path: Path,
    field_ids: list[str],
    required_years: list[int],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Load daily weather, group identical series and compute seasonal summaries."""
    rows_by_field: dict[str, list[dict[str, Any]]] = defaultdict(list)
    seen_by_field: dict[str, set[str]] = defaultdict(set)
    errors: list[str] = []
    with open(weather_path, newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        needed_columns = {"field_id", "date", "T2M_MAX", "T2M_MIN", "PRECTOTCORR"}
        missing_cols = sorted(needed_columns - set(reader.fieldnames or []))
        if missing_cols:
            raise SystemExit(f"weather table {weather_path} missing columns: {missing_cols}")
        for row in reader:
            fid = (row.get("field_id") or "").strip()
            if not fid:
                continue
            date_str = (row.get("date") or "").strip()[:10]
            try:
                d = date.fromisoformat(date_str)
            except ValueError:
                errors.append(f"{fid}: invalid date {date_str!r}")
                continue
            if date_str in seen_by_field[fid]:
                errors.append(f"{fid}: duplicate date {date_str}")
                continue
            seen_by_field[fid].add(date_str)
            try:
                tmax = float(row.get("T2M_MAX"))
                tmin = float(row.get("T2M_MIN"))
                precip = float(row.get("PRECTOTCORR"))
            except (TypeError, ValueError):
                errors.append(f"{fid}: non-numeric weather value on {date_str}")
                continue
            if not all(math.isfinite(v) for v in (tmax, tmin, precip)):
                errors.append(f"{fid}: non-finite weather value on {date_str}")
                continue
            rows_by_field[fid].append({
                "date": date_str,
                "d": d,
                "year": d.year,
                "md": d.month * 100 + d.day,
                "T2M_MAX": tmax,
                "T2M_MIN": tmin,
                "PRECTOTCORR": precip,
                "lat": row.get("lat"),
                "lon": row.get("lon"),
            })

    for fid in field_ids:
        if fid not in rows_by_field:
            errors.append(f"no weather rows for field {fid}")
            continue
        rows_by_field[fid].sort(key=lambda r: r["date"])

    available_years = sorted({r["year"] for rows in rows_by_field.values() for r in rows})
    season_checks: list[dict[str, Any]] = []
    for fid in field_ids:
        rows = rows_by_field.get(fid, [])
        for year in required_years:
            season = [r for r in rows if r["year"] == year and SEASON_START_MD <= r["md"] <= SEASON_END_MD]
            dates = {r["d"] for r in season}
            ok = len(season) == SEASON_DAYS and len(dates) == SEASON_DAYS
            season_checks.append({
                "field_id": fid,
                "year": year,
                "days": len(season),
                "expected_days": SEASON_DAYS,
                "complete": ok,
            })
            if not ok:
                errors.append(f"{fid} {year}: expected {SEASON_DAYS} Apr-Sep days, found {len(season)}")

    # Group identical daily series (all available dates, rounded to 6 decimals).
    signature_groups: dict[tuple[Any, ...], list[str]] = defaultdict(list)
    for fid in field_ids:
        rows = rows_by_field.get(fid, [])
        sig = tuple(
            (
                r["date"],
                round(r["T2M_MAX"], 6),
                round(r["T2M_MIN"], 6),
                round(r["PRECTOTCORR"], 6),
            )
            for r in rows
        )
        signature_groups[sig].append(fid)

    unassigned = set(field_ids) - {fid for group in signature_groups.values() for fid in group}
    if unassigned:
        errors.append(f"weather grouping missed fields: {sorted(unassigned)}")

    ordered_groups = sorted(signature_groups.values(), key=lambda fids: (-len(fids), sorted(fids)[0]))
    groups: list[dict[str, Any]] = []
    field_to_group: dict[str, str] = {}
    for index, fids in enumerate(ordered_groups):
        group_id = chr(ord("A") + index)
        fids_sorted = sorted(fids)
        for fid in fids_sorted:
            field_to_group[fid] = group_id
        sample_rows = rows_by_field.get(fids_sorted[0], [])

        seasonal_summary: dict[str, Any] = {}
        monthly: dict[str, Any] = {}
        for year in available_years:
            season = [r for r in sample_rows if r["year"] == year and SEASON_START_MD <= r["md"] <= SEASON_END_MD]
            if not season:
                continue
            gdd_values = []
            hot30 = 0
            hot35 = 0
            for r in season:
                gdd = max((r["T2M_MAX"] + r["T2M_MIN"]) / 2.0 - GDD_BASE_C, 0.0)
                gdd_values.append(gdd)
                if r["T2M_MAX"] >= HOT_DAY_C:
                    hot30 += 1
                if r["T2M_MAX"] >= 35.0:
                    hot35 += 1
            seasonal_summary[str(year)] = {
                "year": year,
                "days": len(season),
                "gdd_base10": round(sum(gdd_values), 1),
                "hot_days_ge_30c": hot30,
                "hot_days_ge_35c": hot35,
                "precip_mm": round(sum(r["PRECTOTCORR"] for r in season), 1),
                "mean_tmax_c": round(sum(r["T2M_MAX"] for r in season) / len(season), 2),
                "mean_tmin_c": round(sum(r["T2M_MIN"] for r in season) / len(season), 2),
            }
            if year in required_years:
                months = []
                for month in range(4, 10):
                    month_rows = [r for r in season if r["d"].month == month]
                    months.append({
                        "month": month,
                        "month_name": MONTH_NAMES[month],
                        "days": len(month_rows),
                        "precip_mm": round(sum(r["PRECTOTCORR"] for r in month_rows), 1),
                        "gdd_base10": round(
                            sum(max((r["T2M_MAX"] + r["T2M_MIN"]) / 2.0 - GDD_BASE_C, 0.0) for r in month_rows),
                            1,
                        ),
                        "mean_tmax_c": round(sum(r["T2M_MAX"] for r in month_rows) / len(month_rows), 2),
                        "mean_tmin_c": round(sum(r["T2M_MIN"] for r in month_rows) / len(month_rows), 2),
                    })
                monthly[str(year)] = months

        coords = []
        for fid in fids_sorted:
            rows = rows_by_field.get(fid, [])
            if rows:
                coords.append({
                    "field_id": fid,
                    "lat": float(rows[0]["lat"]) if rows[0].get("lat") not in (None, "") else None,
                    "lon": float(rows[0]["lon"]) if rows[0].get("lon") not in (None, "") else None,
                })
        groups.append({
            "id": group_id,
            "fields": fids_sorted,
            "field_count": len(fids_sorted),
            "shared_series": len(fids_sorted) > 1,
            "coords": coords,
            "seasonal_summary": seasonal_summary,
            "monthly": monthly,
            "monthly_years": [y for y in [min(required_years), max(required_years)] if str(y) in monthly],
        })

    weather = {
        "source_path": str(weather_path),
        "source_sha256": sha256_file(weather_path),
        "season_window": "April 1 - September 30",
        "season_days_expected": SEASON_DAYS,
        "gdd_definition": "sum(max((T2M_MAX + T2M_MIN)/2 - 10, 0)) in degree-days Celsius",
        "gdd_base_c": GDD_BASE_C,
        "hot_day_threshold_c": HOT_DAY_C,
        "precipitation_unit": "mm",
        "temperature_unit": "degrees Celsius",
        "source_note": (
            "NASA POWER daily grid-cell weather (~0.5 degree), not on-farm station measurements. "
            "Fields with identical daily series are grouped; they are not independent weather stations."
        ),
        "available_years": available_years,
        "field_to_group": field_to_group,
        "groups": groups,
        "season_checks": season_checks,
        "errors": errors,
    }
    group_rows = []
    for group in groups:
        group_rows.append({
            "id": group["id"],
            "fields": group["fields"],
            "field_count": group["field_count"],
        })
    return weather, group_rows


def full_footprint_ndvi_stats(path: Path, geom_4326) -> dict[str, Any]:
    """Full-footprint coverage/mean on a scene-aligned extended grid."""
    with rasterio.open(path) as src:
        g = shape(transform_geom("EPSG:4326", src.crs, geom_4326.__geo_interface__))
        inv = ~src.transform
        xs = (g.bounds[0], g.bounds[2])
        ys = (g.bounds[1], g.bounds[3])
        pts = [inv * (x, y) for x in xs for y in ys]
        cols = [p[0] for p in pts]
        rows = [p[1] for p in pts]
        col0 = math.floor(min(cols))
        col1 = math.ceil(max(cols))
        row0 = math.floor(min(rows))
        row1 = math.ceil(max(rows))
        width = col1 - col0
        height = row1 - row0
        if width <= 0 or height <= 0:
            return {
                "field_cells_full": 0,
                "valid_cells": 0,
                "coverage_pct": 0.0,
                "ndvi_mean": None,
            }
        transform = Affine(
            src.transform.a, src.transform.b, src.transform.c + col0 * src.transform.a,
            src.transform.d, src.transform.e, src.transform.f + row0 * src.transform.e,
        )
        field_mask = geometry_mask(
            [g.__geo_interface__],
            out_shape=(height, width),
            transform=transform,
            invert=True,
            all_touched=True,
        )
        denominator = int(field_mask.sum())
        c0 = max(col0, 0)
        c1 = min(col1, src.width)
        r0 = max(row0, 0)
        r1 = min(row1, src.height)
        valid_full = np.zeros((height, width), dtype=bool)
        vals_full = np.full((height, width), np.nan, dtype="float32")
        if c1 > c0 and r1 > r0:
            arr = src.read(1, window=Window(c0, r0, c1 - c0, r1 - r0)).astype("float32")
            valid = np.isfinite(arr) & (arr > -1) & (arr <= 1)
            nodata = src.nodata
            if nodata is not None and not (isinstance(nodata, float) and math.isnan(nodata)):
                valid &= arr != nodata
            valid_full[r0 - row0:r1 - row0, c0 - col0:c1 - col0] = valid
            vals_full[r0 - row0:r1 - row0, c0 - col0:c1 - col0] = arr
        selected = field_mask & valid_full
        numerator = int(selected.sum())
        mean = float(vals_full[selected].mean()) if numerator else None
        coverage = (100.0 * numerator / denominator) if denominator else 0.0
        return {
            "field_cells_full": denominator,
            "valid_cells": numerator,
            "coverage_pct": coverage,
            "ndvi_mean": mean,
        }


def load_ndvi_audit(audit_path: Path) -> dict[tuple[str, str, str], dict[str, Any]] | None:
    if not audit_path.is_file():
        return None
    records: dict[tuple[str, str, str], dict[str, Any]] = {}
    with open(audit_path, newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            key = (row.get("field_id", ""), row.get("sensor", ""), row.get("scene_id", ""))
            records[key] = row
    return records


def compute_ndvi_for_field(
    field_id: str,
    field_dir: Path,
    geom_4326,
    pipeline_root: Path,
    years: list[int],
    audit_map: dict[tuple[str, str, str], dict[str, Any]] | None,
    audit_stats: dict[str, int],
) -> dict[str, Any]:
    """Compute full-footprint scene stats and retention for the requested years."""
    scenes_by_year: dict[int, list[dict[str, Any]]] = {year: [] for year in years}
    missing_rasters: list[str] = []
    for sensor in ("sentinel", "landsat"):
        manifest_path = field_dir / "satellite" / sensor / "manifest.json"
        if not manifest_path.is_file():
            continue
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        for year_block in manifest.get("years", []):
            year = int(year_block.get("year"))
            if year not in scenes_by_year:
                continue
            for scene in year_block.get("scenes", []):
                scene_date = scene.get("scene_date") or ""
                if not scene_date or not is_in_season(scene_date):
                    continue
                ndvi_rel = scene.get("ndvi_tif")
                if not ndvi_rel:
                    missing_rasters.append(f"{sensor}:{scene.get('scene_id')}:no_ndvi_tif_field")
                    continue
                raster_path = pipeline_root / ndvi_rel
                if not raster_path.is_file():
                    missing_rasters.append(f"{sensor}:{scene.get('scene_id')}:{raster_path}")
                    continue
                stats = full_footprint_ndvi_stats(raster_path, geom_4326)
                scene_id = scene.get("scene_id") or ""
                record = {
                    "scene_id": scene_id,
                    "date": scene_date,
                    "sensor": sensor,
                    "platform": scene_id.split("_")[0] if scene_id else "",
                    "cloud_cover_pct": session_round(float(scene.get("cloud_cover") or 0.0), 2),
                    "raster_path": str(raster_path),
                    "raster_relpath": ndvi_rel,
                    "field_cells_full": stats["field_cells_full"],
                    "valid_cells": stats["valid_cells"],
                    "coverage_pct": round(stats["coverage_pct"], 4),
                    "coverage_pct_full": stats["coverage_pct"],
                    "ndvi_mean": round(stats["ndvi_mean"], 4) if stats["ndvi_mean"] is not None else None,
                    "ndvi_mean_full": stats["ndvi_mean"],
                    # Private full-precision value retained for exact pair-level
                    # differences; stripped before JSON serialization.
                    "_ndvi_mean_full": stats["ndvi_mean"],
                }
                scenes_by_year[year].append(record)

                if audit_map is not None:
                    audit_row = audit_map.get((field_id, sensor, scene_id))
                    if audit_row is None:
                        audit_stats["missing_in_audit"] += 1
                        if len(audit_stats["mismatches"]) < 10:
                            audit_stats["mismatches"].append({
                                "field_id": field_id,
                                "sensor": sensor,
                                "scene_id": scene_id,
                                "reason": "scene missing from audit CSV",
                            })
                    else:
                        audit_stats["compared"] += 1
                        valid_audit = int(float(audit_row.get("valid_cell_count_full") or 0))
                        cov_audit = float(audit_row.get("corrected_coverage_pct") or 0.0)
                        cells_audit = int(float(audit_row.get("field_cell_count_full") or 0))
                        ok_valid = valid_audit == stats["valid_cells"]
                        ok_cells = cells_audit == stats["field_cells_full"]
                        ok_cov = abs(cov_audit - stats["coverage_pct"]) <= 1e-6
                        if not (ok_valid and ok_cells and ok_cov):
                            audit_stats["mismatches"].append({
                                "field_id": field_id,
                                "sensor": sensor,
                                "scene_id": scene_id,
                                "valid_computed": stats["valid_cells"],
                                "valid_audit": valid_audit,
                                "cells_computed": stats["field_cells_full"],
                                "cells_audit": cells_audit,
                                "coverage_computed": stats["coverage_pct"],
                                "coverage_audit": cov_audit,
                            })

    year_results: dict[str, Any] = {}
    observations: list[dict[str, Any]] = []
    for year in years:
        scenes = scenes_by_year[year]
        scenes.sort(key=lambda s: (s["date"], 0 if s["sensor"] == "sentinel" else 1, s["scene_id"]))
        valid_sentinel = [
            s for s in scenes if s["sensor"] == "sentinel" and s["valid_cells"] >= MIN_VALID_PX
        ]
        retained: list[dict[str, Any]] = []
        insufficient_px = 0
        superseded = 0
        for scene in scenes:
            if scene["valid_cells"] < MIN_VALID_PX:
                insufficient_px += 1
                scene["retained"] = False
                scene["exclusion_reason"] = "insufficient_valid_pixels"
                continue
            if scene["sensor"] == "landsat":
                d = date.fromisoformat(scene["date"])
                near = [
                    other for other in valid_sentinel
                    if abs((date.fromisoformat(other["date"]) - d).days) <= SENSOR_DEDUPE_DAYS
                ]
                if near:
                    superseded += 1
                    scene["retained"] = False
                    scene["exclusion_reason"] = "superseded_by_sentinel_within_3_days"
                    continue
            scene["retained"] = True
            scene["exclusion_reason"] = None
            scene["qualified"] = bool(
                scene["coverage_pct_full"] >= COVERAGE_MIN_PCT and scene["ndvi_mean"] is not None
            )
            if not scene["qualified"]:
                scene["exclusion_reason"] = "below_80pct_full_footprint_coverage"
            retained.append(scene)

        qualified = [s for s in retained if s.get("qualified")]
        observations.extend({
            "year": year,
            "date": s["date"],
            "sensor": s["sensor"],
            "platform": s["platform"],
            "scene_id": s["scene_id"],
            "ndvi_mean": s["ndvi_mean"],
            "_ndvi_mean_full": s["_ndvi_mean_full"],
            "coverage_pct": s["coverage_pct"],
            "valid_cells": s["valid_cells"],
            "field_cells_full": s["field_cells_full"],
            "qualified": bool(s.get("qualified")),
            "exclusion_reason": s.get("exclusion_reason"),
        } for s in retained)

        year_results[str(year)] = {
            "raw_in_season_scenes": len(scenes),
            "coverage_stats_computed": len(scenes),
            "retained_scenes": len(retained),
            "qualified_scenes": len(qualified),
            "excluded_insufficient_valid_pixels": insufficient_px,
            "excluded_superseded_landsat": superseded,
            "retained_below_80pct_coverage": len(retained) - len(qualified),
            "qualified_sentinel": sum(1 for s in qualified if s["sensor"] == "sentinel"),
            "qualified_landsat": sum(1 for s in qualified if s["sensor"] == "landsat"),
            "qualified_scenes_detail": [
                {
                    "date": s["date"],
                    "sensor": s["sensor"],
                    "scene_id": s["scene_id"],
                    "ndvi_mean": s["ndvi_mean"],
                    "coverage_pct": s["coverage_pct"],
                }
                for s in qualified
            ],
            "retained_scene_ids": [s["scene_id"] for s in retained],
        }

    return {
        "years": year_results,
        "observations": observations,
        "missing_rasters": missing_rasters,
    }


def match_years(
    current_scenes: list[dict[str, Any]],
    comparison_scenes: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Deterministic greedy one-to-one same-sensor matching within +/-10 days."""
    candidates: list[tuple[int, str, str, str, str, dict[str, Any], dict[str, Any]]] = []
    for current in current_scenes:
        for comparison in comparison_scenes:
            if current["sensor"] != comparison["sensor"]:
                continue
            day_diff = abs(
                year_neutral_day_of_year(current["date"])
                - year_neutral_day_of_year(comparison["date"])
            )
            if day_diff > MATCH_WINDOW_DAYS:
                continue
            candidates.append((
                day_diff,
                current["date"],
                comparison["date"],
                current["scene_id"],
                comparison["scene_id"],
                current,
                comparison,
            ))
    candidates.sort(key=lambda item: item[:5])
    used_current: set[str] = set()
    used_comparison: set[str] = set()
    pairs: list[dict[str, Any]] = []
    for day_diff, _d_cur, _d_cmp, id_cur, id_cmp, current, comparison in candidates:
        if id_cur in used_current or id_cmp in used_comparison:
            continue
        used_current.add(id_cur)
        used_comparison.add(id_cmp)
        diff_full = current["_ndvi_mean_full"] - comparison["_ndvi_mean_full"]
        pairs.append({
            "rank": len(pairs) + 1,
            "date_2025": current["date"],
            "date_2021": comparison["date"],
            "sensor": current["sensor"],
            "day_diff": day_diff,
            "day_diff_basis": "year-neutral month/day difference on fixed leap-year ordinal",
            "ndvi_2025": round(current["_ndvi_mean_full"], 4),
            "ndvi_2021": round(comparison["_ndvi_mean_full"], 4),
            "difference": round(diff_full, 4),
            "difference_full": diff_full,
            "month_2025": current["date"][5:7],
            "scene_id_2025": current["scene_id"],
            "scene_id_2021": comparison["scene_id"],
        })
    return pairs


def build_field_comparison(
    field_id: str,
    ndvi_result: dict[str, Any],
    cdl_by_year: dict[int, dict[str, list[dict[str, Any]]]],
    current_year: int,
    comparison_year: int,
) -> dict[str, Any]:
    cdl_current = dominant_cdl_row(cdl_by_year[current_year], field_id, current_year)
    cdl_comparison = dominant_cdl_row(cdl_by_year[comparison_year], field_id, comparison_year)
    crop_match = bool(
        cdl_current
        and cdl_comparison
        and cdl_current["crop_name"]
        and cdl_current["crop_name"] == cdl_comparison["crop_name"]
    )

    year_current = ndvi_result["years"][str(current_year)]
    year_comparison = ndvi_result["years"][str(comparison_year)]
    # Match exact full-precision means carried on qualified observations.
    current_full = _qualified_observations(ndvi_result["observations"], current_year)
    comparison_full = _qualified_observations(ndvi_result["observations"], comparison_year)
    pairs_raw = match_years(current_full, comparison_full)
    pairs = []
    for pair in pairs_raw:
        pairs.append({
            key: value for key, value in pair.items() if key != "difference_full"
        })
    diff_full_values = [pair["difference_full"] for pair in pairs_raw]
    months = sorted({p["date_2025"][5:7] for p in pairs_raw})
    month_names = [MONTH_NAMES[int(m)] for m in months]

    reasons: list[str] = []
    if not cdl_current:
        reasons.append(f"CDL dominant crop label missing for {current_year}")
    if not cdl_comparison:
        reasons.append(f"CDL dominant crop label missing for {comparison_year}")
    if cdl_current and cdl_comparison and not crop_match:
        reasons.append(
            f"mapped crop differs ({current_year}: {cdl_current['crop_name']}, "
            f"{comparison_year}: {cdl_comparison['crop_name']}); same-crop comparison required"
        )
    if year_current["qualified_scenes"] < MIN_QUALIFIED_SCENES_PER_YEAR:
        reasons.append(
            f"{current_year} has {year_current['qualified_scenes']} coverage-qualified retained scene(s); "
            f"at least {MIN_QUALIFIED_SCENES_PER_YEAR} required"
        )
    if year_comparison["qualified_scenes"] < MIN_QUALIFIED_SCENES_PER_YEAR:
        reasons.append(
            f"{comparison_year} has {year_comparison['qualified_scenes']} coverage-qualified retained scene(s); "
            f"at least {MIN_QUALIFIED_SCENES_PER_YEAR} required"
        )
    if len(pairs_raw) < MIN_MATCHED_PAIRS:
        reasons.append(
            f"only {len(pairs_raw)} matched same-sensor pair(s) within +/-{MATCH_WINDOW_DAYS} days; "
            f"at least {MIN_MATCHED_PAIRS} required"
        )
    if len(months) < MIN_DISTINCT_MONTHS:
        reasons.append(
            f"matched pairs span only {len(months)} distinct calendar month(s); "
            f"at least {MIN_DISTINCT_MONTHS} required"
        )

    eligible = len(reasons) == 0
    diagnostics = {
        "current_year": current_year,
        "comparison_year": comparison_year,
        "same_mapped_crop": crop_match,
        "qualified_scene_counts": {
            str(current_year): year_current["qualified_scenes"],
            str(comparison_year): year_comparison["qualified_scenes"],
        },
        "retained_scene_counts": {
            str(current_year): year_current["retained_scenes"],
            str(comparison_year): year_comparison["retained_scenes"],
        },
        "raw_in_season_scene_counts": {
            str(current_year): year_current["raw_in_season_scenes"],
            str(comparison_year): year_comparison["raw_in_season_scenes"],
        },
        "matched_pair_count": len(pairs_raw),
        "distinct_month_count": len(months),
        "months": months,
        "month_names": month_names,
        "pairing_rule": (
            "same sensor; abs year-neutral month/day difference <= 10 days; greedy one-to-one "
            "sorted by (day_diff, 2025 date, comparison date, 2025 scene_id, comparison scene_id)"
        ),
    }

    result: dict[str, Any] = {
        "status": "eligible" if eligible else "suppressed",
        "suppression_reason": None,
        "suppression_reasons": reasons,
        "small_sample_label": None,
        "metric": None,
        "pairs": [],
        "diagnostics": diagnostics,
        "scene_stats_by_year": {
            str(year): {
                key: value for key, value in ndvi_result["years"][str(year)].items()
                if key not in ("qualified_scenes_detail", "retained_scene_ids")
            }
            for year in (current_year, comparison_year)
        },
        "scene_observations": ndvi_result["observations"],
        "missing_rasters": ndvi_result["missing_rasters"],
    }
    if eligible:
        median_diff = statistics.median(diff_full_values)
        higher = sum(1 for diff in diff_full_values if diff > 0)
        lower = sum(1 for diff in diff_full_values if diff < 0)
        equal = sum(1 for diff in diff_full_values if diff == 0)
        label = f"One earlier same-crop year ({comparison_year}); {len(pairs_raw)} matched pairs. Descriptive only."
        result["small_sample_label"] = label
        result["pairs"] = pairs
        result["metric"] = {
            "name": "median_matched_pair_ndvi_difference",
            "label": "Median matched-pair field-mean NDVI difference (2025 minus 2021)",
            "definition": (
                "For each matched 2025-2021 same-sensor, same-crop scene pair, subtract the mean NDVI "
                "of the 2021 scene from the mean NDVI of the 2025 scene; report the median across pairs."
            ),
            "unit": "NDVI mean difference (index units)",
            "median_difference": round(median_diff, 4),
            "pair_count": len(pairs_raw),
            "higher_count": higher,
            "lower_count": lower,
            "equal_count": equal,
            "counts_definition": "number of matched pairs where the 2025 NDVI mean is higher/lower than 2021",
            "month_count": len(months),
            "months": months,
            "month_names": month_names,
            "small_sample_label": label,
        }
    else:
        result["suppression_reason"] = (
            "Comparison suppressed — insufficient comparable observations: " + "; ".join(reasons)
        )
    return result


def _qualified_observations(observations: list[dict[str, Any]], year: int) -> list[dict[str, Any]]:
    """Return coverage-qualified observations for one year in deterministic order."""
    selected = [obs for obs in observations if obs["year"] == year and obs.get("qualified")]
    selected.sort(key=lambda o: (o["date"], 0 if o["sensor"] == "sentinel" else 1, o["scene_id"]))
    return selected


def load_terrain(field_id: str, field_dir: Path) -> dict[str, Any]:
    source_ref_path = field_dir / "terrain" / "dem" / "dem_source_reference.json"
    summary_path = field_dir / "derived" / "tables" / "dem_terrain_summary.json"
    if not source_ref_path.is_file() or not summary_path.is_file():
        return {
            "available": False,
            "error": f"terrain inputs missing for {field_id}",
            "source_reference_path": str(source_ref_path),
            "summary_path": str(summary_path),
        }
    source_ref = json.loads(source_ref_path.read_text(encoding="utf-8"))
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    selected = source_ref.get("selected_source") or {}
    resolution = summary.get("resolution") or []
    elevation = summary.get("elevation_range_m") or {}
    slope = summary.get("slope_percentiles") or {}
    fallback = selected.get("fallback_reason") == "dsm_fallback"
    fallback_name = selected.get("adapter_name") or selected.get("source_name") or "unknown"
    analysis_res = round(float(resolution[0]), 2) if resolution else None
    return {
        "available": True,
        "source_adapter": selected.get("adapter_name"),
        "source_name": selected.get("source_name"),
        "source_id": selected.get("source_id"),
        "surface_type": selected.get("surface_type"),
        "nominal_resolution_m": selected.get("resolution_m"),
        "fallback": fallback,
        "fallback_reason": selected.get("fallback_reason"),
        "quality_warning": source_ref.get("quality_warning"),
        "source_warnings": source_ref.get("warnings") or [],
        "source_paths": source_ref.get("source_paths") or [],
        "source_reference_path": str(source_ref_path),
        "summary_path": str(summary_path),
        "analysis_resolution_m": analysis_res,
        "analysis_crs": summary.get("analysis_crs"),
        "elevation_range_m": round(float(elevation.get("range")), 2) if elevation.get("range") is not None else None,
        "slope_p50_pct": round(float(slope.get("p50")), 2) if slope.get("p50") is not None else None,
        "slope_p95_pct": round(float(slope.get("p95")), 2) if slope.get("p95") is not None else None,
        "conditioning_status": summary.get("conditioning_status"),
        "conditioning_backend": summary.get("conditioning_backend"),
        "advisory_label": summary.get("advisory_label"),
        "quality_warnings": summary.get("quality_warnings") or [],
        "comparability_note": (
            f"{fallback_name} fallback DSM ({analysis_res} m analysis grid; "
            f"nominal {selected.get('resolution_m')} m). Do not compare slope/elevation directly with "
            "1 m USGS 3DEP DEM fields; a DSM may include vegetation or above-ground features."
            if fallback
            else f"1 m USGS 3DEP DEM ({analysis_res} m analysis grid)."
        ),
    }


NDVI_PREVIEW_VMIN = 0.05
NDVI_PREVIEW_VMAX = 0.85
NDVI_PALETTE = (
    (247, 252, 245),
    (186, 228, 179),
    (74, 182, 103),
    (0, 90, 50),
)
SOIL_PALETTE = (
    "#8c6d31",
    "#6baed6",
    "#74c476",
    "#fdae6b",
    "#9e9ac8",
    "#e78ac3",
    "#a6d854",
    "#bdbdbd",
    "#fdd0a2",
    "#c7e9c0",
    "#9ecae1",
    "#bcbddc",
)
SOIL_OTHER_COLOR = "#d9d9d9"
DRAINAGE_ORDER = (
    "Very poorly drained",
    "Poorly drained",
    "Somewhat poorly drained",
    "Moderately well drained",
    "Well drained",
    "Somewhat excessively drained",
    "Excessively drained",
)
DRAINAGE_PALETTE = {
    "Very poorly drained": "#1F4E79",
    "Poorly drained": "#2F7FBF",
    "Somewhat poorly drained": "#79B8DD",
    "Moderately well drained": "#8FC49A",
    "Well drained": "#D9C96B",
    "Somewhat excessively drained": "#D99A4E",
    "Excessively drained": "#B45F3C",
}
DRAINAGE_OTHER_COLOR = "#CBD5E1"
DRAINAGE_VIEW_LABEL = "SSURGO-reported drainage class for the dominant mapped component"


def _png_data_uri(png_bytes: bytes) -> str:
    """Percent-encode PNG bytes for an inline data URI without base64 letters.

    Percent-encoding keeps the generated HTML free of arbitrary base64 letter
    sequences while remaining a standard offline ``data:image/png,`` URI.
    """
    return "data:image/png," + "".join(f"%{byte:02X}" for byte in png_bytes)


def _preview_color_ramp(norm: np.ndarray, stops: tuple[tuple[int, int, int], ...]) -> np.ndarray:
    positions = np.linspace(0.0, 1.0, len(stops))
    out = np.zeros(norm.shape + (3,), dtype=np.uint8)
    for channel in range(3):
        values = [stop[channel] for stop in stops]
        out[..., channel] = np.clip(np.interp(norm, positions, values), 0, 255).astype(np.uint8)
    return out


GREENNESS_CLOUD_MASK_NOTE = (
    "Scenes use the existing cloud/QA-masked NDVI rasters: Sentinel-2 cloud/shadow/cloud-shadow/"
    "snow classes from the SCL mask (classes 3, 8, 9, 10, 11) and Landsat QA_PIXEL bits 1-5 "
    "(fill, dilated cloud, cirrus, cloud, cloud shadow) are excluded before compositing."
)
GREENNESS_PROCESSING_NOTE = (
    "The annual composite is a plain per-pixel mean of all retained scene rasters for the year "
    "(no date, season or sensor screening), bilinear-resampled to the first Sentinel-2 scene grid. "
    "The displayed map is clipped to cells whose centres fall inside the field boundary "
    "(all_touched=False); halo pixels outside the boundary are excluded from the map and counts."
)


def _collect_year_scene_rasters(
    field_dir: Path,
    pipeline_root: Path,
    year: int,
) -> list[dict[str, Any]]:
    """Collect retained NDVI scene rasters used by the annual composite."""
    scenes: list[dict[str, Any]] = []
    for sensor in ("sentinel", "landsat"):
        manifest_path = field_dir / "satellite" / sensor / "manifest.json"
        if not manifest_path.is_file():
            continue
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for year_block in manifest.get("years", []):
            if int(year_block.get("year") or -1) != int(year):
                continue
            for scene in year_block.get("scenes", []):
                ndvi_rel = scene.get("ndvi_tif")
                if not ndvi_rel:
                    continue
                rel_path = Path(str(ndvi_rel))
                raster_path = rel_path if rel_path.is_absolute() else pipeline_root / rel_path
                if not raster_path.is_file():
                    continue
                scenes.append({
                    "sensor": sensor,
                    "date": scene.get("scene_date") or "",
                    "scene_id": scene.get("scene_id") or "",
                    "path": raster_path,
                })
    scenes.sort(key=lambda s: (s["date"], 0 if s["sensor"] == "sentinel" else 1, s["scene_id"]))
    return scenes


def _pixel_path_from_geometry(
    geom_4326: Any,
    raster_transform: Affine,
    raster_crs: Any,
    x0: int,
    y0: int,
    orig_w: int,
    orig_h: int,
    out_w: int,
    out_h: int,
) -> str:
    """Build an SVG path for a WGS84 geometry in cropped/scaled image pixels."""
    projected = shape(transform_geom("EPSG:4326", raster_crs, geom_4326.__geo_interface__))
    inv = ~raster_transform
    paths: list[str] = []
    for polygon in _geometry_polygons(projected):
        rings = [polygon.exterior] + list(polygon.interiors)
        for ring in rings:
            points: list[str] = []
            for x_val, y_val in ring.coords:
                col, row = inv * (x_val, y_val)
                px = (col - x0) * out_w / max(orig_w, 1)
                py = (row - y0) * out_h / max(orig_h, 1)
                points.append(f"{px:.2f} {py:.2f}")
            if len(points) >= 3:
                paths.append("M " + " L ".join(points) + " Z")
    return " ".join(paths)


def _greenness_observation_metadata(
    field_dir: Path,
    pipeline_root: Path,
    year: int,
    geom_4326: Any,
    composite_path: Path,
) -> dict[str, Any] | None:
    """Summarize how the annual composite was observed inside and outside the field."""
    scenes = _collect_year_scene_rasters(field_dir, pipeline_root, year)
    try:
        with rasterio.open(composite_path) as comp:
            comp_arr = np.asarray(comp.read(1), dtype="float32")
            comp_valid = np.isfinite(comp_arr) & (comp_arr >= -1.0) & (comp_arr <= 1.0)
            geom = shape(transform_geom("EPSG:4326", comp.crs, geom_4326.__geo_interface__))
            inside = geometry_mask(
                [geom.__geo_interface__],
                out_shape=(comp.height, comp.width),
                transform=comp.transform,
                invert=True,
                all_touched=False,
            )
            inside_n = int(inside.sum())
            halo_n = int((comp_valid & ~inside).sum())
            counts = np.zeros((comp.height, comp.width), dtype=np.int32)
            scene_records: list[dict[str, Any]] = []
            for scene in scenes:
                destination = np.full((comp.height, comp.width), np.nan, dtype="float32")
                try:
                    with rasterio.open(scene["path"]) as src:
                        reproject(
                            source=rasterio.band(src, 1),
                            destination=destination,
                            src_transform=src.transform,
                            src_crs=src.crs,
                            dst_transform=comp.transform,
                            dst_crs=comp.crs,
                            resampling=Resampling.bilinear,
                        )
                except Exception:
                    continue
                valid = np.isfinite(destination) & (destination >= -1.0) & (destination <= 1.0)
                counts += valid.astype(np.int32)
                usable_cells = int((valid & inside).sum())
                fraction = (usable_cells / inside_n) if inside_n else 0.0
                scene_records.append({
                    "date": scene["date"],
                    "sensor": scene["sensor"],
                    "scene_id": scene["scene_id"],
                    "usable_cells": usable_cells,
                    "usable_fraction": fraction,
                    "usable_pct": round(100.0 * fraction, 1),
                })
    except Exception:
        return None

    inside_counts = counts[inside]
    if inside_counts.size:
        min_obs = int(inside_counts.min())
        max_obs = int(inside_counts.max())
        median_raw = float(np.median(inside_counts))
        median_obs: int | float = int(median_raw) if median_raw.is_integer() else round(median_raw, 1)
    else:
        min_obs = median_obs = max_obs = 0

    by_sensor = {
        "sentinel": sum(1 for r in scene_records if r["sensor"] == "sentinel"),
        "landsat": sum(1 for r in scene_records if r["sensor"] == "landsat"),
    }
    dates_by_sensor = {
        "sentinel": sorted({r["date"] for r in scene_records if r["sensor"] == "sentinel" and r["date"]}),
        "landsat": sorted({r["date"] for r in scene_records if r["sensor"] == "landsat" and r["date"]}),
    }
    all_dates = sorted({r["date"] for r in scene_records if r["date"]})
    below_80 = sorted(
        (
            {
                "date": r["date"],
                "sensor": r["sensor"],
                "usable_pct": r["usable_pct"],
            }
            for r in scene_records
            if r["usable_fraction"] < 0.80
        ),
        key=lambda r: (r["date"], r["sensor"]),
    )
    partial = [r for r in scene_records if r["usable_fraction"] < 0.9999]
    lowest = min(scene_records, key=lambda r: (r["usable_fraction"], r["date"]), default=None)
    return {
        "year": int(year),
        "scene_count": len(scene_records),
        "scene_counts_by_sensor": by_sensor,
        "dates_by_sensor": dates_by_sensor,
        "date_range": [all_dates[0], all_dates[-1]] if all_dates else None,
        "all_scene_dates": all_dates,
        "inside_field_cells": inside_n,
        "halo_cells_excluded": halo_n,
        "usable_observations_per_pixel": {
            "min": min_obs,
            "median": median_obs,
            "max": max_obs,
        },
        "scenes_below_80pct_usable_field_coverage": below_80,
        "partial_footprint_scene_count": len(partial),
        "lowest_usable_scene": (
            {
                "date": lowest["date"],
                "sensor": lowest["sensor"],
                "usable_pct": lowest["usable_pct"],
            }
            if lowest is not None
            else None
        ),
        "cloud_mask_note": GREENNESS_CLOUD_MASK_NOTE,
        "processing_note": GREENNESS_PROCESSING_NOTE,
        "clipping_mask": "center-in-field cells (all_touched=False); halo excluded",
    }


def _build_greenness_layer(
    field_dir: Path,
    field_geom_4326: Any,
    pipeline_root: Path,
    years: tuple[int, int],
) -> dict[str, Any]:
    layers: dict[str, Any] = {
        "available": False,
        "label": "Annual greenness composite maps",
        "scale_min": NDVI_PREVIEW_VMIN,
        "scale_max": NDVI_PREVIEW_VMAX,
        "scale_note": "Same color scale for both years: lighter = less green, darker = greener.",
        "clipping_note": (
            "Each annual composite map is clipped to the field boundary with the field outline "
            "overlaid. Edge pixels and uneven scene observations can still affect the map; use it "
            "to prompt field questions, not to identify problem areas or causes."
        ),
        "comparison_note": (
            "These maps are existing per-field annual composite rasters shown as visual context. "
            "They are separate from the individual matched-scene rasters used to calculate the "
            "matched-pair NDVI comparison."
        ),
        "years": {},
        "missing": [],
    }
    for year in years:
        path = field_dir / "derived" / "features" / f"ndvi_year_{year}_composite.tif"
        if not path.is_file():
            layers["missing"].append(f"{year} greenness map missing")
            continue
        try:
            with rasterio.open(path) as dataset:
                masked = dataset.read(1, masked=True)
                data = np.asarray(masked.filled(np.nan), dtype=float)
                valid = np.isfinite(data) & (data >= -1.0) & (data <= 1.0)
                geom = shape(transform_geom("EPSG:4326", dataset.crs, field_geom_4326.__geo_interface__))
                inside = geometry_mask(
                    [geom.__geo_interface__],
                    out_shape=(dataset.height, dataset.width),
                    transform=dataset.transform,
                    invert=True,
                    all_touched=False,
                )
                clipped_valid = valid & inside
                if not clipped_valid.any() or not inside.any():
                    layers["missing"].append(f"{year} greenness map has no valid cells inside the field")
                    continue
                ys, xs = np.where(inside)
                y0 = max(0, int(ys.min()) - 1)
                y1 = min(dataset.height, int(ys.max()) + 2)
                x0 = max(0, int(xs.min()) - 1)
                x1 = min(dataset.width, int(xs.max()) + 2)
                crop = data[y0:y1, x0:x1]
                clip_mask = clipped_valid[y0:y1, x0:x1]
                norm = np.clip(
                    (np.nan_to_num(crop, nan=NDVI_PREVIEW_VMIN) - NDVI_PREVIEW_VMIN)
                    / (NDVI_PREVIEW_VMAX - NDVI_PREVIEW_VMIN),
                    0.0,
                    1.0,
                )
                rgb = _preview_color_ramp(norm, NDVI_PALETTE)
                rgba = np.zeros(rgb.shape[:2] + (4,), dtype=np.uint8)
                rgba[..., :3] = rgb
                rgba[..., 3] = np.where(clip_mask, 255, 0)
                image = Image.fromarray(rgba, "RGBA")
                orig_w = x1 - x0
                orig_h = y1 - y0
                image.thumbnail((200, 200), Image.Resampling.LANCZOS)
                out_w, out_h = image.size
                outline_path = _pixel_path_from_geometry(
                    field_geom_4326,
                    dataset.transform,
                    dataset.crs,
                    x0,
                    y0,
                    orig_w,
                    orig_h,
                    out_w,
                    out_h,
                )
                buf = io.BytesIO()
                image.save(buf, format="PNG", optimize=True)
                observations = _greenness_observation_metadata(
                    field_dir,
                    pipeline_root,
                    year,
                    field_geom_4326,
                    path,
                )
                layers["years"][str(year)] = {
                    "available": True,
                    "image": _png_data_uri(buf.getvalue()),
                    "width": image.width,
                    "height": image.height,
                    "source_path": str(path),
                    "sha256": sha256_file(path),
                    "outline_path": outline_path,
                    "clipped_to_field_boundary": True,
                    "observations": observations,
                }
        except Exception as exc:  # pragma: no cover - defensive fallback
            layers["missing"].append(f"{year} greenness map unavailable: {exc}")
    layers["available"] = all(
        layers["years"].get(str(year), {}).get("available") for year in years
    )
    return layers


def _soil_component_lookup(full_csv: Path) -> dict[str, dict[str, Any]]:
    """Return the dominant component name, comppct_r and drainagecl per map unit.

    Reads only the non-legacy component/horizon table (``ssurgo_full.csv``);
    the legacy summary is never opened here.
    """
    lookup: dict[str, tuple[float, str, float, str | None]] = {}
    if not full_csv.is_file():
        return {}
    try:
        with full_csv.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
    except OSError:
        return {}
    for row in rows:
        mukey = (row.get("mukey") or "").strip()
        component = (row.get("compname") or "").strip()
        if not mukey or not component:
            continue
        try:
            pct = float((row.get("comppct_r") or "0").strip() or 0)
        except ValueError:
            pct = 0.0
        drainagecl = (row.get("drainagecl") or "").strip() or None
        current = lookup.get(mukey)
        if current is None or pct > current[0]:
            lookup[mukey] = (pct, component, pct, drainagecl)
        elif pct == current[0] and current[3] is None and drainagecl:
            # Keep the same dominant component but fill a missing class from the same row set.
            lookup[mukey] = (pct, component, pct, drainagecl)
    return {
        mukey: {
            "component": item[1],
            "comppct_r": round(item[2], 1),
            "drainagecl": item[3],
        }
        for mukey, item in lookup.items()
    }


def _finite_number(value: Any) -> float | None:
    text = str(value).strip() if value is not None else ""
    if not text:
        return None
    try:
        number = float(text)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


SURFACE_HORIZON_COLUMNS = (
    "om_r",
    "ph1to1h2o_r",
    "cec7_r",
    "awc_r",
    "claytotal_r",
    "sandtotal_r",
    "silttotal_r",
    "dbthirdbar_r",
    "ksat_cm_hr",
)

SOIL_CONTEXT_SPECS = (
    {
        "id": "soil_cec7",
        "column": "cec7_r",
        "label": "CEC at pH 7",
        "unit": "cmol(+)/kg",
        "digits": 1,
        "role": "context",
    },
    {
        "id": "soil_awc",
        "column": "awc_r",
        "label": "Available water capacity",
        "unit": "cm/cm",
        "digits": 2,
        "role": "context",
    },
    {
        "id": "soil_clay_pct",
        "column": "claytotal_r",
        "label": "Clay",
        "unit": "%",
        "digits": 1,
        "role": "texture",
    },
    {
        "id": "soil_sand_pct",
        "column": "sandtotal_r",
        "label": "Sand",
        "unit": "%",
        "digits": 1,
        "role": "texture",
    },
    {
        "id": "soil_silt_pct",
        "column": "silttotal_r",
        "label": "Silt",
        "unit": "%",
        "digits": 1,
        "role": "texture",
    },
    {
        "id": "soil_bulk_density_g_cm3",
        "column": "dbthirdbar_r",
        "label": "Bulk density (1/3 bar)",
        "unit": "g/cm³",
        "digits": 2,
        "role": "context",
    },
    {
        "id": "soil_ksat_cm_hr",
        "column": "ksat_cm_hr",
        "label": "Saturated hydraulic conductivity",
        "unit": "cm/hr",
        "digits": 2,
        "role": "context",
    },
)
SOIL_CONTEXT_IDS = tuple(spec["id"] for spec in SOIL_CONTEXT_SPECS)
SOIL_TEXTURE_IDS = tuple(spec["id"] for spec in SOIL_CONTEXT_SPECS if spec["role"] == "texture")


def _soil_surface_lookup(full_csv: Path) -> dict[tuple[str, str], dict[str, Any]]:
    """Return the shallowest horizon values per component from ssurgo_full.csv.

    Reads the non-legacy ``ssurgo_full.csv`` only. The legacy summary is never
    opened, parsed or displayed.
    """
    lookup: dict[tuple[str, str], dict[str, Any]] = {}
    if not full_csv.is_file():
        return {}
    try:
        with full_csv.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
    except OSError:
        return {}
    for row in rows:
        mukey = (row.get("mukey") or "").strip()
        component = (row.get("compname") or "").strip()
        depth_top = _finite_number(row.get("hzdept_r"))
        if not mukey or not component or depth_top is None:
            continue
        values = {column: _finite_number(row.get(column)) for column in SURFACE_HORIZON_COLUMNS}
        if all(value is None for value in values.values()):
            continue
        depth_bottom = _finite_number(row.get("hzdepb_r"))
        candidate = {
            "hzdept_r": depth_top,
            "hzdepb_r": depth_bottom,
            **values,
        }
        key = (mukey, component)
        current = lookup.get(key)
        if current is None or depth_top < current["hzdept_r"]:
            lookup[key] = candidate
        elif depth_top == current["hzdept_r"]:
            # Prefer a row that fills missing values at the same shallowest depth.
            for column, value in values.items():
                if current.get(column) is None and value is not None:
                    current[column] = value
            if current.get("hzdepb_r") is None and depth_bottom is not None:
                current["hzdepb_r"] = depth_bottom
    return lookup


def _soil_surface_indicators(
    full_csv: Path,
    component_lookup: dict[str, dict[str, Any]],
    area_by_mukey: dict[str, float],
) -> dict[str, Any]:
    """Area-weighted surface-horizon SSURGO indicators for one field.

    The weight for each map unit is its clipped polygon area inside the field
    boundary; its dominant component (highest comppct_r) supplies the shallowest
    horizon values. These are soil-survey estimates, not field soil tests.
    """
    surface_lookup = _soil_surface_lookup(full_csv)
    total_mapped_area = sum(area for area in area_by_mukey.values() if area > 0)
    weighted_sums = {column: 0.0 for column in SURFACE_HORIZON_COLUMNS}
    weighted_areas = {column: 0.0 for column in SURFACE_HORIZON_COLUMNS}
    both_area = 0.0
    depths_bottom: list[float] = []
    used_mukeys: list[str] = []
    for mukey, area in sorted(area_by_mukey.items()):
        if area <= 0:
            continue
        component = ((component_lookup.get(mukey) or {}).get("component") or "").strip()
        values = surface_lookup.get((mukey, component))
        if not values:
            continue
        has_value = False
        for column in SURFACE_HORIZON_COLUMNS:
            value = values.get(column)
            if value is not None:
                weighted_sums[column] += area * float(value)
                weighted_areas[column] += area
                has_value = True
        if has_value:
            used_mukeys.append(mukey)
        if values.get("om_r") is not None and values.get("ph1to1h2o_r") is not None:
            both_area += area
        if values.get("hzdepb_r") is not None:
            depths_bottom.append(float(values["hzdepb_r"]))

    def weighted_mean(column: str) -> float | None:
        area = weighted_areas[column]
        return weighted_sums[column] / area if area > 0 else None

    def coverage_pct(column: str) -> float | None:
        area = weighted_areas[column]
        return 100.0 * area / total_mapped_area if total_mapped_area > 0 else None

    om_pct = weighted_mean("om_r")
    ph_water = weighted_mean("ph1to1h2o_r")
    both_coverage = 100.0 * both_area / total_mapped_area if total_mapped_area > 0 else None
    context_indicators: dict[str, dict[str, Any]] = {}
    for spec in SOIL_CONTEXT_SPECS:
        column = spec["column"]
        value = weighted_mean(column)
        context_indicators[spec["id"]] = {
            "id": spec["id"],
            "label": spec["label"],
            "value": round(value, spec["digits"]) if value is not None else None,
            "unit": spec["unit"],
            "source_column": column,
            "area_coverage_pct": round(coverage_pct(column), 2) if coverage_pct(column) is not None else None,
            "definition": (
                "Area-weighted mean of the shallowest horizon for the dominant component "
                "of each mapped SSURGO map unit, weighted by clipped map-unit polygon area "
                "inside the field boundary."
            ),
        }
    return {
        "available": om_pct is not None and ph_water is not None,
        "surface_organic_matter_pct": round(om_pct, 2) if om_pct is not None else None,
        "surface_ph_water": round(ph_water, 2) if ph_water is not None else None,
        "organic_matter_source_column": "om_r",
        "ph_source_column": "ph1to1h2o_r",
        "organic_matter_unit": "percent",
        "ph_unit": "pH units, 1:1 water",
        "definition": (
            "Area-weighted mean of the shallowest (surface) horizon for the dominant "
            "component of each mapped SSURGO map unit, weighted by clipped map-unit "
            "polygon area inside the field boundary."
        ),
        "surface_horizon_bottom_cm_min": round(min(depths_bottom), 1) if depths_bottom else None,
        "surface_horizon_bottom_cm_max": round(max(depths_bottom), 1) if depths_bottom else None,
        "data_coverage_pct_of_mapped_area": round(both_coverage, 2) if both_coverage is not None else None,
        "map_units_with_surface_data": len(used_mukeys),
        "map_units_in_layer": len(area_by_mukey),
        "context_indicators": context_indicators,
        "texture_ids": list(SOIL_TEXTURE_IDS),
        "context_note": (
            "Additional SSURGO surface-horizon survey estimates: farm-median benchmark only, "
            "no target set. Not field soil tests or management thresholds."
        ),
        "caveat": (
            "SSURGO soil-survey estimate, not a field soil test; the legacy "
            "ssurgo_summary.csv is never parsed or displayed. Descriptive context only, "
            "not a yield, management or causal interpretation."
        ),
    }

def _geometry_polygons(geom: Any) -> list[Any]:
    if geom is None or geom.is_empty:
        return []
    if geom.geom_type == "Polygon":
        return [geom]
    if geom.geom_type == "MultiPolygon":
        return list(geom.geoms)
    if hasattr(geom, "geoms"):
        result: list[Any] = []
        for part in geom.geoms:
            result.extend(_geometry_polygons(part))
        return result
    return []


def _build_soil_layer(
    soil_record: dict[str, Any],
    field_geom_5070: Any,
) -> dict[str, Any]:
    source_kind = soil_record.get("source_kind")
    label = (
        "Validated read-only soil map"
        if source_kind == "staged_not_promoted"
        else "Existing soil map — not validation-gated"
    )
    result: dict[str, Any] = {
        "available": False,
        "label": label,
        "source_kind": source_kind,
        "legend": [],
        "missing": [],
        "note": (
            "Dominant mapped component names come from the non-legacy soil table; no soil-test, "
            "yield or management interpretation is made."
        ),
        "largest_single_map_unit_note": (
            "Share of the field boundary covered by the single largest SSURGO mukey map-unit "
            "polygon group (denominator = field boundary area). The dominant component name and "
            "comppct_r are descriptive labels from the non-legacy soil table; no official muname "
            "is available."
        ),
        "legacy_note": "Legacy soil summary withheld (not parsed or displayed).",
        "surface_indicators": {
            "available": False,
            "surface_organic_matter_pct": None,
            "surface_ph_water": None,
            "context_indicators": {},
            "texture_ids": list(SOIL_TEXTURE_IDS),
        },
        "drainage": {
            "available": False,
            "label": DRAINAGE_VIEW_LABEL,
            "source_column": "drainagecl",
            "source_table": "ssurgo_full.csv",
            "legend": [],
            "palette": [
                {"name": name, "color": DRAINAGE_PALETTE[name]} for name in DRAINAGE_ORDER
            ],
            "missing": [],
        },
    }
    package_path = soil_record.get("package_path")
    if not soil_record.get("available") or not package_path:
        result["missing"].append("soil package unavailable")
        return result
    package_dir = Path(package_path)
    geojson_path = package_dir / "ssurgo_soil_types.geojson"
    full_csv = package_dir / "ssurgo_full.csv"
    if not geojson_path.is_file() or not full_csv.is_file():
        result["missing"].append("soil map or component table missing")
        return result
    try:
        soil_gdf = gpd.read_file(geojson_path)
        if soil_gdf.crs is None:
            soil_gdf = soil_gdf.set_crs("EPSG:4326")
        soil_proj = soil_gdf.to_crs("EPSG:5070")
        component_lookup = _soil_component_lookup(full_csv)
        table_mukeys = set(component_lookup)
        records: list[tuple[str, str, Any, float]] = []
        area_by_component: dict[str, float] = defaultdict(float)
        area_by_drainage: dict[str, float] = defaultdict(float)
        area_by_mukey: dict[str, float] = defaultdict(float)
        polygon_count_by_mukey: dict[str, int] = defaultdict(int)
        clipped_geoms: list[Any] = []
        raw_area_total = 0.0
        map_units: set[str] = set()
        blank_mukeys = 0
        for _, row in soil_proj.iterrows():
            geom = row.geometry
            if geom is None or geom.is_empty:
                continue
            if not geom.is_valid:
                try:
                    geom = geom.buffer(0)
                except Exception:
                    continue
            if geom.is_empty:
                continue
            raw_mukey = str(row.get("mukey") or "").strip()
            if not raw_mukey:
                blank_mukeys += 1
            mukey = raw_mukey or "unknown"
            component_info = component_lookup.get(mukey)
            component = component_info["component"] if component_info else f"Map unit {mukey}"
            drainage = (component_info or {}).get("drainagecl") or "Not reported"
            map_units.add(mukey)
            raw_area_total += float(geom.area)
            try:
                clipped = geom.intersection(field_geom_5070)
            except Exception:
                clipped = geom
            area = float(clipped.area) if clipped is not None and not clipped.is_empty else 0.0
            records.append((component, drainage, geom, area))
            if area > 0:
                area_by_component[component] += area
                area_by_drainage[drainage] += area
                area_by_mukey[mukey] += area
                polygon_count_by_mukey[mukey] += 1
                if clipped is not None and not clipped.is_empty:
                    clipped_geoms.append(clipped)
        if not records:
            result["missing"].append("soil map has no polygon features")
            return result
        result["surface_indicators"] = _soil_surface_indicators(
            full_csv, component_lookup, area_by_mukey
        )
        ranked = sorted(area_by_component.items(), key=lambda item: (-item[1], item[0]))
        color_by_component = {
            component: SOIL_PALETTE[index] if index < len(SOIL_PALETTE) else SOIL_OTHER_COLOR
            for index, (component, _area) in enumerate(ranked)
        }
        total_area = sum(area_by_component.values())
        result["legend"] = [
            {
                "component": component,
                "share_pct": round(100.0 * area / total_area, 1) if total_area else None,
                "color": color_by_component.get(component, SOIL_OTHER_COLOR),
            }
            for component, area in ranked[:4]
        ]
        result["n_soil_types"] = len(ranked)
        result["n_map_units"] = len(map_units)

        drainage_present = [name for name in DRAINAGE_ORDER if area_by_drainage.get(name, 0.0) > 0]
        drainage_extra = sorted(
            name for name, area in area_by_drainage.items()
            if area > 0 and name not in DRAINAGE_ORDER
        )
        drainage_classes = drainage_present + drainage_extra
        drainage_color_by_class = {
            name: DRAINAGE_PALETTE.get(name, DRAINAGE_OTHER_COLOR) for name in drainage_classes
        }
        total_drainage_area = sum(area_by_drainage.values()) or total_area
        result["drainage"].update({
            "available": bool(drainage_classes),
            "legend": [
                {
                    "name": name,
                    "share_pct": round(100.0 * area_by_drainage[name] / total_drainage_area, 1)
                    if total_drainage_area else None,
                    "color": drainage_color_by_class[name],
                }
                for name in drainage_classes
            ],
            "n_classes": len(drainage_classes),
            "rule": (
                "Each map-unit polygon inherits the drainage class (drainagecl from "
                "ssurgo_full.csv) of the same mukey dominant component (highest comppct_r)."
            ),
            "note": (
                "SSURGO-reported drainage class for the dominant mapped component. "
                "Descriptive soil-survey attribute only; not measured leaching risk, "
                "permeability, field performance or a field ranking."
            ),
        })
        if not drainage_classes:
            result["drainage"]["missing"].append("drainage class information missing")

        field_area = float(field_geom_5070.area)
        if area_by_mukey and field_area > 0:
            top_mukey, top_area = sorted(
                area_by_mukey.items(), key=lambda item: (-item[1], item[0])
            )[0]
            top_info = component_lookup.get(top_mukey) or {}
            top_component = top_info.get("component") or f"Map unit {top_mukey}"
            top_share = round(100.0 * top_area / field_area, 2)
            result["largest_single_map_unit"] = {
                "mukey": top_mukey,
                "dominant_component": top_component,
                "comppct_r": top_info.get("comppct_r"),
                "clipped_area_ha": round(top_area / 10000.0, 4),
                "field_boundary_area_ha": round(field_area / 10000.0, 4),
                "share_of_field_pct": top_share,
                "polygon_count": int(polygon_count_by_mukey.get(top_mukey, 0)),
                "definition": (
                    "Share of field boundary covered by the single largest SSURGO mukey "
                    "map-unit polygon group; denominator = field boundary area."
                ),
                "component_label_note": (
                    "Dominant component name and comppct_r come from the non-legacy soil table; "
                    "no official muname is available."
                ),
            }
            top_legend_component, top_legend_area = ranked[0]
            top_legend_share = round(100.0 * top_legend_area / total_area, 1) if total_area else None
            result["legend_comparison"] = {
                "aggregated_by": "dominant component name",
                "top_component": top_legend_component,
                "top_component_share_pct": top_legend_share,
                "largest_single_map_unit_share_pct": top_share,
                "differs_from_aggregated_legend": bool(
                    top_legend_component != top_component
                    or (
                        top_legend_share is not None
                        and abs(float(top_legend_share) - top_share) > 0.05
                    )
                ),
            }
        else:
            result["largest_single_map_unit"] = None
            result["legend_comparison"] = None

        try:
            covered_area = float(union_all(clipped_geoms).area) if clipped_geoms else 0.0
        except Exception:
            covered_area = float(sum(area_by_mukey.values()))
        sum_clipped_area = float(sum(area_by_mukey.values()))
        coverage_pct = round(100.0 * covered_area / field_area, 4) if field_area > 0 else None
        gap_area = max(0.0, field_area - covered_area)
        result["coverage_check"] = {
            "field_boundary_area_ha": round(field_area / 10000.0, 4),
            "mapped_area_ha": round(covered_area / 10000.0, 4),
            "coverage_pct_of_field": coverage_pct,
            "gap_ha": round(gap_area / 10000.0, 4),
            "gap_pct_of_field": round(100.0 - coverage_pct, 4) if coverage_pct is not None else None,
            "outside_field_area_m2": round(max(0.0, raw_area_total - covered_area), 2),
            "overlap_excess_m2": round(max(0.0, sum_clipped_area - covered_area), 2),
            "missing_mukey_joins": sorted(map_units - table_mukeys),
            "extra_table_mukeys": sorted(table_mukeys - map_units),
            "blank_mukeys": blank_mukeys,
            "polygon_features_used": len(records),
            "unique_polygon_mukeys": len(map_units),
        }
        minx, miny, maxx, maxy = field_geom_5070.bounds
        width_m = max(maxx - minx, 1e-9)
        height_m = max(maxy - miny, 1e-9)
        max_dim = 180
        if width_m >= height_m:
            width_px = max_dim
            height_px = max(80, int(round(max_dim * height_m / width_m)))
        else:
            height_px = max_dim
            width_px = max(80, int(round(max_dim * width_m / height_m)))
        pad = 6.0
        scale = min((width_px - 2 * pad) / width_m, (height_px - 2 * pad) / height_m)
        off_x = (width_px - width_m * scale) / 2.0
        off_y = (height_px - height_m * scale) / 2.0

        def to_px(x: float, y: float) -> tuple[float, float]:
            return (off_x + (x - minx) * scale, height_px - off_y - (y - miny) * scale)

        image = Image.new("RGBA", (width_px, height_px), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        for component, _drainage, geom, _area in records:
            color = color_by_component.get(component, SOIL_OTHER_COLOR)
            for polygon in _geometry_polygons(geom):
                exterior = [to_px(x, y) for x, y in polygon.exterior.coords]
                if len(exterior) >= 3:
                    draw.polygon(exterior, fill=color)
                for interior in polygon.interiors:
                    hole = [to_px(x, y) for x, y in interior.coords]
                    if len(hole) >= 3:
                        draw.polygon(hole, fill=(0, 0, 0, 0))
        mask = Image.new("L", (width_px, height_px), 0)
        mask_draw = ImageDraw.Draw(mask)
        for polygon in _geometry_polygons(field_geom_5070):
            exterior = [to_px(x, y) for x, y in polygon.exterior.coords]
            if len(exterior) >= 3:
                mask_draw.polygon(exterior, fill=255)
            for interior in polygon.interiors:
                hole = [to_px(x, y) for x, y in interior.coords]
                if len(hole) >= 3:
                    mask_draw.polygon(hole, fill=0)
        arr = np.array(image)
        arr[..., 3] = np.minimum(arr[..., 3], np.array(mask))
        image = Image.fromarray(arr, "RGBA")
        outline_draw = ImageDraw.Draw(image)
        for polygon in _geometry_polygons(field_geom_5070):
            exterior = [to_px(x, y) for x, y in polygon.exterior.coords]
            if len(exterior) >= 3:
                outline_draw.line(exterior + [exterior[0]], fill=(15, 23, 42, 230), width=2)
        buf = io.BytesIO()
        image.save(buf, format="PNG", optimize=True)
        result.update({
            "available": True,
            "image": _png_data_uri(buf.getvalue()),
            "width": width_px,
            "height": height_px,
            "source_path": str(geojson_path),
            "sha256": sha256_file(geojson_path),
        })

        if drainage_classes:
            drainage_image = Image.new("RGBA", (width_px, height_px), (0, 0, 0, 0))
            drainage_draw = ImageDraw.Draw(drainage_image)
            for _component, drainage, geom, _area in records:
                drainage_color = drainage_color_by_class.get(drainage, DRAINAGE_OTHER_COLOR)
                for polygon in _geometry_polygons(geom):
                    exterior = [to_px(x, y) for x, y in polygon.exterior.coords]
                    if len(exterior) >= 3:
                        drainage_draw.polygon(exterior, fill=drainage_color)
                    for interior in polygon.interiors:
                        hole = [to_px(x, y) for x, y in interior.coords]
                        if len(hole) >= 3:
                            drainage_draw.polygon(hole, fill=(0, 0, 0, 0))
            drainage_mask = Image.new("L", (width_px, height_px), 0)
            drainage_mask_draw = ImageDraw.Draw(drainage_mask)
            for polygon in _geometry_polygons(field_geom_5070):
                exterior = [to_px(x, y) for x, y in polygon.exterior.coords]
                if len(exterior) >= 3:
                    drainage_mask_draw.polygon(exterior, fill=255)
                for interior in polygon.interiors:
                    hole = [to_px(x, y) for x, y in interior.coords]
                    if len(hole) >= 3:
                        drainage_mask_draw.polygon(hole, fill=0)
            drainage_arr = np.array(drainage_image)
            drainage_arr[..., 3] = np.minimum(drainage_arr[..., 3], np.array(drainage_mask))
            drainage_image = Image.fromarray(drainage_arr, "RGBA")
            drainage_outline_draw = ImageDraw.Draw(drainage_image)
            for polygon in _geometry_polygons(field_geom_5070):
                exterior = [to_px(x, y) for x, y in polygon.exterior.coords]
                if len(exterior) >= 3:
                    drainage_outline_draw.line(
                        exterior + [exterior[0]], fill=(15, 23, 42, 230), width=2
                    )
            drainage_buf = io.BytesIO()
            drainage_image.save(drainage_buf, format="PNG", optimize=True)
            result["drainage"].update({
                "available": True,
                "image": _png_data_uri(drainage_buf.getvalue()),
                "width": width_px,
                "height": height_px,
            })
        else:
            result["drainage"]["available"] = False
    except Exception as exc:  # pragma: no cover - defensive fallback
        result["missing"].append(f"soil map unavailable: {exc}")
    return result


def _build_terrain_layer(field_dir: Path, terrain_record: dict[str, Any]) -> dict[str, Any]:
    preview_path = field_dir / "derived" / "terrain" / "previews" / "slope_percent.png"
    fallback = bool(terrain_record.get("fallback"))
    label = (
        "Coarse fallback terrain model (Copernicus GLO-30 DSM)"
        if fallback
        else "1 m terrain model (USGS 3DEP)"
    )
    result: dict[str, Any] = {
        "available": False,
        "label": label,
        "fallback": fallback,
        "missing": [],
        "warning": (
            "Coarse fallback terrain model — not directly comparable to the 1 m fields. "
            "A DSM can include vegetation or buildings, so do not compare slope or elevation "
            "directly with the other fields."
            if fallback
            else None
        ),
        "note": terrain_record.get("comparability_note"),
        "slope_p50_pct": terrain_record.get("slope_p50_pct"),
        "slope_p95_pct": terrain_record.get("slope_p95_pct"),
        "elevation_range_m": terrain_record.get("elevation_range_m"),
    }
    if not preview_path.is_file():
        result["missing"].append("terrain preview image missing")
        return result
    try:
        with Image.open(preview_path) as source:
            image = source.convert("RGB")
        image.thumbnail((240, 240), Image.Resampling.LANCZOS)
        image = image.quantize(colors=32, method=Image.Quantize.MEDIANCUT)
        buf = io.BytesIO()
        image.save(buf, format="PNG", optimize=True)
        result.update({
            "available": True,
            "image": _png_data_uri(buf.getvalue()),
            "width": image.width,
            "height": image.height,
            "source_path": str(preview_path),
            "sha256": sha256_file(preview_path),
        })
    except Exception as exc:  # pragma: no cover - defensive fallback
        result["missing"].append(f"terrain preview unavailable: {exc}")
    return result


def build_field_layers(
    field_id: str,
    field_dir: Path,
    soil_record: dict[str, Any],
    field_geom_4326: Any,
    field_geom_5070: Any,
    terrain_record: dict[str, Any],
    pipeline_root: Path,
    years: tuple[int, int],
) -> dict[str, Any]:
    return {
        "greenness": _build_greenness_layer(
            field_dir, field_geom_4326, pipeline_root, years
        ),
        "soil": _build_soil_layer(soil_record, field_geom_5070),
        "terrain": _build_terrain_layer(field_dir, terrain_record),
    }


def build_map_data(boundaries: gpd.GeoDataFrame) -> dict[str, Any]:
    map_gdf = boundaries.to_crs(boundaries.estimate_utm_crs())
    width_px = 760
    height_px = 660
    margin = 48
    minx, miny, maxx, maxy = [float(v) for v in map_gdf.total_bounds]
    span_x = max(maxx - minx, 1e-9)
    span_y = max(maxy - miny, 1e-9)
    scale = min((width_px - 2 * margin) / span_x, (height_px - 2 * margin) / span_y)
    offset_x = (width_px - span_x * scale) / 2.0
    offset_y = (height_px - span_y * scale) / 2.0

    def project(x: float, y: float) -> list[float]:
        px = offset_x + (x - minx) * scale
        py = height_px - offset_y - (y - miny) * scale
        return [round(px, 2), round(py, 2)]

    map_fields: list[dict[str, Any]] = []
    for _, row in map_gdf.sort_values("field_id").iterrows():
        geom = row.geometry
        rings: list[list[list[float]]] = []
        polygons = list(geom.geoms) if geom.geom_type == "MultiPolygon" else [geom]
        for polygon in polygons:
            if polygon.is_empty:
                continue
            coords = list(polygon.exterior.coords)
            if len(coords) > 1 and coords[0] == coords[-1]:
                coords = coords[:-1]
            rings.append([project(x, y) for x, y in coords])
        centroid = geom.centroid
        map_fields.append({
            "field_id": row["field_id"],
            "rings": rings,
            "centroid": project(centroid.x, centroid.y),
        })

    # Choose a readable scale bar around 90 px long.
    candidate_metres = [250, 500, 1000, 2000, 5000, 10000]
    best = min(candidate_metres, key=lambda m: abs(m * scale - 92.0))
    return {
        "width": width_px,
        "height": height_px,
        "crs": str(map_gdf.crs),
        "bounds_m": {"minx": minx, "miny": miny, "maxx": maxx, "maxy": maxy},
        "scale_bar": {
            "metres": best,
            "pixels": round(best * scale, 2),
            "label": f"{best // 1000} km" if best >= 1000 else f"{best} m",
        },
        "fields": map_fields,
    }


def collect_protected_files(data_root: Path, grower: str, farm: str) -> list[Path]:
    files: set[Path] = set()

    def add_file(path: Path) -> None:
        if path.is_file():
            files.add(path.resolve())

    def add_tree(path: Path) -> None:
        if path.is_dir():
            for item in path.rglob("*"):
                if item.is_file():
                    files.add(item.resolve())

    add_tree(data_root / "data-pipeline" / "final-project" / "trial")
    add_tree(data_root / "data-pipeline" / "final-project" / "staging" / grower)
    farm_dir = data_root / "data-pipeline" / "growers" / grower / "farms" / farm
    add_file(farm_dir / "boundary" / "field_boundaries.geojson")
    add_tree(farm_dir / "derived" / "tables")
    add_tree(farm_dir / "derived" / "reports")
    fields_dir = farm_dir / "fields"
    if fields_dir.is_dir():
        for field_dir in sorted(p for p in fields_dir.iterdir() if p.is_dir()):
            add_tree(field_dir / "boundary")
            add_tree(field_dir / "soil")
            add_tree(field_dir / "weather")
            add_file(field_dir / "terrain" / "dem" / "dem_source_reference.json")
            add_file(field_dir / "derived" / "tables" / "dem_terrain_summary.json")
            add_tree(field_dir / "derived" / "features")
            add_file(field_dir / "derived" / "terrain" / "previews" / "slope_percent.png")
    return sorted(files)


def snapshot_files(files: list[Path]) -> dict[str, str]:
    return {str(path): sha256_file(path) for path in files if path.is_file()}


def clean_text(value: Any) -> str | None:
    """Return a stripped string, treating blank/NaN values as missing."""
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    text = str(value).strip()
    return text or None


def strip_private_keys(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: strip_private_keys(v) for k, v in obj.items() if not k.startswith("_")}
    if isinstance(obj, list):
        return [strip_private_keys(v) for v in obj]
    return obj


DIAGNOSTICS_TARGETS_DEFAULT = SCRIPT_DIR / "diagnostics_targets.json"
DIAGNOSTIC_INDICATOR_IDS = (
    "surface_organic_matter_pct",
    "surface_ph_water",
    "weather_precip_mm",
    "weather_gdd_base10",
)
DIAGNOSTIC_SCOPE = ["soil", "weather"]


def _nice_scale_max(value: float) -> float:
    """Return a readable upper visual scale bound for a positive value."""
    if not math.isfinite(value) or value <= 0:
        return 1.0
    magnitude = 10 ** math.floor(math.log10(value))
    for multiplier in (1.0, 1.2, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0, 8.0, 10.0):
        candidate = multiplier * magnitude
        if candidate + 1e-12 >= value:
            return round(candidate, 6)
    return round(10.0 * magnitude, 6)


def _benchmark_context_phrase(status: str) -> str:
    return {
        "above_median": "above the farm median",
        "below_median": "below the farm median",
        "at_median": "at the farm median",
        "above_average": "above the shared-series five-year average",
        "below_average": "below the shared-series five-year average",
        "at_average": "at the shared-series five-year average",
        "not_compared": "not compared with the farm benchmark",
    }.get(status, "compared with the farm benchmark")


def _diagnostic_context_sentence(
    indicator_id: str,
    label: str,
    benchmark_status: str,
    target_status: str,
) -> str:
    """Short, cautious management-context sentence; descriptive, not prescriptive."""
    bench = _benchmark_context_phrase(benchmark_status)
    if indicator_id == "surface_organic_matter_pct":
        target = {
            "meets_target": "at or above the 4.6% interpretation reference",
            "below_target": "below the 4.6% interpretation reference",
        }.get(target_status, "not compared with a target")
        return (
            f"Surface organic matter is {bench} and {target}. Treat this SSURGO "
            "surface-horizon estimate as a prompt to confirm with field soil tests, "
            "not as a diagnosis or management prescription."
        )
    if indicator_id == "surface_ph_water":
        target = {
            "meets_target": "at or above the 6.0 sufficiency reference",
            "below_target": "below the 6.0 sufficiency reference",
        }.get(target_status, "not compared with a target")
        return (
            f"Surface pH is {bench} and {target}. Confirm with a field soil test before "
            "lime decisions; this SSURGO estimate is not a management prescription."
        )
    if indicator_id == "weather_precip_mm":
        target = {
            "above_normal": "above the 1991–2020 same-grid normal",
            "below_normal": "below the 1991–2020 same-grid normal",
            "at_normal": "at the 1991–2020 same-grid normal",
        }.get(target_status, "not compared with a climate normal")
        return (
            f"April–September precipitation is {bench} and {target}. Seasonal grid-cell "
            "totals do not show shorter dry periods between image dates or establish cause."
        )
    if indicator_id == "weather_gdd_base10":
        target = {
            "above_normal": "above the 1991–2020 same-grid normal",
            "below_normal": "below the 1991–2020 same-grid normal",
            "at_normal": "at the 1991–2020 same-grid normal",
        }.get(target_status, "not compared with a climate normal")
        return (
            f"Growing degree-days are {bench} and {target}. Grid-cell weather is context "
            "only and does not establish a cause for greenness differences."
        )
    return (
        f"{label} is {bench}; no target is set. This SSURGO surface-horizon estimate "
        "is context only, not a field soil test."
    )


def load_diagnostics_targets(path: Path, explicit: bool = False) -> tuple[dict[str, Any], dict[str, Any]]:
    """Load optional local diagnostic targets plus provenance metadata.

    A missing default file is allowed and leaves every target as no target set.
    An explicitly supplied file must exist; malformed JSON is always an error.
    """
    meta: dict[str, Any] = {
        "path": str(path),
        "available": False,
        "sha256": None,
        "schema_version": None,
        "description": None,
        "scope": None,
        "notes": [],
    }
    if not path.is_file():
        if explicit:
            raise SystemExit(f"diagnostics targets file not found: {path}")
        return {}, meta
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"invalid diagnostics targets file {path}: {exc}") from exc
    targets = raw.get("targets")
    if not isinstance(targets, dict):
        raise SystemExit(f"diagnostics targets file missing object 'targets': {path}")
    meta.update({
        "available": True,
        "sha256": sha256_file(path),
        "schema_version": raw.get("schema_version"),
        "description": raw.get("description"),
        "scope": raw.get("scope"),
        "notes": raw.get("notes") or [],
    })
    return targets, meta


def _format_indicator_value(value: float | None, digits: int, suffix: str = "") -> str:
    if value is None:
        return "—"
    return f"{float(value):.{digits}f}{suffix}"


def _resolve_diagnostic_target(
    definition: dict[str, Any] | None,
    weather_series: str | None = None,
) -> dict[str, Any] | None:
    if not isinstance(definition, dict):
        return None
    target_type = definition.get("target_type")
    if target_type == "none":
        return None
    value = definition.get("target_value")
    display = definition.get("display")
    if definition.get("by_weather_series"):
        series_item = (definition.get("by_weather_series") or {}).get(str(weather_series or ""))
        if not isinstance(series_item, dict):
            return None
        value = series_item.get("target_value")
        display = series_item.get("display")
    if value is None:
        return None
    return {
        "value": value,
        "operator": definition.get("operator"),
        "unit": definition.get("unit"),
        "display": display,
        "label": definition.get("label"),
        "target_type": target_type,
        "reference_period": definition.get("reference_period"),
        "weather_series": str(weather_series) if definition.get("by_weather_series") else None,
        "source": definition.get("source"),
        "caveat": definition.get("caveat"),
    }


def _diagnostic_target_status(
    value: float | None,
    target: dict[str, Any] | None,
    indicator_id: str,
) -> tuple[str, str]:
    if target is None:
        return "no_target_set", "No target set"
    if value is None:
        return "not_compared", "Not compared"
    target_value = target.get("value")
    if target_value is None:
        return "no_target_set", "No target set"
    target_value = float(target_value)
    if target.get("target_type") == "climate_normal":
        if value > target_value:
            return "above_normal", "Above 30-yr normal"
        if value < target_value:
            return "below_normal", "Below 30-yr normal"
        return "at_normal", "At 30-yr normal"
    operator = target.get("operator") or ">="
    if operator == ">=":
        meets = value >= target_value
    elif operator == ">":
        meets = value > target_value
    elif operator == "<=":
        meets = value <= target_value
    elif operator == "<":
        meets = value < target_value
    else:
        meets = value >= target_value
    if meets:
        return "meets_target", "Meets target"
    return "below_target", "Below target"


def _median_comparison_status(value: float | None, benchmark: float | None) -> tuple[str, str]:
    if value is None or benchmark is None:
        return "not_compared", "Not compared"
    if value > benchmark:
        return "above_median", "Above median"
    if value < benchmark:
        return "below_median", "Below median"
    return "at_median", "At median"


def _average_comparison_status(value: float | None, benchmark: float | None) -> tuple[str, str]:
    if value is None or benchmark is None:
        return "not_compared", "Not compared"
    if value > benchmark:
        return "above_average", "Above 5-yr average"
    if value < benchmark:
        return "below_average", "Below 5-yr average"
    return "at_average", "At 5-yr average"


def build_field_diagnostics(
    fields_output: list[dict[str, Any]],
    weather: dict[str, Any],
    target_defs: dict[str, Any],
    targets_meta: dict[str, Any],
    current_year: int,
) -> dict[str, Any]:
    """Attach soil and weather diagnostics plus descriptive soil context.

    Farm benchmarks use field medians (soil, including soil context) and a
    five-year average within each shared weather series. Targets come from the
    optional local target file; absent targets stay as ``target: null`` with
    ``target_status: "no_target_set"``. Soil context variables are
    farm-median-only and always keep ``target: null`` / ``no_target_set``.
    """
    weather_groups = {g["id"]: g for g in (weather.get("groups") or [])}
    weather_benchmarks: dict[str, dict[str, Any]] = {}
    for gid, group in weather_groups.items():
        seasonal = group.get("seasonal_summary") or {}
        precip_values = [
            float(record["precip_mm"])
            for record in seasonal.values()
            if record.get("precip_mm") is not None
        ]
        gdd_values = [
            float(record["gdd_base10"])
            for record in seasonal.values()
            if record.get("gdd_base10") is not None
        ]
        weather_benchmarks[gid] = {
            "count": min(len(precip_values), len(gdd_values)),
            "field_count": int(group.get("field_count") or len(group.get("fields") or [])),
            "precip_avg": round(sum(precip_values) / len(precip_values), 1) if precip_values else None,
            "gdd_avg": round(sum(gdd_values) / len(gdd_values), 1) if gdd_values else None,
        }

    def surface(field: dict[str, Any]) -> dict[str, Any]:
        return ((((field.get("layers") or {}).get("soil") or {}).get("surface_indicators")) or {})

    om_values = [
        float(ind["surface_organic_matter_pct"])
        for field in fields_output
        for ind in [surface(field)]
        if ind.get("surface_organic_matter_pct") is not None
    ]
    ph_values = [
        float(ind["surface_ph_water"])
        for field in fields_output
        for ind in [surface(field)]
        if ind.get("surface_ph_water") is not None
    ]
    om_median = round(float(statistics.median(om_values)), 2) if om_values else None
    ph_median = round(float(statistics.median(ph_values)), 2) if ph_values else None

    context_values: dict[str, list[float]] = {sid: [] for sid in SOIL_CONTEXT_IDS}
    for field in fields_output:
        context = surface(field).get("context_indicators") or {}
        for spec in SOIL_CONTEXT_SPECS:
            item = context.get(spec["id"]) or {}
            if item.get("value") is not None:
                context_values[spec["id"]].append(float(item["value"]))
    context_medians = {
        spec["id"]: (
            round(float(statistics.median(context_values[spec["id"]])), spec["digits"])
            if context_values[spec["id"]]
            else None
        )
        for spec in SOIL_CONTEXT_SPECS
    }
    context_visual_scales = {
        spec["id"]: {
            "min": 0.0,
            "max": _nice_scale_max(
                max(
                    [context_medians[spec["id"]] or 0.0]
                    + context_values[spec["id"]]
                )
            ),
        }
        for spec in SOIL_CONTEXT_SPECS
    }
    om_visual_scale = {
        "min": 0.0,
        "max": _nice_scale_max(max(om_values + [om_median or 0.0, 4.6, 5.0])),
    }
    ph_visual_scale = {
        "min": min(5.0, math.floor(min(ph_values))) if ph_values else 5.0,
        "max": max(8.0, math.ceil(max(ph_values))) if ph_values else 8.0,
    }

    def make_indicator(
        *,
        indicator_id: str,
        group: str,
        label: str,
        value: float | None,
        digits: int,
        suffix: str,
        benchmark_label: str,
        benchmark_value: float | None,
        benchmark_digits: int,
        benchmark_suffix: str,
        benchmark_count: int,
        benchmark_count_label: str,
        benchmark_status: tuple[str, str],
        benchmark_note: str,
        comparability: dict[str, Any],
        source_caveat: str,
        target_definition: dict[str, Any] | None,
        weather_series: str | None = None,
        visual_scale: dict[str, float] | None = None,
    ) -> dict[str, Any]:
        target = _resolve_diagnostic_target(target_definition, weather_series)
        target_status, target_status_label = _diagnostic_target_status(value, target, indicator_id)
        if target is None:
            target_note = (
                (target_definition or {}).get("reason")
                or "No target supplied for this indicator; target cells stay No target set."
            )
        else:
            target_note = target.get("caveat") or ""
        benchmark_unit = {
            "surface_organic_matter_pct": "%",
            "surface_ph_water": "pH",
            "weather_precip_mm": "mm",
            "weather_gdd_base10": "degree-days",
        }[indicator_id]
        value_display = _format_indicator_value(value, digits, suffix)
        benchmark_display = _format_indicator_value(benchmark_value, benchmark_digits, benchmark_suffix)
        return {
            "id": indicator_id,
            "group": group,
            "label": label,
            "value": round(float(value), digits) if value is not None else None,
            "unit": benchmark_unit,
            "value_display": value_display,
            "benchmark": {
                "label": benchmark_label,
                "value": round(float(benchmark_value), benchmark_digits) if benchmark_value is not None else None,
                "unit": benchmark_unit,
                "display": benchmark_display,
                "count": benchmark_count,
                "count_label": benchmark_count_label,
                "status": benchmark_status[0],
                "status_label": benchmark_status[1],
                "note": benchmark_note,
            },
            "comparability": comparability,
            "source_caveat": source_caveat,
            "visual_scale": visual_scale,
            "target": target,
            "target_status": target_status,
            "target_status_label": target_status_label,
            "target_note": target_note,
            "context_sentence": _diagnostic_context_sentence(
                indicator_id, label, benchmark_status[0], target_status
            ),
        }

    soil_caveat_common = (
        "SSURGO surface-horizon estimate; the legacy ssurgo_summary.csv is never parsed or displayed. "
        "Descriptive context only, not a field soil test or a yield/management interpretation."
    )
    context_caveat_common = (
        "SSURGO surface-horizon estimate, not a field soil test. Farm-median benchmark only; "
        "no target is set. Descriptive context only, not a management threshold or yield interpretation."
    )
    weather_source_note = weather.get("source_note") or (
        "NASA POWER daily grid-cell weather (~0.5 degree), not on-farm station measurements."
    )

    for field in fields_output:
        soil_surface = surface(field)
        weather_series = str(field.get("weather_group") or "")
        group = weather_groups.get(weather_series) or {}
        group_count = int(group.get("field_count") or len(group.get("fields") or []) or 0)
        group_fields = group.get("fields") or []
        weather_benchmark = weather_benchmarks.get(weather_series) or {}
        weather_benchmark_label = f"Series {weather_series} 5-year average (2021–2025)"
        weather_count_label = (
            f"n={weather_benchmark.get('count', 0)} seasons; "
            f"{group_count} field(s) share this grid-cell series"
        )
        weather_comparability = {
            "status": "shared_grid_cell_context",
            "label": "Shared grid-cell weather series",
            "note": (
                f"NASA POWER ~0.5 degree grid cell; series {weather_series} is identical for "
                f"{group_count} field(s) ({', '.join(group_fields)}); not independent weather stations."
            ),
            "included_in_benchmark": True,
        }

        seasonal = group.get("seasonal_summary") or {}
        current_weather = seasonal.get(str(current_year)) or {}
        current_precip = current_weather.get("precip_mm")
        current_gdd = current_weather.get("gdd_base10")

        om_value = soil_surface.get("surface_organic_matter_pct")
        ph_value = soil_surface.get("surface_ph_water")
        indicators = [
            make_indicator(
                indicator_id="surface_organic_matter_pct",
                group="soil",
                label="Surface organic matter",
                value=om_value,
                digits=2,
                suffix="%",
                benchmark_label="Farm median",
                benchmark_value=om_median,
                benchmark_digits=2,
                benchmark_suffix="%",
                benchmark_count=len(om_values),
                benchmark_count_label=f"n={len(om_values)} fields",
                benchmark_status=_median_comparison_status(
                    float(om_value) if om_value is not None else None, om_median
                ),
                benchmark_note="Median of area-weighted surface-horizon SSURGO estimates across the farm.",
                comparability={
                    "status": "comparable",
                    "label": "Comparable SSURGO survey estimates",
                    "note": "Area-weighted surface-horizon SSURGO estimates, not field soil tests.",
                    "included_in_benchmark": True,
                },
                source_caveat=soil_caveat_common,
                target_definition=target_defs.get("surface_organic_matter_pct"),
                visual_scale=om_visual_scale,
            ),
            make_indicator(
                indicator_id="surface_ph_water",
                group="soil",
                label="Surface pH (1:1 water)",
                value=ph_value,
                digits=2,
                suffix="",
                benchmark_label="Farm median",
                benchmark_value=ph_median,
                benchmark_digits=2,
                benchmark_suffix="",
                benchmark_count=len(ph_values),
                benchmark_count_label=f"n={len(ph_values)} fields",
                benchmark_status=_median_comparison_status(
                    float(ph_value) if ph_value is not None else None, ph_median
                ),
                benchmark_note="Median of area-weighted surface-horizon SSURGO estimates across the farm.",
                comparability={
                    "status": "comparable",
                    "label": "Comparable SSURGO survey estimates",
                    "note": "Area-weighted surface-horizon SSURGO estimates, not field soil tests.",
                    "included_in_benchmark": True,
                },
                source_caveat=soil_caveat_common,
                target_definition=target_defs.get("surface_ph_water"),
                visual_scale=ph_visual_scale,
            ),
            make_indicator(
                indicator_id="weather_precip_mm",
                group="weather",
                label="April–September precipitation",
                value=current_precip,
                digits=1,
                suffix=" mm",
                benchmark_label=weather_benchmark_label,
                benchmark_value=weather_benchmark.get("precip_avg"),
                benchmark_digits=1,
                benchmark_suffix=" mm",
                benchmark_count=int(weather_benchmark.get("count") or 0),
                benchmark_count_label=weather_count_label,
                benchmark_status=_average_comparison_status(
                    float(current_precip) if current_precip is not None else None,
                    weather_benchmark.get("precip_avg"),
                ),
                benchmark_note="Five-year average of the shared grid-cell series, not a long-term normal.",
                comparability=weather_comparability,
                source_caveat=f"{weather_source_note} Seasonal totals do not capture shorter dry periods between image dates and do not prove cause.",
                target_definition=target_defs.get("weather_precip_mm"),
                weather_series=weather_series,
            ),
            make_indicator(
                indicator_id="weather_gdd_base10",
                group="weather",
                label="Growing degree-days, base 10 °C",
                value=current_gdd,
                digits=1,
                suffix="",
                benchmark_label=weather_benchmark_label,
                benchmark_value=weather_benchmark.get("gdd_avg"),
                benchmark_digits=1,
                benchmark_suffix="",
                benchmark_count=int(weather_benchmark.get("count") or 0),
                benchmark_count_label=weather_count_label,
                benchmark_status=_average_comparison_status(
                    float(current_gdd) if current_gdd is not None else None,
                    weather_benchmark.get("gdd_avg"),
                ),
                benchmark_note="Five-year average of the shared grid-cell series, not a long-term normal.",
                comparability=weather_comparability,
                source_caveat=(
                    f"{weather_source_note} GDD = sum(max((Tmax + Tmin)/2 - 10, 0)) in degree-days Celsius, "
                    "April 1–September 30, uncapped; grid-cell context only, not a causal attribution."
                ),
                target_definition=target_defs.get("weather_gdd_base10"),
                weather_series=weather_series,
            ),
        ]

        raw_context = soil_surface.get("context_indicators") or {}
        context_indicators: list[dict[str, Any]] = []
        for spec in SOIL_CONTEXT_SPECS:
            sid = spec["id"]
            raw = raw_context.get(sid) or {}
            value = raw.get("value")
            numeric_value = float(value) if value is not None else None
            benchmark_value = context_medians[sid]
            benchmark_status, benchmark_status_label = _median_comparison_status(
                numeric_value, benchmark_value
            )
            unit = spec["unit"]
            display_value = _format_indicator_value(numeric_value, spec["digits"])
            display_benchmark = _format_indicator_value(benchmark_value, spec["digits"])
            coverage = raw.get("area_coverage_pct")
            unit_suffix = "" if unit == "%" else f" {unit}"
            target_note = (
                "No target set: soil context variable only. No management threshold has been "
                "defined for this SSURGO surface-horizon estimate."
            )
            context_indicators.append({
                "id": sid,
                "group": "soil_context",
                "role": spec["role"],
                "label": spec["label"],
                "value": round(numeric_value, spec["digits"]) if numeric_value is not None else None,
                "unit": unit,
                "value_display": display_value + (unit if unit == "%" else ""),
                "source_column": spec["column"],
                "data_coverage_pct_of_mapped_area": coverage,
                "benchmark": {
                    "label": "Farm median",
                    "value": round(benchmark_value, spec["digits"]) if benchmark_value is not None else None,
                    "unit": unit,
                    "display": display_benchmark + ("%" if unit == "%" else f" {unit}"),
                    "count": len(context_values[sid]),
                    "count_label": f"n={len(context_values[sid])} fields",
                    "status": benchmark_status,
                    "status_label": benchmark_status_label,
                    "note": "Median of area-weighted surface-horizon SSURGO estimates across the farm.",
                },
                "comparability": {
                    "status": "survey_estimate_only",
                    "label": "SSURGO surface-horizon estimate only",
                    "note": "Not a field soil test; benchmark is the farm median across SSURGO estimates.",
                    "included_in_benchmark": True,
                },
                "source_caveat": context_caveat_common,
                "visual_scale": context_visual_scales[sid],
                "target": None,
                "target_status": "no_target_set",
                "target_status_label": "No target set",
                "target_note": target_note,
                "context_sentence": _diagnostic_context_sentence(
                    sid, spec["label"], benchmark_status, "no_target_set"
                ) + (f" Data coverage: {fmt_percent(coverage)}% of mapped area." if coverage is not None else ""),
            })

        field["field_diagnostics"] = {
            "scope": list(DIAGNOSTIC_SCOPE),
            "indicators": indicators,
            "soil_context": {
                "available": any(ind.get("value") is not None for ind in context_indicators),
                "indicator_ids": list(SOIL_CONTEXT_IDS),
                "texture_ids": list(SOIL_TEXTURE_IDS),
                "indicators": context_indicators,
                "note": (
                    "SSURGO surface-horizon survey estimates for soil context; farm-median benchmark "
                    "only, target stays No target set. Not field soil tests."
                ),
            },
        }

    all_indicators = [
        ind
        for field in fields_output
        for ind in (field.get("field_diagnostics") or {}).get("indicators") or []
    ]
    benchmark_counts: dict[str, int] = defaultdict(int)
    target_counts: dict[str, int] = defaultdict(int)
    for ind in all_indicators:
        benchmark_counts[(ind.get("benchmark") or {}).get("status") or "unknown"] += 1
        target_counts[ind.get("target_status") or "unknown"] += 1

    all_context = [
        ind
        for field in fields_output
        for ind in ((field.get("field_diagnostics") or {}).get("soil_context") or {}).get("indicators") or []
    ]
    context_benchmark_counts: dict[str, int] = defaultdict(int)
    context_target_counts: dict[str, int] = defaultdict(int)
    for ind in all_context:
        context_benchmark_counts[(ind.get("benchmark") or {}).get("status") or "unknown"] += 1
        context_target_counts[ind.get("target_status") or "unknown"] += 1

    return {
        "scope": list(DIAGNOSTIC_SCOPE),
        "targets_file": targets_meta,
        "benchmark_methods": {
            "soil": (
                f"Farm median across all {len(om_values)} fields with area-weighted surface-horizon "
                "SSURGO organic-matter and pH estimates; these are survey estimates, not field tests."
            ),
            "weather": (
                "Five-year average (2021–2025) within each assigned shared NASA POWER grid-cell "
                "weather series (n=5 seasons); labelled as a 5-year average, not a long-term normal."
            ),
        },
        "target_semantics": {
            "surface_organic_matter_pct": (
                "ISU soil-test organic matter class boundary (High 4.6–19%); interpretation threshold, "
                "not a yield-optimum target; dashboard values are SSURGO surface-horizon estimates, not field tests."
            ),
            "surface_ph_water": (
                "ISU PM 1688 pH 6.0 sufficiency for high-pH/calcareous subsoil (Kossuth County is in the "
                "Clarion–Nicollet–Webster association); not a field soil test or lime prescription."
            ),
            "weather_precip_mm": (
                "1991–2020 NASA POWER same-grid climate normal; a climate reference, not a management target; "
                "reported as Above/Below/At 30-yr normal rather than meets/misses target."
            ),
            "weather_gdd_base10": (
                "1991–2020 NASA POWER same-grid climate normal using the dashboard GDD formula; a climate "
                "reference, not a management target; reported as Above/Below/At 30-yr normal."
            ),
        },
        "indicator_count_per_field": len(DIAGNOSTIC_INDICATOR_IDS),
        "benchmark_status_counts": dict(sorted(benchmark_counts.items())),
        "target_status_counts": dict(sorted(target_counts.items())),
        "soil_context": {
            "indicator_ids": list(SOIL_CONTEXT_IDS),
            "texture_ids": list(SOIL_TEXTURE_IDS),
            "benchmark_method": (
                "Farm median across all fields with area-weighted surface-horizon SSURGO values "
                "for each context variable; farm-median benchmark only."
            ),
            "target_policy": "No targets are set for soil context; target stays null and target_status stays no_target_set.",
            "visual_scales": context_visual_scales,
            "benchmark_status_counts": dict(sorted(context_benchmark_counts.items())),
            "target_status_counts": dict(sorted(context_target_counts.items())),
        },
        "notes": [
            "Two comparisons are kept separate: this field vs the farm benchmark, and this field vs the supplied target or climate normal.",
            "If the local target file is absent or omits an indicator, that indicator keeps target: null and target_status: no_target_set.",
            "Weather targets are 1991–2020 NASA POWER same-grid climate normals (climate references, not management targets); weather benchmark remains the shared series 5-year average (2021–2025).",
            "Soil context variables (CEC, AWC, texture fractions, bulk density, Ksat) are SSURGO surface-horizon estimates with farm-median benchmarks only; target stays null / no_target_set and no management threshold is created.",
            "Terrain slope is no longer a field diagnostic; slope values remain in the terrain map and technical records only and still have no numeric row-crop target.",
        ],
    }


def fmt_percent(value: float | None) -> str:
    return "—" if value is None else f"{float(value):.2f}"



def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data-root", default=os.environ.get("DATA_PIPELINE_DATA_ROOT"))
    parser.add_argument("--grower", default="ia-grower")
    parser.add_argument("--farm", default="iowa-farm")
    parser.add_argument("--state-slug", default=None)
    parser.add_argument("--current-year", type=int, default=2025)
    parser.add_argument("--comparison-year", type=int, default=2021)
    parser.add_argument("--history-start-year", type=int, default=2021)
    parser.add_argument("--history-end-year", type=int, default=2025)
    parser.add_argument("--weather-table", default=None)
    parser.add_argument("--audit-csv", default=None)
    parser.add_argument("--diagnostics-targets", default=None)
    parser.add_argument("--out-dir", default=None)
    args = parser.parse_args()

    if not args.data_root:
        raise SystemExit("set DATA_PIPELINE_DATA_ROOT or pass --data-root")
    data_root = Path(args.data_root).expanduser().resolve()
    pipeline_root = data_root / "data-pipeline"
    if not pipeline_root.is_dir():
        raise SystemExit(f"data-pipeline directory not found under {data_root}")

    grower = args.grower
    farm = args.farm
    current_year = args.current_year
    comparison_year = args.comparison_year
    years = [current_year, comparison_year]
    if args.history_start_year > args.history_end_year:
        raise SystemExit(
            f"--history-start-year ({args.history_start_year}) must not be after "
            f"--history-end-year ({args.history_end_year})"
        )
    history_years = list(range(args.history_start_year, args.history_end_year + 1))
    cdl_years = sorted(set(years) | set(history_years))
    state_slug = args.state_slug or grower.split("-")[0]
    # Common grower slugs: ia-grower -> iowa; allow explicit override.
    state_slug_map = {"ia": "iowa", "il": "illinois", "in": "indiana", "mn": "minnesota"}
    if args.state_slug is None and state_slug in state_slug_map:
        state_slug = state_slug_map[state_slug]

    farm_dir = pipeline_root / "growers" / grower / "farms" / farm
    fields_dir = farm_dir / "fields"
    tables_dir = farm_dir / "derived" / "tables"
    out_dir = (
        Path(args.out_dir).expanduser().resolve()
        if args.out_dir
        else pipeline_root / "final-project" / "dashboards" / grower
    )
    staging_root = pipeline_root / "final-project" / "staging" / grower / "soil"
    audit_path = (
        Path(args.audit_csv).expanduser().resolve()
        if args.audit_csv
        else pipeline_root / "final-project" / "staging" / grower / "ndvi" / "coverage_full_footprint_audit.csv"
    )

    protected_files = collect_protected_files(data_root, grower, farm)
    before_snapshot = snapshot_files(protected_files)

    boundary_path = farm_dir / "boundary" / "field_boundaries.geojson"
    if not boundary_path.is_file():
        raise SystemExit(f"farm boundary file not found: {boundary_path}")
    boundaries = gpd.read_file(boundary_path)
    if boundaries.crs is None:
        boundaries = boundaries.set_crs("EPSG:4326")
    if "field_id" not in boundaries.columns:
        raise SystemExit(f"field boundaries missing field_id column: {boundary_path}")
    boundaries = boundaries.sort_values("field_id").reset_index(drop=True)
    field_ids = [str(v) for v in boundaries["field_id"].tolist()]

    # Project boundary geometries to EPSG:5070 for area values; keep WGS84 for NDVI transforms.
    boundaries_5070 = boundaries.to_crs("EPSG:5070")
    map_data = build_map_data(boundaries)

    cdl_by_year, cdl_provenance = load_cdl_tables(tables_dir, state_slug, cdl_years)
    weather_path = find_weather_table(tables_dir, state_slug, args.weather_table, data_root)
    weather, _ = load_weather(weather_path, field_ids, sorted(range(min(years), max(years) + 1)))
    diagnostics_targets_path = (
        Path(args.diagnostics_targets).expanduser().resolve()
        if args.diagnostics_targets
        else DIAGNOSTICS_TARGETS_DEFAULT
    )
    target_defs, targets_meta = load_diagnostics_targets(
        diagnostics_targets_path, explicit=bool(args.diagnostics_targets)
    )

    # Soil packages: staged first, live fallback; legacy summaries hashed only.
    soil_bundle = load_soil_packages(field_ids, fields_dir, staging_root)
    soil_records = soil_bundle["fields"]
    staging_verification = soil_bundle.get("staging_verification") or {}

    audit_map = load_ndvi_audit(audit_path)
    audit_stats: dict[str, Any] = {
        "available": audit_map is not None,
        "audit_path": str(audit_path),
        "rows_in_audit": len(audit_map) if audit_map is not None else 0,
        "compared": 0,
        "missing_in_audit": 0,
        "mismatches": [],
    }

    fields_output: list[dict[str, Any]] = []
    for index, boundary_row in enumerate(boundaries.itertuples(index=False)):
        fid = str(boundary_row.field_id)
        field_dir = fields_dir / fid
        geom_4326 = boundary_row.geometry
        area_ha = float(boundaries_5070.geometry.iloc[index].area / 10000.0)
        area_acres = float(boundaries["area_acres"].iloc[index]) if "area_acres" in boundaries.columns and boundaries["area_acres"].iloc[index] is not None else area_ha * 2.471053814671653

        cdl_current = dominant_cdl_row(cdl_by_year[current_year], fid, current_year)
        cdl_comparison = dominant_cdl_row(cdl_by_year[comparison_year], fid, comparison_year)
        cdl_history = []
        for history_year in history_years:
            history_row = dominant_cdl_row(cdl_by_year[history_year], fid, history_year)
            cdl_history.append({
                "year": history_year,
                "crop_name": history_row["crop_name"] if history_row else None,
                "crop_code": history_row["crop_code"] if history_row else None,
                "pct": history_row["pct"] if history_row else None,
                "crop_source": history_row["crop_source"] if history_row else None,
            })
        crop_sequence = [item["crop_name"] for item in cdl_history if item.get("crop_name")]

        ndvi_result = compute_ndvi_for_field(
            fid,
            field_dir,
            geom_4326,
            pipeline_root,
            years,
            audit_map,
            audit_stats,
        )
        comparison = build_field_comparison(fid, ndvi_result, cdl_by_year, current_year, comparison_year)
        soil_record = soil_records.get(fid, {
            "available": False,
            "source_kind": "unavailable",
            "source_label": "Soil package unavailable",
            "package_path": None,
            "warnings": ["no soil record"],
        })
        terrain_record = load_terrain(fid, field_dir)
        field_geom_5070 = boundaries_5070.geometry.iloc[index]
        layer_assets = build_field_layers(
            fid,
            field_dir,
            soil_record,
            geom_4326,
            field_geom_5070,
            terrain_record,
            pipeline_root,
            (current_year, comparison_year),
        )
        county_val = clean_text(getattr(boundary_row, "county_name", None)) or clean_text(getattr(boundary_row, "county", None))
        state_val = clean_text(getattr(boundary_row, "state", None))
        if not state_val:
            state_fips = clean_text(getattr(boundary_row, "state_fips", None))
            state_val = {"19": "IA", "17": "IL", "18": "IN", "27": "MN"}.get(state_fips or "", None)

        fields_output.append({
            "field_id": fid,
            "order": index,
            "area_ha": round(area_ha, 2),
            "area_acres": round(area_acres, 1),
            "boundary_path": str(field_dir / "boundary" / "field_boundary.geojson"),
            "source": clean_text(getattr(boundary_row, "source", None)),
            "county": county_val,
            "state": state_val,
            "cdl": {
                str(current_year): cdl_current,
                str(comparison_year): cdl_comparison,
                "crop_history": cdl_history,
                "history_years": history_years,
                "crop_sequence": crop_sequence,
                "sequence_label": " → ".join(crop_sequence),
                "label": "CDL-mapped crops, not confirmed grower records",
                "crop_match": bool(
                    cdl_current and cdl_comparison and cdl_current["crop_name"] == cdl_comparison["crop_name"]
                ),
                "table_paths": {str(y): cdl_provenance[str(y)]["path"] for y in cdl_years},
            },
            "ndvi": comparison,
            "soil": soil_record,
            "terrain": terrain_record,
            "layers": layer_assets,
            "weather_group": weather["field_to_group"].get(fid),
            "weather_group_fields": next(
                (g["fields"] for g in weather["groups"] if g["id"] == weather["field_to_group"].get(fid)),
                [],
            ),
        })

    # Strip private fields recursively before serialization.
    fields_output = strip_private_keys(fields_output)
    field_diagnostics = build_field_diagnostics(
        fields_output, weather, target_defs, targets_meta, current_year
    )

    eligible_fields = [f["field_id"] for f in fields_output if f["ndvi"]["status"] == "eligible"]
    suppressed_fields = [f["field_id"] for f in fields_output if f["ndvi"]["status"] == "suppressed"]
    eligible_metrics = [f["ndvi"]["metric"] for f in fields_output if f["ndvi"]["status"] == "eligible"]
    total_pairs = sum(m["pair_count"] for m in eligible_metrics)
    higher_count = sum(m["higher_count"] for m in eligible_metrics)
    lower_count = sum(m["lower_count"] for m in eligible_metrics)
    equal_count = sum(m["equal_count"] for m in eligible_metrics)
    medians = [m["median_difference"] for m in eligible_metrics]
    fallback_fields = [f["field_id"] for f in fields_output if f["terrain"].get("fallback")]
    terrain_one_m_fields = [
        f["field_id"] for f in fields_output
        if f["terrain"].get("available") and not f["terrain"].get("fallback")
    ]
    soil_legend_differs_fields = [
        f["field_id"] for f in fields_output
        if ((f["layers"]["soil"].get("legend_comparison") or {}).get("differs_from_aggregated_legend"))
    ]
    summary = {
        "total_fields": len(fields_output),
        "eligible_field_count": len(eligible_fields),
        "suppressed_field_count": len(suppressed_fields),
        "eligible_fields": eligible_fields,
        "suppressed_fields": suppressed_fields,
        "total_matched_pairs": total_pairs,
        "higher_count": higher_count,
        "lower_count": lower_count,
        "equal_count": equal_count,
        "eligible_median_range": [min(medians), max(medians)] if medians else None,
        "all_eligible_medians_negative": bool(medians and all(m < 0 for m in medians)),
        "comparison_years": {"current": current_year, "comparison": comparison_year},
        "weather_group_count": len(weather["groups"]),
        "terrain_fallback_fields": fallback_fields,
        "terrain_one_meter_fields": terrain_one_m_fields,
        "soil_legend_differs_from_single_map_unit_fields": soil_legend_differs_fields,
    }

    provenance = {
        "data_root": str(data_root),
        "pipeline_root": str(pipeline_root),
        "grower": grower,
        "farm": farm,
        "state_slug": state_slug,
        "current_year": current_year,
        "comparison_year": comparison_year,
        "crop_history_years": history_years,
        "farm_dir": str(farm_dir),
        "boundary_path": str(boundary_path),
        "cdl_tables": cdl_provenance,
        "crop_history_note": (
            "Per-field crop histories are taken from read-only per-year CDL tables. "
            "They are CDL-mapped crops, not confirmed grower records."
        ),
        "weather_table": {
            "path": str(weather_path),
            "sha256": weather["source_sha256"],
        },
        "ndvi": {
            "manifest_pattern": str(fields_dir / "<field>" / "satellite" / "<sensor>" / "manifest.json"),
            "audit_csv": str(audit_path),
            "audit_csv_available": audit_path.is_file(),
            "raster_root": str(pipeline_root),
            "method_note": (
                "Full-footprint coverage uses a scene-aligned extended grid over the complete field "
                "bounding box; denominator is field-touched cells; numerator is valid finite in-range "
                "NDVI cells inside raster extent; >=80% coverage and >=500 valid pixels; Landsat within "
                "+/-3 days of valid Sentinel dropped; matched pairs same-sensor within +/-10 days using "
                "year-neutral month/day, greedy one-to-one deterministic sort. Matched comparisons use "
                "individual scene rasters; the annual composite maps shown in field cards are separate "
                "visual-context inputs."
            ),
        },
        "soil": {
            "staging_root": str(staging_root) if staging_root.is_dir() else None,
            "staging_manifest_path": staging_verification.get("manifest_path"),
            "staging_validation_report_path": staging_verification.get("validation_report_path"),
            "package_paths": {fid: soil_records[fid].get("package_path") for fid in field_ids},
            "staged_fields": soil_bundle.get("staged_fields", []),
            "live_fields": soil_bundle.get("live_fields", []),
            "legacy_summary_policy": soil_bundle.get("legacy_summary_policy"),
            "staging_manifest_promotion_status": staging_verification.get("promotion_status"),
        },
        "field_layers": {
            "greenness_composite_pattern": str(fields_dir / "<field>" / "derived" / "features" / "ndvi_year_<year>_composite.tif"),
            "terrain_preview_pattern": str(fields_dir / "<field>" / "derived" / "terrain" / "previews" / "slope_percent.png"),
            "soil_map_pattern": str(fields_dir / "<field>" / "soil" / "ssurgo_soil_types.geojson"),
            "note": (
                "Field layer maps are rendered inline from read-only per-field annual composite rasters, "
                "terrain previews and soil polygons. Annual composite greenness maps are clipped to the "
                "field boundary (center-in-field cells; halo excluded) and are visual context separate "
                "from the individual matched-scene NDVI rasters behind the matched-pair comparison. "
                "The largest single mapped soil map unit is the share of field boundary area covered by "
                "the largest single SSURGO mukey map-unit polygon group."
            ),
        },
        "diagnostics_targets": field_diagnostics.get("targets_file"),
        "terrain": {
            "summary_path_pattern": str(fields_dir / "<field>" / "derived" / "tables" / "dem_terrain_summary.json"),
            "source_reference_pattern": str(fields_dir / "<field>" / "terrain" / "dem" / "dem_source_reference.json"),
            "fallback_fields": fallback_fields,
            "comparability_warning": (
                "ia-r1 uses a Copernicus GLO-30 DSM fallback (~25.8 m analysis grid; nominal 30 m); "
                "do not compare its slope/elevation directly with 1 m USGS 3DEP DEM fields."
            ),
        },
        "outputs": {
            "dashboard_html": str(out_dir / "dashboard.html"),
            "dashboard_json": str(out_dir / "data" / "dashboard.json"),
            "checks_json": str(out_dir / "manifests" / "checks.json"),
        },
    }

    dashboard_data = {
        "schema_version": OUTPUT_SCHEMA_VERSION,
        "generated_utc": utc_now_iso(),
        "title": f"{grower} / {farm} grower historical dashboard",
        "grower": grower,
        "farm": farm,
        "county": next((f["county"] for f in fields_output if f["county"]), None),
        "state": next((f["state"] for f in fields_output if f["state"]), None),
        "comparison_years": {"current": current_year, "comparison": comparison_year},
        "summary": summary,
        "fields": fields_output,
        "map": map_data,
        "weather": weather,
        "field_diagnostics": field_diagnostics,
        "staging_soil_verification": {
            key: staging_verification.get(key)
            for key in (
                "manifest_path", "manifest_exists", "manifest_sha256", "generated_utc", "scope",
                "promotion_status", "files_checked", "files_declared", "all_match", "mismatches",
                "validation_report_path",
            )
        },
        "terrain_policy": {
            "fallback_fields": fallback_fields,
            "one_meter_fields": terrain_one_m_fields,
            "note": (
                "Terrain source and resolution differ across fields. ia-r1 uses Copernicus GLO-30 DSM "
                "fallback (~25.8 m analysis grid; nominal 30 m); the other nine fields use 1 m USGS 3DEP DEM. "
                "Do not compare ia-r1 slope/elevation directly with the 1 m fields. Conditioning backend "
                "unavailable; hydrology products are advisory proxies, not engineered drainage design."
            ),
        },
        "provenance": provenance,
        "notes": [
            "These are Iowa demo fields, not fields belonging to a verified single farm.",
            "Descriptive only; no pooled multi-year rank or year ranking.",
            "No yield, growth-stage, or causal claims are derived from these matched pairs.",
            "Crops in the 2021–2025 history are CDL-mapped crops, not confirmed grower records.",
            "Annual greenness composite maps are clipped to the field boundary, use visual context separate from the matched-pair NDVI comparison, and can still be affected by edge pixels and uneven observations.",
            "The largest single mapped soil map unit is the share of field boundary area covered by one SSURGO mukey map-unit polygon group; it is not an official soil name or a soil-test measurement.",
            "Soil missing-value counts refer to survey-table rows, not field samples or percentages of field area.",
            "Surface organic matter and pH are area-weighted surface-horizon SSURGO survey estimates from om_r and ph1to1h2o_r in the non-legacy soil table, not field soil tests; the legacy summary is still withheld.",
            "Field diagnostics show soil and weather indicators with two separate comparisons: this field vs the farm benchmark, and this field vs the supplied target or 1991–2020 climate normal.",
            "Organic matter (>=4.6%, ISU soil-test 'High' class boundary) and pH (>=6.0, ISU PM 1688 high-pH subsoil sufficiency) targets are interpretation thresholds for lab soil tests, not yield goals; dashboard values are SSURGO surface-horizon estimates.",
            "Terrain slope is not a field diagnostic; slope values remain in the terrain map and technical records only and have no numeric row-crop target. The coarse Copernicus GLO-30 DSM fallback field (ia-r1) is not directly comparable for terrain.",
            "Soil context variables (CEC at pH 7, available water capacity, clay/sand/silt texture, bulk density, saturated hydraulic conductivity) are SSURGO surface-horizon estimates with farm-median benchmarks only; no targets are set (target: null, target_status: no_target_set) and no management thresholds are implied.",
            "No field N/P/K or lab soil-test data are available; N/P/K availability is not inferred from SSURGO and the N/P/K unavailable note appears only in technical field details.",
            "Soil legacy summaries are unvalidated and withheld; only structural facts and clearly labeled surface-horizon survey estimates are shown.",
            "Staged soil packages are read-only and were not promoted.",
        ],
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    data_dir = out_dir / "data"
    manifests_dir = out_dir / "manifests"
    data_dir.mkdir(parents=True, exist_ok=True)
    manifests_dir.mkdir(parents=True, exist_ok=True)

    dashboard_json_path = data_dir / "dashboard.json"
    dashboard_json_text = json.dumps(dashboard_data, indent=2, allow_nan=False) + "\n"
    dashboard_json_path.write_text(dashboard_json_text, encoding="utf-8")

    after_snapshot = snapshot_files(protected_files)
    changed = sorted(
        path for path in set(before_snapshot) | set(after_snapshot)
        if before_snapshot.get(path) != after_snapshot.get(path)
    )

    forbidden_summary_keys_present = sorted(
        key for key in FORBIDDEN_LEGACY_SUMMARY_KEYS if key in dashboard_json_text
    )
    forbidden_tokens = [
        token for token in ("PGD", "Persistent Greenness Deviation", "final-project/trial")
        if token in dashboard_json_text
    ]
    staged_pkg_count = sum(1 for r in soil_records.values() if r.get("staged"))
    live_pkg_count = sum(1 for r in soil_records.values() if not r.get("staged"))
    all_soil_available = all(r.get("available") for r in soil_records.values())
    all_legacy_withheld = all(
        r.get("legacy_summary", {}).get("parsed") is False
        and r.get("legacy_summary", {}).get("displayed") is False
        for r in soil_records.values()
    )
    all_surface_indicators = all(
        bool((((f.get("layers") or {}).get("soil") or {}).get("surface_indicators") or {}).get("available"))
        and (((f.get("layers") or {}).get("soil") or {}).get("surface_indicators") or {}).get("surface_organic_matter_pct") is not None
        and (((f.get("layers") or {}).get("soil") or {}).get("surface_indicators") or {}).get("surface_ph_water") is not None
        and sorted((((f.get("layers") or {}).get("soil") or {}).get("surface_indicators") or {}).get("context_indicators") or {})
            == sorted(SOIL_CONTEXT_IDS)
        for f in fields_output
    )

    all_weather_complete = bool(weather["season_checks"]) and all(c["complete"] for c in weather["season_checks"])
    all_weather_fields_grouped = set(weather["field_to_group"]) == set(field_ids)
    group_partition_ok = sorted(fid for g in weather["groups"] for fid in g["fields"]) == sorted(field_ids)
    crop_history_complete = all(
        len(f["cdl"].get("crop_history") or []) == len(history_years)
        and [item.get("year") for item in (f["cdl"].get("crop_history") or [])] == history_years
        and all(item.get("crop_name") for item in (f["cdl"].get("crop_history") or []))
        for f in fields_output
    ) and all(str(year) in cdl_provenance for year in cdl_years)
    all_required_pairing_rules = True
    for field in fields_output:
        ndvi = field["ndvi"]
        if ndvi["status"] == "eligible":
            pairs = ndvi["pairs"]
            metric = ndvi["metric"]
            ids_cur = [p["scene_id_2025"] for p in pairs]
            ids_cmp = [p["scene_id_2021"] for p in pairs]
            rules_ok = (
                len(ids_cur) == len(set(ids_cur))
                and len(ids_cmp) == len(set(ids_cmp))
                and all(p["sensor"] in ("sentinel", "landsat") for p in pairs)
                and all(p["day_diff"] <= MATCH_WINDOW_DAYS for p in pairs)
                and len(pairs) >= MIN_MATCHED_PAIRS
                and metric["month_count"] >= MIN_DISTINCT_MONTHS
                and metric["pair_count"] == len(pairs)
            )
            all_required_pairing_rules = all_required_pairing_rules and rules_ok
        else:
            all_required_pairing_rules = all_required_pairing_rules and bool(ndvi["suppression_reasons"])

    diagnostics_issues: list[str] = []
    diag_targets_file = field_diagnostics.get("targets_file") or {}
    if diag_targets_file.get("available") and not diag_targets_file.get("sha256"):
        diagnostics_issues.append("targets file lacks sha256 provenance")
    if not diag_targets_file.get("available"):
        # Missing default targets are allowed only when every target stays null/no_target_set.
        for fld in fields_output:
            for ind in (fld.get("field_diagnostics") or {}).get("indicators") or []:
                if ind.get("target") is not None or ind.get("target_status") != "no_target_set":
                    diagnostics_issues.append(
                        f"{fld['field_id']}/{ind.get('id')}: target present without targets file"
                    )
    for fld in fields_output:
        fid = fld["field_id"]
        fdiag = fld.get("field_diagnostics") or {}
        inds = fdiag.get("indicators") or []
        if fdiag.get("scope") != list(DIAGNOSTIC_SCOPE):
            diagnostics_issues.append(f"{fid}: diagnostics scope mismatch")
        if [ind.get("id") for ind in inds] != list(DIAGNOSTIC_INDICATOR_IDS):
            diagnostics_issues.append(f"{fid}: indicator ids mismatch")
            continue
        for ind in inds:
            iid = ind["id"]
            bench = ind.get("benchmark") or {}
            target = ind.get("target")
            status = ind.get("target_status")
            if ind.get("group") not in ("soil", "weather"):
                diagnostics_issues.append(f"{fid}/{iid}: group missing")
            if ind.get("value") is None:
                if bench.get("status") != "not_compared":
                    diagnostics_issues.append(f"{fid}/{iid}: missing value must be not_compared benchmark")
            elif ind.get("group") == "weather":
                if bench.get("status") not in ("above_average", "below_average", "at_average"):
                    diagnostics_issues.append(f"{fid}/{iid}: weather benchmark status {bench.get('status')}")
            elif ind.get("group") == "soil":
                if bench.get("status") not in ("above_median", "below_median", "at_median"):
                    diagnostics_issues.append(f"{fid}/{iid}: soil benchmark status {bench.get('status')}")
            if iid in ("weather_precip_mm", "weather_gdd_base10"):
                if target is not None and status not in ("above_normal", "below_normal", "at_normal"):
                    diagnostics_issues.append(f"{fid}/{iid}: weather target status {status}")
                if target is None and status != "no_target_set":
                    diagnostics_issues.append(f"{fid}/{iid}: absent weather target not no_target_set")
            else:
                if target is not None and status not in ("meets_target", "below_target"):
                    diagnostics_issues.append(f"{fid}/{iid}: soil target status {status}")
                if target is None and status != "no_target_set":
                    diagnostics_issues.append(f"{fid}/{iid}: absent soil target not no_target_set")

        context_block = fdiag.get("soil_context") or {}
        context_inds = context_block.get("indicators") or []
        if context_block.get("indicator_ids") != list(SOIL_CONTEXT_IDS):
            diagnostics_issues.append(f"{fid}: soil context indicator ids mismatch")
        if context_block.get("texture_ids") != list(SOIL_TEXTURE_IDS):
            diagnostics_issues.append(f"{fid}: soil context texture ids mismatch")
        if [ind.get("id") for ind in context_inds] != list(SOIL_CONTEXT_IDS):
            diagnostics_issues.append(f"{fid}: soil context rows mismatch")
        for ind in context_inds:
            iid = ind.get("id")
            bench = ind.get("benchmark") or {}
            if ind.get("group") != "soil_context":
                diagnostics_issues.append(f"{fid}/{iid}: soil context group mismatch")
            if ind.get("target") is not None or ind.get("target_status") != "no_target_set":
                diagnostics_issues.append(f"{fid}/{iid}: soil context target must stay null/no_target_set")
            if ind.get("target_status_label") != "No target set":
                diagnostics_issues.append(f"{fid}/{iid}: soil context target label must be No target set")
            status = bench.get("status")
            if status not in ("above_median", "below_median", "at_median", "not_compared"):
                diagnostics_issues.append(f"{fid}/{iid}: soil context benchmark status {status}")
            if ind.get("value") is None and status != "not_compared":
                diagnostics_issues.append(f"{fid}/{iid}: missing context value must be not_compared")

    # Explicit check that soil context keeps null/no_target_set and no target counts leak.
    absent_targets_preserved = all(
        ind.get("target") is None and ind.get("target_status") == "no_target_set"
        for fld in fields_output
        for ind in ((fld.get("field_diagnostics") or {}).get("soil_context") or {}).get("indicators") or []
    )
    context_summary = field_diagnostics.get("soil_context") or {}
    context_summary_ok = (
        context_summary.get("indicator_ids") == list(SOIL_CONTEXT_IDS)
        and context_summary.get("texture_ids") == list(SOIL_TEXTURE_IDS)
        and set((context_summary.get("target_status_counts") or {}).keys()) <= {"no_target_set"}
        and sum((context_summary.get("target_status_counts") or {}).values())
            == len(fields_output) * len(SOIL_CONTEXT_IDS)
    )
    diagnostics_ok = (
        not diagnostics_issues
        and absent_targets_preserved
        and context_summary_ok
        and len(field_diagnostics.get("target_status_counts") or {}) > 0
    )
    diagnostics_detail = (
        f"fields={len(fields_output)} indicators/field={field_diagnostics.get('indicator_count_per_field')}; "
        f"target_status={field_diagnostics.get('target_status_counts')}; "
        f"benchmark_status={field_diagnostics.get('benchmark_status_counts')}; "
        f"soil_context_indicators={len(SOIL_CONTEXT_IDS)} context_target_status="
        f"{context_summary.get('target_status_counts')}; "
        f"targets_file_available={diag_targets_file.get('available')} "
        f"sha256={str(diag_targets_file.get('sha256') or '')[:12]}; issues={diagnostics_issues[:5]}"
    )

    checks = [
        {
            "name": "fields_loaded",
            "passed": len(fields_output) == len(boundaries) and len(fields_output) >= 1,
            "detail": f"{len(fields_output)} fields from {boundary_path}",
        },
        {
            "name": "cdl_crop_history_complete",
            "passed": crop_history_complete,
            "detail": (
                f"{sum(len(f['cdl'].get('crop_history') or []) for f in fields_output)} field-year rows "
                f"for {len(fields_output)} fields across history years {history_years}; "
                "labeled CDL-mapped, not confirmed grower records"
            ),
        },
        {
            "name": "soil_sources_resolved",
            "passed": all_soil_available and staged_pkg_count > 0 and live_pkg_count > 0,
            "detail": f"{staged_pkg_count} staged / {live_pkg_count} live packages; all available={all_soil_available}",
        },
        {
            "name": "staged_soil_manifest_verified",
            "passed": bool(staging_verification.get("all_match")) and not staging_verification.get("mismatches"),
            "detail": (
                f"{staging_verification.get('files_checked')}/"
                f"{staging_verification.get('files_declared')} manifest files hash-matched; "
                f"promotion_status={staging_verification.get('promotion_status')}"
            ),
        },
        {
            "name": "legacy_soil_summary_withheld",
            "passed": all_legacy_withheld and not forbidden_summary_keys_present,
            "detail": (
                f"all legacy_summary parsed/displayed flags false; forbidden keys present="
                f"{forbidden_summary_keys_present}"
            ),
        },
        {
            "name": "soil_surface_indicators_computed",
            "passed": all_surface_indicators,
            "detail": (
                "surface-horizon om_r, ph1to1h2o_r and soil-context (cec7_r, awc_r, clay/sand/silt, "
                "dbthirdbar_r, ksat_cm_hr) area-weighted SSURGO estimates computed "
                f"for all fields={all_surface_indicators}; legacy summary still withheld"
            ),
        },
        {
            "name": "field_diagnostics_computed",
            "passed": diagnostics_ok,
            "detail": diagnostics_detail,
        },
        {
            "name": "ndvi_full_footprint_stats_computed",
            "passed": all(not f["ndvi"]["missing_rasters"] for f in fields_output),
            "detail": f"missing rasters={sum(len(f['ndvi']['missing_rasters']) for f in fields_output)}",
        },
        {
            "name": "ndvi_audit_cross_check",
            "passed": bool(audit_stats["available"] and audit_stats["missing_in_audit"] == 0 and not audit_stats["mismatches"]),
            "detail": (
                f"audit rows={audit_stats['rows_in_audit']}; compared={audit_stats['compared']}; "
                f"missing_in_audit={audit_stats['missing_in_audit']}; mismatches={len(audit_stats['mismatches'])}"
            ),
        },
        {
            "name": "ndvi_eligibility_statuses",
            "passed": len(eligible_fields) + len(suppressed_fields) == len(fields_output)
            and len(eligible_fields) > 0 and len(suppressed_fields) > 0,
            "detail": f"eligible={eligible_fields}; suppressed={suppressed_fields}",
        },
        {
            "name": "ndvi_pairing_rules",
            "passed": all_required_pairing_rules,
            "detail": "eligible pairs one-to-one, same-sensor, <=10d, >=4 pairs, >=3 months; suppressed carry reasons",
        },
        {
            "name": "weather_seasons_complete",
            "passed": all_weather_complete and all_weather_fields_grouped and group_partition_ok,
            "detail": (
                f"groups={[(g['id'], g['field_count']) for g in weather['groups']]}; "
                f"season checks={len(weather['season_checks'])}; errors={len(weather['errors'])}"
            ),
        },
        {
            "name": "terrain_sources_loaded",
            "passed": all(f["terrain"].get("available") for f in fields_output),
            "detail": f"fallback fields={fallback_fields}; one-meter fields={terrain_one_m_fields}",
        },
        {
            "name": "field_layer_maps_built",
            "passed": all(
                f["layers"]["greenness"].get("available")
                and f["layers"]["greenness"].get("years", {}).get(str(current_year), {}).get("available")
                and f["layers"]["greenness"].get("years", {}).get(str(comparison_year), {}).get("available")
                and f["layers"]["soil"].get("available")
                and f["layers"]["terrain"].get("available")
                and (
                    f["layers"]["soil"].get("label") == "Validated read-only soil map"
                    if f["soil"].get("source_kind") == "staged_not_promoted"
                    else f["layers"]["soil"].get("label") == "Existing soil map — not validation-gated"
                )
                for f in fields_output
            ),
            "detail": (
                "greenness 2021/2025, soil and terrain layer maps built for "
                f"{sum(1 for f in fields_output if f['layers']['greenness'].get('available'))}/{len(fields_output)} fields; "
                "soil labels distinguish validated staged maps from existing live maps"
            ),
        },
        {
            "name": "soil_largest_map_unit_metric_computed",
            "passed": all(
                f["layers"]["soil"].get("largest_single_map_unit")
                and f["layers"]["soil"]["largest_single_map_unit"].get("mukey")
                and f["layers"]["soil"]["largest_single_map_unit"].get("share_of_field_pct") is not None
                and f["layers"]["soil"].get("coverage_check")
                and not f["layers"]["soil"]["coverage_check"].get("missing_mukey_joins")
                and not f["layers"]["soil"]["coverage_check"].get("extra_table_mukeys")
                and f["layers"]["soil"]["coverage_check"].get("blank_mukeys") == 0
                for f in fields_output
            ),
            "detail": (
                f"largest single map unit computed for {len(fields_output)} fields; "
                f"aggregated legend differs in {len(soil_legend_differs_fields)}/{len(fields_output)} fields "
                f"({soil_legend_differs_fields}); clean mukey joins for all fields"
            ),
        },
        {
            "name": "greenness_maps_clipped_and_observations_summarized",
            "passed": all(
                all(
                    f["layers"]["greenness"].get("years", {}).get(str(year), {}).get("clipped_to_field_boundary")
                    and f["layers"]["greenness"].get("years", {}).get(str(year), {}).get("outline_path")
                    and f["layers"]["greenness"].get("years", {}).get(str(year), {}).get("observations")
                    for year in (current_year, comparison_year)
                )
                for f in fields_output
            ),
            "detail": (
                "2025 and 2021 greenness maps clipped to field boundary with outline and per-year "
                "observation metadata for all fields"
            ),
        },
        {
            "name": "soil_drainage_map_built",
            "passed": all(
                (f["layers"]["soil"].get("drainage") or {}).get("available")
                and (f["layers"]["soil"].get("drainage") or {}).get("image", "").startswith("data:image/png,")
                and (f["layers"]["soil"].get("drainage") or {}).get("label") == DRAINAGE_VIEW_LABEL
                and (f["layers"]["soil"].get("drainage") or {}).get("legend")
                and [item.get("name") for item in (f["layers"]["soil"].get("drainage") or {}).get("palette") or []]
                    == list(DRAINAGE_ORDER)
                and [item.get("name") for item in (f["layers"]["soil"].get("drainage") or {}).get("legend") or []]
                    == [
                        name for name in DRAINAGE_ORDER
                        if any(
                            item.get("name") == name
                            for item in (f["layers"]["soil"].get("drainage") or {}).get("legend") or []
                        )
                    ]
                and abs(
                    sum(float(item.get("share_pct") or 0.0)
                        for item in (f["layers"]["soil"].get("drainage") or {}).get("legend") or [])
                    - 100.0
                ) < 0.5
                for f in fields_output
            ),
            "detail": (
                "fixed 7-class wet-to-dry drainage palette; per-field drainage map and present-class "
                "area shares derived from ssurgo_full.csv drainagecl via the dominant component rule"
            ),
        },
        {
            "name": "content_exclusions_json",
            "passed": not forbidden_tokens and not forbidden_summary_keys_present,
            "detail": f"forbidden tokens={forbidden_tokens}; forbidden summary keys={forbidden_summary_keys_present}",
        },
        {
            "name": "protected_inputs_unchanged",
            "passed": not changed and bool(before_snapshot),
            "detail": f"{len(protected_files)} protected files hashed before/after; changed={changed}",
        },
    ]
    checks_payload = {
        "generated_utc": utc_now_iso(),
        "scope": "build_dashboard.py read-only build checks",
        "output_dir": str(out_dir),
        "dashboard_json_path": str(dashboard_json_path),
        "dashboard_json_sha256": sha256_file(dashboard_json_path),
        "input_provenance": provenance,
        "staged_soil_verification": staging_verification,
        "soil_summary": {
            "staged_fields": soil_bundle.get("staged_fields", []),
            "live_fields": soil_bundle.get("live_fields", []),
            "staged_packages": staged_pkg_count,
            "live_packages": live_pkg_count,
            "all_legacy_summaries_parsed": False,
            "forbidden_summary_keys_present": forbidden_summary_keys_present,
        },
        "ndvi_summary": {
            "eligible_fields": eligible_fields,
            "suppressed_fields": suppressed_fields,
            "total_matched_pairs": total_pairs,
            "audit_cross_check": audit_stats,
        },
        "weather_summary": {
            "groups": [{"id": g["id"], "fields": g["fields"]} for g in weather["groups"]],
            "season_checks_complete": all_weather_complete,
            "errors": weather["errors"],
        },
        "terrain_summary": {
            "fallback_fields": fallback_fields,
            "one_meter_fields": terrain_one_m_fields,
        },
        "diagnostics_summary": {
            "scope": field_diagnostics.get("scope"),
            "targets_file": field_diagnostics.get("targets_file"),
            "benchmark_status_counts": field_diagnostics.get("benchmark_status_counts"),
            "target_status_counts": field_diagnostics.get("target_status_counts"),
            "indicator_count_per_field": field_diagnostics.get("indicator_count_per_field"),
            "soil_context": field_diagnostics.get("soil_context"),
        },
        "protected_inputs": {
            "files_checked": len(protected_files),
            "before_sha256": before_snapshot,
            "after_sha256": after_snapshot,
            "all_unchanged": before_snapshot == after_snapshot and bool(before_snapshot),
            "changed": changed,
        },
        "checks": checks,
        "all_passed": all(c["passed"] for c in checks),
        "render": None,
    }
    checks_path = manifests_dir / "checks.json"
    checks_path.write_text(json.dumps(checks_payload, indent=2) + "\n", encoding="utf-8")

    print(f"wrote {dashboard_json_path}")
    print(f"wrote {checks_path}")
    print(
        f"fields={len(fields_output)} eligible={len(eligible_fields)} suppressed={len(suppressed_fields)} "
        f"pairs={total_pairs} higher={higher_count} lower={lower_count}"
    )
    failed = [c for c in checks if not c["passed"]]
    if failed:
        for check in failed:
            print(f"CHECK FAILED: {check['name']}: {check['detail']}", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
