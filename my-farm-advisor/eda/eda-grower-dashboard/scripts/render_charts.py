"""Inline SVG charts for the grower historical dashboard (stdlib only)."""

from __future__ import annotations

import html
import math
from datetime import date
from typing import Any

COLORS = {
    "eligible_fill": "#99f6e4",
    "eligible_stroke": "#0f766e",
    "suppressed_fill": "#fde68a",
    "suppressed_stroke": "#b45309",
    "ineligible_fill": "#e2e8f0",
    "ineligible_stroke": "#94a3b8",
    "ink": "#0f172a",
    "muted": "#475569",
    "grid": "#cbd5e1",
    "grid_light": "#e2e8f0",
    "paper": "#ffffff",
    "panel": "#f8fafc",
    "year_2021": "#2563eb",
    "year_2021_bar": "#60a5fa",
    "year_2025": "#d97706",
    "year_2025_bar": "#f59e0b",
    "sentinel": "#0d9488",
    "landsat": "#7c3aed",
}
SENSOR_LABELS = {"sentinel": "Sentinel-2", "landsat": "Landsat"}
MONTH_TICKS = [(4, "Apr"), (5, "May"), (6, "Jun"), (7, "Jul"), (8, "Aug"), (9, "Sep")]


def esc(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def fmt(value: Any, digits: int = 1, missing: str = "—") -> str:
    if value is None:
        return missing
    try:
        return f"{float(value):.{digits}f}"
    except (TypeError, ValueError):
        return missing


def signed(value: Any, digits: int = 4, missing: str = "—") -> str:
    if value is None:
        return missing
    try:
        return f"{float(value):+.{digits}f}"
    except (TypeError, ValueError):
        return missing


def season_day_index(date_str: str) -> int:
    """0-based day index from April 1 on a fixed leap-year calendar."""
    d = date.fromisoformat(date_str)
    ordinal = date(2000, d.month, d.day).timetuple().tm_yday
    return ordinal - date(2000, 4, 1).timetuple().tm_yday


def _rects_overlap(a: list[float], b: list[float]) -> bool:
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def _label_rect(x: float, y: float, width: float, anchor: str) -> list[float]:
    if anchor == "start":
        x0, x1 = x, x + width
    elif anchor == "end":
        x0, x1 = x - width, x
    else:
        x0, x1 = x - width / 2.0, x + width / 2.0
    return [x0, y - 12.5, x1, y + 4.5]


def place_map_labels(map_data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Place map labels inside large fields and as callouts around small ones."""
    width = float(map_data["width"])
    height = float(map_data["height"])
    fields: list[tuple[dict[str, Any], list[float]]] = []
    for field in map_data["fields"]:
        pts = [pt for ring in field["rings"] for pt in ring]
        bbox = [min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)]
        fields.append((field, bbox))

    placements: dict[str, dict[str, Any]] = {}
    placed_rects: list[list[float]] = []
    small: list[tuple[float, dict[str, Any], list[float], float]] = []

    for field, bbox in fields:
        fid = field["field_id"]
        text_w = len(fid) * 6.8 + 10.0
        bw, bh = bbox[2] - bbox[0], bbox[3] - bbox[1]
        cx, cy = float(field["centroid"][0]), float(field["centroid"][1])
        if bw >= text_w + 10 and bh >= 28:
            placements[fid] = {
                "x": cx, "y": cy + 4.0, "anchor": "middle", "inside": True, "leader": None,
            }
            placed_rects.append(_label_rect(cx, cy + 4.0, text_w, "middle"))
        else:
            small.append((bw * bh, field, bbox, text_w))

    small.sort(key=lambda item: (item[0], item[1]["field_id"]))
    for _area, field, bbox, text_w in small:
        fid = field["field_id"]
        cx, cy = float(field["centroid"][0]), float(field["centroid"][1])
        obstacles: list[list[float]] = []
        for other, obb in fields:
            if other["field_id"] == fid:
                continue
            obstacles.append([obb[0] - 8, obb[1] - 8, obb[2] + 8, obb[3] + 8])
        obstacles.extend([[r[0] - 4, r[1] - 4, r[2] + 4, r[3] + 4] for r in placed_rects])

        candidates = [
            ("start", bbox[2] + 16, cy + 4.0, (bbox[2] + 2, cy, bbox[2] + 11, cy)),
            ("end", bbox[0] - 16, cy + 4.0, (bbox[0] - 2, cy, bbox[0] - 11, cy)),
            ("middle", cx, bbox[1] - 12, (cx, bbox[1] - 2, cx, bbox[1] - 8)),
            ("middle", cx, bbox[3] + 20, (cx, bbox[3] + 2, cx, bbox[3] + 8)),
        ]
        chosen: dict[str, Any] | None = None
        for anchor, lx, ly, leader in candidates:
            rect = _label_rect(lx, ly, text_w, anchor)
            if rect[0] < 8 or rect[2] > width - 8 or rect[1] < 14 or rect[3] > height - 8:
                continue
            if any(_rects_overlap(rect, ob) for ob in obstacles):
                continue
            chosen = {"x": lx, "y": ly, "anchor": anchor, "inside": False, "leader": leader}
            placed_rects.append(rect)
            break
        if chosen is None:
            lx, ly = cx, bbox[3] + 20
            rect = _label_rect(lx, ly, text_w, "middle")
            chosen = {
                "x": lx, "y": ly, "anchor": "middle", "inside": False,
                "leader": (cx, bbox[3] + 2, cx, bbox[3] + 8),
            }
            placed_rects.append(rect)
        placements[fid] = chosen
    return placements


def _field_path_d(field: dict[str, Any]) -> str:
    d_parts = []
    for ring in field["rings"]:
        if not ring:
            continue
        coords = " L ".join(f"{p[0]:.2f},{p[1]:.2f}" for p in ring)
        d_parts.append(f"M {coords} Z")
    return " ".join(d_parts)


def _append_map_north_and_scale(parts: list[str], map_data: dict[str, Any], width: float, height: float) -> None:
    # North arrow (upper right, clear of fields at top-left/center).
    nx, ny = width - 42, 40
    parts.append(
        f'<g class="map-north" aria-hidden="true">'
        f'<path d="M {nx} {ny - 18} L {nx - 8} {ny + 8} L {nx} {ny + 2} L {nx + 8} {ny + 8} Z" '
        f'fill="{COLORS["ink"]}" opacity="0.82"/>'
        f'<text x="{nx}" y="{ny + 24}" text-anchor="middle" font-size="12" font-weight="700" '
        f'fill="{COLORS["ink"]}">N</text></g>'
    )

    # Scale bar (bottom left).
    sb = map_data["scale_bar"]
    sx0, sy = 44.0, height - 24.0
    sx1 = sx0 + float(sb["pixels"])
    parts.append(
        f'<g class="map-scale" aria-label="Scale bar {esc(sb["label"])}">'
        f'<line x1="{sx0:.1f}" y1="{sy:.1f}" x2="{sx1:.1f}" y2="{sy:.1f}" stroke="{COLORS["ink"]}" stroke-width="2.4"/>'
        f'<line x1="{sx0:.1f}" y1="{sy - 4:.1f}" x2="{sx0:.1f}" y2="{sy + 4:.1f}" stroke="{COLORS["ink"]}" stroke-width="2"/>'
        f'<line x1="{sx1:.1f}" y1="{sy - 4:.1f}" x2="{sx1:.1f}" y2="{sy + 4:.1f}" stroke="{COLORS["ink"]}" stroke-width="2"/>'
        f'<text x="{sx0:.1f}" y="{sy - 8:.1f}" font-size="11" font-weight="600" fill="{COLORS["ink"]}">{esc(sb["label"])}</text>'
        f'<text x="{sx1 + 8:.1f}" y="{sy + 4:.1f}" font-size="9.5" fill="{COLORS["muted"]}">local projected metres</text></g>'
    )


def _append_map_label(parts: list[str], place: dict[str, Any], fid: str) -> None:
    if place["leader"]:
        x1, y1, x2, y2 = place["leader"]
        parts.append(
            f'<line class="map-leader" x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}"/>'
        )
    parts.append(
        f'<text class="map-label" x="{float(place["x"]):.1f}" y="{float(place["y"]):.1f}" '
        f'text-anchor="{place["anchor"]}">{esc(fid)}</text>'
    )


def render_map_svg(data: dict[str, Any], aerial: dict[str, Any] | None = None) -> str:
    """Main field map: all fields are selectable with amber-selected / indigo-unselected styling."""
    map_data = data["map"]
    width, height = map_data["width"], map_data["height"]
    placements = place_map_labels(map_data)
    ordered_fields = sorted(data["fields"], key=lambda f: f["order"])
    selected = ordered_fields[0]["field_id"] if ordered_fields else data["fields"][0]["field_id"]
    total_fields = len(map_data["fields"])
    overview = (aerial or {}).get("overview") or {}
    overview_uri = overview.get("data_uri")

    parts: list[str] = []
    parts.append(
        f'<svg id="field-map-svg" class="map-svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" role="img" '
        f'aria-label="Map of all {total_fields} fields; select any field to view its details">'
    )
    parts.append("<title>Field map</title>")
    desc = (
        "All ten fields drawn in local projected coordinates. Every field is selectable. "
        "The selected field is highlighted with an amber core outline, a dark casing and a light amber wash; "
        "unselected fields have an indigo core outline with a dark casing and no fill. "
        "Comparison status is shown separately on the greenness comparison map."
    )
    if overview_uri:
        desc += (
            " A dated USDA NAIP 2025 aerial overview sits beneath the field boundaries as landscape "
            "context only — not evidence of yield, not a cause of greenness differences and not a spray restriction."
        )
    parts.append(f"<desc>{esc(desc)}</desc>")
    parts.append(
        f'<rect x="0" y="0" width="{width}" height="{height}" rx="14" fill="{COLORS["panel"]}" '
        f'stroke="{COLORS["grid_light"]}"/>'
    )
    if overview_uri:
        parts.append(
            f'<image id="field-map-aerial" class="map-aerial" href="{overview_uri}" '
            f'x="0" y="0" width="{width}" height="{height}" preserveAspectRatio="none" '
            f'aria-hidden="true"/>'
        )

    for field in map_data["fields"]:
        fid = field["field_id"]
        aria = (
            f"{fid}: field boundary; select to view its annual greenness maps, "
            "dominant mapped soil components and terrain"
        )
        d = _field_path_d(field)
        place = placements[fid]
        parts.append(
            f'<g class="map-field{" is-selected" if fid == selected else ""}" data-field-id="{esc(fid)}" '
            f'tabindex="0" role="button" aria-pressed="{"true" if fid == selected else "false"}" '
            f'aria-label="{esc(aria)}">'
        )
        parts.append(f"<title>{esc(aria)}</title>")
        parts.append(f'<path class="field-casing" d="{d}" fill="none"/>')
        parts.append(f'<path class="field-shape" d="{d}" fill-rule="evenodd"/>')
        _append_map_label(parts, place, fid)
        parts.append("</g>")

    _append_map_north_and_scale(parts, map_data, float(width), float(height))

    parts.append("</svg>")
    return "\n".join(parts)


def render_comparison_map_svg(data: dict[str, Any]) -> str:
    """Separate interactive map for the 2025 vs 2021 matched-image greenness comparison."""
    map_data = data["map"]
    width, height = map_data["width"], map_data["height"]
    fields_by_id = {f["field_id"]: f for f in data["fields"]}
    placements = place_map_labels(map_data)
    summary = data["summary"]
    eligible_fields = list(summary.get("eligible_fields") or [])
    suppressed_fields = list(summary.get("suppressed_fields") or [])
    selected = eligible_fields[0] if eligible_fields else None
    total_fields = len(map_data["fields"])

    parts: list[str] = []
    parts.append(
        f'<svg id="comparison-map-svg" class="map-svg comparison-map-svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" role="img" '
        f'aria-label="Map of {total_fields} fields for the 2025 vs 2021 greenness comparison: '
        f'{len(eligible_fields)} can be compared and {len(suppressed_fields)} cannot be compared">'
    )
    parts.append("<title>2021–2025 greenness comparison map</title>")
    parts.append(
        "<desc>Teal fields have enough matched same-sensor images for a descriptive 2025 vs 2021 comparison "
        "and are selectable. Faded grey fields cannot be compared; each has a reason available by mouse hover, "
        "keyboard focus or the reason list beside the map.</desc>"
    )
    parts.append(
        f'<rect x="0" y="0" width="{width}" height="{height}" rx="14" fill="{COLORS["panel"]}" '
        f'stroke="{COLORS["grid_light"]}"/>'
    )

    for field in map_data["fields"]:
        fid = field["field_id"]
        meta = fields_by_id.get(fid, {})
        ndvi = meta.get("ndvi", {})
        eligible = ndvi.get("status") == "eligible"
        status = "eligible" if eligible else "ineligible"
        reasons = list(ndvi.get("suppression_reasons") or [])
        if eligible:
            metric = ndvi.get("metric") or {}
            status_text = (
                f"can be compared; {metric.get('pair_count')} matched pairs; "
                f"median difference {signed(metric.get('median_difference'))}"
            )
            selection_help = "Activate to select this field for the comparison."
            message = (
                f"{fid}: can be compared; median matched-pair NDVI difference "
                f"{signed(metric.get('median_difference'))} ({metric.get('pair_count')} pairs)."
            )
        else:
            reasons_text = "; ".join(reasons) or "insufficient comparable observations"
            status_text = f"cannot be compared: {reasons_text}"
            selection_help = "Focus or activate to view why this field cannot be compared."
            message = f"{fid} cannot be compared: {reasons_text}."
        aria = f"{fid}: {status_text}. {selection_help}"
        d = _field_path_d(field)
        place = placements[fid]
        classes = f"comparison-field {status}"
        if eligible and fid == selected:
            classes += " is-selected"
        extra_attrs = ""
        if eligible:
            extra_attrs = (
                f' aria-pressed="{"true" if fid == selected else "false"}"'
                f' data-selection-message="{esc(message)}"'
            )
        else:
            extra_attrs = (
                ' aria-disabled="true"'
                f' aria-describedby="comparison-reason-{esc(fid)}"'
                f' data-selection-message="{esc(message)}"'
            )
        parts.append(
            f'<g class="{classes}" data-field-id="{esc(fid)}" data-status="{status}" '
            f'tabindex="0" role="button"{extra_attrs} aria-label="{esc(aria)}">'
        )
        parts.append(f"<title>{esc(aria)}</title>")
        parts.append(f'<path class="comparison-shape {status}" d="{d}" fill-rule="evenodd"/>')
        _append_map_label(parts, place, fid)
        parts.append("</g>")

    _append_map_north_and_scale(parts, map_data, float(width), float(height))

    # Legend (top left, clear area left of upper fields).
    lx, ly = 64.0, 52.0
    parts.append(
        f'<g class="map-legend" aria-hidden="true">'
        f'<rect x="{lx}" y="{ly - 16}" width="300" height="70" rx="9" fill="#ffffff" fill-opacity="0.93" '
        f'stroke="{COLORS["grid"]}"/>'
        f'<rect x="{lx + 12}" y="{ly - 4}" width="16" height="11" rx="2" fill="{COLORS["eligible_fill"]}" '
        f'stroke="{COLORS["eligible_stroke"]}" stroke-width="1.4"/>'
        f'<text x="{lx + 36}" y="{ly + 6}" font-size="11" fill="{COLORS["ink"]}">Can compare ({len(eligible_fields)})</text>'
        f'<rect x="{lx + 12}" y="{ly + 17}" width="16" height="11" rx="2" fill="{COLORS["ineligible_fill"]}" '
        f'fill-opacity="0.8" stroke="{COLORS["ineligible_stroke"]}" stroke-width="1.4" stroke-dasharray="3 2"/>'
        f'<text x="{lx + 36}" y="{ly + 27}" font-size="11" fill="{COLORS["ink"]}">Cannot compare — faded grey ({len(suppressed_fields)})</text>'
        f'<text x="{lx + 12}" y="{ly + 45}" font-size="9.5" fill="{COLORS["muted"]}">Hover, focus or select a grey field for the reason</text>'
        f'</g>'
    )
    parts.append("</svg>")
    return "\n".join(parts)


def render_observation_strip_svg(data: dict[str, Any]) -> str:
    fields = sorted(data["fields"], key=lambda f: f["order"])
    width = 980.0
    left, right, top = 54.0, 18.0, 72.0
    gap_x, gap_y = 26.0, 20.0
    cols, rows = 2, math.ceil(len(fields) / 2)
    panel_w = (width - left - right - gap_x) / cols
    panel_h = 126.0
    height = top + rows * panel_h + max(rows - 1, 0) * gap_y + 26.0
    plot_left_pad, plot_right_pad = 38.0, 8.0
    plot_top_pad, plot_bottom_pad = 24.0, 22.0

    parts: list[str] = []
    parts.append(
        f'<svg id="observation-strip-svg" class="chart-svg" viewBox="0 0 {width:.0f} {height:.0f}" '
        f'width="{width:.0f}" height="{height:.0f}" role="img" '
        f'aria-label="Small-multiple chart of retained-scene field-mean NDVI observations for 2021 and 2025 by field">'
    )
    parts.append("<title>Retained-scene NDVI observations, 2021 versus 2025</title>")
    parts.append(
        "<desc>Each panel is one field, showing field-mean NDVI from April through September. "
        "Filled orange circles are 2025 retained scenes; open blue circles are 2021 retained scenes; "
        "circles meet at least 80% full-footprint coverage; x marks are retained scenes below 80% coverage.</desc>"
    )
    parts.append(
        f'<text x="18" y="24" font-size="16" font-weight="700" fill="{COLORS["ink"]}">'
        f'Retained-scene NDVI observations, 2021 vs 2025 (Apr–Sep)</text>'
    )
    parts.append(
        f'<text x="18" y="43" font-size="11.5" fill="{COLORS["muted"]}">'
        f'Field-mean NDVI on the full-footprint grid. Orange filled circle = 2025 qualified; blue open circle = 2021 qualified.</text>'
    )
    parts.append(
        f'<text x="18" y="58" font-size="11.5" fill="{COLORS["muted"]}">'
        f'× = retained scene below 80% full-footprint coverage (not coverage-qualified).</text>'
    )
    # Small legend at top right.
    lx = width - 330
    parts.append(
        f'<g font-size="10.5" fill="{COLORS["ink"]}">'
        f'<circle cx="{lx}" cy="17" r="4.5" fill="{COLORS["year_2025"]}"/>'
        f'<text x="{lx + 10}" y="20.5">2025 qualified</text>'
        f'<circle cx="{lx + 105}" cy="17" r="4.5" fill="#ffffff" stroke="{COLORS["year_2021"]}" stroke-width="1.8"/>'
        f'<text x="{lx + 115}" y="20.5">2021 qualified</text>'
        f'<text x="{lx + 214}" y="20.5" font-size="12">×</text>'
        f'<text x="{lx + 224}" y="20.5">&lt;80% retained</text></g>'
    )

    y_min, y_max = 0.0, 1.0
    for idx, field in enumerate(fields):
        col, row = idx % cols, idx // cols
        x0 = left + col * (panel_w + gap_x)
        y0 = top + row * (panel_h + gap_y)
        px0 = x0 + plot_left_pad
        px1 = x0 + panel_w - plot_right_pad
        py0 = y0 + plot_top_pad
        py1 = y0 + panel_h - plot_bottom_pad
        plot_w = px1 - px0
        plot_h = py1 - py0
        fid = field["field_id"]
        ndvi = field["ndvi"]
        eligible = ndvi.get("status") == "eligible"
        diag = ndvi.get("diagnostics", {})
        if eligible:
            metric = ndvi.get("metric") or {}
            status_text = (
                f"eligible · {metric.get('pair_count')} pairs · median {signed(metric.get('median_difference'))}"
            )
        else:
            q = diag.get("qualified_scene_counts", {})
            status_text = (
                f"insufficient · 2025:{q.get('2025', '—')} / 2021:{q.get('2021', '—')} qualified "
                f"· {diag.get('matched_pair_count', 0)} pairs"
            )
        parts.append(
            f'<g class="strip-panel" data-field-id="{esc(field["field_id"])}">'
            f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{panel_w:.1f}" height="{panel_h:.1f}" rx="8" '
            f'fill="#ffffff" stroke="{COLORS["grid_light"]}"/>'
        )
        parts.append(
            f'<text x="{x0 + 9:.1f}" y="{y0 + 15:.1f}" font-size="12" font-weight="700" '
            f'fill="{COLORS["ink"]}">{esc(field["field_id"])}</text>'
        )
        parts.append(
            f'<text x="{x0 + panel_w - 9:.1f}" y="{y0 + 15:.1f}" text-anchor="end" font-size="10.2" '
            f'fill="{COLORS["eligible_stroke"] if eligible else COLORS["suppressed_stroke"]}">{esc(status_text)}</text>'
        )
        if not eligible:
            reasons = "; ".join(ndvi.get("suppression_reasons") or [])
            parts.append(f"<title>{esc(fid)} — insufficient observations: {esc(reasons)}</title>")
        # Grid and axes.
        for tick in (0.0, 0.25, 0.5, 0.75, 1.0):
            yy = py1 - (tick - y_min) / (y_max - y_min) * plot_h
            parts.append(
                f'<line x1="{px0:.1f}" y1="{yy:.1f}" x2="{px1:.1f}" y2="{yy:.1f}" '
                f'stroke="{COLORS["grid_light"]}" stroke-width="{0.8 if tick in (0.25, 0.75) else 1.0}"/>'
            )
        for tick in (0.0, 0.5, 1.0):
            yy = py1 - (tick - y_min) / (y_max - y_min) * plot_h
            parts.append(
                f'<text x="{px0 - 5:.1f}" y="{yy + 3.5:.1f}" text-anchor="end" font-size="9.3" '
                f'fill="{COLORS["muted"]}">{tick:.1f}</text>'
            )
        month_days = [(4, "Apr"), (5, "May"), (6, "Jun"), (7, "Jul"), (8, "Aug"), (9, "Sep")]
        for month, label in month_days:
            day_idx = date(2000, month, 1).timetuple().tm_yday - date(2000, 4, 1).timetuple().tm_yday
            xx = px0 + day_idx / 182.0 * plot_w
            parts.append(
                f'<line x1="{xx:.1f}" y1="{py0:.1f}" x2="{xx:.1f}" y2="{py1:.1f}" '
                f'stroke="{COLORS["grid_light"]}" stroke-width="0.7" stroke-dasharray="2 3"/>'
            )
            parts.append(
                f'<text x="{xx:.1f}" y="{py1 + 14:.1f}" text-anchor="middle" font-size="9.3" '
                f'fill="{COLORS["muted"]}">{label}</text>'
            )
        parts.append(
            f'<rect x="{px0:.1f}" y="{py0:.1f}" width="{plot_w:.1f}" height="{plot_h:.1f}" '
            f'fill="none" stroke="{COLORS["grid"]}" stroke-width="0.9"/>'
        )
        # Observations.
        obs_sorted = sorted(
            ndvi.get("scene_observations") or [],
            key=lambda o: (0 if o.get("qualified") else 1, 0 if o.get("year") == 2021 else 1, o.get("date") or ""),
        )
        for obs in obs_sorted:
            if obs.get("ndvi_mean") is None or not obs.get("date"):
                continue
            mean = float(obs["ndvi_mean"])
            day_idx = max(0, min(182, season_day_index(obs["date"])))
            xx = px0 + day_idx / 182.0 * plot_w
            yy = py1 - (max(y_min, min(y_max, mean)) - y_min) / (y_max - y_min) * plot_h
            year = obs.get("year")
            sensor = SENSOR_LABELS.get(obs.get("sensor", ""), obs.get("sensor", ""))
            tip = (
                f"{field['field_id']} {year}-{obs['date'][5:]} · {sensor} · NDVI {mean:.4f} · "
                f"coverage {fmt(obs.get('coverage_pct'), 2)}% · "
                f"{'qualified' if obs.get('qualified') else 'retained, below 80% coverage'}"
            )
            if obs.get("qualified"):
                if year == 2021:
                    parts.append(
                        f'<circle cx="{xx:.1f}" cy="{yy:.1f}" r="4.2" fill="#ffffff" '
                        f'stroke="{COLORS["year_2021"]}" stroke-width="1.9"><title>{esc(tip)}</title></circle>'
                    )
                else:
                    parts.append(
                        f'<circle cx="{xx:.1f}" cy="{yy:.1f}" r="4.2" fill="{COLORS["year_2025"]}" '
                        f'stroke="#ffffff" stroke-width="0.8"><title>{esc(tip)}</title></circle>'
                    )
            else:
                color = COLORS["year_2021"] if year == 2021 else COLORS["year_2025"]
                parts.append(
                    f'<g opacity="0.72"><path d="M {xx - 3.4:.1f} {yy - 3.4:.1f} L {xx + 3.4:.1f} {yy + 3.4:.1f} '
                    f'M {xx - 3.4:.1f} {yy + 3.4:.1f} L {xx + 3.4:.1f} {yy - 3.4:.1f}" '
                    f'stroke="{color}" stroke-width="1.6" stroke-linecap="round"/><title>{esc(tip)}</title></g>'
                )
        parts.append("</g>")

    parts.append(
        f'<text x="18" y="{height - 8:.1f}" font-size="10" fill="{COLORS["muted"]}">'
        f'X axis: Apr 1 – Sep 30 season (month ticks). Y axis: field-mean NDVI (0–1 shared scale).</text>'
    )
    parts.append("</svg>")
    return "\n".join(parts)


def render_pair_diff_svg(data: dict[str, Any]) -> str:
    eligible = [
        f for fid in data["summary"].get("eligible_fields", [])
        for f in data["fields"] if f["field_id"] == fid
    ]
    width = 980.0
    left, right = 182.0, 106.0
    top = 100.0
    row_h = 46.0
    height = top + max(len(eligible), 1) * row_h + 48.0
    plot_x0 = left
    plot_x1 = width - right

    diffs = [float(p["difference"]) for f in eligible for p in (f["ndvi"].get("pairs") or [])]
    data_min = min(diffs) if diffs else -0.1
    data_max = max(diffs) if diffs else 0.05
    lo = min(data_min, 0.0) - 0.02
    hi = max(data_max, 0.0) + 0.02
    span = hi - lo
    step = 0.05
    for candidate in (0.01, 0.02, 0.025, 0.05, 0.1, 0.2):
        if span / candidate <= 7:
            step = candidate
            break
    tick_start = math.floor(lo / step) * step
    ticks: list[float] = []
    t = tick_start
    while t <= hi + step * 0.001:
        if t >= lo - step * 0.5:
            ticks.append(round(t, 4))
        t += step
    axis_min = min(ticks[0], 0.0)
    axis_max = max(ticks[-1], 0.0)

    def xpos(val: float) -> float:
        return plot_x0 + (val - axis_min) / (axis_max - axis_min) * (plot_x1 - plot_x0)

    sensors_present = sorted({p["sensor"] for f in eligible for p in (f["ndvi"].get("pairs") or [])})
    parts: list[str] = []
    parts.append(
        f'<svg id="matched-pair-diff-svg" class="chart-svg" viewBox="0 0 {width:.0f} {height:.0f}" '
        f'width="{width:.0f}" height="{height:.0f}" role="img" '
        f'aria-label="Dot plot of matched-pair 2025 minus 2021 field-mean NDVI differences for eligible fields">'
    )
    parts.append("<title>Matched-pair field-mean NDVI difference, 2025 minus 2021</title>")
    parts.append(
        "<desc>One row per eligible field. Each dot is a same-sensor matched scene pair within ten days; "
        "a diamond marks the field median difference. All six eligible medians are negative.</desc>"
    )
    parts.append(
        f'<text x="20" y="24" font-size="16" font-weight="700" fill="{COLORS["ink"]}">'
        f'Matched-pair NDVI difference, 2025 minus 2021</text>'
    )
    parts.append(
        f'<text x="20" y="43" font-size="11.5" fill="{COLORS["muted"]}">'
        f'Each dot = one same-sensor scene pair within ±10 days (field-mean NDVI 2025 − 2021); '
        f'diamond = field median; dashed line = zero difference.</text>'
    )
    # Legend top-right.
    lgx = width - 310
    parts.append(f'<g font-size="10.5" fill="{COLORS["ink"]}">')
    for i, sensor in enumerate(sensors_present):
        cx = lgx + i * 105
        parts.append(
            f'<circle cx="{cx}" cy="20" r="4.5" fill="{COLORS.get(sensor, "#475569")}"/>'
            f'<text x="{cx + 9}" y="23.5">{esc(SENSOR_LABELS.get(sensor, sensor))}</text>'
        )
    parts.append(
        f'<path d="M {lgx + 214} 14 l 6 6 l -6 6 l -6 -6 z" fill="{COLORS["ink"]}"/>'
        f'<text x="{lgx + 225}" y="23.5">Field median</text></g>'
    )

    # Axis grid and ticks.
    for tick in ticks:
        xx = xpos(tick)
        is_zero = abs(tick) < 1e-9
        dash_attr = 'stroke-dasharray="4 3"' if is_zero else ""
        parts.append(
            f'<line x1="{xx:.1f}" y1="{top - 14:.1f}" x2="{xx:.1f}" y2="{height - 40:.1f}" '
            f'stroke="{COLORS["ink"] if is_zero else COLORS["grid_light"]}" '
            f'stroke-width="{1.4 if is_zero else 0.9}" {dash_attr}/>'
        )
        parts.append(
            f'<text x="{xx:.1f}" y="{height - 24:.1f}" text-anchor="middle" font-size="10" '
            f'fill="{COLORS["muted"]}">{tick:+.2f}</text>'
        )
    parts.append(
        f'<text x="{(plot_x0 + plot_x1) / 2:.1f}" y="{height - 7:.1f}" text-anchor="middle" font-size="10.5" '
        f'fill="{COLORS["muted"]}">NDVI difference (2025 minus 2021, index units)</text>'
    )
    parts.append(
        f'<line x1="{plot_x0:.1f}" y1="{top - 14:.1f}" x2="{plot_x1:.1f}" y2="{top - 14:.1f}" '
        f'stroke="{COLORS["grid"]}" stroke-width="1"/>'
    )

    for idx, field in enumerate(eligible):
        fid = field["field_id"]
        ndvi = field["ndvi"]
        metric = ndvi.get("metric") or {}
        pairs = ndvi.get("pairs") or []
        yc = top + idx * row_h + row_h / 2.0
        parts.append(
            f'<g class="diff-row" data-field-id="{esc(fid)}">'
            f'<line x1="{plot_x0:.1f}" y1="{yc + row_h / 2 - 3:.1f}" x2="{plot_x1:.1f}" '
            f'y2="{yc + row_h / 2 - 3:.1f}" stroke="{COLORS["grid_light"]}" stroke-width="0.7"/>'
        )
        parts.append(
            f'<text x="20" y="{yc - 1:.1f}" font-size="12" font-weight="700" fill="{COLORS["ink"]}">{esc(fid)}</text>'
        )
        parts.append(
            f'<text x="20" y="{yc + 13:.1f}" font-size="10" fill="{COLORS["muted"]}">'
            f'{len(pairs)} pairs · {metric.get("month_count", 0)} months</text>'
        )
        n = len(pairs)
        for j, pair in enumerate(sorted(pairs, key=lambda p: (float(p["difference"]), p["date_2025"]))):
            diff = float(pair["difference"])
            offs = (j - (n - 1) / 2.0) * 5.2
            xx = xpos(diff)
            yy = yc + offs
            color = COLORS.get(pair.get("sensor", ""), "#475569")
            tip = (
                f"{fid}: 2025-{pair['date_2025'][5:]} vs 2021-{pair['date_2021'][5:]} · "
                f"{SENSOR_LABELS.get(pair.get('sensor'), pair.get('sensor'))} · "
                f"NDVI {fmt(pair.get('ndvi_2025'), 4)} vs {fmt(pair.get('ndvi_2021'), 4)} · "
                f"difference {signed(diff, 4)}"
            )
            parts.append(
                f'<circle cx="{xx:.1f}" cy="{yy:.1f}" r="4.3" fill="{color}" stroke="#ffffff" '
                f'stroke-width="0.9"><title>{esc(tip)}</title></circle>'
            )
        med = metric.get("median_difference")
        if med is not None:
            mx = xpos(float(med))
            parts.append(
                f'<path d="M {mx:.1f} {yc - 6.5:.1f} L {mx + 6:.1f} {yc:.1f} '
                f'L {mx:.1f} {yc + 6.5:.1f} L {mx - 6:.1f} {yc:.1f} Z" '
                f'fill="{COLORS["ink"]}" stroke="#ffffff" stroke-width="1"/>'
            )
            parts.append(
                f'<text x="{plot_x1 + 14:.1f}" y="{yc + 4:.1f}" font-size="11.5" font-weight="700" '
                f'fill="{COLORS["ink"]}">{signed(med)}</text>'
            )
        parts.append("</g>")

    if not eligible:
        parts.append(
            f'<text x="{plot_x0:.1f}" y="{top + 20:.1f}" font-size="12" fill="{COLORS["muted"]}">'
            f'No eligible fields in this dashboard.</text>'
        )
    parts.append("</svg>")
    return "\n".join(parts)
