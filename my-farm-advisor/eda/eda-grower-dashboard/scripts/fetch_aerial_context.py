#!/usr/bin/env python3
"""Fetch and cache approved 2025 USDA NAIP dated landscape-context imagery.

Reads ``<out-dir>/data/dashboard.json`` (for the map viewport and field
boundaries), downloads one landscape overview and ten selected-field close-ups
from the public USDA FPAC ``conus_naip`` ImageServer, verifies that the service
returns 2025 Iowa 60 cm tiles, records actual acquisition dates (including
mosaic seams), and writes local JPEG + WebP files plus
``<out-dir>/data/aerial_context.json``.

The renderer reads only the local manifest and image files produced here; it
never calls the network.  Run this script at build time with the runtime venv
(requests, Pillow, pyproj).

Usage:
    python3 scripts/fetch_aerial_context.py \\
      --out-dir /path/to/workspace/final-project-output/ia-grower [--force]
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests
from PIL import Image
from pyproj import Transformer

SERVICE_URL = "https://apps.geo.fpac.usda.gov/geo-imagery/rest/services/naip/conus_naip/ImageServer"
SOURCE_NAME = "USDA FPAC NAIP (conus_naip ImageServer)"
IMAGERY_YEAR = 2025
STATE = "IA"
CRS = "EPSG:32615"
ATTRIBUTION = "Imagery: USDA Farm Service Agency, National Agriculture Imagery Program (NAIP)."
USAGE_NOTE = (
    "Dated landscape context only — not evidence of yield, not a cause of "
    "greenness differences and not a spray restriction."
)
LICENSE = {
    "status": "public_domain_unrestricted_use",
    "references": [
        "https://www.fsa.usda.gov/Internet/FSA_Notice/ap_26.pdf",
        "https://catalog.data.gov/dataset/national-agriculture-imagery-program-naip-imagery",
    ],
    "basis": (
        "FSA Notice AP-26 states NAIP imagery has been placed in the public "
        "domain allowing unrestricted use and sharing; attribution is requested "
        "to USDA Farm Service Agency, National Agricultural Imagery Program (NAIP)."
    ),
}
OVERVIEW_EXPORT_SIZE = (1520, 1320)
CLOSEUP_EXPORT_SIZE = (900, 900)
CLOSEUP_BUFFER_M = 500.0
WEBP_QUALITY = 80
EXPORT_PARAMS = {
    "bboxSR": "32615",
    "imageSR": "32615",
    "format": "jpg",
    "pixelType": "U8",
    "compressionQuality": "90",
    "interpolation": "Bilinear",
    "f": "image",
}
CATALOG_FIELDS = "Name,year_ts,ST,QQNAME,QQDATE,MinPS,MaxPS"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _qdate_to_iso(ms: Any) -> str | None:
    if not ms:
        return None
    try:
        return datetime.fromtimestamp(float(ms) / 1000.0, timezone.utc).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OSError):
        return None


def _ring_area(ring: list[tuple[float, float]]) -> float:
    total = 0.0
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        total += x1 * y2 - x2 * y1
    return total / 2.0


def _polygon_rings(coords: Any, geom_type: str) -> list[list[tuple[float, float]]]:
    """Yield exterior/interior coordinate rings from a Polygon or MultiPolygon."""
    rings: list[list[tuple[float, float]]] = []
    if geom_type == "Polygon":
        for ring in coords:
            rings.append([(float(x), float(y)) for x, y in ring])
    elif geom_type == "MultiPolygon":
        for poly in coords:
            for ring in poly:
                rings.append([(float(x), float(y)) for x, y in ring])
    else:
        raise ValueError(f"Unsupported boundary geometry type: {geom_type}")
    return rings


def _ring_bounds(rings: list[list[tuple[float, float]]]) -> tuple[float, float, float, float]:
    xs = [x for ring in rings for x, _ in ring]
    ys = [y for ring in rings for _, y in ring]
    return min(xs), min(ys), max(xs), max(ys)


def _load_boundaries(path: Path, field_ids: list[str]) -> dict[str, list[list[tuple[float, float]]]]:
    geojson = json.loads(path.read_text(encoding="utf-8"))
    transformer = Transformer.from_crs("EPSG:4326", CRS, always_xy=True)
    boundaries: dict[str, list[list[tuple[float, float]]]] = {}
    for feature in geojson.get("features") or []:
        props = feature.get("properties") or {}
        fid = props.get("field_id")
        if fid not in field_ids:
            continue
        geometry = feature.get("geometry") or {}
        rings_4326 = _polygon_rings(geometry.get("coordinates") or [], geometry.get("type") or "")
        rings_utm: list[list[tuple[float, float]]] = []
        for ring in rings_4326:
            projected = [transformer.transform(x, y) for x, y in ring]
            rings_utm.append([(float(x), float(y)) for x, y in projected])
        boundaries[fid] = rings_utm
    missing = [fid for fid in field_ids if fid not in boundaries]
    if missing:
        raise SystemExit(f"Missing field boundaries for: {missing}")
    return boundaries


def _overview_view_bounds(map_data: dict[str, Any]) -> tuple[float, float, float, float]:
    """Derive the exact UTM view rectangle shown by the 760x660 main map SVG."""
    width = float(map_data["width"])
    height = float(map_data["height"])
    bounds = map_data["bounds_m"]
    xs: list[float] = []
    ys: list[float] = []
    for field in map_data.get("fields") or []:
        for ring in field.get("rings") or []:
            for x, y in ring:
                xs.append(float(x))
                ys.append(float(y))
    if not xs:
        raise SystemExit("dashboard.json map has no field rings")
    scale_x = (max(xs) - min(xs)) / (float(bounds["maxx"]) - float(bounds["minx"]))
    scale_y = (max(ys) - min(ys)) / (float(bounds["maxy"]) - float(bounds["miny"]))
    scale = (scale_x + scale_y) / 2.0
    x0 = float(bounds["minx"]) - min(xs) / scale
    x1 = x0 + width / scale
    y_top = float(bounds["maxy"]) + min(ys) / scale
    y0 = y_top - height / scale
    return x0, y0, x1, y_top


def _request_bytes(session: requests.Session, url: str, params: dict[str, Any], *, attempts: int = 3) -> requests.Response:
    last_error: Exception | None = None
    for _ in range(attempts):
        try:
            response = session.get(url, params=params, timeout=120)
            response.raise_for_status()
            return response
        except Exception as exc:  # pragma: no cover - network retry path
            last_error = exc
    raise SystemExit(f"Request failed after {attempts} attempts: {url} ({last_error})")


def _query_catalog(
    session: requests.Session, bbox: tuple[float, float, float, float]
) -> list[dict[str, Any]]:
    params = {
        "where": f"year_ts={IMAGERY_YEAR} AND ST='{STATE}'",
        "geometry": ",".join(f"{v:.6f}" for v in bbox),
        "geometryType": "esriGeometryEnvelope",
        "inSR": "32615",
        "spatialRel": "esriSpatialRelIntersects",
        "outFields": CATALOG_FIELDS,
        "returnGeometry": "false",
        "f": "json",
    }
    response = _request_bytes(session, SERVICE_URL + "/query", params)
    payload = response.json()
    if payload.get("error"):
        raise SystemExit(f"Catalog query error: {payload['error']}")
    items: list[dict[str, Any]] = []
    for feature in payload.get("features") or []:
        attrs = feature.get("attributes") or {}
        name = str(attrs.get("Name") or "")
        year_ts = attrs.get("year_ts")
        if year_ts != IMAGERY_YEAR:
            raise SystemExit(f"Catalog returned a non-{IMAGERY_YEAR} item: {name} year_ts={year_ts}")
        if attrs.get("ST") != STATE:
            raise SystemExit(f"Catalog returned a non-{STATE} item: {name} ST={attrs.get('ST')}")
        if "_060_" not in name or f"_{IMAGERY_YEAR}" not in name:
            raise SystemExit(f"Catalog returned an unexpected tile/resolution name: {name}")
        items.append(
            {
                "name": name,
                "year": year_ts,
                "state": attrs.get("ST"),
                "qq_name": attrs.get("QQNAME"),
                "acquisition_date": _qdate_to_iso(attrs.get("QQDATE")),
                "min_pixel_size_m": attrs.get("MinPS"),
                "max_pixel_size_m": attrs.get("MaxPS"),
            }
        )
    if not items:
        raise SystemExit(f"No {IMAGERY_YEAR} {STATE} NAIP catalog tiles intersect bbox {bbox}")
    items.sort(key=lambda item: item["name"])
    return items


def _identify_center(
    session: requests.Session, x: float, y: float
) -> dict[str, Any]:
    params = {
        "geometry": json.dumps({"x": x, "y": y, "spatialReference": {"wkid": 32615}}),
        "geometryType": "esriGeometryPoint",
        "inSR": "32615",
        "returnCatalogItems": "true",
        "returnGeometry": "false",
        "f": "json",
    }
    response = _request_bytes(session, SERVICE_URL + "/identify", params)
    payload = response.json()
    catalog = ((payload.get("catalogItems") or {}).get("features") or [])
    active = []
    for feature in catalog:
        attrs = feature.get("attributes") or {}
        # identify also lists service-level overview/pyramid rasters whose
        # year_ts is null; the NAIP source tiles carry year_ts and QDATE.
        if attrs.get("year_ts") is None:
            continue
        active.append(
            {
                "name": str(attrs.get("Name") or ""),
                "year": attrs.get("year_ts"),
                "acquisition_date": _qdate_to_iso(attrs.get("QQDATE")),
            }
        )
    if not active:
        raise SystemExit(f"identify returned no active NAIP year tile at {x}, {y}")
    if any(item["year"] != IMAGERY_YEAR for item in active):
        raise SystemExit(f"identify returned a non-{IMAGERY_YEAR} item: {active}")
    return {
        "location_utm": [round(x, 3), round(y, 3)],
        "pixel_values": payload.get("value"),
        "active_tiles": active,
    }


def _export_jpeg(
    session: requests.Session,
    bbox: tuple[float, float, float, float],
    size: tuple[int, int],
    cache_path: Path,
    *,
    force: bool,
) -> bytes:
    if not force and cache_path.is_file():
        cached = cache_path.read_bytes()
        try:
            with Image.open(io.BytesIO(cached)) as im:
                if im.format == "JPEG" and im.size == size and im.mode == "RGB":
                    return cached
        except Exception:
            pass
    params = dict(EXPORT_PARAMS)
    params["bbox"] = ",".join(f"{v:.6f}" for v in bbox)
    params["size"] = f"{size[0]},{size[1]}"
    response = _request_bytes(session, SERVICE_URL + "/exportImage", params)
    content_type = response.headers.get("content-type", "")
    if not content_type.startswith("image/jpeg"):
        raise SystemExit(
            f"exportImage returned unexpected content-type {content_type!r} for bbox {bbox}"
        )
    content = response.content
    with Image.open(io.BytesIO(content)) as im:
        if im.format != "JPEG" or im.size != size or im.mode != "RGB":
            raise SystemExit(
                f"exportImage returned {im.format} {im.size} {im.mode}, expected JPEG {size} RGB"
            )
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_bytes(content)
    return content


def _save_webp(jpeg_bytes: bytes, path: Path, expected_size: tuple[int, int]) -> tuple[bytes, dict[str, Any]]:
    with Image.open(io.BytesIO(jpeg_bytes)) as im:
        rgb = im.convert("RGB")
        buf = io.BytesIO()
        rgb.save(buf, format="WEBP", quality=WEBP_QUALITY, method=6)
        webp_bytes = buf.getvalue()
    with Image.open(io.BytesIO(webp_bytes)) as check:
        if check.format != "WEBP" or check.size != expected_size or check.mode != "RGB":
            raise SystemExit(
                f"WebP verification failed for {path}: {check.format} {check.size} {check.mode}"
            )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(webp_bytes)
    return webp_bytes, {
        "format": "WEBP",
        "quality": WEBP_QUALITY,
        "width": expected_size[0],
        "height": expected_size[1],
        "bytes": len(webp_bytes),
        "sha256": sha256_bytes(webp_bytes),
    }


def _path_d_from_pixels(rings_px: list[list[list[float]]]) -> str:
    parts: list[str] = []
    for ring in rings_px:
        if not ring:
            continue
        coords = " L ".join(f"{x:.2f},{y:.2f}" for x, y in ring)
        parts.append(f"M {coords} Z")
    return " ".join(parts)


def _date_summary(items: list[dict[str, Any]]) -> dict[str, Any]:
    dates = sorted({item["acquisition_date"] for item in items if item.get("acquisition_date")})
    if not dates:
        raise SystemExit("No acquisition dates found in catalog items")
    seam = len(dates) > 1
    if seam:
        seam_note = (
            f"Acquired {', '.join(dates)}; this mosaic crosses a date seam "
            "between imagery dates."
        )
    else:
        seam_note = f"Acquired {dates[0]}."
    return {
        "acquisition_dates": dates,
        "mosaic_seam": seam,
        "seam_note": seam_note,
    }


def _catalog_for_export(
    session: requests.Session,
    bbox: tuple[float, float, float, float],
    center: tuple[float, float],
) -> dict[str, Any]:
    items = _query_catalog(session, bbox)
    date_info = _date_summary(items)
    center_info = _identify_center(session, *center)
    return {
        "catalog_items": items,
        "tile_names": [item["name"] for item in items],
        **date_info,
        "center_identify": center_info,
    }


def fetch_aerial_context(out_dir: Path, *, force: bool = False) -> dict[str, Any]:
    json_path = out_dir / "data" / "dashboard.json"
    if not json_path.is_file():
        raise SystemExit(f"dashboard.json not found: {json_path}")
    data = json.loads(json_path.read_text(encoding="utf-8"))
    field_ids = [f["field_id"] for f in sorted(data.get("fields") or [], key=lambda f: f.get("order", 0))]
    if len(field_ids) != 10:
        raise SystemExit(f"Expected 10 fields, found {len(field_ids)}")
    provenance = data.get("provenance") or {}
    boundary_path = Path(provenance.get("boundary_path") or "")
    if not boundary_path.is_file():
        raise SystemExit(f"Boundary GeoJSON not found: {boundary_path}")

    aerial_dir = out_dir / "assets" / "aerial"
    aerial_dir.mkdir(parents=True, exist_ok=True)
    boundaries_utm = _load_boundaries(boundary_path, field_ids)

    session = requests.Session()
    session.headers.update({"User-Agent": "my-farm-advisor-dashboard/1.0 (offline dated context export)"})

    overview_bbox = tuple(round(v, 6) for v in _overview_view_bounds(data["map"]))
    overview_minx, overview_miny, overview_maxx, overview_maxy = overview_bbox
    overview_center = (
        (overview_minx + overview_maxx) / 2.0,
        (overview_miny + overview_maxy) / 2.0,
    )
    overview_jpeg_path = aerial_dir / "naip_2025_overview.jpg"
    overview_webp_path = aerial_dir / "naip_2025_overview.webp"
    overview_jpeg = _export_jpeg(
        session, overview_bbox, OVERVIEW_EXPORT_SIZE, overview_jpeg_path, force=force
    )
    overview_webp, overview_webp_meta = _save_webp(
        overview_jpeg, overview_webp_path, OVERVIEW_EXPORT_SIZE
    )
    overview_catalog = _catalog_for_export(session, overview_bbox, overview_center)
    overview_record = {
        "id": "field-map-aerial",
        "role": "main_map_overview",
        "file": f"assets/aerial/{overview_webp_path.name}",
        "jpeg_file": f"assets/aerial/{overview_jpeg_path.name}",
        "crs": CRS,
        "bbox_utm": list(overview_bbox),
        "extent_m": {
            "width": round(overview_maxx - overview_minx, 3),
            "height": round(overview_maxy - overview_miny, 3),
        },
        "export_size": {
            "width": OVERVIEW_EXPORT_SIZE[0],
            "height": OVERVIEW_EXPORT_SIZE[1],
        },
        "display_size": {
            "width": int(data["map"]["width"]),
            "height": int(data["map"]["height"]),
        },
        "jpeg": {
            "format": "JPEG",
            "width": OVERVIEW_EXPORT_SIZE[0],
            "height": OVERVIEW_EXPORT_SIZE[1],
            "bytes": len(overview_jpeg),
            "sha256": sha256_bytes(overview_jpeg),
        },
        "webp": overview_webp_meta,
        **overview_catalog,
    }

    closeups: dict[str, Any] = {}
    for fid in field_ids:
        rings_utm = boundaries_utm[fid]
        minx, miny, maxx, maxy = _ring_bounds(rings_utm)
        cx, cy = (minx + maxx) / 2.0, (miny + maxy) / 2.0
        side = max(maxx - minx, maxy - miny) + 2.0 * CLOSEUP_BUFFER_M
        bbox = tuple(
            round(v, 6)
            for v in (cx - side / 2.0, cy - side / 2.0, cx + side / 2.0, cy + side / 2.0)
        )
        bx0, by0, bx1, by1 = bbox
        jpeg_path = aerial_dir / f"naip_2025_{fid}.jpg"
        webp_path = aerial_dir / f"naip_2025_{fid}.webp"
        jpeg = _export_jpeg(session, bbox, CLOSEUP_EXPORT_SIZE, jpeg_path, force=force)
        _webp, webp_meta = _save_webp(jpeg, webp_path, CLOSEUP_EXPORT_SIZE)
        catalog = _catalog_for_export(session, bbox, (cx, cy))
        rings_px: list[list[list[float]]] = []
        for ring in rings_utm:
            px_ring = [
                [
                    round((x - bx0) / (bx1 - bx0) * CLOSEUP_EXPORT_SIZE[0], 2),
                    round((by1 - y) / (by1 - by0) * CLOSEUP_EXPORT_SIZE[1], 2),
                ]
                for x, y in ring
            ]
            rings_px.append(px_ring)
        closeups[fid] = {
            "id": f"aerial-{fid}",
            "role": "selected_field_closeup",
            "file": f"assets/aerial/{webp_path.name}",
            "jpeg_file": f"assets/aerial/{jpeg_path.name}",
            "crs": CRS,
            "bbox_utm": list(bbox),
            "field_bbox_utm": [round(minx, 6), round(miny, 6), round(maxx, 6), round(maxy, 6)],
            "field_center_utm": [round(cx, 6), round(cy, 6)],
            "buffer_m": CLOSEUP_BUFFER_M,
            "side_m": round(side, 3),
            "export_size": {
                "width": CLOSEUP_EXPORT_SIZE[0],
                "height": CLOSEUP_EXPORT_SIZE[1],
            },
            "display_size": {
                "width": CLOSEUP_EXPORT_SIZE[0],
                "height": CLOSEUP_EXPORT_SIZE[1],
            },
            "jpeg": {
                "format": "JPEG",
                "width": CLOSEUP_EXPORT_SIZE[0],
                "height": CLOSEUP_EXPORT_SIZE[1],
                "bytes": len(jpeg),
                "sha256": sha256_bytes(jpeg),
            },
            "webp": webp_meta,
            "boundary_rings_px": rings_px,
            "boundary_path_d": _path_d_from_pixels(rings_px),
            **catalog,
        }

    manifest = {
        "schema_version": "1.0",
        "generated_utc": utc_now_iso(),
        "source": {
            "name": SOURCE_NAME,
            "imagery_year": IMAGERY_YEAR,
            "state": STATE,
            "service_url": SERVICE_URL,
            "service_resolution_m": 0.6,
            "export_format": "JPEG transcode to WebP",
            "option": "B (overview plus ten selected-field close-ups)",
            "requested_bbox_crs": CRS,
        },
        "license": LICENSE,
        "attribution": ATTRIBUTION,
        "usage_note": USAGE_NOTE,
        "not_for": [
            "evidence of yield",
            "causal explanation of greenness differences",
            "spray restrictions or management prescriptions",
        ],
        "overview": overview_record,
        "closeups": closeups,
    }
    manifest_path = out_dir / "data" / "aerial_context.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out-dir", required=True)
    parser.add_argument(
        "--force",
        action="store_true",
        help="re-download JPEG exports even if valid cached JPEGs already exist",
    )
    args = parser.parse_args()
    out_dir = Path(args.out_dir).expanduser().resolve()
    manifest = fetch_aerial_context(out_dir, force=args.force)
    overview = manifest["overview"]
    closeups = manifest["closeups"]
    total_webp = overview["webp"]["bytes"] + sum(v["webp"]["bytes"] for v in closeups.values())
    print(f"wrote {out_dir / 'data' / 'aerial_context.json'}")
    print(
        f"overview dates={overview['acquisition_dates']} seam={overview['mosaic_seam']} "
        f"webp={overview['webp']['bytes']} bytes"
    )
    for fid, record in closeups.items():
        print(
            f"{fid}: dates={record['acquisition_dates']} seam={record['mosaic_seam']} "
            f"webp={record['webp']['bytes']} bytes"
        )
    print(f"total webp bytes={total_webp}")


if __name__ == "__main__":
    try:
        main()
    except requests.RequestException as exc:  # pragma: no cover - network failures
        print(f"Network error: {exc}", file=sys.stderr)
        raise SystemExit(1)
