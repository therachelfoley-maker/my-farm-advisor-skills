"""Interactive inline-SVG weather figure for the grower dashboard (stdlib only).

Server-renders the approved default state (Series A, 2025 compared with 2021,
April selected) and embeds the approved vanilla-JavaScript renderer so every
control, month target and table redraw works offline in the single HTML file.
"""

from __future__ import annotations

import html
import json
import math
from pathlib import Path
from typing import Any

from render_charts import esc

MONTHS = [
    {"n": 4, "name": "April", "short": "Apr"},
    {"n": 5, "name": "May", "short": "May"},
    {"n": 6, "name": "June", "short": "Jun"},
    {"n": 7, "name": "July", "short": "Jul"},
    {"n": 8, "name": "August", "short": "Aug"},
    {"n": 9, "name": "September", "short": "Sep"},
]
METRICS = [
    {"key": "precip_mm", "label": "Rainfall", "unit": "mm", "digits": 1},
    {"key": "mean_tmax_c", "label": "Mean daily max", "unit": "°C", "digits": 2},
    {"key": "mean_tmin_c", "label": "Mean daily min", "unit": "°C", "digits": 2},
    {"key": "gdd_base10", "label": "GDD (base 10 °C)", "unit": "degree-days", "digits": 1},
]
CHART = {
    "W": 980,
    "H": 604,
    "X0": 76,
    "X1": 894,
    "TOP_Y0": 38,
    "TOP_Y1": 306,
    "BOT_Y0": 368,
    "BOT_Y1": 534,
    "PRECIP_MAX": 300,
    "TEMP_MIN": -5,
    "TEMP_MAX": 35,
    "GDD_MAX": 500,
    "PRECIP_TICKS": [0, 100, 200, 300],
    "TEMP_TICKS": [-5, 0, 10, 20, 30],
    "GDD_TICKS": [0, 100, 200, 300, 400, 500],
    "BAR_W": 24,
    "BAR_GAP": 6,
}
SLOT = (CHART["X1"] - CHART["X0"]) / len(MONTHS)


def _js_esc(value: Any) -> str:
    text = "" if value is None else str(value)
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&#39;")
    )


def _num(value: Any, digits: int) -> str:
    if value is None or value == "":
        return "—"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    if not math.isfinite(number):
        return "—"
    return f"{number:.{digits}f}"


def _month_by_number(month: Any) -> dict[str, Any] | None:
    try:
        number = int(month)
    except (TypeError, ValueError):
        return None
    for item in MONTHS:
        if item["n"] == number:
            return item
    return None


def _month_name(month: Any) -> str:
    item = _month_by_number(month)
    return item["name"] if item else str(month)


def _get_group(payload: dict[str, Any], series_id: Any) -> dict[str, Any]:
    groups = payload.get("groups") or []
    for group in groups:
        if group.get("id") == series_id:
            return group
    return groups[0]


def _rows_by_month(group: dict[str, Any], year: Any) -> dict[int, dict[str, Any]]:
    rows = (group.get("monthly") or {}).get(str(year)) or []
    return {int(row["month"]): row for row in rows}


def _slot_left(index: int) -> float:
    return CHART["X0"] + index * SLOT


def _slot_center(index: int) -> float:
    return CHART["X0"] + (index + 0.5) * SLOT


def _y_pos(value: Any, y0: float, y1: float, min_value: float, max_value: float) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        v = min_value
    if not math.isfinite(v):
        v = min_value
    v = max(min_value, min(max_value, v))
    return y1 - ((v - min_value) / (max_value - min_value)) * (y1 - y0)


def _path_d(points: list[tuple[float, float]]) -> str:
    return " ".join(
        ("M" if index == 0 else "L") + f" {x:.1f} {y:.1f}"
        for index, (x, y) in enumerate(points)
    )


def _temp_points(
    rows: dict[int, dict[str, Any]], y0: float, y1: float, field: str
) -> list[dict[str, float]]:
    points = []
    for index, month in enumerate(MONTHS):
        rec = rows.get(month["n"])
        if not rec or rec.get(field) is None:
            continue
        points.append({
            "month": month["n"],
            "x": _slot_center(index),
            "y": _y_pos(rec.get(field), y0, y1, CHART["TEMP_MIN"], CHART["TEMP_MAX"]),
        })
    return points


def _diamond_points(cx: float, cy: float, r: float) -> str:
    return " ".join([
        f"{cx},{cy - r}",
        f"{cx + r},{cy}",
        f"{cx},{cy + r}",
        f"{cx - r},{cy}",
    ])


def _record_description(record: dict[str, Any] | None, year: Any) -> str:
    if not record:
        return f"{year}: no data"
    return (
        f"{year}: rainfall {_num(record.get('precip_mm'), 1)} millimetres, mean daily maximum temperature "
        f"{_num(record.get('mean_tmax_c'), 2)} degrees Celsius, mean daily minimum temperature "
        f"{_num(record.get('mean_tmin_c'), 2)} degrees Celsius, growing degree-days "
        f"{_num(record.get('gdd_base10'), 1)}"
    )


def _series_title(group: dict[str, Any]) -> str:
    count = int(group.get("fieldCount") or 0)
    return f"Series {group['id']} — {count} {'field' if count == 1 else 'fields'}"


def chart_svg(payload: dict[str, Any], state: dict[str, Any]) -> str:
    """Port of the approved weather-figure chart renderer (default state server-side)."""
    group = _get_group(payload, state.get("series"))
    primary_rows = _rows_by_month(group, state.get("primary"))
    compare = state.get("compare")
    compare_rows = _rows_by_month(group, compare) if compare else None
    selected = int(state.get("month"))
    parts: list[str] = []
    year_phrase = f"{state.get('primary')} compared with {compare}" if compare else str(state.get("primary"))
    title = f"Series {group['id']} weather for {year_phrase}, April to September"
    desc = (
        "Two aligned monthly panels with a shared April to September month axis. The top panel shows "
        "monthly rainfall as bars in millimetres on the left axis, and monthly mean daily maximum and "
        "minimum temperature as lines in degrees Celsius on the right axis. Maximum temperature uses "
        "circular markers and minimum temperature uses diamond markers. The lower panel shows monthly "
        "growing degree-days, base 10 degrees Celsius, as bars in degree-days. "
        + (
            f"{state.get('primary')} is shown with solid bars, solid lines and filled markers; "
            f"{compare} is shown with outlined bars, dashed lines and hollow markers. "
            if compare
            else f"Only {state.get('primary')} is shown. "
        )
        + "Use the month buttons, month readout and monthly table for exact values without hovering."
    )
    parts.append(f'<title id="weather-chart-title">{_js_esc(title)}</title>')
    parts.append(f'<desc id="weather-chart-desc">{_js_esc(desc)}</desc>')
    parts.append('<g aria-hidden="true">')

    month_numbers = [m["n"] for m in MONTHS]
    sel_idx = month_numbers.index(selected) if selected in month_numbers else -1
    if sel_idx >= 0:
        parts.append(
            f'<rect class="month-highlight" x="{_slot_left(sel_idx) + 5:.1f}" y="{CHART["TOP_Y0"] - 4}" '
            f'width="{SLOT - 10:.1f}" height="{CHART["BOT_Y1"] - CHART["TOP_Y0"] + 8}" rx="8"/>'
        )

    parts.append(
        f'<text class="axis-title axis-rain" x="{CHART["X0"]}" y="21">Rainfall (mm, left axis)</text>'
    )
    parts.append(
        f'<text class="axis-title axis-temp" x="{CHART["X1"]}" y="21" text-anchor="end">'
        "Mean daily temperature (°C, right axis)</text>"
    )
    parts.append(
        f'<text class="axis-title axis-gdd" x="{CHART["X0"]}" y="{CHART["BOT_Y0"] - 16}">'
        "Growing degree-days — monthly sum (degree-days, base 10 °C)</text>"
    )

    for tick in CHART["PRECIP_TICKS"]:
        y = _y_pos(tick, CHART["TOP_Y0"], CHART["TOP_Y1"], 0, CHART["PRECIP_MAX"])
        parts.append(
            f'<line class="grid-line" x1="{CHART["X0"]}" y1="{y:.1f}" x2="{CHART["X1"]}" y2="{y:.1f}"/>'
        )
        parts.append(
            f'<text class="tick-label" x="{CHART["X0"] - 9}" y="{y + 4:.1f}" text-anchor="end">{tick}</text>'
        )

    for tick in CHART["TEMP_TICKS"]:
        y = _y_pos(tick, CHART["TOP_Y0"], CHART["TOP_Y1"], CHART["TEMP_MIN"], CHART["TEMP_MAX"])
        parts.append(
            f'<line class="tick-mark" x1="{CHART["X1"]}" y1="{y:.1f}" x2="{CHART["X1"] + 5}" y2="{y:.1f}"/>'
        )
        parts.append(
            f'<text class="tick-label" x="{CHART["X1"] + 9}" y="{y + 4:.1f}">{tick}</text>'
        )

    for tick in CHART["GDD_TICKS"]:
        y = _y_pos(tick, CHART["BOT_Y0"], CHART["BOT_Y1"], 0, CHART["GDD_MAX"])
        parts.append(
            f'<line class="grid-line" x1="{CHART["X0"]}" y1="{y:.1f}" x2="{CHART["X1"]}" y2="{y:.1f}"/>'
        )
        parts.append(
            f'<text class="tick-label" x="{CHART["X0"] - 9}" y="{y + 4:.1f}" text-anchor="end">{tick}</text>'
        )

    for index in range(1, len(MONTHS)):
        bx = f"{_slot_left(index):.1f}"
        parts.append(
            f'<line class="grid-line month-boundary" x1="{bx}" y1="{CHART["TOP_Y0"]}" '
            f'x2="{bx}" y2="{CHART["TOP_Y1"]}"/>'
        )
        parts.append(
            f'<line class="grid-line month-boundary" x1="{bx}" y1="{CHART["BOT_Y0"]}" '
            f'x2="{bx}" y2="{CHART["BOT_Y1"]}"/>'
        )

    for index, month in enumerate(MONTHS):
        cx = _slot_center(index)
        rec_p = primary_rows.get(month["n"])
        rec_c = compare_rows.get(month["n"]) if compare_rows else None
        primary_x = cx - (CHART["BAR_W"] + CHART["BAR_GAP"] / 2) if compare else cx - CHART["BAR_W"] / 2
        compare_x = cx + CHART["BAR_GAP"] / 2
        if rec_p and rec_p.get("precip_mm") is not None:
            y_p = _y_pos(rec_p["precip_mm"], CHART["TOP_Y0"], CHART["TOP_Y1"], 0, CHART["PRECIP_MAX"])
            parts.append(
                f'<rect class="bar bar-primary rain" x="{primary_x:.1f}" y="{y_p:.1f}" '
                f'width="{CHART["BAR_W"]}" height="{max(CHART["TOP_Y1"] - y_p, 0.8):.1f}" rx="2.5"/>'
            )
        if rec_c and rec_c.get("precip_mm") is not None:
            y_c = _y_pos(rec_c["precip_mm"], CHART["TOP_Y0"], CHART["TOP_Y1"], 0, CHART["PRECIP_MAX"])
            parts.append(
                f'<rect class="bar bar-compare rain" x="{compare_x:.1f}" y="{y_c:.1f}" '
                f'width="{CHART["BAR_W"]}" height="{max(CHART["TOP_Y1"] - y_c, 0.8):.1f}" rx="2.5"/>'
            )

    primary_groups = [
        {"role": "primary", "metric": "tmax", "shape": "circle",
         "pts": _temp_points(primary_rows, CHART["TOP_Y0"], CHART["TOP_Y1"], "mean_tmax_c")},
        {"role": "primary", "metric": "tmin", "shape": "diamond",
         "pts": _temp_points(primary_rows, CHART["TOP_Y0"], CHART["TOP_Y1"], "mean_tmin_c")},
    ]
    primary_groups = [pg for pg in primary_groups if pg["pts"]]
    compare_groups = [
        {"role": "compare", "metric": "tmax", "shape": "circle",
         "pts": _temp_points(compare_rows, CHART["TOP_Y0"], CHART["TOP_Y1"], "mean_tmax_c")},
        {"role": "compare", "metric": "tmin", "shape": "diamond",
         "pts": _temp_points(compare_rows, CHART["TOP_Y0"], CHART["TOP_Y1"], "mean_tmin_c")},
    ] if compare_rows else []
    compare_groups = [pg for pg in compare_groups if pg["pts"]]

    for pg in primary_groups:
        d = _path_d([(p["x"], p["y"]) for p in pg["pts"]])
        parts.append(f'<path class="temp-underlay" d="{d}"/>')
        parts.append(f'<path class="temp-line {pg["role"]} {pg["metric"]}" d="{d}"/>')
    for pg in compare_groups:
        d = _path_d([(p["x"], p["y"]) for p in pg["pts"]])
        parts.append(f'<path class="temp-line {pg["role"]} {pg["metric"]}" d="{d}"/>')

    def marker(pg: dict[str, Any], point: dict[str, float]) -> str:
        is_sel = point["month"] == selected
        if pg["role"] == "compare":
            r = (5.4 if pg["shape"] == "diamond" else 4.9) + (0.8 if is_sel else 0)
        else:
            r = (3.7 if pg["shape"] == "diamond" else 3.3) + (0.9 if is_sel else 0)
        cls = f"temp-point {pg['role']} {pg['metric']}" + (" is-selected" if is_sel else "")
        if pg["shape"] == "diamond":
            return f'<polygon class="{cls}" points="{_diamond_points(point["x"], point["y"], r)}"/>'
        return f'<circle class="{cls}" cx="{point["x"]:.1f}" cy="{point["y"]:.1f}" r="{r:.1f}"/>'

    for pg in compare_groups:
        for pt in pg["pts"]:
            parts.append(marker(pg, pt))
    for pg in primary_groups:
        for pt in pg["pts"]:
            parts.append(marker(pg, pt))

    for index, month in enumerate(MONTHS):
        cx = _slot_center(index)
        rec_p = primary_rows.get(month["n"])
        rec_c = compare_rows.get(month["n"]) if compare_rows else None
        primary_x = cx - (CHART["BAR_W"] + CHART["BAR_GAP"] / 2) if compare else cx - CHART["BAR_W"] / 2
        compare_x = cx + CHART["BAR_GAP"] / 2
        if rec_p and rec_p.get("gdd_base10") is not None:
            y_p = _y_pos(rec_p["gdd_base10"], CHART["BOT_Y0"], CHART["BOT_Y1"], 0, CHART["GDD_MAX"])
            parts.append(
                f'<rect class="bar bar-primary gdd" x="{primary_x:.1f}" y="{y_p:.1f}" '
                f'width="{CHART["BAR_W"]}" height="{max(CHART["BOT_Y1"] - y_p, 0.8):.1f}" rx="2.5"/>'
            )
        if rec_c and rec_c.get("gdd_base10") is not None:
            y_c = _y_pos(rec_c["gdd_base10"], CHART["BOT_Y0"], CHART["BOT_Y1"], 0, CHART["GDD_MAX"])
            parts.append(
                f'<rect class="bar bar-compare gdd" x="{compare_x:.1f}" y="{y_c:.1f}" '
                f'width="{CHART["BAR_W"]}" height="{max(CHART["BOT_Y1"] - y_c, 0.8):.1f}" rx="2.5"/>'
            )

    parts.append(
        f'<rect class="panel-frame" x="{CHART["X0"]}" y="{CHART["TOP_Y0"]}" width="{CHART["X1"] - CHART["X0"]}" '
        f'height="{CHART["TOP_Y1"] - CHART["TOP_Y0"]}"/>'
    )
    parts.append(
        f'<rect class="panel-frame" x="{CHART["X0"]}" y="{CHART["BOT_Y0"]}" width="{CHART["X1"] - CHART["X0"]}" '
        f'height="{CHART["BOT_Y1"] - CHART["BOT_Y0"]}"/>'
    )

    for index, month in enumerate(MONTHS):
        cx = _slot_center(index)
        is_sel = month["n"] == selected
        parts.append(
            f'<text class="month-label{" is-selected" if is_sel else ""}" x="{cx:.1f}" '
            f'y="{CHART["BOT_Y1"] + 22}" text-anchor="middle">{month["name"]}</text>'
        )
        if is_sel:
            parts.append(
                f'<line class="month-underline" x1="{cx - 17:.1f}" y1="{CHART["BOT_Y1"] + 29}" '
                f'x2="{cx + 17:.1f}" y2="{CHART["BOT_Y1"] + 29}"/>'
            )
    parts.append(
        f'<text class="axis-title axis-months" x="{(CHART["X0"] + CHART["X1"]) / 2:.1f}" '
        'y="588" text-anchor="middle">Month (April–September)</text>'
    )
    parts.append("</g>")

    parts.append('<g class="month-hits" role="group" aria-label="Inspect a month">')
    for index, month in enumerate(MONTHS):
        left = _slot_left(index)
        rec_p = primary_rows.get(month["n"])
        rec_c = compare_rows.get(month["n"]) if compare_rows else None
        label = (
            f"{month['name']} {state.get('primary')}, series {group['id']}. "
            f"{_record_description(rec_p, state.get('primary'))}"
        )
        if compare:
            label += (
                f". {_record_description(rec_c, compare)}, compared with {state.get('primary')}"
            )
        label += ". Activate to inspect this month."
        parts.append(
            f'<rect class="month-hit" x="{left + 4:.1f}" y="{CHART["TOP_Y0"] - 2}" '
            f'width="{SLOT - 8:.1f}" height="{CHART["BOT_Y1"] + 30 - CHART["TOP_Y0"] + 2}" rx="7" '
            f'data-month="{month["n"]}" tabindex="0" role="button" '
            f'aria-pressed="{"true" if month["n"] == selected else "false"}" '
            f'aria-label="{_js_esc(label)}"/>'
        )
    parts.append("</g>")
    return "".join(parts)


def table_html(payload: dict[str, Any], state: dict[str, Any]) -> str:
    group = _get_group(payload, state.get("series"))
    primary_rows = _rows_by_month(group, state.get("primary"))
    compare = state.get("compare")
    compare_rows = _rows_by_month(group, compare) if compare else None
    selected = int(state.get("month"))
    count = int(group.get("fieldCount") or 0)
    caption = (
        f"Monthly weather values for series {group['id']} ({count} {'field' if count == 1 else 'fields'}), "
        f"{state.get('primary')}"
        + (f" compared with {compare}" if compare else "")
        + "; April to September. Rainfall is the monthly total in millimetres; temperature values are "
        "monthly mean daily maximum and minimum in degrees Celsius; GDD is the monthly sum in "
        "degree-days, base 10 degrees Celsius."
    )
    out = [f"<caption>{_js_esc(caption)}</caption>", "<thead>"]
    if compare:
        out.append(
            '<tr><th scope="col" rowspan="2">Month</th>'
            '<th scope="colgroup" colspan="2">Rainfall (mm)</th>'
            '<th scope="colgroup" colspan="2">Mean daily max (°C)</th>'
            '<th scope="colgroup" colspan="2">Mean daily min (°C)</th>'
            '<th scope="colgroup" colspan="2">GDD (degree-days, base 10 °C)</th></tr>'
        )
        out.append(
            "<tr>"
            f'<th scope="col" class="num">{state.get("primary")} selected</th>'
            f'<th scope="col" class="num">{compare} comparison</th>'
            f'<th scope="col" class="num">{state.get("primary")} selected</th>'
            f'<th scope="col" class="num">{compare} comparison</th>'
            f'<th scope="col" class="num">{state.get("primary")} selected</th>'
            f'<th scope="col" class="num">{compare} comparison</th>'
            f'<th scope="col" class="num">{state.get("primary")} selected</th>'
            f'<th scope="col" class="num">{compare} comparison</th>'
            "</tr>"
        )
    else:
        out.append(
            '<tr><th scope="col">Month</th><th scope="col" class="num">Rainfall (mm)</th>'
            '<th scope="col" class="num">Mean daily max (°C)</th>'
            '<th scope="col" class="num">Mean daily min (°C)</th>'
            '<th scope="col" class="num">GDD (degree-days, base 10 °C)</th></tr>'
        )
    out.append("</thead><tbody>")
    for month in MONTHS:
        p = primary_rows.get(month["n"]) or {}
        c = (compare_rows.get(month["n"]) or {}) if compare_rows else None
        row_class = ' class="is-inspected"' if month["n"] == selected else ""
        out.append(f'<tr{row_class}><th scope="row">{month["name"]}</th>')
        if c:
            out.append(
                f'<td class="num">{_num(p.get("precip_mm"), 1)}</td><td class="num">{_num(c.get("precip_mm"), 1)}</td>'
            )
            out.append(
                f'<td class="num">{_num(p.get("mean_tmax_c"), 2)}</td><td class="num">{_num(c.get("mean_tmax_c"), 2)}</td>'
            )
            out.append(
                f'<td class="num">{_num(p.get("mean_tmin_c"), 2)}</td><td class="num">{_num(c.get("mean_tmin_c"), 2)}</td>'
            )
            out.append(
                f'<td class="num">{_num(p.get("gdd_base10"), 1)}</td><td class="num">{_num(c.get("gdd_base10"), 1)}</td>'
            )
        else:
            out.append(
                f'<td class="num">{_num(p.get("precip_mm"), 1)}</td>'
                f'<td class="num">{_num(p.get("mean_tmax_c"), 2)}</td>'
                f'<td class="num">{_num(p.get("mean_tmin_c"), 2)}</td>'
                f'<td class="num">{_num(p.get("gdd_base10"), 1)}</td>'
            )
        out.append("</tr>")
    out.append("</tbody>")
    return "".join(out)


def readout_html(payload: dict[str, Any], state: dict[str, Any]) -> str:
    group = _get_group(payload, state.get("series"))
    primary_rows = _rows_by_month(group, state.get("primary"))
    compare = state.get("compare")
    compare_rows = _rows_by_month(group, compare) if compare else None
    rec = primary_rows.get(int(state.get("month"))) or {}
    cmp = (compare_rows.get(int(state.get("month"))) or {}) if compare_rows else None
    out = [
        f'<div class="readout-head"><strong>{_month_name(state.get("month"))} {state.get("primary")}</strong>'
    ]
    if compare:
        out.append(f'<span class="compare-chip">vs {compare}</span>')
    count = int(group.get("fieldCount") or 0)
    out.append(
        f'<span class="readout-series">Series {_js_esc(group["id"])} · {count} '
        f'{"field" if count == 1 else "fields"}</span></div>'
    )
    out.append('<dl class="readout-grid">')
    for metric in METRICS:
        out.append(
            f'<div class="readout-item"><dt>{_js_esc(metric["label"])}</dt><dd>'
            f'<span class="readout-primary">{_num(rec.get(metric["key"]), metric["digits"])} '
            f'<span class="unit">{_js_esc(metric["unit"])}</span></span>'
        )
        if cmp:
            out.append(
                f'<span class="readout-compare">{compare}: '
                f'{_num(cmp.get(metric["key"]), metric["digits"])} {_js_esc(metric["unit"])}</span>'
            )
        out.append("</dd></div>")
    out.append("</dl>")
    return "".join(out)


def legend_html(state: dict[str, Any]) -> str:
    out = [
        '<span class="key"><span class="style-key solid" aria-hidden="true"></span>'
        f'{state.get("primary")} (selected year: solid fill, solid line, filled marker)</span>'
    ]
    if state.get("compare"):
        out.append(
            '<span class="key"><span class="style-key compare" aria-hidden="true"></span>'
            f'{state.get("compare")} (comparison year: outlined bar, dashed line, hollow marker)</span>'
        )
    return "".join(out)


def weather_payload(data: dict[str, Any]) -> dict[str, Any]:
    """Build the approved weather-figure payload from dashboard.json only."""
    weather = data.get("weather") or {}
    years = sorted(int(year) for year in (weather.get("available_years") or []))
    groups = []
    for group in weather.get("groups") or []:
        monthly: dict[str, list[dict[str, Any]]] = {}
        for year in years:
            rows = (group.get("monthly") or {}).get(str(year)) or []
            monthly[str(year)] = [
                {
                    "month": int(row["month"]),
                    "precip_mm": row.get("precip_mm"),
                    "gdd_base10": row.get("gdd_base10"),
                    "mean_tmax_c": row.get("mean_tmax_c"),
                    "mean_tmin_c": row.get("mean_tmin_c"),
                }
                for row in rows
            ]
        groups.append({
            "id": group["id"],
            "fieldCount": int(group.get("field_count", len(group.get("fields") or []))),
            "fields": list(group.get("fields") or []),
            "monthly": monthly,
        })
    comparison_years = data.get("comparison_years") or {}
    default_primary = int(comparison_years.get("current", years[-1] if years else 2025))
    default_compare = int(comparison_years.get("comparison", years[0] if years else 2021))
    return {
        "availableYears": years,
        "defaultPrimary": default_primary,
        "defaultCompare": default_compare,
        "seasonWindow": weather.get("season_window", "April 1 - September 30"),
        "gddDefinition": weather.get("gdd_definition", ""),
        "sourceNote": weather.get("source_note", ""),
        "groups": groups,
    }


def _initial_state(payload: dict[str, Any]) -> dict[str, Any]:
    groups = payload.get("groups") or []
    return {
        "series": groups[0]["id"] if groups else "A",
        "primary": payload["defaultPrimary"],
        "compare": payload["defaultCompare"],
        "month": 4,
    }


def render_weather_figure(data: dict[str, Any]) -> str:
    """Render the approved interactive weather figure markup (default state)."""
    payload = weather_payload(data)
    state = _initial_state(payload)
    group = _get_group(payload, state["series"])
    years = payload["availableYears"]
    primary = payload["defaultPrimary"]
    compare = payload["defaultCompare"]
    count = int(group.get("fieldCount") or 0)
    primary_options = "\n".join(
        f'<option value="{year}"{" selected" if year == primary else ""}>{year}</option>'
        for year in years
    )
    compare_options = ['<option value="none">No comparison</option>']
    for year in years:
        if year == primary:
            continue
        compare_options.append(
            f'<option value="{year}"{" selected" if year == compare else ""}>{year}</option>'
        )
    month_buttons = "\n".join(
        f'<button type="button" class="month-btn" data-month="{month["n"]}" '
        f'aria-pressed="{"true" if month["n"] == state["month"] else "false"}">'
        f'{month["name"]}</button>'
        for month in MONTHS
    )
    init_chart = chart_svg(payload, state)
    init_table = table_html(payload, state)
    init_readout = readout_html(payload, state)
    init_legend = legend_html(state)
    fields_text = ", ".join(group.get("fields") or [])
    series_label = (
        f"{_series_title(group)} {'shares' if count == 1 else 'share'} one daily grid-cell record"
    )
    return f"""
  <div class="weather-figure" id="weather-figure">
    <div class="figure-top">
      <div>
        <p class="kicker">Weather context · Existing monthly values</p>
        <h3 id="weather-figure-heading" tabindex="-1">Monthly rainfall, temperature and GDD</h3>
      </div>
      <p class="data-note">NASA POWER grid-cell context (~0.5° grid)<br>Not an on-farm station record</p>
    </div>

    <div class="controls">
      <fieldset class="control-group">
        <legend>Weather series</legend>
        <div class="segmented" role="group" aria-label="Weather series">
          <button type="button" class="series-btn" data-series="A" aria-pressed="{"true" if state["series"] == "A" else "false"}">Series A</button>
          <button type="button" class="series-btn" data-series="B" aria-pressed="{"true" if state["series"] == "B" else "false"}">Series B</button>
        </div>
        <p class="series-meta"><strong id="series-label">{esc(series_label)}</strong><span id="series-fields">Fields: {esc(fields_text)}</span></p>
      </fieldset>
      <div class="control-group">
        <label for="year-primary">Selected year</label>
        <select id="year-primary">
{primary_options}
        </select>
      </div>
      <div class="control-group">
        <label for="year-compare">Compare with</label>
        <select id="year-compare">
{chr(10).join(compare_options)}
        </select>
      </div>
    </div>

    <div class="legend" aria-label="Metric legend">
      <span class="key"><span class="swatch swatch-rain" aria-hidden="true"></span>Rainfall (mm, monthly total)</span>
      <span class="key"><span class="swatch swatch-temp max" aria-hidden="true"></span>Mean daily max temp (°C) — circle marker</span>
      <span class="key"><span class="swatch swatch-temp min" aria-hidden="true"></span>Mean daily min temp (°C) — diamond marker</span>
      <span class="key"><span class="swatch swatch-gdd" aria-hidden="true"></span>GDD (degree-days, base 10 °C)</span>
    </div>
    <div class="legend legend-year" id="year-legend" aria-label="Year comparison key">{init_legend}</div>

    <div class="chart-scroll">
      <svg id="weather-svg" class="weather-svg" viewBox="0 0 980 604" width="980" height="604" role="group" aria-labelledby="weather-chart-title weather-chart-desc" preserveAspectRatio="xMidYMid meet">{init_chart}</svg>
    </div>
    <p class="chart-hint">Tap or click a month column on the chart, or use the month buttons below. With a month focused, Left/Right arrows move between months; Home/End jump to April/September.</p>
    <noscript><p class="noscript">JavaScript is off, so the year, comparison, series and month controls are inactive. The default 2025-versus-2021 figure and the full monthly table remain visible below.</p></noscript>

    <div class="month-inspector">
      <div class="picker-row">
        <span class="picker-label" id="month-picker-label">Inspect month</span>
        <div class="month-picker" id="month-picker" role="group" aria-labelledby="month-picker-label">
{month_buttons}
        </div>
      </div>
      <div class="month-readout" id="month-readout" aria-live="polite" aria-atomic="true">{init_readout}</div>
    </div>

    <div class="table-block">
      <div class="table-intro">
        <h3>Monthly values</h3>
        <p>All six months for the selected series and years. Selecting a month highlights its table row and updates the readout. Displayed values are rounded for reading only.</p>
      </div>
      <div class="table-wrap">
        <table id="monthly-table">{init_table}</table>
      </div>
    </div>

    <p class="figure-footnote"><strong>Units and definitions.</strong> Rainfall is the monthly total in millimetres. Temperature lines are monthly mean daily maximum (orange, circle markers) and mean daily minimum (violet, diamond markers) in degrees Celsius. GDD is the monthly sum of daily GDD: {esc(payload.get("gddDefinition") or "sum(max((Tmax + Tmin) / 2 − 10, 0)) in °C degree-days, base 10 °C")}. The chart shows April–September; each season covers 183 days. Solid fill/solid line/filled marker = selected year; outlined bar/dashed line/hollow marker = comparison year.</p>
  </div>"""


def weather_figure_scripts(data: dict[str, Any]) -> str:
    """Inline JSON payload, approved renderer script and init invocation."""
    payload = weather_payload(data)
    payload_text = (
        json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )
    js_source = weather_figure_js_source()
    return f"""<script type="application/json" id="weather-data">{payload_text}</script>
<script>
{js_source}
</script>
<script>
(function () {{
  var dataEl = document.getElementById('weather-data');
  if (window.WeatherFigure && dataEl) {{
    window.WeatherFigureController = WeatherFigure.init(JSON.parse(dataEl.textContent));
  }}
}}());
</script>"""


def weather_figure_js_source() -> str:
    source_path = Path(__file__).with_name("weather_figure.js")
    source = source_path.read_text(encoding="utf-8")
    assert "</script" not in source.lower(), "weather renderer contains a closing script tag"
    return source


WEATHER_FIGURE_CSS = """
.weather-figure{margin-top:14px;padding:18px 18px 16px;border:1px solid var(--line);border-radius:14px;background:#fff}
.weather-figure .figure-top{display:flex;flex-wrap:wrap;gap:12px 24px;align-items:flex-start;justify-content:space-between}
.weather-figure .kicker{margin:0 0 4px;color:var(--muted);font-size:.76rem;font-weight:800;letter-spacing:.07em;text-transform:uppercase}
.weather-figure .figure-top h3{margin:0;font-size:clamp(1.18rem,2vw,1.42rem);line-height:1.22;letter-spacing:-.015em}
.weather-figure .data-note{margin:3px 0 0;max-width:360px;color:var(--muted);font-size:.8rem;text-align:right}
.weather-figure .controls{display:grid;grid-template-columns:minmax(300px,1.6fr) repeat(2,minmax(150px,220px));gap:16px 18px;align-items:start;margin-top:18px;padding:16px 0 4px;border-top:1px solid #e7edf4}
.weather-figure .control-group{min-width:0;margin:0;padding:0;border:0}
.weather-figure .control-group>label,.weather-figure .control-group>legend{display:block;margin:0 0 6px;padding:0;color:var(--muted);font-size:.75rem;font-weight:800;letter-spacing:.06em;text-transform:uppercase}
.weather-figure .segmented{display:inline-flex;gap:6px;padding:3px;border:1px solid #d6deea;border-radius:11px;background:#f8fafc}
.weather-figure .series-btn,.weather-figure .month-btn,.weather-figure select{min-height:38px;border:1px solid #c7d2e1;border-radius:9px;background:#fff;color:#172033;font:inherit;font-size:.86rem;cursor:pointer}
.weather-figure .series-btn{min-height:34px;border-color:transparent;background:transparent;padding:5px 14px;font-weight:700}
.weather-figure .series-btn[aria-pressed="true"]{background:#172033;color:#fff;border-color:#172033}
.weather-figure .series-btn:hover,.weather-figure .month-btn:hover{background:#eef3f9}
.weather-figure .series-btn[aria-pressed="true"]:hover{background:#263247}
.weather-figure select{width:100%;padding:6px 9px}
.weather-figure select:focus-visible,.weather-figure button:focus-visible,.weather-figure .month-hit:focus-visible{outline:3px solid rgba(29,78,216,.35);outline-offset:2px}
.weather-figure .series-meta{display:flex;flex-direction:column;gap:2px;margin:8px 0 0;font-size:.8rem;color:#566477}
.weather-figure .series-meta strong{color:#334155;font-weight:700}
.weather-figure .legend{display:flex;flex-wrap:wrap;gap:7px 17px;align-items:center;margin-top:12px;color:#45536a;font-size:.81rem}
.weather-figure .legend-year{margin-top:7px;color:#5b687b;font-size:.79rem}
.weather-figure .key{display:inline-flex;align-items:center;gap:6px}
.weather-figure .swatch{display:inline-block;flex:none;border:0;border-radius:0}
.weather-figure .swatch-rain,.weather-figure .swatch-gdd{width:15px;height:11px;border-radius:2px}
.weather-figure .swatch-rain{background:#2563eb}
.weather-figure .swatch-gdd{background:#0f766e}
.weather-figure .swatch-temp{position:relative;width:26px;height:9px}
.weather-figure .swatch-temp::before{content:"";position:absolute;left:0;right:0;top:3px;border-top:3px solid currentColor}
.weather-figure .swatch-temp::after{content:"";position:absolute;left:9px;top:1px;width:8px;height:8px;background:currentColor}
.weather-figure .swatch-temp.max{color:#c2410c}
.weather-figure .swatch-temp.max::after{border-radius:50%}
.weather-figure .swatch-temp.min{color:#6d28d9}
.weather-figure .swatch-temp.min::after{border-radius:1px;transform:rotate(45deg)}
.weather-figure .style-key{display:inline-block;flex:none;width:19px;height:11px;border-radius:2px}
.weather-figure .style-key.solid{background:#516078}
.weather-figure .style-key.compare{border:2px dashed #516078;background:#fff}
.weather-figure .chart-scroll{margin-top:10px;overflow-x:auto;padding:2px 0 5px}
.weather-figure .weather-svg{display:block;width:100%;min-width:760px;height:auto;font-family:inherit}
.weather-figure .weather-svg text{font-family:inherit}
.weather-figure .weather-svg .axis-title{font-size:12.5px;font-weight:800}
.weather-figure .weather-svg .axis-rain{fill:#2563eb}
.weather-figure .weather-svg .axis-temp{fill:#c2410c}
.weather-figure .weather-svg .axis-gdd{fill:#0f766e}
.weather-figure .weather-svg .axis-months{fill:#566477;font-size:11px;font-weight:700}
.weather-figure .weather-svg .tick-label{fill:#536176;font-size:11.5px;font-variant-numeric:tabular-nums}
.weather-figure .weather-svg .month-label{fill:#536176;font-size:12.5px}
.weather-figure .weather-svg .month-label.is-selected{fill:#172033;font-weight:800}
.weather-figure .weather-svg .month-highlight{fill:#172033;fill-opacity:.055}
.weather-figure .weather-svg .grid-line{stroke:#dce4ef;stroke-width:1}
.weather-figure .weather-svg .grid-line.month-boundary{stroke:#e7edf5;stroke-dasharray:2 5}
.weather-figure .weather-svg .tick-mark{stroke:#94a3b8;stroke-width:1}
.weather-figure .weather-svg .panel-frame{fill:none;stroke:#b7c3d4;stroke-width:1.2}
.weather-figure .weather-svg .month-underline{stroke:#172033;stroke-width:2.4;stroke-linecap:round}
.weather-figure .weather-svg .bar-primary.rain{fill:#2563eb}
.weather-figure .weather-svg .bar-compare.rain{fill:#eff6ff;stroke:#2563eb;stroke-width:1.9;stroke-dasharray:4 3}
.weather-figure .weather-svg .bar-primary.gdd{fill:#0f766e}
.weather-figure .weather-svg .bar-compare.gdd{fill:#ecfdf5;stroke:#0f766e;stroke-width:1.9;stroke-dasharray:4 3}
.weather-figure .weather-svg .temp-underlay{fill:none;stroke:#fff;stroke-width:6;stroke-linecap:round;stroke-linejoin:round;stroke-opacity:.92}
.weather-figure .weather-svg .temp-line{fill:none;stroke-linecap:round;stroke-linejoin:round}
.weather-figure .weather-svg .temp-line.primary{stroke-width:2.5}
.weather-figure .weather-svg .temp-line.compare{stroke-width:2;stroke-dasharray:6 4;stroke-opacity:.62}
.weather-figure .weather-svg .temp-line.tmax{stroke:#c2410c}
.weather-figure .weather-svg .temp-line.tmin{stroke:#6d28d9}
.weather-figure .weather-svg .temp-point{stroke-width:1.4}
.weather-figure .weather-svg .temp-point.primary{stroke:#fff}
.weather-figure .weather-svg .temp-point.tmax.primary{fill:#c2410c}
.weather-figure .weather-svg .temp-point.tmin.primary{fill:#6d28d9}
.weather-figure .weather-svg .temp-point.compare{fill:#fff;stroke-width:2}
.weather-figure .weather-svg .temp-point.tmax.compare{stroke:#c2410c}
.weather-figure .weather-svg .temp-point.tmin.compare{stroke:#6d28d9}
.weather-figure .weather-svg .temp-point.tmax.is-selected.primary{fill:#9a3412}
.weather-figure .weather-svg .temp-point.tmin.is-selected.primary{fill:#5b21b6}
.weather-figure .weather-svg .month-hit{fill:transparent;cursor:pointer}
.weather-figure .weather-svg .month-hit:hover{fill:#0f172a;fill-opacity:.025}
.weather-figure .weather-svg .month-hit:focus{outline:none}
.weather-figure .weather-svg .month-hit:focus-visible{fill:#1d4ed8;fill-opacity:.045;stroke:#1d4ed8;stroke-width:3;stroke-dasharray:6 4}
.weather-figure .chart-hint{margin:6px 0 0;color:#566477;font-size:.8rem}
.weather-figure .month-inspector{margin-top:14px;padding:14px 16px 16px;border:1px solid #d6deea;border-radius:14px;background:#fbfcfe}
.weather-figure .picker-row{display:flex;flex-wrap:wrap;align-items:center;gap:9px 12px}
.weather-figure .picker-label{color:#566477;font-size:.75rem;font-weight:800;letter-spacing:.06em;text-transform:uppercase}
.weather-figure .month-picker{display:flex;flex-wrap:wrap;gap:6px}
.weather-figure .month-btn{min-height:34px;padding:4px 12px;font-size:.82rem;font-weight:650}
.weather-figure .month-btn[aria-pressed="true"]{background:#172033;border-color:#172033;color:#fff;font-weight:800}
.weather-figure .month-btn[aria-pressed="true"]:hover{background:#263247}
.weather-figure .month-readout{margin-top:14px}
.weather-figure .readout-head{display:flex;flex-wrap:wrap;align-items:center;gap:7px 9px;margin-bottom:10px}
.weather-figure .readout-head strong{font-size:1.04rem}
.weather-figure .compare-chip{padding:2px 8px;border:1px solid #d3dce9;border-radius:999px;background:#eef3f9;color:#334155;font-size:.74rem;font-weight:800}
.weather-figure .readout-series{margin-left:auto;color:#566477;font-size:.78rem}
.weather-figure .readout-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:9px;margin:0}
.weather-figure .readout-item{min-width:0;padding:10px 12px;border:1px solid #dce4ee;border-radius:10px;background:#fff}
.weather-figure .readout-item dt{margin:0 0 4px;color:#566477;font-size:.71rem;font-weight:800;letter-spacing:.045em;text-transform:uppercase}
.weather-figure .readout-item dd{display:flex;flex-direction:column;gap:2px;margin:0}
.weather-figure .readout-primary{font-size:1.05rem;font-weight:800;font-variant-numeric:tabular-nums;line-height:1.3}
.weather-figure .readout-primary .unit{color:#566477;font-size:.76rem;font-weight:600}
.weather-figure .readout-compare{color:#5d6b7e;font-size:.79rem;font-variant-numeric:tabular-nums}
.weather-figure .table-block{margin-top:24px}
.weather-figure .table-intro{display:flex;flex-wrap:wrap;gap:4px 20px;align-items:baseline;justify-content:space-between;margin-bottom:9px}
.weather-figure .table-intro h3{margin:0;font-size:1.08rem}
.weather-figure .table-intro p{max-width:650px;margin:0;color:#566477;font-size:.8rem}
.weather-figure .table-wrap{overflow-x:auto;margin:0;border:1px solid #d6deea;border-radius:12px;background:#fff}
.weather-figure #monthly-table{width:100%;min-width:800px;border-collapse:collapse;font-size:.85rem}
.weather-figure #monthly-table caption{padding:12px 14px 10px;color:#566477;font-size:.78rem;line-height:1.45;text-align:left;background:#fff;border-bottom:0}
.weather-figure #monthly-table th,.weather-figure #monthly-table td{padding:9px 11px;border-bottom:1px solid #e6ecf3;vertical-align:middle}
.weather-figure #monthly-table thead th{background:#f1f5fa;color:#334155;font-size:.76rem;font-weight:800;line-height:1.3}
.weather-figure #monthly-table thead tr:first-child th[colspan]{text-align:center;border-left:1px solid #dce4ee}
.weather-figure #monthly-table thead tr:first-child th[rowspan]{vertical-align:bottom;background:#eaf0f7}
.weather-figure #monthly-table tbody th{color:#334155;font-weight:750;text-align:left;white-space:nowrap}
.weather-figure #monthly-table tbody td{font-variant-numeric:tabular-nums}
.weather-figure #monthly-table .num{text-align:right;white-space:nowrap}
.weather-figure #monthly-table tbody tr:last-child th,.weather-figure #monthly-table tbody tr:last-child td{border-bottom:0}
.weather-figure #monthly-table tbody tr.is-inspected{background:#eef6ff}
.weather-figure #monthly-table tbody tr.is-inspected th{box-shadow:inset 4px 0 0 #2563eb}
.weather-figure .figure-footnote{margin:14px 0 0;color:#566477;font-size:.79rem}
.weather-figure .noscript{margin:12px 0 0;padding:10px 12px;border:1px solid #f5d08b;border-radius:10px;background:#fffbeb;color:#713f12;font-size:.84rem}
@media (max-width:860px){
  .weather-figure .controls{grid-template-columns:1fr 1fr}
  .weather-figure .control-group:first-child{grid-column:1 / -1}
  .weather-figure .readout-grid{grid-template-columns:repeat(2,minmax(0,1fr))}
  .weather-figure .readout-series{margin-left:0;width:100%}
}
@media (max-width:560px){
  .weather-figure .controls{grid-template-columns:1fr}
  .weather-figure .control-group:first-child{grid-column:auto}
  .weather-figure .data-note{text-align:left}
  .weather-figure .readout-grid{grid-template-columns:1fr}
}
@media print{
  .weather-figure .controls,.weather-figure .chart-hint{display:none}
}
"""


# Backward-compatible alias for callers that imported the old helper name.
def render_weather_svg(group: dict[str, Any]) -> str:  # pragma: no cover - compatibility only
    raise NotImplementedError("use render_weather_figure(data) for the interactive weather figure")
