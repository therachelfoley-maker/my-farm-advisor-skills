"""HTML section builders for the grower historical dashboard (stdlib only)."""

from __future__ import annotations

import math
from typing import Any

from render_charts import (
    SENSOR_LABELS,
    esc,
    fmt,
    render_comparison_map_svg,
    render_map_svg,
    render_observation_strip_svg,
    render_pair_diff_svg,
    signed,
)
from render_layers import (
    render_aerial_closeup_svg,
    render_greenness_pair_svg,
    render_greenness_single_svg,
    render_layer_image_svg,
)
from render_weather import render_weather_figure, weather_figure_scripts


def status_badge(status: str) -> str:
    if status == "eligible":
        return '<span class="badge badge-eligible">Eligible comparison</span>'
    return '<span class="badge badge-insufficient">Insufficient observations</span>'


def _fmt_whole(value: Any) -> str:
    if value is None:
        return "—"
    try:
        return f"{int(round(float(value))):,}"
    except (TypeError, ValueError):
        return "—"


def _weather_relation(current: Any, comparison: Any, higher: str, lower: str, similar: str) -> str:
    if current is None or comparison is None:
        return similar
    if comparison == 0:
        return higher if current > 0 else similar
    change = (float(current) - float(comparison)) / abs(float(comparison))
    if abs(change) <= 0.05:
        return similar
    return higher if change > 0 else lower


NUMBER_WORDS = {
    1: "one",
    2: "two",
    3: "three",
    4: "four",
    5: "five",
    6: "six",
    7: "seven",
    8: "eight",
    9: "nine",
    10: "ten",
}


def _number_word(value: int) -> str:
    return NUMBER_WORDS.get(int(value), str(value))


def _crop_history_rows(field: dict[str, Any]) -> list[dict[str, Any]]:
    cdl = field.get("cdl") or {}
    history = cdl.get("crop_history") or []
    if history:
        return sorted(history, key=lambda item: int(item.get("year") or 0))
    rows = []
    for year_key, value in cdl.items():
        if str(year_key).isdigit() and isinstance(value, dict):
            rows.append({
                "year": int(year_key),
                "crop_name": value.get("crop_name"),
                "pct": value.get("pct"),
                "crop_source": value.get("crop_source"),
            })
    return sorted(rows, key=lambda item: item["year"])


def _crop_history_years(fields: list[dict[str, Any]]) -> list[int]:
    for field in fields:
        years = (field.get("cdl") or {}).get("history_years")
        if years:
            return [int(year) for year in years]
    found = sorted({
        int(item["year"])
        for field in fields
        for item in _crop_history_rows(field)
        if item.get("year") is not None
    })
    return found or [2021, 2022, 2023, 2024, 2025]


CROP_TINTS = {
    "Corn": {"bg": "#FBF1D6", "edge": "#D19B2C", "ink": "#3D2A00"},
    "Soybeans": {"bg": "#E1F0E5", "edge": "#3F8F62", "ink": "#123B25"},
}
CROP_TINT_FALLBACK = {"bg": "#EEF2F6", "edge": "#94A3B8", "ink": "#0F172A"}


def _crop_name_for_year(field: dict[str, Any], year: int) -> str:
    for item in _crop_history_rows(field):
        if item.get("year") == year:
            return item.get("crop_name") or "—"
    return "—"


def _crop_chip(crop: Any, extra_style: str = "") -> str:
    crop_text = "" if crop is None else str(crop)
    label = crop_text or "—"
    tint = CROP_TINTS.get(crop_text, CROP_TINT_FALLBACK)
    return (
        f'<span class="crop-chip" style="background:{tint["bg"]};border-color:{tint["edge"]};'
        f'color:{tint["ink"]};{extra_style}">{esc(label)}</span>'
    )


def _crop_mini_grid(years: list[int], crops: list[str]) -> str:
    cells = "".join(
        f'<div class="crop-mini-cell"><span class="crop-mini-year">{esc(year)}</span>'
        f'{_crop_chip(crop, "min-width:0;padding:3px 6px;font-size:.76rem;width:100%")}</div>'
        for year, crop in zip(years, crops)
    )
    return f'<div class="crop-mini-grid">{cells}</div>'


def _soil_gap_html(soil: dict[str, Any]) -> str:
    """Plain-language soil-data gaps for one field card, with row-count clarity."""
    rows = soil.get("tabular_rows")
    rows_text = _fmt_whole(rows) if rows is not None else "—"
    ph_missing = soil.get("ph_cacl2_missing_rows")
    if ph_missing == 0:
        ph_text = (
            f"<code>ph_cacl2</code> (pH in CaCl₂) has no missing survey-table rows "
            f"(0 of {rows_text} rows)."
        )
    elif ph_missing is not None:
        ph_text = (
            f"<code>ph_cacl2</code> (pH in CaCl₂) is missing for {_fmt_whole(ph_missing)} "
            f"of {rows_text} survey-table rows."
        )
    else:
        ph_text = "<code>ph_cacl2</code> missing-row count is unavailable."
    base_non_null = soil.get("base_sat_pct_non_null_rows")
    base_status = soil.get("base_sat_pct_status") or ""
    if base_non_null == 0 and base_status == "left_blank_unreliable_source_ratio":
        base_text = (
            f"<code>base_sat_pct</code> (base saturation) is blank/unreliable for all {rows_text} "
            "survey-table rows (0 populated; the source ratio was unreliable)."
        )
    elif base_non_null == 0:
        base_text = (
            f"<code>base_sat_pct</code> (base saturation) is blank for all {rows_text} "
            "survey-table rows (0 populated)."
        )
    elif base_non_null is not None and rows is not None and base_non_null < rows:
        base_text = (
            f"<code>base_sat_pct</code> (base saturation) is populated for "
            f"{_fmt_whole(base_non_null)} of {rows_text} survey-table rows."
        )
    else:
        base_text = "<code>base_sat_pct</code> survey-table row status is unavailable."
    extras = [ph_text, base_text]
    gap = soil.get("gap_pct")
    if gap is not None and float(gap) > 0:
        extras.append(
            f"Mapped soil polygon coverage is {fmt(soil.get('coverage_pct'), 4)}% of field area "
            f"(gap {fmt(gap, 4)}%)."
        )
    invalid = soil.get("raw_invalid_geometries")
    if invalid:
        noun = "geometry was" if int(invalid) == 1 else "geometries were"
        extras.append(
            f"{_fmt_whole(invalid)} raw soil polygon {noun} invalid and repaired for mapping."
        )
    items = "".join(f"<li>{text}</li>" for text in extras)
    return (
        '<div class="soil-gaps small">'
        "<p><strong>Soil-data gaps:</strong> Missing-value counts are SSURGO survey-table rows, "
        "not field samples and not percentages of the field.</p>"
        f'<ul class="facts">{items}</ul>'
        "</div>"
    )


def _weather_plain_summary(group: dict[str, Any], years: dict[str, int]) -> str:
    """Short plain-English weather summary for one shared daily-series group."""
    seasonal = group.get("seasonal_summary") or {}
    cur_year = years["current"]
    cmp_year = years["comparison"]
    cur = seasonal.get(str(cur_year)) or {}
    cmp = seasonal.get(str(cmp_year)) or {}
    if not cur or not cmp:
        return "Season weather summary unavailable."
    precip_rel = _weather_relation(
        cur.get("precip_mm"), cmp.get("precip_mm"), "more", "less", "about the same"
    )
    if precip_rel == "more":
        precip_text = (
            f"had more total rainfall than {cmp_year} "
            f"({fmt(cur.get('precip_mm'), 1)} mm vs {fmt(cmp.get('precip_mm'), 1)} mm)"
        )
    elif precip_rel == "less":
        precip_text = (
            f"had less total rainfall than {cmp_year} "
            f"({fmt(cur.get('precip_mm'), 1)} mm vs {fmt(cmp.get('precip_mm'), 1)} mm)"
        )
    else:
        precip_text = (
            f"had about the same total rainfall as {cmp_year} "
            f"({fmt(cur.get('precip_mm'), 1)} mm vs {fmt(cmp.get('precip_mm'), 1)} mm)"
        )
    gdd_rel = _weather_relation(
        cur.get("gdd_base10"),
        cmp.get("gdd_base10"),
        "more",
        "fewer",
        "about the same number of",
    )
    hot_rel = _weather_relation(
        cur.get("hot_days_ge_30c"),
        cmp.get("hot_days_ge_30c"),
        "more",
        "fewer",
        "about the same number of",
    )
    return (
        f"April–September {cur_year} {precip_text}, with {gdd_rel} growing degree days "
        f"({_fmt_whole(cur.get('gdd_base10'))} vs {_fmt_whole(cmp.get('gdd_base10'))}) and {hot_rel} "
        f"hot days at or above 30 °C ({_fmt_whole(cur.get('hot_days_ge_30c'))} vs "
        f"{_fmt_whole(cmp.get('hot_days_ge_30c'))})."
    )


def _greenness_observation_details(obs: dict[str, Any] | None, year: int | str) -> str:
    """Expandable observation and processing details for one clipped greenness map."""
    if not obs:
        return '<p class="small">Scene observation metadata unavailable for this map.</p>'
    counts = obs.get("scene_counts_by_sensor") or {}
    dates = obs.get("dates_by_sensor") or {}
    obs_range = obs.get("usable_observations_per_pixel") or {}
    below = obs.get("scenes_below_80pct_usable_field_coverage") or []
    below_text = "; ".join(
        f"{item.get('date')} ({SENSOR_LABELS.get(item.get('sensor'), item.get('sensor'))}, "
        f"{fmt(item.get('usable_pct'), 1)}% usable)"
        for item in below
    ) if below else "none"
    partial_count = obs.get("partial_footprint_scene_count")
    lowest = obs.get("lowest_usable_scene") or {}
    partial_text = (
        f"{partial_count if partial_count is not None else '—'} of "
        f"{obs.get('scene_count', '—')} scenes had less than 100% usable cells inside the field"
    )
    if lowest:
        partial_text += (
            f"; the lowest was {fmt(lowest.get('usable_pct'), 1)}% on {lowest.get('date')} "
            f"({SENSOR_LABELS.get(lowest.get('sensor'), lowest.get('sensor'))})"
        )
    date_range = obs.get("date_range") or []
    range_text = (
        f" (full date span {date_range[0]} to {date_range[1]})" if len(date_range) == 2 else ""
    )
    sentinel_dates = ", ".join(dates.get("sentinel") or []) or "—"
    landsat_dates = ", ".join(dates.get("landsat") or []) or "—"
    return f"""
        <ul class="facts">
          <li><strong>Scenes included:</strong> {obs.get("scene_count", "—")} retained scene rasters ({counts.get("sentinel", "—")} Sentinel-2 and {counts.get("landsat", "—")} Landsat 8/9).</li>
          <li><strong>Scene dates:</strong> Sentinel-2: {esc(sentinel_dates)}; Landsat: {esc(landsat_dates)}{esc(range_text)}.</li>
          <li><strong>Usable observations per field pixel:</strong> {obs_range.get("min", "—")}–{obs_range.get("max", "—")} scenes (median scene count {obs_range.get("median", "—")}) across {_fmt_whole(obs.get("inside_field_cells"))} field cells; {_fmt_whole(obs.get("halo_cells_excluded"))} halo cells outside the field boundary were excluded.</li>
          <li><strong>Partial footprints and lower coverage:</strong> {esc(partial_text)}. Scenes below 80% usable field coverage: {esc(below_text)}.</li>
          <li><strong>Cloud/QA masking:</strong> {esc(obs.get("cloud_mask_note") or "")}</li>
          <li><strong>Compositing and clipping:</strong> {esc(obs.get("processing_note") or "")} Edge pixels and uneven observations can still affect the map shown; use it to ask questions, not to identify problem areas or causes.</li>
        </ul>"""


def _soil_largest_metric_html(soil_layer: dict[str, Any]) -> str:
    """Concise largest-single-map-unit metric plus expandable calculation details."""
    largest = soil_layer.get("largest_single_map_unit") or {}
    if not largest:
        return (
            '<p class="callout callout-warn small">Largest single mapped soil map unit '
            "unavailable for this field.</p>"
        )
    coverage = soil_layer.get("coverage_check") or {}
    legend_cmp = soil_layer.get("legend_comparison") or {}
    share = largest.get("share_of_field_pct")
    component = largest.get("dominant_component") or "dominant component unavailable"
    comppct = largest.get("comppct_r")
    component_note = (
        f" ({fmt(comppct, 0)}% of map unit component)" if comppct is not None else ""
    )
    missing_joins = coverage.get("missing_mukey_joins") or []
    extra_table = coverage.get("extra_table_mukeys") or []
    if not missing_joins and not extra_table and coverage.get("blank_mukeys") == 0:
        join_text = (
            "no missing polygon-to-table mukey joins; no extra table-only map units; "
            "blank mukeys: 0"
        )
    else:
        join_text = (
            f"missing polygon-to-table mukey joins: {len(missing_joins)}; extra table-only "
            f"map units: {len(extra_table)}; blank mukeys: {coverage.get('blank_mukeys', '—')}"
        )
    differs = bool(legend_cmp.get("differs_from_aggregated_legend"))
    legend_compare_text = (
        "Here the two differ: the largest single map unit is not the largest aggregated "
        "legend component."
        if differs
        else "Here the largest single map unit matches the largest aggregated legend component."
    )
    return f"""
        <div class="inline-metric soil-metric-main">
          <p class="inline-metric-value">Largest single mapped soil map unit: <strong>{fmt(share, 2)}% of field</strong></p>
          <p class="small">mukey <code>{esc(largest.get("mukey"))}</code> · dominant component: {esc(component)}{esc(component_note)}</p>
        </div>
        <details class="soil-metric-details">
          <summary>Calculation, coverage, joins and limitations for the largest single mapped soil map unit</summary>
          <ul class="facts">
            <li><strong>Calculation:</strong> clipped area of the single SSURGO <code>mukey</code> {esc(largest.get("mukey"))} map-unit polygon group ({fmt(largest.get("clipped_area_ha"), 2)} ha) divided by the field boundary area ({fmt(largest.get("field_boundary_area_ha"), 2)} ha) = <strong>{fmt(share, 2)}%</strong>. Polygons are clipped in EPSG:5070; the denominator is the field boundary area, not the sum of mapped soil polygons.</li>
            <li><strong>Coverage check:</strong> the mapped soil union covers {fmt(coverage.get("coverage_pct_of_field"), 4)}% of the field boundary (gap {fmt(coverage.get("gap_pct_of_field"), 4)}%; {fmt(coverage.get("gap_ha"), 4)} ha); outside-field soil area {fmt(coverage.get("outside_field_area_m2"), 2)} m²; overlap excess {fmt(coverage.get("overlap_excess_m2"), 2)} m².</li>
            <li><strong>Joins and label:</strong> {esc(join_text)}; polygon map-unit keys used: {coverage.get("unique_polygon_mukeys", "—")}. The dominant component name and <code>comppct_r</code> are descriptive labels from the non-legacy soil table; no official <code>muname</code> is available.</li>
            <li><strong>Difference from the aggregated component-name legend:</strong> map colors group polygons by dominant component name (top legend entry here: {esc(legend_cmp.get("top_component") or "—")} at {fmt(legend_cmp.get("top_component_share_pct"), 1)}%). This metric is one <code>mukey</code> polygon group ({fmt(share, 2)}% of field). {esc(legend_compare_text)}</li>
            <li><strong>Limitations:</strong> a map unit can contain several components; component name and <code>comppct_r</code> describe the dominant component only. These are survey map polygons, not field soil-test measurements; no yield, management or causal interpretation is made.</li>
          </ul>
        </details>"""


def _soil_surface_indicators_html(soil_layer: dict[str, Any], fid: str) -> str:
    """Compact surface-horizon organic matter and pH estimate tiles plus caveats."""
    ind = soil_layer.get("surface_indicators") or {}
    if not ind.get("available"):
        return (
            '<p class="callout callout-warn small">Surface-horizon organic matter '
            "and pH estimates are unavailable for this field.</p>"
        )
    om = ind.get("surface_organic_matter_pct")
    ph = ind.get("surface_ph_water")
    depth_min = ind.get("surface_horizon_bottom_cm_min")
    depth_max = ind.get("surface_horizon_bottom_cm_max")
    depth_text = (
        f"{fmt(depth_min, 0)}–{fmt(depth_max, 0)} cm"
        if depth_min is not None and depth_max is not None
        else "—"
    )
    return f"""
        <div class="soil-surface-indicators" aria-label="{esc(fid)} surface-horizon SSURGO indicators">
          <div class="soil-surface-grid">
            <div class="soil-surface-card">
              <p class="soil-surface-label">Organic matter, surface horizon</p>
              <p class="soil-surface-value">{fmt(om, 2)}<span>%</span></p>
              <p class="soil-surface-sub"><code>om_r</code> · area-weighted SSURGO estimate</p>
            </div>
            <div class="soil-surface-card">
              <p class="soil-surface-label">pH, 1:1 water, surface horizon</p>
              <p class="soil-surface-value">{fmt(ph, 2)}</p>
              <p class="soil-surface-sub"><code>ph1to1h2o_r</code> · area-weighted SSURGO estimate</p>
            </div>
          </div>
          <details class="soil-surface-details">
            <summary>How the surface organic matter and pH estimates are calculated</summary>
            <ul class="facts">
              <li><strong>Source columns:</strong> <code>om_r</code> (organic matter, %) and <code>ph1to1h2o_r</code> (pH in 1:1 water) from the non-legacy <code>ssurgo_full.csv</code> table. The legacy <code>ssurgo_summary.csv</code> is withheld — not parsed or displayed.</li>
              <li><strong>Calculation:</strong> area-weighted mean of the shallowest (surface) horizon for the dominant component (highest <code>comppct_r</code>) of each mapped SSURGO map unit, weighted by clipped map-unit polygon area inside the field boundary. Surface horizon bottoms here: {esc(depth_text)}; map units with surface data: {ind.get("map_units_with_surface_data", "—")} of {ind.get("map_units_in_layer", "—")}; data coverage: {fmt(ind.get("data_coverage_pct_of_mapped_area"), 2)}% of mapped area.</li>
              <li><strong>Limits:</strong> {esc(ind.get("caveat") or "SSURGO soil-survey estimate, not a field soil test.")}</li>
            </ul>
          </details>
        </div>"""


def render_header(data: dict[str, Any]) -> str:
    summary = data["summary"]
    years = data["comparison_years"]
    loc = ", ".join(x for x in (data.get("county"), data.get("state")) if x)
    location = f" · {loc}" if loc else ""
    crop_years = data.get("provenance", {}).get("crop_history_years") or [
        years["comparison"],
        years["current"],
    ]
    crop_span = f"{min(crop_years)}–{max(crop_years)}"
    cards = [
        ("Fields on the map", str(summary["total_fields"]), "all ten boundaries selectable"),
        (
            "Years compared",
            f'{years["current"]} vs {years["comparison"]}',
            "one earlier year; descriptive only",
        ),
        (
            "CDL crop history",
            crop_span,
            "CDL-mapped crops, not confirmed grower records",
        ),
        (
            "Matched image pairs",
            str(summary["total_matched_pairs"]),
            f"{summary['higher_count']} higher and {summary['lower_count']} lower in {years['current']}",
        ),
        (
            "Weather groups",
            str(summary["weather_group_count"]),
            "fields sharing the same grid-cell weather record",
        ),
    ]
    cards_html = "\n".join(
        f'<div class="stat-card"><div class="stat-label">{esc(label)}</div>'
        f'<div class="stat-value">{esc(value)}</div><div class="stat-detail">{esc(detail)}</div></div>'
        for label, value, detail in cards
    )
    return f"""
<header class="hero">
  <div class="hero-top">
    <div>
      <p class="eyebrow">Iowa demo fields · {esc(data.get("grower"))} / {esc(data.get("farm"))}{esc(location)}</p>
      <h1>Iowa demo fields in {years["current"]}: soil, weather and terrain context</h1>
      <p class="lede">These are Iowa demo fields for demonstration, not fields belonging to a verified single farm. Pick a field on the map to see its mapped soil, SSURGO surface-horizon survey estimates, terrain and shared grid-cell weather, with farm-median and target or 1991–2020 climate-normal diagnostics below. A clipped annual greenness map and the separate 2021–2025 matched-image comparison remain available as optional descriptive context. Crop histories are CDL-mapped crops, not confirmed grower records. Everything here describes what the maps show; comparisons are descriptive only, with no yield, growth-stage or causal claims.</p>
    </div>
  </div>
  <div class="badge-row">
    <span class="badge badge-neutral">Read-only inputs</span>
    <span class="badge badge-neutral">One earlier year: {years["comparison"]}</span>
    <span class="badge badge-neutral">No pooled multi-year rank</span>
    <span class="badge badge-neutral">Staged soil not promoted</span>
    <span class="badge badge-neutral">Overlap is not proof of a cause</span>
  </div>
  <div class="stat-grid">{cards_html}</div>
</header>"""



def _kpi_mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _kpi_weighted(pairs: list[tuple[float, Any]]) -> tuple[float | None, int]:
    clean = [(float(w), float(v)) for w, v in pairs if isinstance(v, (int, float)) and not isinstance(v, bool)]
    if not clean:
        return None, 0
    weight = sum(w for w, _ in clean)
    if weight <= 0:
        weight = float(len(clean))
        clean = [(1.0, v) for _, v in clean]
    return sum(w * v for w, v in clean) / weight, len(clean)


def render_summary_section(data: dict[str, Any]) -> str:
    fields = data.get("fields") or []
    summary = data.get("summary") or {}
    years = data.get("comparison_years") or {}
    cur = str(years.get("current", ""))
    comp = str(years.get("comparison", ""))
    total = len(fields)
    eligible = summary.get("eligible_field_count")
    if eligible is None:
        eligible = sum(1 for f in fields if (f.get("ndvi") or {}).get("status") == "eligible")
    suppressed = total - int(eligible or 0)
    acres = sum(float(f.get("area_acres") or 0) for f in fields)
    hectares = sum(float(f.get("area_ha") or 0) for f in fields)

    ndvi_cur: list[float] = []
    ndvi_comp: list[float] = []
    for f in fields:
        nd = f.get("ndvi") or {}
        if nd.get("status") != "eligible":
            continue
        pairs = nd.get("pairs") or []
        cur_vals = [p.get(f"ndvi_{cur}") for p in pairs if isinstance(p.get(f"ndvi_{cur}"), (int, float))]
        comp_vals = [p.get(f"ndvi_{comp}") for p in pairs if isinstance(p.get(f"ndvi_{comp}"), (int, float))]
        if cur_vals:
            ndvi_cur.append(sum(cur_vals) / len(cur_vals))
        if comp_vals:
            ndvi_comp.append(sum(comp_vals) / len(comp_vals))
    ndvi_current = _kpi_mean(ndvi_cur)
    ndvi_compare = _kpi_mean(ndvi_comp)

    weather = data.get("weather") or {}
    field_to_group = weather.get("field_to_group") or {}
    groups = {g.get("id"): g for g in (weather.get("groups") or [])}
    rain_cur: list[tuple[float, Any]] = []
    rain_comp: list[tuple[float, Any]] = []
    series_used: set[str] = set()
    for f in fields:
        gid = field_to_group.get(f.get("field_id"))
        group = groups.get(gid)
        if not group:
            continue
        seasonal = group.get("seasonal_summary") or {}
        weight = float(f.get("area_ha") or 0) or 1.0
        cur_p = (seasonal.get(cur) or {}).get("precip_mm")
        comp_p = (seasonal.get(comp) or {}).get("precip_mm")
        if isinstance(cur_p, (int, float)):
            rain_cur.append((weight, cur_p))
            series_used.add(str(gid))
        if isinstance(comp_p, (int, float)):
            rain_comp.append((weight, comp_p))
    rain_current, rain_n = _kpi_weighted(rain_cur)
    rain_compare, _ = _kpi_weighted(rain_comp)

    om_pairs: list[tuple[float, Any]] = []
    ph_pairs: list[tuple[float, Any]] = []
    for f in fields:
        weight = float(f.get("area_ha") or 0) or 1.0
        indic = {
            ind.get("id"): ind
            for ind in ((f.get("field_diagnostics") or {}).get("indicators") or [])
        }
        om_pairs.append((weight, (indic.get("surface_organic_matter_pct") or {}).get("value")))
        ph_pairs.append((weight, (indic.get("surface_ph_water") or {}).get("value")))
    om_mean, om_n = _kpi_weighted(om_pairs)
    ph_mean, ph_n = _kpi_weighted(ph_pairs)

    distinct_counts: list[int] = []
    fields_ge_two = 0
    for f in fields:
        cdl = f.get("cdl") or {}
        history = cdl.get("crop_history") or []
        crops = {str(h.get("crop_name")).strip() for h in history if h.get("crop_name")}
        if not crops:
            crops = {str(c).strip() for c in (cdl.get("crop_sequence") or []) if c}
        if crops:
            distinct_counts.append(len(crops))
            if len(crops) >= 2:
                fields_ge_two += 1
    avg_crops = _kpi_mean([float(x) for x in distinct_counts])
    crop_years = data.get("provenance", {}).get("crop_history_years") or []
    crop_span = f"{min(crop_years)}–{max(crop_years)}" if crop_years else (f"{comp}–{cur}" if cur and comp else "")

    ndvi_detail = "No matched-pair NDVI comparison is available."
    if ndvi_current is not None:
        ndvi_detail = (
            f"{cur} mean of matched-scene field means"
            + (f" · {comp}: {ndvi_compare:.2f}" if ndvi_compare is not None else "")
            + f" · {len(ndvi_cur)} comparison-eligible fields"
        )
    rain_detail = "Weather groups are unavailable."
    if rain_current is not None:
        rain_detail = (
            f"Apr 1 – Sep 30 {cur}, area-weighted across {rain_n} fields"
            + (f" · {comp}: {rain_compare:.0f} mm" if rain_compare is not None else "")
            + f" · {len(series_used)} NASA POWER grid-cell series"
        )
    om_detail = (
        f"Area-weighted SSURGO surface-horizon estimate · {om_n} fields · not a soil test"
        if om_mean is not None else "No soil surface organic matter estimate is available."
    )
    ph_detail = (
        f"Area-weighted SSURGO surface-horizon estimate · {ph_n} fields · not a soil test"
        if ph_mean is not None else "No soil surface pH estimate is available."
    )
    crop_detail = (
        f"Mean CDL-mapped crops per field, {crop_span} · {fields_ge_two} of {len(distinct_counts)} fields with ≥2 crops"
        if avg_crops is not None else "No CDL crop history is available."
    )

    cards = [
        ("Fields", f"{total}", f"{int(eligible or 0)} eligible for the {cur} vs {comp} matched-pair comparison · {suppressed} suppressed"),
        ("Total boundary area", f"{acres:,.1f} ac", f"{hectares:,.1f} ha across {total} mapped field boundaries"),
        ("Average NDVI", f"{ndvi_current:.2f}" if ndvi_current is not None else "—", ndvi_detail),
        ("Growing-season rainfall", f"{rain_current:.0f} mm" if rain_current is not None else "—", rain_detail),
        ("Surface organic matter", f"{om_mean:.1f}%" if om_mean is not None else "—", om_detail),
        ("Surface pH", f"{ph_mean:.2f}" if ph_mean is not None else "—", ph_detail),
        ("Crop diversity (CDL)", f"{avg_crops:.1f}" if avg_crops is not None else "—", crop_detail),
    ]
    cards_html = "\n".join(
        f'<div class="kpi-card"><div class="kpi-label">{esc(label)}</div>'
        f'<div class="kpi-value">{esc(value)}</div><div class="kpi-detail">{esc(detail)}</div></div>'
        for label, value, detail in cards
    )
    return f"""
<section id="summary" class="section" aria-labelledby="summary-heading">
  <div class="section-head">
    <p class="kicker">Farm summary</p>
    <h2 id="summary-heading">Key indicators at a glance</h2>
    <p class="section-note">Descriptive averages for these demo fields, computed from the mapped field boundaries, weather series, soil survey layers and CDL crop history shown on this page. They are context only — not a verified single farm, a benchmark or a management recommendation.</p>
  </div>
  <div class="kpi-grid">
{cards_html}
  </div>
  <p class="kpi-foot"><strong>What is not scored:</strong> no single soil-health score or sustainability index is calculated. Soil values are individual SSURGO surface-horizon survey estimates, not lab soil tests; tillage, cover-crop, nutrient and irrigation management records are not inputs. Crop diversity counts CDL-mapped crops, not confirmed grower records.</p>
</section>"""


def _kpi_pearson(xs: list[float], ys: list[float]) -> float | None:
    n = min(len(xs), len(ys))
    if n < 3:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    den = (sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys)) ** 0.5
    if not den:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den


def _kpi_range(values: list[float]) -> tuple[float, float] | None:
    return (min(values), max(values)) if values else None


def render_insights_section(data: dict[str, Any]) -> str:
    fields = data.get("fields") or []
    summary = data.get("summary") or {}
    years = data.get("comparison_years") or {}
    cur = str(years.get("current", ""))
    comp = str(years.get("comparison", ""))
    total = len(fields)

    def field_ndvi_mean(f: dict[str, Any], year: str) -> float | None:
        pairs = (f.get("ndvi") or {}).get("pairs") or []
        vals = [
            p.get(f"ndvi_{year}") for p in pairs
            if isinstance(p.get(f"ndvi_{year}"), (int, float)) and not isinstance(p.get(f"ndvi_{year}"), bool)
        ]
        return sum(vals) / len(vals) if vals else None

    def field_crops(f: dict[str, Any]) -> list[str]:
        cdl = f.get("cdl") or {}
        history = cdl.get("crop_history") or []
        crops = sorted({str(h.get("crop_name")).strip() for h in history if h.get("crop_name")})
        if not crops:
            crops = sorted({str(c).strip() for c in (cdl.get("crop_sequence") or []) if c})
        return crops

    field_to_group = (data.get("weather") or {}).get("field_to_group") or {}
    infos: list[dict[str, Any]] = []
    for f in fields:
        fid = str(f.get("field_id") or "")
        inds = {
            ind.get("id"): ind
            for ind in ((f.get("field_diagnostics") or {}).get("indicators") or [])
        }
        context = {
            ind.get("id"): ind.get("value")
            for ind in (((f.get("field_diagnostics") or {}).get("soil_context") or {}).get("indicators") or [])
        }
        terrain = f.get("terrain") or {}
        ndvi = f.get("ndvi") or {}
        metric = ndvi.get("metric") or {}
        med = metric.get("median_difference")
        infos.append({
            "fid": fid,
            "acres": float(f.get("area_acres") or 0),
            "ha": float(f.get("area_ha") or 0),
            "eligible": ndvi.get("status") == "eligible",
            "med": float(med) if isinstance(med, (int, float)) and not isinstance(med, bool) else None,
            "nd_cur": field_ndvi_mean(f, cur),
            "nd_comp": field_ndvi_mean(f, comp),
            "om": (inds.get("surface_organic_matter_pct") or {}).get("value"),
            "ph": (inds.get("surface_ph_water") or {}).get("value"),
            "om_status": (inds.get("surface_organic_matter_pct") or {}).get("target_status"),
            "ph_status": (inds.get("surface_ph_water") or {}).get("target_status"),
            "precip_status": (inds.get("weather_precip_mm") or {}).get("target_status"),
            "slope": terrain.get("slope_p50_pct"),
            "slope95": terrain.get("slope_p95_pct"),
            "fallback": bool(terrain.get("fallback")),
            "terrain_src": terrain.get("source_adapter") or terrain.get("source_name") or "",
            "crops": field_crops(f),
            "group": field_to_group.get(fid),
            "context": context,
        })

    elig = [i for i in infos if i["eligible"]]
    suppressed = [i["fid"] for i in infos if not i["eligible"]]
    med_rows = sorted([i for i in elig if i["med"] is not None], key=lambda i: (i["med"], i["fid"]))
    med_vals = [i["med"] for i in med_rows]
    nd_cur_vals = [i["nd_cur"] for i in elig if i["nd_cur"] is not None]
    nd_comp_vals = [i["nd_comp"] for i in elig if i["nd_comp"] is not None]
    nd_cur_mean = sum(nd_cur_vals) / len(nd_cur_vals) if nd_cur_vals else None
    nd_comp_mean = sum(nd_comp_vals) / len(nd_comp_vals) if nd_comp_vals else None
    pair_count = summary.get("total_matched_pairs")
    lower_count = summary.get("lower_count")
    higher_count = summary.get("higher_count")

    # --- weather series ---
    weather = data.get("weather") or {}
    groups = weather.get("groups") or []
    group_summaries = []
    for g in groups:
        seasonal = g.get("seasonal_summary") or {}
        pvals, gvals = [], []
        for y, row in seasonal.items():
            if isinstance(row, dict):
                if isinstance(row.get("precip_mm"), (int, float)):
                    pvals.append((str(y), float(row["precip_mm"])))
                if isinstance(row.get("gdd_base10"), (int, float)):
                    gvals.append((str(y), float(row["gdd_base10"])))
        group_summaries.append((str(g.get("id")), pvals, gvals))
    all_precip_rows = [(gid, y, v) for gid, pvals, _ in group_summaries for y, v in pvals]
    all_gdd_rows = [(gid, y, v) for gid, _, gvals in group_summaries for y, v in gvals]

    def weighted_weather(metric_key: str, year: str) -> float | None:
        num = den = 0.0
        for info in elig or infos:
            group = next((g for g in groups if str(g.get("id")) == str(info.get("group"))), None)
            if not group:
                continue
            row = (group.get("seasonal_summary") or {}).get(year) or {}
            value = row.get(metric_key)
            if isinstance(value, (int, float)):
                w = info["ha"] or 1.0
                num += w * float(value)
                den += w
        return num / den if den else None

    rain_cur = weighted_weather("precip_mm", cur)
    rain_comp = weighted_weather("precip_mm", comp)
    gdd_cur = weighted_weather("gdd_base10", cur)
    gdd_comp = weighted_weather("gdd_base10", comp)
    precip_status = [i["precip_status"] for i in infos if isinstance(i["precip_status"], str)]
    all_precip_above_normal = bool(precip_status) and all(st == "above_normal" for st in precip_status)

    rain_group_bits = []
    for gid, pvals, _ in group_summaries:
        pm = dict(pvals)
        if cur in pm and comp in pm:
            rain_group_bits.append(f"Series {gid}: {pm[cur]:.1f} vs {pm[comp]:.1f} mm")

    # 5-year extremes
    season_extreme_text = ""
    if all_precip_rows:
        low_v = min(v for _, _, v in all_precip_rows)
        high_v = max(v for _, _, v in all_precip_rows)
        low_years = sorted({y for _, y, v in all_precip_rows if v == low_v})
        high_years = sorted({y for _, y, v in all_precip_rows if v == high_v})
        gdd_range = _kpi_range([v for _, _, v in all_gdd_rows])
        low_word = low_years[0] if len(low_years) == 1 else "/".join(low_years)
        high_word = high_years[0] if len(high_years) == 1 else "/".join(high_years)
        season_extreme_text = (
            f"Across the five-year weather series, seasonal precipitation ranged "
            f"{low_v:.0f}–{high_v:.0f} mm (driest {low_word}, wettest {high_word})"
            + (f", and GDD ranged {gdd_range[0]:,.0f}–{gdd_range[1]:,.0f}." if gdd_range else ".")
        )

    # --- soil / terrain / crop / size ---
    om_vals = [(i["om"], i["fid"]) for i in infos if isinstance(i["om"], (int, float))]
    ph_vals = [(i["ph"], i["fid"]) for i in infos if isinstance(i["ph"], (int, float))]
    om_vals.sort()
    ph_vals.sort()
    om_span = f"{om_vals[0][0]:.1f}–{om_vals[-1][0]:.1f}%" if om_vals else "—"
    ph_span = f"{ph_vals[0][0]:.2f}–{ph_vals[-1][0]:.2f}" if ph_vals else "—"
    om_below = [i for i in infos if i["om_status"] == "below_target" and isinstance(i["om"], (int, float))]
    ph_below = [i for i in infos if i["ph_status"] == "below_target" and isinstance(i["ph"], (int, float))]
    ph_meets = sum(1 for i in infos if isinstance(i["ph_status"], str) and i["ph_status"] == "meets_target")

    slope_rows = sorted(
        [(float(i["slope"]), float(i["slope95"]) if isinstance(i["slope95"], (int, float)) else None, i["fid"]) for i in infos if isinstance(i["slope"], (int, float))],
        key=lambda x: (-x[0], x[2]),
    )
    slope50_range = _kpi_range([s for s, _, _ in slope_rows])
    slope95_range = _kpi_range([s for _, s, _ in slope_rows if s is not None])
    fallback_fields = [i["fid"] for i in infos if i["fallback"]]
    terrain_note = (
        f" Terrain for {esc(', '.join(fallback_fields))} uses a coarser "
        f"{esc(next((i['terrain_src'] for i in infos if i['fallback']), 'fallback'))} fallback, so its slopes are not directly comparable."
        if fallback_fields else ""
    )

    area_rows = sorted([(i["acres"], i["fid"]) for i in infos], key=lambda x: x[0])
    area_span = (
        f"{area_rows[0][0]:,.1f} ac ({esc(area_rows[0][1])}) to {area_rows[-1][0]:,.1f} ac ({esc(area_rows[-1][1])})"
        if area_rows else "—"
    )
    crop_multi = [i["fid"] for i in infos if len(i["crops"]) >= 2]
    crop_single = [i for i in infos if len(i["crops"]) == 1]
    crop_span = ""
    crop_years = data.get("provenance", {}).get("crop_history_years") or []
    if crop_years:
        crop_span = f"{min(crop_years)}–{max(crop_years)}"
    elif cur and comp:
        crop_span = f"{comp}–{cur}"
    crop_single_text = (
        ", ".join(f"{esc(i['fid'])} ({esc(i['crops'][0])} every year)" for i in crop_single)
        if crop_single else "none"
    )

    context_ids = {
        "soil_cec7": ("CEC", 1, "cmol(+)/kg"),
        "soil_awc": ("available water capacity", 2, "cm/cm"),
        "soil_clay_pct": ("clay", 1, "%"),
        "soil_sand_pct": ("sand", 1, "%"),
        "soil_silt_pct": ("silt", 1, "%"),
    }
    context_bits = []
    for cid, (label, digits, unit) in context_ids.items():
        vals = [i["context"].get(cid) for i in infos if isinstance(i["context"].get(cid), (int, float))]
        rng = _kpi_range(vals)
        if rng:
            unit_txt = f"{esc(unit)}" if unit == "%" else f" {esc(unit)}"
            context_bits.append(f"{label} {rng[0]:.{digits}f}–{rng[1]:.{digits}f}{unit_txt}")

    # --- cross-field correlation hint (descriptive, small n) ---
    corr_vals = [
        i for i in elig
        if i["nd_cur"] is not None and isinstance(i["slope"], (int, float)) and isinstance(i["om"], (int, float))
    ]
    corr_sentence = ""
    if len(corr_vals) >= 4:
        r_slope = _kpi_pearson([float(i["slope"]) for i in corr_vals], [float(i["nd_cur"]) for i in corr_vals])
        r_om = _kpi_pearson([float(i["om"]) for i in corr_vals], [float(i["nd_cur"]) for i in corr_vals])
        parts = []
        if r_slope is not None and abs(r_slope) >= 0.5:
            parts.append(f"{'higher' if r_slope > 0 else 'lower'} on steeper fields (r = {r_slope:+.2f})")
        if r_om is not None and abs(r_om) >= 0.5:
            parts.append(f"{'higher' if r_om > 0 else 'lower'} on higher-organic-matter fields (r = {r_om:+.2f})")
        if parts:
            corr_sentence = (
                f" Within the {len(corr_vals)} eligible fields, {cur} field-mean NDVI was "
                + " and ".join(parts)
                + "; this is descriptive co-variation in a small sample, not a cause or a prediction."
            )

    # --- build narrative bullets ---
    patterns: list[str] = []
    if med_rows:
        every_negative = all(v < 0 for v in med_vals)
        if every_negative:
            patterns.append(
                f"<strong>Greenness down across the board:</strong> every eligible field's median "
                f"matched-pair NDVI difference was negative ({med_vals[0]:+.2f} to {med_vals[-1]:+.2f}); "
                f"{lower_count} of {pair_count} pairs were lower in {cur} than {comp}"
                + (f", and the eligible-field mean NDVI was {nd_cur_mean:.2f} vs {nd_comp_mean:.2f}." if nd_cur_mean is not None and nd_comp_mean is not None else ".")
            )
        else:
            patterns.append(
                f"<strong>Mixed greenness change:</strong> median matched-pair NDVI differences ranged "
                f"{med_vals[0]:+.2f} to {med_vals[-1]:+.2f} ({higher_count} of {pair_count} pairs higher in {cur})."
            )
    if rain_cur is not None and rain_comp is not None:
        more_or_less = "more" if rain_cur > rain_comp else ("less" if rain_cur < rain_comp else "the same")
        gdd_bit = ""
        if gdd_cur is not None and gdd_comp is not None:
            gdd_bit = f", while GDD was {'lower' if gdd_cur < gdd_comp else 'higher'} ({gdd_cur:,.0f} vs {gdd_comp:,.0f})"
        patterns.append(
            f"<strong>Rain total did not track greenness:</strong> area-weighted April–September rainfall "
            f"was {more_or_less} in {cur} than {comp} ({rain_cur:.0f} vs {rain_comp:.0f} mm){gdd_bit}"
            + ("; both weather series were above their 30-year precipitation normals" if all_precip_above_normal else "")
            + f". Total rainfall alone does not explain the lower {cur} NDVI — rainfall timing between image dates is not in these seasonal totals. Descriptive, not causal."
        )
    if season_extreme_text:
        patterns.append("<strong>Year-to-year swing is large:</strong> " + esc(season_extreme_text))

    # watch list / standouts
    watch_items: list[str] = []
    if med_rows:
        top3 = med_rows[:3]
        watch_items.append(
            "<strong>Largest matched NDVI declines:</strong> "
            + ", ".join(f"{esc(i['fid'])} ({i['med']:+.2f})" for i in top3)
            + " — scouting and image-timing checks would start here before drawing conclusions."
        )
        best = sorted([i for i in elig if i["nd_cur"] is not None], key=lambda i: (-(i["nd_cur"]), i["fid"]))[0] if any(i["nd_cur"] is not None for i in elig) else None
        smallest = med_rows[-1]
        if best and best["fid"] == smallest["fid"]:
            watch_items.append(
                f"<strong>Relative standout:</strong> {esc(best['fid'])} had the highest {cur} matched-scene NDVI "
                f"({best['nd_cur']:.2f}) and the smallest median decline ({smallest['med']:+.2f}) among eligible fields — relative wording only, not a score."
            )
        elif best:
            watch_items.append(
                f"<strong>Relative standouts:</strong> {esc(best['fid'])} had the highest {cur} matched-scene NDVI "
                f"({best['nd_cur']:.2f}); {esc(smallest['fid'])} had the smallest median decline ({smallest['med']:+.2f}). Relative wording only, not a score."
            )
    if slope_rows:
        top_slope = slope_rows[:3]
        watch_items.append(
            "<strong>Terrain to walk:</strong> steepest mapped fields are "
            + ", ".join(
                f"{esc(fid)} ({s:.2f}% median"
                + (f", {s95:.1f}% p95)" if s95 is not None else ")")
                for s, s95, fid in top_slope
            )
            + "."
        )
    if om_vals:
        below_text = ", ".join(f"{esc(i['fid'])} ({i['om']:.2f}%)" for i in om_below) if om_below else "none"
        next_low = next((i for i in infos if i["fid"] == om_vals[1][1]), None) if len(om_vals) > 1 else None
        watch_items.append(
            f"<strong>Soil-fertility context:</strong> lowest organic-matter estimate is {esc(om_vals[0][1])} "
            f"({om_vals[0][0]:.2f}%); below the ≥4.6% survey target: {below_text}"
            + (f"; next lowest {esc(next_low['fid'])} ({next_low['om']:.2f}%) sits just above it" if next_low and not om_below else "")
            + ". SSURGO survey estimates, not soil tests."
        )
    if suppressed:
        watch_items.append(
            f"<strong>No comparison evidence (data gap, not a clean bill):</strong> {esc(', '.join(suppressed))} "
            f"lack enough matched scenes; their greenness change is suppressed, not ranked."
        )

    variation: list[str] = []
    variation.append(f"<strong>Field size:</strong> mapped areas span {area_span}; total {sum(i['acres'] for i in infos):,.1f} ac.")
    if slope50_range and slope95_range:
        variation.append(
            f"<strong>Terrain:</strong> median slope spans {slope50_range[0]:.2f}–{slope50_range[1]:.2f}% and "
            f"95th-percentile slope {slope95_range[0]:.1f}–{slope95_range[1]:.1f}%; elevation is gently rolling, not level."
            + terrain_note
        )
    if om_vals and ph_vals:
        texture = next((bit for bit in context_bits if bit.startswith("clay")), "")
        texture += next((f", {bit}" for bit in context_bits if bit.startswith("sand")), "")
        variation.append(
            f"<strong>Soil survey estimates:</strong> organic matter spans {om_span} and pH {ph_span}; "
            + (f"texture ranges {esc(texture)}; " if texture else "")
            + f"pH meets the ≥6.0 survey target on {ph_meets} of {total} fields. These are SSURGO surface-horizon estimates, not lab tests."
        )
    if len(groups) > 1:
        variation.append(
            f"<strong>Weather:</strong> {total} fields share {len(groups)} grid-cell series"
            + (f"; Series {' / '.join(g for g, _, _ in group_summaries)} differ only slightly within a year" if len(groups) <= 3 else "")
            + " — weather is mostly a farm-wide factor here, not a field-to-field separator."
        )
    elif groups:
        variation.append(f"<strong>Weather:</strong> all fields share one grid-cell series; weather varies by year, not by field.")
    if crop_span:
        variation.append(
            f"<strong>Crop history:</strong> {len(crop_multi)} of {total} fields carry at least two CDL-mapped crops over {esc(crop_span)}; "
            f"single-crop fields: {crop_single_text}. CDL-mapped crops, not confirmed grower records."
        )

    actions: list[str] = []
    if om_below or om_vals:
        sample_fields = [i["fid"] for i in om_below[:2]]
        if len(om_vals) > 1:
            second = om_vals[1][1]
            if second not in sample_fields:
                sample_fields.append(second)
        actions.append(
            "<strong>Ground-truth the soil estimates first:</strong> collect lab soil tests on "
            + esc(", ".join(sample_fields[:2]))
            + " before fertility or amendment decisions; the dashboard numbers are SSURGO survey estimates, not field tests."
        )
    if slope_rows:
        actions.append(
            "<strong>Scout terrain physically:</strong> inspect "
            + esc(", ".join(fid for _, _, fid in slope_rows[:3]))
            + " for erosion, ponding or waterway signs; slope is terrain-model context only and does not measure soil loss."
            + (" Check " + esc(", ".join(fallback_fields)) + " on a new 1 m survey before fine-scale work." if fallback_fields else "")
        )
    if med_rows:
        actions.append(
            "<strong>Investigate before acting:</strong> for "
            + esc(", ".join(i["fid"] for i in med_rows[:3]))
            + " check 2025 rainfall timing between image dates, crop stage and field operations; the matched NDVI comparison shows a difference, not its cause or yield impact."
        )
    if suppressed:
        actions.append(
            "<strong>Fill the evidence gap:</strong> gather more usable satellite dates (or keep these out of comparisons) for "
            + esc(", ".join(suppressed))
            + " so they can be compared under the disclosed rules."
        )
    actions.append(
        "<strong>Repeat and verify:</strong> re-run the dashboard when a new growing season is added; multiple comparison years, on-farm observations and lab tests are the next evidence step before management changes."
    )

    variable_items: list[str] = []
    spread_bits = []
    if om_vals:
        spread_bits.append(f"organic matter {om_span}")
    if slope50_range:
        spread_bits.append(f"median slope {slope50_range[0]:.2f}–{slope50_range[1]:.2f}%")
    if not spread_bits:
        spread_bits.append("the layers mapped on this page")
    variable_items.append(
        "<strong>Most discriminating layers across fields:</strong> "
        + esc(" and ".join(spread_bits))
        + " vary strongly between fields"
        + (", whereas growing-season rainfall differs only slightly across the two weather series" if len(groups) > 1 else "")
        + "."
    )
    if rain_cur is not None and rain_comp is not None and nd_cur_mean is not None and nd_comp_mean is not None:
        diff_word = "lower" if nd_cur_mean < nd_comp_mean else "higher"
        variable_items.append(
            f"<strong>Season-wide signal:</strong> every eligible field declined together and the farm-mean NDVI was {diff_word} in {cur} "
            f"({nd_cur_mean:.2f} vs {nd_comp_mean:.2f}); a shared seasonal or timing factor is at least as plausible as field-specific differences. "
            "Rainfall total alone did not track it." + esc(corr_sentence)
        )
    variable_items.append(
        "<strong>Evidence limits:</strong> the comparisons use one earlier year and "
        f"{min(pair_count if isinstance(pair_count, int) else 0, 999)} matched pairs across {len(elig)} eligible fields; "
        "soil and weather are grid-cell or survey context, not on-farm measurements. Treat these variables as questions to verify, not drivers."
    )

    def ul(items: list[str]) -> str:
        return '<ul class="facts">' + "".join(f"<li>{item}</li>" for item in items) + "</ul>"

    return f"""
<section id="insights" class="section insights-section" aria-labelledby="insights-heading">
  <div class="section-head">
    <p class="kicker">Decision support</p>
    <h2 id="insights-heading">What stands out</h2>
    <p class="section-note">Plain-language reading of the numbers above for these demo fields: observed patterns, fields that deserve a closer look or are relative standouts, how conditions vary, possible next steps and which layers stand out. Descriptive only — no yield, growth-stage, cause or management-effect claims and not a verified single farm.</p>
  </div>
  <div class="insight-grid">
    <article class="insight-card">
      <h3>Patterns and trends</h3>
      {ul(patterns) if patterns else "<p>Not enough numeric data to summarise patterns.</p>"}
    </article>
    <article class="insight-card">
      <h3>Fields to watch — and relative standouts</h3>
      {ul(watch_items) if watch_items else "<p>No field-level watch points could be computed.</p>"}
    </article>
    <article class="insight-card">
      <h3>How conditions vary across fields</h3>
      {ul(variation) if variation else "<p>No cross-field variation could be compared.</p>"}
    </article>
    <article class="insight-card">
      <h3>What could be done next</h3>
      {ul(actions)}
    </article>
    <article class="insight-card insight-wide">
      <h3>Which variables stand out</h3>
      {ul(variable_items)}
    </article>
  </div>
  <p class="kpi-foot"><strong>Use with care:</strong> these are questions and priorities drawn from demo-field layers, not recommendations or verified farm facts. Confirm on the ground with soil tests, scouting and field records before acting.</p>
</section>"""

def render_metric_section(data: dict[str, Any]) -> str:
    summary = data["summary"]
    years = data["comparison_years"]
    eligible_rows = []
    for fid in summary["eligible_fields"]:
        field = next(f for f in data["fields"] if f["field_id"] == fid)
        metric = field["ndvi"].get("metric") or {}
        diag = field["ndvi"].get("diagnostics") or {}
        eligible_rows.append(
            "<tr>"
            f'<th scope="row">{esc(fid)}</th>'
            f'<td>{esc((field["cdl"].get(str(years["current"])) or {}).get("crop_name", "—"))}</td>'
            f'<td class="num">{metric.get("pair_count", "—")}</td>'
            f'<td class="num">{metric.get("month_count", "—")}</td>'
            f'<td class="num">{fmt(metric.get("higher_count"), 0)} / {fmt(metric.get("lower_count"), 0)} / {fmt(metric.get("equal_count"), 0)}</td>'
            f'<td class="num strong">{signed(metric.get("median_difference"))}</td>'
            f'<td>{esc(metric.get("small_sample_label") or "")}</td>'
            "</tr>"
        )
    suppressed_rows = []
    for fid in summary["suppressed_fields"]:
        field = next(f for f in data["fields"] if f["field_id"] == fid)
        ndvi = field["ndvi"]
        diag = ndvi.get("diagnostics") or {}
        reasons = "; ".join(ndvi.get("suppression_reasons") or [])
        q = diag.get("qualified_scene_counts", {})
        suppressed_rows.append(
            "<tr>"
            f'<th scope="row">{esc(fid)}</th>'
            f'<td class="num">{q.get(str(years["current"]), "—")} / {q.get(str(years["comparison"]), "—")}</td>'
            f'<td class="num">{diag.get("matched_pair_count", "—")}</td>'
            f'<td>{esc(reasons)}</td>'
            "</tr>"
        )
    return f"""
<section id="metric" class="section">
  <div class="section-head">
    <p class="kicker">Optional technical detail</p>
    <h2>How the greenness comparison is calculated</h2>
  </div>
  <div class="metric-explain">
    <p><strong>Definition:</strong> Median matched-pair field-mean NDVI difference ({years["current"]} minus {years["comparison"]}). For each eligible field, match a {years["current"]} scene to a {years["comparison"]} scene of the same sensor within ±10 days using year-neutral month/day (fixed leap-year ordinal), one-to-one and greedy in deterministic order. For each matched pair subtract the {years["comparison"]} full-footprint field-mean NDVI from the {years["current"]} value; report the field&rsquo;s median across matched pairs and the count of pairs that are higher or lower in {years["current"]}.</p>
    <p><strong>Eligibility gates:</strong> each year must have at least 6 retained scenes meeting ≥80% full-footprint coverage (denominator = field-touched cells on a scene-aligned grid extended to the full field bounding box; numerator = valid in-range NDVI cells inside the raster extent; ≥500 valid pixels; Landsat within ±3 days of a valid Sentinel-2 scene dropped). A field also needs at least 4 matched pairs spanning at least 3 distinct calendar months in {years["current"]}, plus the same mapped CDL crop in both years. Fields failing a gate are suppressed with explicit reasons instead of shown as a comparison.</p>
    <p><strong>Interpretation:</strong> a negative value means the matched {years["current"]} scenes had lower field-mean NDVI than the matched {years["comparison"]} scenes for that field. This is a descriptive, small-sample scene comparison, not a yield, growth-stage or causal measure. No pooled multi-year rank is computed.</p>
  </div>
  <h3>Eligible fields ({len(eligible_rows)})</h3>
  <div class="table-wrap">
    <table>
      <caption>Eligible 2025 vs 2021 matched-pair NDVI comparison by field</caption>
      <thead>
        <tr>
          <th scope="col">Field</th>
          <th scope="col">CDL crop {years["current"]}</th>
          <th scope="col" class="num">Pairs</th>
          <th scope="col" class="num">Months</th>
          <th scope="col" class="num">Higher / lower / equal</th>
          <th scope="col" class="num">Median difference</th>
          <th scope="col">Small-sample note</th>
        </tr>
      </thead>
      <tbody>
        {"".join(eligible_rows)}
      </tbody>
    </table>
  </div>
  <h3>Suppressed fields ({len(suppressed_rows)}) — insufficient comparable observations</h3>
  <div class="table-wrap">
    <table>
      <caption>Fields with insufficient comparable observations and why the comparison is suppressed</caption>
      <thead>
        <tr>
          <th scope="col">Field</th>
          <th scope="col" class="num">{years["current"]} / {years["comparison"]} qualified scenes</th>
          <th scope="col" class="num">Matched pairs</th>
          <th scope="col">Explicit insufficient-observation reasons</th>
        </tr>
      </thead>
      <tbody>
        {"".join(suppressed_rows)}
      </tbody>
    </table>
  </div>
</section>"""


def render_technical_field_details(data: dict[str, Any]) -> str:
    years = data["comparison_years"]
    fields = sorted(data["fields"], key=lambda f: f["order"])
    default_fid = next((fid for fid in data["summary"]["eligible_fields"]), fields[0]["field_id"])
    crop_years = _crop_history_years(fields)
    cards = []
    for field in fields:
        fid = field["field_id"]
        ndvi = field["ndvi"]
        diag = ndvi.get("diagnostics") or {}
        eligible = ndvi.get("status") == "eligible"
        active = " is-active" if fid == default_fid else ""
        hidden_attr = ""
        cdl_history = _crop_history_rows(field)
        history_years = [item["year"] for item in cdl_history if item.get("year") is not None]
        history_start = history_years[0] if history_years else years["comparison"]
        history_end = history_years[-1] if history_years else years["current"]
        crop_grid = _crop_mini_grid(
            crop_years, [_crop_name_for_year(field, year) for year in crop_years]
        )
        crop_pct_parts = [
            f"{item.get('year')} {item.get('crop_name') or '—'} ({fmt(item.get('pct'), 1)}% of CDL pixels)"
            for item in cdl_history
            if item.get("pct") is not None
        ]
        crop_pct_note = (
            f'<p class="small">CDL pixel shares: {esc("; ".join(crop_pct_parts))}.</p>'
            if crop_pct_parts
            else ""
        )
        greenness_map_rows = []
        greenness_layer = (field.get("layers") or {}).get("greenness") or {}
        for year in (years["comparison"], years["current"]):
            year_layer = (greenness_layer.get("years") or {}).get(str(year)) or {}
            if year_layer.get("source_path"):
                greenness_map_rows.append(
                    f"<li><strong>{year} annual composite map:</strong> "
                    f"<code class=\"path\">{esc(year_layer.get('source_path'))}</code> · "
                    f"SHA-256 <code class=\"hash\">{esc(year_layer.get('sha256') or '—')}</code></li>"
                )
        greenness_map_details = ""
        if greenness_map_rows:
            greenness_map_details = f"""
        <details class="greenness-map-inputs">
          <summary>Annual greenness map inputs ({years["comparison"]} / {years["current"]} composite rasters; separate from matched-pair scene inputs)</summary>
          <ul class="facts">{"".join(greenness_map_rows)}</ul>
        </details>"""
        greenness_pair_svg = render_greenness_pair_svg(field, years)
        greenness_pair_html = ""
        if greenness_pair_svg:
            greenness_pair_html = f"""
        {greenness_pair_svg}
        <p class="layer-caption small">Clipped annual greenness composite maps for {years["current"]} and {years["comparison"]} on the same color scale. Darker green = more vegetation (higher NDVI). Edge pixels and uneven observations can still affect these maps; use them to prompt field questions, not to identify problem areas or causes.</p>"""
        greenness_obs_parts = []
        for obs_year in (years["comparison"], years["current"]):
            obs_year_layer = (greenness_layer.get("years") or {}).get(str(obs_year)) or {}
            greenness_obs_parts.append(
                f'<details class="greenness-observation-details">'
                f'<summary>{obs_year} clipped greenness map observations and scene dates</summary>'
                f'{_greenness_observation_details(obs_year_layer.get("observations"), obs_year)}'
                f'</details>'
            )
        greenness_obs_details = "".join(greenness_obs_parts)
        if eligible:
            metric = ndvi.get("metric") or {}
            metric_html = f"""
        <div class="metric-box metric-eligible">
          <div class="metric-main">{signed(metric.get("median_difference"))}</div>
          <div class="metric-sub">median matched-pair NDVI difference ({years["current"]} − {years["comparison"]})</div>
          <ul class="facts">
            <li><strong>{metric.get("pair_count")}</strong> matched pairs across <strong>{metric.get("month_count")}</strong> distinct months ({esc(", ".join(metric.get("month_names") or []))})</li>
            <li><strong>{metric.get("higher_count")}</strong> pairs higher in {years["current"]}, <strong>{metric.get("lower_count")}</strong> lower, <strong>{metric.get("equal_count")}</strong> equal</li>
            <li>{esc(metric.get("small_sample_label") or "")}</li>
          </ul>
        </div>"""
        else:
            reasons = "".join(f"<li>{esc(r)}</li>" for r in (ndvi.get("suppression_reasons") or []))
            metric_html = f"""
        <div class="metric-box metric-suppressed">
          <div class="metric-suppressed-title">Comparison suppressed — insufficient comparable observations</div>
          <ul class="facts">{reasons}</ul>
        </div>"""
        pairs_html = ""
        if eligible and ndvi.get("pairs"):
            pair_rows = "".join(
                "<tr>"
                f'<td>{esc(p["date_2025"])}</td><td>{esc(p["date_2021"])}</td>'
                f'<td>{esc(SENSOR_LABELS.get(p["sensor"], p["sensor"]))}</td>'
                f'<td class="num">{p["day_diff"]}</td>'
                f'<td class="num">{fmt(p["ndvi_2025"], 4)}</td>'
                f'<td class="num">{fmt(p["ndvi_2021"], 4)}</td>'
                f'<td class="num strong">{signed(p["difference"])}</td>'
                "</tr>"
                for p in ndvi["pairs"]
            )
            pairs_html = f"""
        <details class="pair-details">
          <summary>Matched scene pairs ({len(ndvi["pairs"])})</summary>
          <div class="table-wrap">
            <table>
              <thead><tr><th scope="col">2025 scene date</th><th scope="col">2021 scene date</th><th scope="col">Sensor</th><th scope="col" class="num">Day diff</th><th scope="col" class="num">NDVI 2025</th><th scope="col" class="num">NDVI 2021</th><th scope="col" class="num">Difference</th></tr></thead>
              <tbody>{pair_rows}</tbody>
            </table>
          </div>
        </details>"""
        scene_stats_rows = []
        for year in (years["current"], years["comparison"]):
            stats = (ndvi.get("scene_stats_by_year") or {}).get(str(year), {})
            scene_stats_rows.append(
                f"<tr><th scope=\"row\">{year}</th>"
                f'<td class="num">{stats.get("raw_in_season_scenes", "—")}</td>'
                f'<td class="num">{stats.get("retained_scenes", "—")}</td>'
                f'<td class="num">{stats.get("qualified_scenes", "—")}</td>'
                f'<td class="num">{stats.get("retained_below_80pct_coverage", "—")}</td>'
                f'<td class="num">{stats.get("excluded_insufficient_valid_pixels", "—")}</td>'
                f'<td class="num">{stats.get("excluded_superseded_landsat", "—")}</td></tr>'
            )
        soil = field.get("soil") or {}
        soil_available = soil.get("available")
        soil_warnings = "".join(f"<li>{esc(w)}</li>" for w in (soil.get("warnings") or []))
        soil_files_rows = []
        for item in soil.get("input_files") or []:
            is_legacy = item.get("filename") == "ssurgo_summary.csv"
            role_note = (
                "withheld — unvalidated legacy summary, hashed only; not parsed or displayed"
                if is_legacy
                else esc(item.get("role", "read-only input"))
            )
            verified = item.get("hash_verified")
            verified_text = "—" if verified is None else ("match" if verified else "MISMATCH")
            soil_files_rows.append(
                "<tr>"
                f'<td><code>{esc(item.get("filename"))}</code></td>'
                f'<td><code class="path">{esc(item.get("path"))}</code></td>'
                f'<td>{role_note}</td>'
                f'<td class="num">{fmt(item.get("bytes"), 0)}</td>'
                f'<td><code class="hash">{esc(item.get("sha256") or "—")}</code></td>'
                f'<td>{esc(verified_text)}</td>'
                "</tr>"
            )
        soil_files_html = f"""
        <details class="soil-files">
          <summary>Soil input files, paths and hashes ({len(soil.get("input_files") or [])} files; read-only)</summary>
          <div class="table-wrap">
            <table>
              <thead><tr><th scope="col">File</th><th scope="col">Path</th><th scope="col">Role / policy</th><th scope="col" class="num">Bytes</th><th scope="col">SHA-256</th><th scope="col">Staged manifest</th></tr></thead>
              <tbody>{"".join(soil_files_rows)}</tbody>
            </table>
          </div>
        </details>"""
        soil_label = soil.get("source_label") or "Soil package unavailable"
        legacy = soil.get("legacy_summary") or {}
        soil_layer_details = (field.get("layers") or {}).get("soil") or {}
        terrain = field.get("terrain") or {}
        terrain_warn_items = []
        for warning in terrain.get("quality_warnings") or []:
            if isinstance(warning, dict):
                terrain_warn_items.append(
                    f"<li>{esc(warning.get('code', ''))}: {esc(warning.get('message', ''))}</li>"
                )
        terrain_warn = "".join(terrain_warn_items)
        weather_group = field.get("weather_group")
        cards.append(f"""
<article class="field-detail{active}" data-field-id="{esc(fid)}" data-status="{"eligible" if eligible else "insufficient"}"{hidden_attr}>
  <div class="detail-head">
    <h3>{esc(fid)}</h3>
    {status_badge("eligible" if eligible else "suppressed")}
  </div>
  <div class="detail-grid">
    <section>
      <h4>Field &amp; mapped crop</h4>
      <ul class="facts">
        <li><strong>Area:</strong> {fmt(field.get("area_ha"), 2)} ha ({fmt(field.get("area_acres"), 1)} acres)</li>
        <li><strong>Location / source:</strong> {esc(field.get("county") or "—")}, {esc(field.get("state") or "—")} · {esc(field.get("source") or "—")}</li>
        <li><strong>CDL-mapped crops {history_start}–{history_end} (not confirmed grower records):</strong>{crop_grid}{crop_pct_note}</li>
        <li><strong>Weather series:</strong> Series {esc(weather_group)} ({len(field.get("weather_group_fields") or [])} field(s) sharing identical grid-cell series)</li>
      </ul>
      {metric_html}
      {pairs_html}
      {greenness_pair_html}
      {greenness_map_details}
      {greenness_obs_details}
      <details class="scene-details">
        <summary>NDVI scene-retention accounting ({years["current"]} vs {years["comparison"]})</summary>
        <div class="table-wrap">
          <table>
            <thead><tr><th scope="col">Year</th><th scope="col" class="num">In-season scenes</th><th scope="col" class="num">Retained</th><th scope="col" class="num">Qualified (≥80%)</th><th scope="col" class="num">Retained &lt;80%</th><th scope="col" class="num">Excluded &lt;500 px</th><th scope="col" class="num">Excluded Landsat ≤3 d</th></tr></thead>
            <tbody>{"".join(scene_stats_rows)}</tbody>
          </table>
        </div>
      </details>
    </section>
    <section>
      <h4>Soil input (structural facts and surface-horizon indicators)</h4>
      <p class="small"><strong>{esc(soil_label)}</strong>{" — available" if soil_available else " — unavailable"}</p>
      <ul class="facts">
        <li><strong>Package:</strong> <code class="path">{esc(soil.get("package_path") or "—")}</code></li>
        <li><strong>Package status:</strong> {esc(soil.get("package_status") or "—")} · validation: {esc(soil.get("validation_status") or "—")} · promotion: {esc(soil.get("promotion_status") or "—")}</li>
        <li><strong>Coverage:</strong> {fmt(soil.get("coverage_pct"), 4)}% · gap {fmt(soil.get("gap_pct"), 4)}% · field area {fmt(soil.get("field_area_ha"), 2)} ha</li>
        <li><strong>Map units / components / polygon features / horizon rows:</strong> {soil.get("n_mukeys", "—")} / {soil.get("n_components", "—")} / {soil.get("n_polygon_features", "—")} / {soil.get("n_horizon_rows", "—")}</li>
        <li><strong>Restriction rows:</strong> {soil.get("restrictions_rows", "—")} · raw invalid geometries repaired/flagged: {soil.get("raw_invalid_geometries", "—")} of {soil.get("n_raw_polygon_rows", "—")}</li>
        <li><strong>ph_cacl2 non-null / missing survey-table rows (not field samples or field-area percentages):</strong> {soil.get("ph_cacl2_non_null_rows", "—")} / {soil.get("ph_cacl2_missing_rows", "—")} of {soil.get("tabular_rows", "—")}</li>
        <li><strong>base_sat_pct:</strong> {soil.get("base_sat_pct_non_null_rows", "—")} non-null survey-table rows · status: {esc(soil.get("base_sat_pct_status") or "—")}</li>
        <li><strong>Legacy summary:</strong> <code>ssurgo_summary.csv</code> {esc(legacy.get("status") or "withheld")} · parsed: <strong>no</strong> · displayed: <strong>no</strong> · SHA-256 <code class="hash">{esc(legacy.get("sha256") or "—")}</code></li>
        <li><strong>Surface-horizon indicators (SSURGO survey estimate, not field soil tests):</strong> organic matter {fmt(((soil_layer_details.get("surface_indicators") or {}).get("surface_organic_matter_pct")), 2)}% (<code>om_r</code>) · pH {fmt(((soil_layer_details.get("surface_indicators") or {}).get("surface_ph_water")), 2)} (1:1 water, <code>ph1to1h2o_r</code>); area-weighted across mapped polygons, calculation in the selected-field card.</li>
        <li><strong>Soil context (SSURGO surface-horizon survey estimates; farm-median benchmark only, no target set):</strong> {esc(", ".join(f"{c.get('label')} {fmt(c.get('value'), 2)} {c.get('unit')}" for c in (((field.get("field_diagnostics") or {}).get("soil_context") or {}).get("indicators") or [])))}. These are not field soil tests and imply no management threshold.</li>
        <li class="nutrient-data-unavailable"><strong>N/P/K field data unavailable:</strong> no field N/P/K or lab soil-test data are available in this dashboard, and nutrient supply is not inferred from SSURGO. N/P/K are excluded from field diagnostics and farm overview.</li>
      </ul>
      {_soil_largest_metric_html(soil_layer_details)}
      <details class="soil-warnings"><summary>Soil validation notes / warnings</summary><ul class="facts">{soil_warnings or "<li>None.</li>"}</ul></details>
      {soil_files_html}
      <h4>Terrain metadata</h4>
      <ul class="facts">
        <li><strong>Source:</strong> {esc(terrain.get("source_adapter") or "—")} · nominal resolution {fmt(terrain.get("nominal_resolution_m"), 1)} m · analysis grid {fmt(terrain.get("analysis_resolution_m"), 2)} m</li>
        <li><strong>Surface / fallback:</strong> {esc(terrain.get("surface_type") or "—")} · fallback reason: {esc(terrain.get("fallback_reason") or "none")}</li>
        <li><strong>Slope p50 / p95 (%):</strong> {fmt(terrain.get("slope_p50_pct"), 2)} / {fmt(terrain.get("slope_p95_pct"), 2)} · elevation range {fmt(terrain.get("elevation_range_m"), 2)} m</li>
        <li><strong>Conditioning:</strong> {esc(terrain.get("conditioning_status") or "—")} · advisory label: <code>{esc(terrain.get("advisory_label") or "—")}</code></li>
        <li><strong>Comparability:</strong> {esc(terrain.get("comparability_note") or "—")}</li>
        <li><strong>Terrain quality notes:</strong><ul class="facts">{terrain_warn or "<li>None.</li>"}</ul></li>
      </ul>
      <p class="small"><strong>Terrain source reference:</strong> <code class="path">{esc(terrain.get("source_reference_path") or "—")}</code> · <strong>summary:</strong> <code class="path">{esc(terrain.get("summary_path") or "—")}</code></p>
    </section>
  </div>
</article>""")
    return f"""
<div class="field-details">
  {"".join(cards)}
</div>"""


def _render_crop_overview(fields: list[dict[str, Any]]) -> str:
    history_years = _crop_history_years(fields)
    start_year = history_years[0]
    end_year = history_years[-1]
    year_headers = "".join(f'<th scope="col">{year}</th>' for year in history_years)
    rows = []
    for field in fields:
        year_cells = "".join(
            f'<td class="crop-td">{_crop_chip(_crop_name_for_year(field, year))}</td>'
            for year in history_years
        )
        rows.append(f'<tr><th scope="row">{esc(field["field_id"])}</th>{year_cells}</tr>')
    return f"""
  <section class="crop-overview" id="crop-overview" aria-labelledby="crop-overview-heading">
    <h3 id="crop-overview-heading" tabindex="-1">Compact overview: CDL-mapped crops, {start_year}–{end_year}</h3>
    <p class="small">Crop histories are CDL-mapped crops, not confirmed grower records. Each year column shows the dominant CDL-mapped crop for that field-year; years read left to right. Corn cells are tinted pale gold and soybean cells pale green.</p>
    <div class="table-wrap crop-table-wrap">
      <table class="crop-table crop-table-tinted">
        <caption>CDL-mapped crops, {start_year}–{end_year} — dominant mapped crop per field-year (not confirmed grower records). Years read left to right.</caption>
        <thead><tr><th scope="col">Field</th>{year_headers}</tr></thead>
        <tbody>{"".join(rows)}</tbody>
      </table>
    </div>
  </section>"""


def _number_or_none(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _nice_axis(max_value: float, target_ticks: int = 4) -> tuple[float, list[float]]:
    if not math.isfinite(max_value) or max_value <= 0:
        max_value = 1.0
    raw = max_value / max(1, target_ticks)
    magnitude = 10 ** math.floor(math.log10(raw))
    step = magnitude * 10
    for candidate in (1, 2, 2.5, 5, 10):
        step = candidate * magnitude
        if step >= raw:
            break
    top = math.ceil(max_value / step) * step
    count = int(round(top / step))
    return top, [i * step for i in range(count + 1)]


def _axis_tick_label(value: float) -> str:
    return f"{value:,.0f}" if abs(value - round(value)) < 1e-9 else f"{value:,.1f}"


def _field_weather_svg(
    fid: str,
    group: dict[str, Any],
    seasonal: dict[str, Any],
    years: list[int],
    current_year: int,
) -> str:
    ordered_years = sorted(years)
    records = [(year, seasonal.get(str(year)) or {}) for year in ordered_years]
    if not records:
        return ""

    def values(key: str) -> list[tuple[int, float]]:
        out = []
        for year, record in records:
            number = _number_or_none(record.get(key))
            if number is not None:
                out.append((year, number))
        return out

    precip_values = values("precip_mm")
    gdd_values = values("gdd_base10")
    tmax_values = values("mean_tmax_c")
    tmin_values = values("mean_tmin_c")
    if not (precip_values or gdd_values or tmax_values or tmin_values):
        return ""

    w, h = 720.0, 320.0
    x0, x1 = 62.0, 658.0
    top_y0, top_y1 = 38.0, 166.0
    bot_y0, bot_y1 = 214.0, 272.0
    label_y = 294.0
    n_years = len(ordered_years)
    slot = (x1 - x0) / n_years
    centers = [x0 + (i + 0.5) * slot for i in range(n_years)]
    center_by_year = {year: centers[i] for i, year in enumerate(ordered_years)}

    precip_top, precip_ticks = _nice_axis(max((v for _, v in precip_values), default=0.0), 4)
    gdd_top, gdd_ticks = _nice_axis(max((v for _, v in gdd_values), default=0.0), 4)
    temp_values = [v for _, v in tmax_values] + [v for _, v in tmin_values]
    if temp_values:
        temp_lo = math.floor(min(temp_values) / 5.0) * 5.0
        temp_hi = math.ceil(max(temp_values) / 5.0) * 5.0
        if temp_hi - temp_lo < 10.0:
            temp_lo -= 5.0
            temp_hi += 5.0
    else:
        temp_lo, temp_hi = 0.0, 10.0
    temp_step = 5.0 if (temp_hi - temp_lo) <= 40.0 else 10.0
    temp_ticks = []
    tick = temp_lo
    while tick <= temp_hi + 1e-9:
        temp_ticks.append(round(tick, 6))
        tick += temp_step

    def y_precip(value: float) -> float:
        return top_y1 - (value / precip_top) * (top_y1 - top_y0)

    def y_temp(value: float) -> float:
        return top_y1 - ((value - temp_lo) / (temp_hi - temp_lo)) * (top_y1 - top_y0)

    def y_gdd(value: float) -> float:
        return bot_y1 - (value / gdd_top) * (bot_y1 - bot_y0)

    count = int(group.get("field_count") or len(group.get("fields") or []))
    series_id = group.get("id")
    title = f"Series {series_id} seasonal weather for {fid}, {ordered_years[0]}–{ordered_years[-1]}"
    desc = (
        "April to September seasonal rainfall bars, mean daily maximum temperature circle line, "
        "mean daily minimum temperature diamond line, and growing degree-day bars by year. "
        "The same values are listed in the table beside the chart."
    )
    parts = [
        f'<svg class="field-weather-svg" id="field-weather-svg-{esc(fid)}" viewBox="0 0 720 320" '
        f'width="720" height="320" role="img" '
        f'aria-labelledby="field-weather-svg-title-{esc(fid)} field-weather-svg-desc-{esc(fid)}" '
        'preserveAspectRatio="xMidYMid meet">',
        f'<title id="field-weather-svg-title-{esc(fid)}">{esc(title)}</title>',
        f'<desc id="field-weather-svg-desc-{esc(fid)}">{esc(desc)}</desc>',
        f'<rect class="fw-frame" x="{x0:.1f}" y="{top_y0:.1f}" width="{x1 - x0:.1f}" height="{top_y1 - top_y0:.1f}" rx="4"/>',
        f'<rect class="fw-frame" x="{x0:.1f}" y="{bot_y0:.1f}" width="{x1 - x0:.1f}" height="{bot_y1 - bot_y0:.1f}" rx="4"/>',
        f'<text class="fw-axis-title" x="{x0:.1f}" y="16" fill="#2563eb">Rainfall (mm)</text>',
        f'<text class="fw-axis-title" x="{x1:.1f}" y="16" text-anchor="end" fill="#9a3412">Mean daily temp (°C)</text>',
        f'<text class="fw-axis-title" x="{x0:.1f}" y="199" fill="#0f766e">GDD (base 10 °C)</text>',
    ]

    for tick in precip_ticks:
        y = y_precip(tick)
        parts.append(f'<line class="fw-grid" x1="{x0:.1f}" y1="{y:.1f}" x2="{x1:.1f}" y2="{y:.1f}"/>')
        parts.append(f'<text class="fw-tick" x="{x0 - 8:.1f}" y="{y + 3.5:.1f}" text-anchor="end" fill="#2563eb">{_axis_tick_label(tick)}</text>')
    for tick in temp_ticks:
        y = y_temp(tick)
        parts.append(f'<line class="fw-tick-mark" x1="{x1:.1f}" y1="{y:.1f}" x2="{x1 + 4:.1f}" y2="{y:.1f}"/>')
        parts.append(f'<text class="fw-tick" x="{x1 + 8:.1f}" y="{y + 3.5:.1f}" fill="#9a3412">{_axis_tick_label(tick)}</text>')
    for tick in gdd_ticks:
        y = y_gdd(tick)
        parts.append(f'<line class="fw-grid" x1="{x0:.1f}" y1="{y:.1f}" x2="{x1:.1f}" y2="{y:.1f}"/>')
        parts.append(f'<text class="fw-tick" x="{x0 - 8:.1f}" y="{y + 3.5:.1f}" text-anchor="end" fill="#0f766e">{_axis_tick_label(tick)}</text>')

    bar_width = min(42.0, slot * 0.34)
    for year, value in precip_values:
        x = center_by_year[year] - bar_width / 2
        y = y_precip(value)
        parts.append(
            f'<rect class="fw-rain-bar" x="{x:.1f}" y="{y:.1f}" width="{bar_width:.1f}" '
            f'height="{top_y1 - y:.1f}" rx="2.5"><title>{year} rainfall: {value:.1f} mm</title></rect>'
        )
    for year, value in gdd_values:
        x = center_by_year[year] - bar_width / 2
        y = y_gdd(value)
        parts.append(
            f'<rect class="fw-gdd-bar" x="{x:.1f}" y="{y:.1f}" width="{bar_width:.1f}" '
            f'height="{bot_y1 - y:.1f}" rx="2.5"><title>{year} GDD base 10 °C: {value:.1f}</title></rect>'
        )

    def line_and_points(series: list[tuple[int, float]], y_fn: Any, kind: str) -> None:
        if not series:
            return
        points = [(center_by_year[year], y_fn(value)) for year, value in series]
        if len(points) > 1:
            path = " ".join(
                ("M" if i == 0 else "L") + f" {x:.1f} {y:.1f}" for i, (x, y) in enumerate(points)
            )
            parts.append(f'<path class="fw-line {kind}" d="{path}"/>')
        for (x, y), (year, value) in zip(points, series):
            label = "mean daily maximum" if kind == "max" else "mean daily minimum"
            marker_title = f'<title>{year} {label}: {value:.2f} °C</title>'
            if kind == "max":
                parts.append(
                    f'<circle class="fw-point max" cx="{x:.1f}" cy="{y:.1f}" r="4.2">{marker_title}</circle>'
                )
            else:
                r = 4.8
                pts = f"{x:.1f},{y - r:.1f} {x + r:.1f},{y:.1f} {x:.1f},{y + r:.1f} {x - r:.1f},{y:.1f}"
                parts.append(f'<polygon class="fw-point min" points="{pts}">{marker_title}</polygon>')

    line_and_points(tmax_values, y_temp, "max")
    line_and_points(tmin_values, y_temp, "min")

    for i, year in enumerate(ordered_years):
        cls = "fw-year is-current" if year == current_year else "fw-year"
        parts.append(
            f'<text class="{cls}" x="{centers[i]:.1f}" y="{label_y:.1f}" text-anchor="middle">{year}</text>'
        )
    parts.append("</svg>")
    return "".join(parts)


def _render_field_weather(
    field: dict[str, Any],
    group: dict[str, Any] | None,
    total_fields: int,
    years: dict[str, int],
) -> str:
    if not group:
        return '<p class="small">Field weather context unavailable.</p>'
    fid = field["field_id"]
    series_id = group["id"]
    count = int(group.get("field_count") or len(group.get("fields") or []))
    seasonal = group.get("seasonal_summary") or {}
    season_years = [
        int(year) for year in sorted(seasonal, key=lambda k: int(k))
        if _number_or_none((seasonal.get(year) or {}).get("precip_mm")) is not None
    ]
    if not season_years:
        return '<p class="small">Five-year seasonal weather values unavailable for this field.</p>'
    share_note = (
        f"Shared grid-cell weather series {series_id} — identical for {count} of {total_fields} fields."
        if count > 1
        else f"Grid-cell weather series {series_id} — only this field uses this series."
    )
    chart_svg = _field_weather_svg(fid, group, seasonal, season_years, int(years["current"]))
    rows = []
    for year in season_years:
        record = seasonal.get(str(year)) or {}
        highlight = ' class="highlight-row"' if year in (int(years["current"]), int(years["comparison"])) else ""
        rows.append(
            f'<tr{highlight}><th scope="row">{year}</th>'
            f'<td class="num">{fmt(record.get("precip_mm"), 1)}</td>'
            f'<td class="num">{fmt(record.get("gdd_base10"), 1)}</td>'
            f'<td class="num">{fmt(record.get("mean_tmax_c"), 2)}</td>'
            f'<td class="num">{fmt(record.get("mean_tmin_c"), 2)}</td></tr>'
        )
    heading_id = f"field-weather-heading-{fid}"
    return f"""
  <section class="field-weather" aria-labelledby="{esc(heading_id)}">
    <div class="field-weather-head">
      <div>
        <p class="kicker">Field weather</p>
        <h4 id="{esc(heading_id)}">Weather over the years, {season_years[0]}–{season_years[-1]}</h4>
      </div>
      <p class="small field-weather-series">{esc(share_note)}</p>
    </div>
    <p class="small">April–September seasonal totals and mean daily temperatures for this field's assigned NASA POWER grid cell (~0.5°). Grid-cell weather is context only, not an on-farm station record.</p>
    <div class="field-weather-body">
      <figure class="field-weather-chart">
        {chart_svg}
        <div class="field-weather-legend" aria-label="Field weather chart key">
          <span class="key"><span class="fw-key fw-rain" aria-hidden="true"></span>Rainfall</span>
          <span class="key"><span class="fw-key fw-temp max" aria-hidden="true"></span>Mean daily max (circle)</span>
          <span class="key"><span class="fw-key fw-temp min" aria-hidden="true"></span>Mean daily min (diamond)</span>
          <span class="key"><span class="fw-key fw-gdd" aria-hidden="true"></span>GDD</span>
        </div>
      </figure>
      <div class="field-weather-table-wrap table-wrap">
        <table class="field-weather-table">
          <caption>Series {esc(series_id)} seasonal weather, April–September, {season_years[0]}–{season_years[-1]} ({esc(len(rows))} seasons, 183 days each)</caption>
          <thead><tr><th scope="col">Year</th><th scope="col" class="num">Rain mm</th><th scope="col" class="num">GDD base 10 °C</th><th scope="col" class="num">Mean Tmax °C</th><th scope="col" class="num">Mean Tmin °C</th></tr></thead>
          <tbody>{"".join(rows)}</tbody>
        </table>
      </div>
    </div>
    <button type="button" class="field-weather-link" data-weather-series="{esc(series_id)}" aria-controls="overview-panel-weather">View monthly weather for series {esc(series_id)}</button>
    <p class="small field-weather-note">Seasonal totals do not capture shorter dry periods between image dates and do not prove cause.</p>
  </section>"""


def render_map_section(data: dict[str, Any], aerial: dict[str, Any] | None = None) -> str:
    years = data["comparison_years"]
    fields = sorted(data["fields"], key=lambda f: f["order"])
    default_fid = fields[0]["field_id"]
    buttons = []
    for field in fields:
        fid = field["field_id"]
        active = " is-active" if fid == default_fid else ""
        pressed = "true" if fid == default_fid else "false"
        buttons.append(
            f'<button type="button" class="field-select-btn{active}" data-field-id="{esc(fid)}" '
            f'aria-pressed="{pressed}">'
            f'<span class="dot dot-field" aria-hidden="true"></span>{esc(fid)}</button>'
        )
    overview = (aerial or {}).get("overview") or {}
    if overview.get("data_uri"):
        seam_note = overview.get("seam_note") or (
            "Acquired " + ", ".join(overview.get("acquisition_dates") or []) + "."
        )
        usage_note = aerial.get("usage_note") or ""
        attribution = aerial.get("attribution") or ""
        map_caption = (
            f"All {len(fields)} field boundaries, all selectable, overlaid on USDA NAIP 2025 dated "
            f"aerial landscape context. {esc(seam_note)} {esc(usage_note)} {esc(attribution)} "
            f"Comparison status is shown on the separate {years['current']} vs {years['comparison']} "
            "greenness comparison map in optional details."
        )
    else:
        map_caption = (
            f"All {len(fields)} field boundaries, all selectable. Comparison status is shown on the "
            f"separate {years['current']} vs {years['comparison']} greenness comparison map in optional details."
        )
    return f"""
<section id="map" class="section">
  <div class="section-head">
    <p class="kicker">Start with the map</p>
    <h2>Pick a field for its soil, weather and terrain context</h2>
    <p class="section-note">All {len(fields)} fields are shown and selectable with the same styling. Selecting a field opens its soil, weather and terrain context: dominant mapped soil components with surface-horizon survey estimates, terrain, and shared grid-cell weather; a clipped {years["current"]} annual greenness map is included as a descriptive layer only. Every field also has CDL-mapped crop history and dated landscape context, and the largest single mapped soil map-unit composition metric is kept in optional technical records and the soil validation table. Soil and weather diagnostics (including farm-wide and per-field views) appear with each selected field card, and the matched-year greenness comparison map, pair records and technical details are in the optional details section below.</p>
  </div>
  <div class="map-layout">
    <figure class="figure-card map-card">
      {render_map_svg(data, aerial)}
      <figcaption>{map_caption}</figcaption>
    </figure>
    <div class="map-side">
      <h3>Choose a field</h3>
      <div class="map-key" role="group" aria-label="Main map key">
        <p class="map-key-title"><strong>Map key</strong></p>
        <p class="map-key-item"><span class="map-key-swatch map-key-selected" aria-hidden="true"></span><span class="map-key-label">Selected field — amber outline and wash</span></p>
        <p class="map-key-item"><span class="map-key-swatch map-key-unselected" aria-hidden="true"></span><span class="map-key-label">Unselected — indigo outline, no fill</span></p>
        <p class="small map-key-note">All {len(fields)} fields selectable · status on separate comparison map</p>
      </div>
      <div class="field-btn-grid" role="group" aria-label="Select a field to view its details">
        {"".join(buttons)}
      </div>
      <div class="legend-list">
        <p><span class="dot dot-field"></span><strong>All {len(fields)} fields are selectable</strong> in this main field view. The matched-year comparison map and reasons for fields without enough matched observations are in optional details.</p>
      </div>
    </div>
  </div>
  <div class="callout callout-note overlap-callout">
    <p><strong>Overlap is a reason to investigate, not proof of a cause.</strong> If a greenness pattern lines up with dominant mapped soil components or terrain, treat that overlap as a prompt for a field visit or more data. Edge pixels and uneven observations can also affect the clipped greenness map. This page does not make yield, growth-stage or causal claims.</p>
  </div>
</section>"""


def render_greenness_comparison_section(data: dict[str, Any]) -> str:
    """Separate interactive map for the 2025 vs 2021 matched-image comparison."""
    years = data["comparison_years"]
    summary = data["summary"]
    cur_year = years["current"]
    cmp_year = years["comparison"]
    fields = sorted(data["fields"], key=lambda f: f["order"])
    fields_by_id = {f["field_id"]: f for f in fields}
    eligible_ids = list(summary["eligible_fields"])
    suppressed_ids = list(summary["suppressed_fields"])
    default_fid = eligible_ids[0] if eligible_ids else None

    eligible_buttons = []
    initial_status = "Select a teal field on the map or with the buttons to see its comparison."
    for fid in eligible_ids:
        field = fields_by_id[fid]
        metric = field["ndvi"].get("metric") or {}
        active = fid == default_fid
        if active:
            initial_status = (
                f"Selected {fid}: can be compared; median matched-pair NDVI difference "
                f"{signed(metric.get('median_difference'))} ({metric.get('pair_count')} pairs)."
            )
        eligible_buttons.append(
            f'<button type="button" class="comparison-select-btn{" is-active" if active else ""}" '
            f'data-field-id="{esc(fid)}" data-status="eligible" aria-pressed="{"true" if active else "false"}">'
            f'<span class="dot dot-eligible" aria-hidden="true"></span>{esc(fid)}</button>'
        )

    detail_panels = []
    for field in fields:
        fid = field["field_id"]
        ndvi = field["ndvi"]
        diag = ndvi.get("diagnostics") or {}
        eligible = fid in eligible_ids
        active = " is-active" if fid == default_fid else ""
        if eligible:
            metric = ndvi.get("metric") or {}
            median = metric.get("median_difference")
            if median is not None and float(median) < 0:
                direction = "lower"
            elif median is not None and float(median) > 0:
                direction = "higher"
            else:
                direction = "about the same"
            pairs_html = ""
            if ndvi.get("pairs"):
                pair_rows = "".join(
                    "<tr>"
                    f'<td>{esc(p["date_2025"])}</td><td>{esc(p["date_2021"])}</td>'
                    f'<td>{esc(SENSOR_LABELS.get(p["sensor"], p["sensor"]))}</td>'
                    f'<td class="num">{p["day_diff"]}</td>'
                    f'<td class="num">{fmt(p["ndvi_2025"], 4)}</td>'
                    f'<td class="num">{fmt(p["ndvi_2021"], 4)}</td>'
                    f'<td class="num strong">{signed(p["difference"])}</td>'
                    "</tr>"
                    for p in ndvi["pairs"]
                )
                pairs_html = f"""
        <details class="pair-details">
          <summary>Matched scene pairs ({len(ndvi["pairs"])})</summary>
          <div class="table-wrap">
            <table>
              <thead><tr><th scope="col">{cur_year} scene date</th><th scope="col">{cmp_year} scene date</th><th scope="col">Sensor</th><th scope="col" class="num">Day diff</th><th scope="col" class="num">NDVI {cur_year}</th><th scope="col" class="num">NDVI {cmp_year}</th><th scope="col" class="num">Difference</th></tr></thead>
              <tbody>{pair_rows}</tbody>
            </table>
          </div>
        </details>"""
            detail_panels.append(f"""
      <article class="comparison-detail{active}" data-field-id="{esc(fid)}" data-status="eligible">
        <h4>{esc(fid)} — can be compared</h4>
        <div class="metric-box metric-eligible">
          <div class="metric-main">{signed(median)}</div>
          <div class="metric-sub">median matched-pair NDVI difference ({cur_year} minus {cmp_year})</div>
          <p>Across <strong>{metric.get("pair_count")}</strong> matched same-sensor image pairs, field-mean greenness (NDVI) was <strong>{direction}</strong> in {cur_year} than in {cmp_year}. Of those pairs, {metric.get("higher_count")} were higher in {cur_year}, {metric.get("lower_count")} lower and {metric.get("equal_count")} equal.</p>
          <ul class="facts">
            <li>Pairs span <strong>{metric.get("month_count")}</strong> distinct months ({esc(", ".join(metric.get("month_names") or []))}).</li>
            <li>{esc(metric.get("small_sample_label") or "")}</li>
          </ul>
        </div>
        {pairs_html}
        <p class="small">The clipped annual greenness composite maps for this field are shown in the selected-field section above and in the full record in optional details; they use different inputs from this matched-image comparison.</p>
      </article>""")
        else:
            reasons = "".join(
                f"<li>{esc(reason)}</li>" for reason in (ndvi.get("suppression_reasons") or [])
            )
            qualified = diag.get("qualified_scene_counts") or {}
            detail_panels.append(f"""
      <article class="comparison-detail comparison-detail-ineligible{active}" data-field-id="{esc(fid)}" data-status="ineligible">
        <h4>{esc(fid)} — cannot be compared</h4>
        <div class="metric-box metric-ineligible">
          <div class="metric-ineligible-title">No {cur_year} vs {cmp_year} comparison number is shown for this field.</div>
          <p>This field is faded grey on the comparison map because there are not enough comparable observations to calculate a reliable matched-pair comparison. Reasons:</p>
          <ul class="facts">{reasons}</ul>
          <p class="small">Coverage-qualified scenes: {cur_year} = {qualified.get(str(cur_year), "—")}, {cmp_year} = {qualified.get(str(cmp_year), "—")} · matched pairs: {diag.get("matched_pair_count", "—")}.</p>
        </div>
        <p class="small">This field is not hidden: its crop history, annual greenness maps, dominant mapped soil components and terrain remain available in the main field view and selected-field section.</p>
      </article>""")

    reason_items = []
    for fid in suppressed_ids:
        field = fields_by_id[fid]
        ndvi = field["ndvi"]
        diag = ndvi.get("diagnostics") or {}
        qualified = diag.get("qualified_scene_counts") or {}
        reasons = "; ".join(ndvi.get("suppression_reasons") or [])
        reason_items.append(
            f'<li class="comparison-reason-item" id="comparison-reason-{esc(fid)}" '
            f'data-reason-field="{esc(fid)}">'
            f"<strong>{esc(fid)}</strong> — {esc(reasons)}. "
            f'<span class="small">Coverage-qualified scenes: {cur_year} = {qualified.get(str(cur_year), "—")}, '
            f'{cmp_year} = {qualified.get(str(cmp_year), "—")}; matched pairs: {diag.get("matched_pair_count", "—")}.</span>'
            "</li>"
        )

    return f"""
<section id="greenness-comparison" class="section">
  <div class="section-head">
    <p class="kicker">Optional detail — separate comparison map</p>
    <h2>2021–2025 greenness comparison by field</h2>
    <p class="section-note">This comparison map is in optional details and is separate from the main field map. Teal fields have enough matched same-sensor images to compare {cur_year} with {cmp_year} and are selectable. Faded grey fields cannot be compared: hover, focus with the keyboard or select a grey field to see why, or read the reason list beside the map. Grey fields remain available in the main field view. This comparison uses individual matched same-sensor scene rasters, not the annual composite maps.</p>
  </div>
  <div class="map-layout">
    <figure class="figure-card map-card">
      {render_comparison_map_svg(data)}
      <figcaption>All {len(fields)} fields on the {cur_year} vs {cmp_year} greenness comparison map. Teal fields can be compared and are selectable; faded grey fields cannot be compared. Hover, focus or select a grey field, or read the reason list, to see why. Fields that cannot be compared are shown in grey rather than hidden.</figcaption>
    </figure>
    <div class="map-side comparison-side">
      <h3>Compare a field</h3>
      <p class="small comparison-status" id="comparison-status" aria-live="polite">{esc(initial_status)}</p>
      <div class="field-btn-grid comparison-btn-grid" role="group" aria-label="Select a comparable field for the greenness comparison">
        {"".join(eligible_buttons)}
      </div>
      <div class="comparison-details">
        {"".join(detail_panels)}
      </div>
      <h3>Fields that cannot be compared</h3>
      <p class="small">These fields are faded grey on the comparison map because they lack enough comparable observations for a reliable {cur_year} vs {cmp_year} number. Their reasons are listed here and announced when the field is focused or selected on the map.</p>
      <ul class="facts comparison-reason-list">
        {"".join(reason_items)}
      </ul>
    </div>
  </div>
</section>"""


DIAGNOSTIC_GROUP_LABELS = {
    "soil": "Soil",
    "weather": "Weather",
}


def _diag_pct(value: Any, scale: dict[str, Any] | None, default: float | None = None) -> float | None:
    """Return a 0-100 position within a diagnostic visual scale."""
    if value is None or not isinstance(scale, dict):
        return default
    try:
        lo = float(scale.get("min"))
        hi = float(scale.get("max"))
        number = float(value)
    except (TypeError, ValueError):
        return default
    if not (math.isfinite(lo) and math.isfinite(hi) and math.isfinite(number)) or hi <= lo:
        return default
    return max(0.0, min(100.0, 100.0 * (number - lo) / (hi - lo)))


def _status_chip(status: str, label: str, prefix: str = "") -> str:
    prefix_html = f'<span class="diag-status-prefix">{esc(prefix)}</span> ' if prefix else ""
    return (
        f'<span class="diag-status-wrap">{prefix_html}'
        f'<span class="diag-status diag-status-{esc(status)}">{esc(label)}</span></span>'
    )


def _approved_status_chips(ind: dict[str, Any]) -> str:
    bench = ind.get("benchmark") or {}
    bench_status = str(bench.get("status") or "not_compared")
    target_status = str(ind.get("target_status") or "no_target_set")
    target_prefix = "Normal" if ind.get("group") == "weather" else "Target"
    return (
        '<div class="diag-status-row">'
        + _status_chip(bench_status, str(bench.get("status_label") or bench_status), "Farm benchmark")
        + _status_chip(target_status, str(ind.get("target_status_label") or target_status), target_prefix)
        + "</div>"
    )


def _soil_gauge_html(ind: dict[str, Any]) -> str:
    scale = ind.get("visual_scale") or {}
    value = ind.get("value")
    bench = ind.get("benchmark") or {}
    target = ind.get("target")
    bench_value = bench.get("value") if bench.get("status") != "not_compared" else None
    target_value = (target or {}).get("value")
    value_pct = _diag_pct(value, scale, 0.0) or 0.0
    bench_pct = _diag_pct(bench_value, scale)
    target_pct = _diag_pct(target_value, scale)
    lo = scale.get("min", "—")
    hi = scale.get("max", "—")
    parts = [
        '<div class="diag-gauge" role="img" aria-label="'
        + esc(
            f"{ind.get('label')}: value {ind.get('value_display')}; "
            f"farm median {bench.get('display')}; "
            f"target {target.get('display') if target else 'No target set'}; "
            f"scale {lo} to {hi}"
        )
        + '">'
        + '<div class="diag-gauge-track">'
        + f'<span class="diag-gauge-value" style="width:{value_pct:.2f}%"></span>'
    ]
    if bench_pct is not None:
        parts.append(
            f'<span class="diag-gauge-marker diag-gauge-median" style="left:{bench_pct:.2f}%" '
            f'title="Farm median {esc(bench.get("display") or "")}"></span>'
        )
    if target_pct is not None:
        parts.append(
            f'<span class="diag-gauge-marker diag-gauge-target" style="left:{target_pct:.2f}%" '
            f'title="Target {esc(target.get("display") if target else "")}"></span>'
        )
    parts.append("</div>")
    legend_parts = [
        '<span class="diag-gauge-key-item"><span class="key-value"></span>This field</span>',
        f'<span class="diag-gauge-key-item"><span class="key-median"></span>Farm median {esc(bench.get("display") or "—")}</span>',
    ]
    if target is not None:
        legend_parts.append(
            f'<span class="diag-gauge-key-item"><span class="key-target"></span>Target {esc(target.get("display") or "—")}</span>'
        )
    else:
        legend_parts.append('<span class="diag-gauge-key-item"><span class="key-target"></span>No target set</span>')
    parts.append(f'<div class="diag-gauge-key">{"".join(legend_parts)}</div>')
    parts.append(f'<p class="diag-gauge-scale small">Scale: {esc(lo)} to {esc(hi)} {esc(ind.get("unit") if ind.get("unit") != "%" else "")}</p>')
    parts.append("</div>")
    return "".join(parts)


def _weather_bars_html(ind: dict[str, Any]) -> str:
    bench = ind.get("benchmark") or {}
    target = ind.get("target")
    value = ind.get("value")
    bench_value = bench.get("value") if bench.get("status") != "not_compared" else None
    target_value = (target or {}).get("value") if target else None
    candidates = [v for v in (value, bench_value, target_value) if v is not None]
    max_value = max((float(v) for v in candidates), default=0.0)
    if max_value <= 0:
        max_value = 1.0
    rows_data = [
        ("2025 (this field)", value, ind.get("value_display") or "—", "current"),
        ("5-yr average (2021–2025)", bench_value, bench.get("display") or "—", "average"),
    ]
    if target is not None:
        rows_data.append(("1991–2020 normal", target_value, target.get("display") or "—", "normal"))
    else:
        rows_data.append(("1991–2020 normal", None, "No target set", "normal"))
    bars = []
    for label, number, display, kind in rows_data:
        pct = 0.0
        if number is not None:
            try:
                pct = max(0.0, min(100.0, 100.0 * float(number) / max_value))
            except (TypeError, ValueError):
                pct = 0.0
        bars.append(
            '<div class="diag-weather-bar-row">'
            f'<span class="diag-weather-bar-label">{esc(label)}</span>'
            f'<span class="diag-weather-bar-track"><span class="diag-weather-bar diag-weather-bar-{kind}" style="width:{pct:.2f}%"></span></span>'
            f'<span class="diag-weather-bar-number">{esc(display)}</span>'
            "</div>"
        )
    aria = (
        f"{ind.get('label')}: 2025 {ind.get('value_display')}; "
        f"five-year average {bench.get('display')}; "
        f"1991-2020 normal {target.get('display') if target else 'no target set'}"
    )
    return (
        f'<div class="diag-weather-bars" role="img" aria-label="{esc(aria)}">'
        + "".join(bars)
        + "</div>"
    )


def _diagnostic_card_html(ind: dict[str, Any]) -> str:
    iid = str(ind.get("id") or "")
    bench = ind.get("benchmark") or {}
    target = ind.get("target")
    benchmark_status = str(bench.get("status") or "not_compared")
    target_status = str(ind.get("target_status") or "no_target_set")
    group = str(ind.get("group") or "")
    comparability = ind.get("comparability") or {}
    target_label = (target or {}).get("label") if target else "No target set"
    source = (target or {}).get("source") if target else None
    source_name = (source or {}).get("name") if isinstance(source, dict) else None
    comparability_html = ""
    if comparability and comparability.get("status") not in ("comparable", "shared_grid_cell_context"):
        comparability_html = (
            f'<p class="diag-comparability"><strong>{esc(comparability.get("label") or "Not compared")}:</strong> '
            f'{esc(comparability.get("note") or "")}</p>'
        )
    source_html = (
        f'<li><strong>Target source:</strong> {esc(source_name)}</li>'
        if source_name else ""
    )
    target_display = (target or {}).get("display") if target else "No target set"
    if group == "weather":
        visual_html = _weather_bars_html(ind)
        benchmark_note = "5-yr average of the shared grid-cell series, not a long-term normal."
    else:
        visual_html = _soil_gauge_html(ind)
        benchmark_note = "Farm median of area-weighted surface-horizon SSURGO estimates."
    return f"""
    <div class="diag-card diag-card-{esc(group)}" data-diagnostic-id="{esc(iid)}" data-diagnostic-group="{esc(group)}" data-benchmark-status="{esc(benchmark_status)}" data-target-status="{esc(target_status)}">
      <div class="diag-card-head">
        <div>
          <p class="diag-group-tag">{esc(DIAGNOSTIC_GROUP_LABELS.get(group, group))}</p>
          <h4 class="diag-label">{esc(ind.get("label") or iid)}</h4>
        </div>
        <p class="diag-value">{esc(ind.get("value_display") or "—")}</p>
      </div>
      {visual_html}
      {_approved_status_chips(ind)}
      <p class="small diag-context-sentence">{esc(ind.get("context_sentence") or "")}</p>
      <div class="diag-compare-grid">
        <div class="diag-compare diag-benchmark">
          <p class="diag-compare-label">Farm benchmark</p>
          <p class="diag-compare-value">{esc(bench.get("display") or "—")}</p>
          <p class="diag-compare-meta">{esc(bench.get("label") or "—")} · {esc(bench.get("count_label") or "")} · {esc(benchmark_note)}</p>
        </div>
        <div class="diag-compare diag-target">
          <p class="diag-compare-label">Target / climate normal</p>
          <p class="diag-compare-value">{esc(target_display or "No target set")}</p>
          <p class="diag-compare-meta">{esc(target_label or "No target set")} · {esc(ind.get("target_note") or "")}</p>
        </div>
      </div>
      {comparability_html}
      <p class="small diag-caveat">{esc(ind.get("source_caveat") or "")}</p>
      <details class="diag-notes">
        <summary>Notes and source for {esc(ind.get("label") or iid)}</summary>
        <ul class="facts">
          <li><strong>Target/normal:</strong> {esc(target_label or "No target set")}</li>
          {source_html}
          <li><strong>Caveat:</strong> {esc(ind.get("source_caveat") or "")}</li>
          <li><strong>Status meaning:</strong> Farm benchmark and target/normal statuses are independent; a field can be above the farm median yet below a target, or vice versa.</li>
        </ul>
      </details>
    </div>"""


def _context_value_display(ind: dict[str, Any]) -> str:
    value = str(ind.get("value_display") or "—")
    unit = str(ind.get("unit") or "")
    if value == "—" or not unit or unit == "%":
        return value
    return f"{value} {unit}"


def _context_bar_html(ind: dict[str, Any]) -> str:
    sid = str(ind.get("id") or "")
    scale = ind.get("visual_scale") or {}
    bench = ind.get("benchmark") or {}
    value = ind.get("value")
    value_pct = _diag_pct(value, scale, 0.0) or 0.0
    bench_pct = _diag_pct(bench.get("value"), scale)
    status = str(bench.get("status") or "not_compared")
    coverage = ind.get("data_coverage_pct_of_mapped_area")
    coverage_text = f" · coverage {fmt(coverage, 2)}% of mapped area" if coverage is not None else ""
    marker = (
        f'<span class="diag-gauge-marker diag-gauge-median" style="left:{bench_pct:.2f}%" '
        f'title="Farm median {esc(bench.get("display") or "")}"></span>'
        if bench_pct is not None else ""
    )
    return f"""
      <div class="soil-context-item" data-context-id="{esc(sid)}" data-benchmark-status="{esc(status)}" data-target-status="no_target_set">
        <div class="soil-context-item-head">
          <span class="soil-context-item-label">{esc(ind.get("label") or sid)}</span>
          <span class="soil-context-item-value">{esc(_context_value_display(ind))}</span>
        </div>
        <div class="diag-gauge-track soil-context-track">
          <span class="diag-gauge-value diag-context-value" style="width:{value_pct:.2f}%"></span>
          {marker}
        </div>
        <div class="soil-context-item-meta">
          {_status_chip(status, str(bench.get("status_label") or status), "Farm median")}
          <span class="diag-status diag-status-no_target_set">No target set</span>
          <span class="small">Farm median {esc(bench.get("display") or "—")}{esc(coverage_text)}</span>
        </div>
      </div>"""


def _soil_context_html(field: dict[str, Any], fid: str) -> str:
    diag = field.get("field_diagnostics") or {}
    context = diag.get("soil_context") or {}
    indicators = context.get("indicators") or []
    if not indicators:
        return ""
    by_id = {str(ind.get("id")): ind for ind in indicators}
    non_texture = [
        ind for ind in indicators
        if str(ind.get("role")) != "texture" and str(ind.get("id")) not in ("soil_clay_pct", "soil_sand_pct", "soil_silt_pct")
    ]
    texture_specs = [
        ("soil_clay_pct", "Clay", "#b45309"),
        ("soil_sand_pct", "Sand", "#d97706"),
        ("soil_silt_pct", "Silt", "#64748b"),
    ]
    texture_inds = [by_id[sid] for sid, _, _ in texture_specs if by_id.get(sid)]
    texture_values = []
    for sid, label, color in texture_specs:
        ind = by_id.get(sid) or {}
        val = ind.get("value")
        try:
            number = float(val) if val is not None else None
        except (TypeError, ValueError):
            number = None
        if number is not None and number >= 0:
            texture_values.append((sid, label, color, number, ind))
    texture_total = sum(item[3] for item in texture_values)
    if texture_total > 0:
        stacked_segments = "".join(
            f'<span class="texture-segment" style="width:{100.0 * number / texture_total:.2f}%;background:{color}" '
            f'title="{esc(label)} {fmt(number, 1)}%"></span>'
            for _sid, label, color, number, _ind in texture_values
        )
        texture_legend = "".join(
            f'<div class="texture-legend-item" data-context-id="{esc(sid)}">'
            f'<span class="texture-swatch" style="background:{color}"></span>'
            f'<span><strong>{esc(label)}</strong> {esc(_context_value_display(ind))}</span>'
            f'{_status_chip(str((ind.get("benchmark") or {}).get("status") or "not_compared"), str((ind.get("benchmark") or {}).get("status_label") or "Not compared"), "Farm median")}'
            f'<span class="small">No target set</span>'
            "</div>"
            for sid, label, color, number, ind in texture_values
        )
        texture_html = f"""
      <div class="soil-texture">
        <h6 class="soil-context-subhead">Texture fractions (SSURGO surface horizon, % of texture sum)</h6>
        <div class="texture-stack" role="img" aria-label="{esc(fid)} surface-horizon texture composition (clay, sand, silt percentages)">{stacked_segments}</div>
        <div class="texture-legend">{texture_legend}</div>
      </div>"""
    else:
        texture_html = (
            '<div class="soil-texture"><h6 class="soil-context-subhead">Texture fractions</h6>'
            '<p class="small">Texture fractions are unavailable for this field.</p></div>'
        )
    bars_html = "".join(_context_bar_html(ind) for ind in non_texture)
    return f"""
    <section class="diag-context" aria-label="{esc(fid)} soil context (SSURGO surface-horizon estimates, farm median only)">
      <div class="diag-context-head">
        <h5>Soil context — additional SSURGO surface-horizon estimates</h5>
        <p class="small">Farm-median comparison only; every context variable keeps <strong>No target set</strong>. These are survey estimates, not field soil tests, and imply no management threshold.</p>
      </div>
      <div class="soil-context-grid">{bars_html}</div>
      {texture_html}
    </section>"""


def _field_diagnostics_html(field: dict[str, Any], fid: str) -> str:
    """Render soil and weather diagnostics plus separate soil context."""
    diag = field.get("field_diagnostics") or {}
    indicators = diag.get("indicators") or []
    if not indicators:
        return ""
    cards = "".join(_diagnostic_card_html(ind) for ind in indicators)
    context_html = _soil_context_html(field, fid)
    return f"""
  <section class="field-diagnostics" aria-label="{esc(fid)} field diagnostics: soil and weather">
    <div class="field-diagnostics-head">
      <h4>Field diagnostics: soil and weather</h4>
      <p class="small">Two comparisons are shown separately: <strong>farm benchmark</strong> (this field vs the farm median or shared-series 5-year average) and <strong>target / climate normal</strong> (this field vs the supplied target or 1991–2020 same-grid normal). A field can be below the farm benchmark while still above a target; the benchmark and target/normal statuses are independent. All soil values are SSURGO surface-horizon survey estimates, not field soil tests.</p>
    </div>
    <div class="diag-grid">{cards}</div>
    {context_html}
  </section>"""


def _farm_chip(status: str, label: str, kind: str) -> str:
    prefix = "Normal" if kind == "normal" else ("Target" if kind == "target" else "Farm")
    return f'<span class="farm-chip farm-chip-{esc(kind)} farm-chip-{esc(status)}">{esc(prefix)}: {esc(label)}</span>'


def _farm_approved_cell(ind: dict[str, Any]) -> str:
    bench = ind.get("benchmark") or {}
    bench_status = str(bench.get("status") or "not_compared")
    target_status = str(ind.get("target_status") or "no_target_set")
    target_kind = "normal" if ind.get("group") == "weather" else "target"
    chips = _farm_chip(bench_status, str(bench.get("status_label") or bench_status), "benchmark")
    chips += _farm_chip(target_status, str(ind.get("target_status_label") or target_status), target_kind)
    return (
        f'<div class="farm-cell"><span class="farm-value">{esc(ind.get("value_display") or "—")}</span>'
        f'<div class="farm-chips">{chips}</div></div>'
    )


def _farm_context_cell(ind: dict[str, Any]) -> str:
    bench = ind.get("benchmark") or {}
    status = str(bench.get("status") or "not_compared")
    return (
        f'<div class="farm-cell"><span class="farm-value">{esc(_context_value_display(ind))}</span>'
        f'<div class="farm-chips">{_farm_chip(status, str(bench.get("status_label") or status), "benchmark")}</div></div>'
    )


def _render_farm_context_cell(field: dict[str, Any]) -> str:
    context = ((field.get("field_diagnostics") or {}).get("soil_context") or {}).get("indicators") or []
    by_id = {str(ind.get("id")): ind for ind in context}
    cec = _farm_context_cell(by_id["soil_cec7"]) if by_id.get("soil_cec7") else "—"
    awc = _farm_context_cell(by_id["soil_awc"]) if by_id.get("soil_awc") else "—"
    bulk = _farm_context_cell(by_id["soil_bulk_density_g_cm3"]) if by_id.get("soil_bulk_density_g_cm3") else "—"
    ksat = _farm_context_cell(by_id["soil_ksat_cm_hr"]) if by_id.get("soil_ksat_cm_hr") else "—"
    texture_inds = [by_id.get(sid) for sid in ("soil_clay_pct", "soil_sand_pct", "soil_silt_pct")]
    texture_parts = []
    for label, ind in zip(("Clay", "Sand", "Silt"), texture_inds):
        if not ind:
            continue
        bench = ind.get("benchmark") or {}
        status = str(bench.get("status") or "not_compared")
        texture_parts.append(
            f'<div class="farm-texture-item"><strong>{esc(label)}</strong> '
            f'{esc(_context_value_display(ind))} '
            f'{_farm_chip(status, str(bench.get("status_label") or status), "benchmark")}</div>'
        )
    texture = f'<div class="farm-cell farm-texture-cell">{"".join(texture_parts)}</div>' if texture_parts else "—"
    return {"texture": texture, "cec": cec, "awc": awc, "bulk": bulk, "ksat": ksat}


def _render_farm_diagnostics_overview(data: dict[str, Any]) -> str:
    """Farm-wide approved diagnostic matrix plus separate soil-context matrix."""
    fields = sorted(data["fields"], key=lambda f: f["order"])
    approved_rows = []
    context_rows = []
    approved_ids = [
        "surface_organic_matter_pct",
        "surface_ph_water",
        "weather_precip_mm",
        "weather_gdd_base10",
    ]
    for field in fields:
        fid = field["field_id"]
        indicators = {
            str(ind.get("id")): ind
            for ind in ((field.get("field_diagnostics") or {}).get("indicators") or [])
        }
        cells = "".join(
            f'<td data-label="{esc(label)}">{_farm_approved_cell(indicators[iid]) if indicators.get(iid) else "—"}</td>'
            for iid, label in (
                ("surface_organic_matter_pct", "Surface organic matter %"),
                ("surface_ph_water", "Surface pH (1:1 water)"),
                ("weather_precip_mm", "Apr–Sep precipitation mm"),
                ("weather_gdd_base10", "GDD base 10 °C"),
            )
        )
        approved_rows.append(
            f'<tr class="farm-diag-row" data-field-id="{esc(fid)}">'
            f'<th scope="row" data-label="Field"><button type="button" class="farm-diag-select" data-field-id="{esc(fid)}">{esc(fid)}</button></th>'
            f"{cells}</tr>"
        )
        ctx = _render_farm_context_cell(field)
        context_rows.append(
            f'<tr class="farm-diag-row farm-context-row" data-field-id="{esc(fid)}">'
            f'<th scope="row" data-label="Field"><button type="button" class="farm-diag-select" data-field-id="{esc(fid)}">{esc(fid)}</button></th>'
            f'<td data-label="CEC (cmol(+)/kg)">{ctx["cec"]}</td>'
            f'<td data-label="AWC (cm/cm)">{ctx["awc"]}</td>'
            f'<td data-label="Texture (clay / sand / silt)">{ctx["texture"]}</td>'
            f'<td data-label="Bulk density (g/cm³)">{ctx["bulk"]}</td>'
            f'<td data-label="Ksat (cm/hr)">{ctx["ksat"]}</td>'
            "</tr>"
        )
    summary = data.get("field_diagnostics") or {}
    scope = ", ".join(summary.get("scope") or [])
    return f"""
  <section class="farm-diagnostics-overview" id="farm-diagnostics-overview" aria-labelledby="farm-diagnostics-heading">
    <div class="farm-diag-head">
      <p class="kicker">Farm-wide overview</p>
      <h3 id="farm-diagnostics-heading" tabindex="-1">Farm-wide diagnostics overview</h3>
      <p class="small">Approved field diagnostics scope: {esc(scope)}. Farm benchmark statuses and target/climate-normal statuses are kept separate in every cell. Select a field name or row to select that field and jump to its field card below. Soil values are area-weighted SSURGO surface-horizon survey estimates, not field soil tests.</p>
    </div>
    <h4 class="farm-matrix-heading">Four approved indicators</h4>
    <div class="table-wrap farm-matrix-wrap">
      <table class="farm-matrix farm-approved-matrix" id="farm-approved-matrix">
        <caption>Farm-wide approved diagnostics: this field vs farm benchmark and this field vs target/normal (separate comparisons)</caption>
        <thead>
          <tr>
            <th scope="col">Field</th>
            <th scope="col">Surface organic matter %</th>
            <th scope="col">Surface pH (1:1 water)</th>
            <th scope="col">Apr–Sep precipitation, mm</th>
            <th scope="col">GDD base 10 °C</th>
          </tr>
        </thead>
        <tbody>{"".join(approved_rows)}</tbody>
      </table>
    </div>
    <h4 class="farm-matrix-heading">Soil context variables — farm median only</h4>
    <p class="small">Available SSURGO surface-horizon context variables (CEC at pH 7, available water capacity, clay/sand/silt texture, bulk density, saturated hydraulic conductivity). Every context indicator keeps <strong>No target set</strong>; only farm-median comparison is shown, with no management threshold.</p>
    <div class="table-wrap farm-matrix-wrap">
      <table class="farm-matrix farm-context-matrix" id="farm-soil-context-matrix">
        <caption>Farm-wide SSURGO soil context: surface-horizon estimates vs farm median only (no targets set)</caption>
        <thead>
          <tr>
            <th scope="col">Field</th>
            <th scope="col">CEC (cmol(+)/kg)</th>
            <th scope="col">AWC (cm/cm)</th>
            <th scope="col">Texture (clay / sand / silt)</th>
            <th scope="col">Bulk density (g/cm³)</th>
            <th scope="col">Ksat (cm/hr)</th>
          </tr>
        </thead>
        <tbody>{"".join(context_rows)}</tbody>
      </table>
    </div>
  </section>"""


def render_selected_field_section(data: dict[str, Any], aerial: dict[str, Any] | None = None) -> str:
    years = data["comparison_years"]
    cur_year = years["current"]
    cmp_year = years["comparison"]
    fields = sorted(data["fields"], key=lambda f: f["order"])
    default_fid = fields[0]["field_id"]
    weather_groups = {g["id"]: g for g in ((data.get("weather") or {}).get("groups") or [])}
    aerial = aerial or {}
    aerial_closeups = aerial.get("closeups") or {}
    aerial_usage_note = aerial.get("usage_note") or ""
    aerial_attribution = aerial.get("attribution") or ""
    crop_years = _crop_history_years(fields)
    cards = []
    for field in fields:
        fid = field["field_id"]
        ndvi = field["ndvi"]
        eligible = ndvi.get("status") == "eligible"
        status = "eligible" if eligible else "suppressed"
        active = " is-active" if fid == default_fid else ""
        crop_history = _crop_history_rows(field)
        crop_history_years = [
            item["year"] for item in crop_history if item.get("year") is not None
        ]
        history_start = crop_history_years[0] if crop_history_years else cmp_year
        history_end = crop_history_years[-1] if crop_history_years else cur_year
        crop_grid = _crop_mini_grid(
            crop_years, [_crop_name_for_year(field, year) for year in crop_years]
        )
        if eligible:
            comparison_status_html = (
                '<p class="small comparison-status-line"><strong>Matched-year comparison:</strong> '
                f"eligible for the {cur_year} vs {cmp_year} comparison. The matched-pair values, "
                "pair table and full record are in optional details.</p>"
            )
        else:
            comparison_status_html = (
                '<p class="small comparison-status-line"><strong>Matched-year comparison:</strong> '
                "suppressed — not enough comparable observations. Exact reasons are on the "
                "greenness comparison map and in the optional field record.</p>"
            )

        layers = field.get("layers") or {}
        greenness = layers.get("greenness") or {}
        soil_layer = layers.get("soil") or {}
        terrain_layer = layers.get("terrain") or {}
        soil_source_kind = (field.get("soil") or {}).get("source_kind")
        soil_validation_html = ""
        if soil_source_kind == "live_existing_read_only":
            soil_validation_html = (
                '<div class="callout callout-warn small"><strong>Not validation-gated:</strong> '
                "This existing live soil package has not passed the staging validation; it is shown "
                "read-only as an existing input.</div>"
            )

        green_year_layer = (greenness.get("years") or {}).get(str(cur_year)) or {}
        green_obs = green_year_layer.get("observations") or {}
        green_svg = render_greenness_single_svg(field, cur_year)
        if green_svg:
            green_html = f"""
        {green_svg}
        <div class="scale-row" aria-hidden="true"><span>Less green</span><span class="scale-bar"></span><span>More green</span></div>
        <p class="layer-caption small"><strong>{cur_year} annual greenness composite, clipped to the field boundary (dark outline).</strong> Darker green = more vegetation (higher NDVI). Edge pixels and uneven observations can still affect the map; use it to prompt field questions, not to identify problem areas or causes.</p>
        <details class="greenness-observation-details">
          <summary>{cur_year} map observations, clipping and scene dates</summary>
          {_greenness_observation_details(green_obs, cur_year)}
        </details>"""
        else:
            missing = "; ".join(greenness.get("missing") or []) or "Greenness layer map unavailable."
            green_html = f'<p class="callout callout-warn small">{esc(missing)}</p>'
        greenness_input_note = (
            f'<p class="small greenness-input-note"><strong>Annual maps use different inputs from the matched-image comparison:</strong> '
            f"This existing per-field {cur_year} annual composite raster is shown as visual context, "
            "not as the source of the matched-pair NDVI comparison, which uses individual same-sensor scene rasters "
            f"matched within ±10 days. The matched-year comparison and the {cmp_year} map are in optional details.</p>"
        )

        soil_gaps_html = _soil_gap_html(field.get("soil") or {})
        soil_label = soil_layer.get("label") or (
            "Validated read-only soil map"
            if soil_source_kind == "staged_not_promoted"
            else "Existing soil map — not validation-gated"
        )
        drainage = soil_layer.get("drainage") or {}
        drainage_label = drainage.get("label") or "SSURGO-reported drainage class for the dominant mapped component"
        drainage_image = drainage.get("image") or ""
        drainage_legend = drainage.get("legend") or []
        soil_aria = f"{fid} dominant mapped soil components map — {soil_label}"
        drainage_aria = f"{fid} {drainage_label} map"
        soil_svg = render_layer_image_svg(
            soil_layer,
            svg_id=f"layer-soil-{fid}",
            aria_label=soil_aria,
            max_width=300,
            max_height=230,
            extra_attrs=(
                f' data-drainage-src="{esc(drainage_image)}"'
                f' data-component-label="{esc(soil_aria)}"'
                f' data-drainage-label="{esc(drainage_aria)}"'
            ),
        )
        if soil_svg:
            legend = soil_layer.get("legend") or []
            legend_html = "".join(
                '<li><span class="swatch" style="background:'
                f'{esc(item.get("color") or "#d9d9d9")}"></span>{esc(item.get("component") or "Dominant mapped component")} '
                f'<span class="muted">{fmt(item.get("share_pct"), 1)}%</span></li>'
                for item in legend
            )
            n_components = soil_layer.get("n_soil_types")
            extra_note = (
                f'<p class="small">Top {len(legend)} of {n_components} mapped dominant components listed in the legend; '
                "other colors are additional dominant mapped components. Legend percentages are aggregated by dominant component name and are shares of mapped field area, not the largest single map-unit metric.</p>"
                if n_components and n_components > len(legend)
                else '<p class="small">Legend percentages are aggregated by dominant component name and are shares of mapped field area, not the largest single map-unit metric.</p>'
            )
            drainage_legend_html = "".join(
                '<li><span class="swatch" style="background:'
                f'{esc(item.get("color") or "#CBD5E1")}"></span>{esc(item.get("name") or "Not reported")} '
                f'<span class="muted">{fmt(item.get("share_pct"), 1)}%</span></li>'
                for item in drainage_legend
            )
            drainage_note = (
                f'{esc(drainage.get("note") or "Descriptive SSURGO soil-survey attribute only.")} '
                "Present classes only, ordered wet to dry; percentages are shares of mapped field area."
            )
            drainage_controls = ""
            drainage_panel = ""
            if drainage_image and drainage_legend:
                drainage_controls = f"""
        <div class="soil-view-switch" role="group" aria-label="{esc(fid)} soil map view">
          <button type="button" class="soil-view-btn is-active" data-soil-view-target="component" aria-pressed="true">Dominant mapped components</button>
          <button type="button" class="soil-view-btn" data-soil-view-target="drainage" aria-pressed="false">Drainage class</button>
        </div>"""
                drainage_panel = f"""
        <div class="soil-view-panel" data-soil-view-panel="drainage" hidden>
          <ul class="soil-legend soil-drainage-legend">{drainage_legend_html}</ul>
          <p class="small">{drainage_note}</p>
        </div>"""
            soil_html = f"""
        <div class="soil-view" data-soil-view="component">
          <div class="soil-view-head">
            <p class="layer-label soil-view-label" data-soil-view-label="component">{esc(soil_label)}</p>
            <p class="layer-label soil-view-label" data-soil-view-label="drainage" hidden>{esc(drainage_label)}</p>
            {drainage_controls}
          </div>
          {soil_svg}
          <div class="soil-view-panel" data-soil-view-panel="component">
            {_soil_surface_indicators_html(soil_layer, fid)}
            {f'<ul class="soil-legend">{legend_html}</ul>' if legend_html else ''}
            {extra_note}
          </div>
          {drainage_panel}
          <details class="soil-legend-details">
            <summary>Soil map legend notes, data gaps and input policy</summary>
            <p class="small">{esc(soil_layer.get("note") or "")}</p>
            <p class="small">{esc(soil_layer.get("legacy_note") or "Legacy soil summary withheld (not parsed or displayed).")}</p>
            {soil_gaps_html}
          </details>
        </div>"""
        else:
            missing = "; ".join(soil_layer.get("missing") or []) or "Soil map unavailable."
            soil_html = f'<p class="layer-label">{esc(soil_label)}</p><p class="callout callout-warn small">{esc(missing)}</p>'

        terrain_label = terrain_layer.get("label") or (
            "Coarse fallback terrain model (Copernicus GLO-30 DSM)"
            if terrain_layer.get("fallback")
            else "1 m terrain model (USGS 3DEP)"
        )
        terrain_svg = render_layer_image_svg(
            terrain_layer,
            svg_id=f"layer-terrain-{fid}",
            aria_label=f"{fid} terrain slope map — {terrain_label}",
            max_width=300,
            max_height=230,
        )
        terrain_warning_html = ""
        if terrain_layer.get("fallback") and terrain_layer.get("warning"):
            terrain_warning_html = (
                '<div class="callout callout-warn small"><strong>Terrain warning:</strong> '
                f'{esc(terrain_layer["warning"])}</div>'
            )
        if terrain_svg:
            terrain_html = f"""
        <p class="layer-label">{esc(terrain_label)}</p>
        {terrain_svg}
        {terrain_warning_html}
        <p class="small">Typical slope (median) {fmt(terrain_layer.get("slope_p50_pct"), 2)}% · steeper slopes (95th percentile) {fmt(terrain_layer.get("slope_p95_pct"), 2)}%.</p>
        <p class="small">{esc(terrain_layer.get("note") or "")}</p>"""
        else:
            missing = "; ".join(terrain_layer.get("missing") or []) or "Terrain preview unavailable."
            terrain_html = f'<p class="layer-label">{esc(terrain_label)}</p><p class="callout callout-warn small">{esc(missing)}</p>{terrain_warning_html}'

        group = weather_groups.get(field.get("weather_group"))
        field_weather_html = _render_field_weather(field, group, len(fields), years)
        field_diagnostics_html = _field_diagnostics_html(field, fid)
        area_text = f"{fmt(field.get('area_ha'), 1)} ha ({fmt(field.get('area_acres'), 0)} acres)"
        county = field.get("county") or "—"
        state = field.get("state") or "—"
        closeup = aerial_closeups.get(fid) or {}
        aerial_svg = render_aerial_closeup_svg(closeup, fid) if closeup else ""
        if aerial_svg:
            seam_note = closeup.get("seam_note") or (
                "Acquired " + ", ".join(closeup.get("acquisition_dates") or []) + "."
            )
            aerial_html = f"""
  <figure class="figure-card aerial-card">
    {aerial_svg}
    <figcaption><strong>USDA NAIP 2025 dated landscape context — {esc(fid)}.</strong> {esc(seam_note)} {esc(aerial_usage_note)} {esc(aerial_attribution)}</figcaption>
  </figure>"""
        else:
            aerial_html = ""
        cards.append(f"""
<article class="field-focus{active}" id="field-focus-{esc(fid)}" tabindex="-1" data-field-id="{esc(fid)}" data-status="{status}">
  <div class="detail-head">
    <h3>{esc(fid)}</h3>
  </div>
  <p class="field-summary"><strong>{esc(fid)}</strong> is {area_text} in {esc(county)}, {esc(state)}.</p>
  <div class="field-crop-history" data-field-id="{esc(fid)}" data-crop-view="field">
    <div class="field-crop-head">
      <p class="small"><strong>CDL-mapped crops, {history_start}–{history_end} (not confirmed grower records):</strong></p>
      <div class="field-crop-toggle" role="group" aria-label="Crop history for {esc(fid)}">
        <span class="field-crop-toggle-btn is-active" aria-current="true">This field</span>
        <button type="button" class="field-crop-toggle-btn field-crop-overview-link" data-crop-overview-target="crop-overview" aria-controls="overview-panel-crop">Whole farm</button>
      </div>
    </div>
    <div class="field-crop-panel field-crop-this" id="field-crop-this-{esc(fid)}" data-crop-view-panel="field">
      {crop_grid}
    </div>
  </div>
  {aerial_html}
  <div class="layer-grid">
    <section class="layer-card">
      <h4>2025 annual greenness map (clipped)</h4>
      {greenness_input_note}
      {green_html}
    </section>
    <section class="layer-card">
      <h4>Dominant mapped soil components</h4>
      {soil_validation_html}
      <p class="small">A map unit can contain several components; colors show the dominant mapped soil component for each map-unit polygon.</p>
      {soil_html}
    </section>
    <section class="layer-card">
      <h4>Terrain</h4>
      {terrain_html}
    </section>
  </div>
  {comparison_status_html}
  {field_weather_html}
  {field_diagnostics_html}
  <div class="callout callout-note">
    <p><strong>Overlap is a reason to investigate, not proof of a cause.</strong> Compare the greenness, dominant mapped soil components and terrain maps as a starting point for questions, not as an explanation; edge pixels and uneven observations can also affect the greenness map.</p>
  </div>
</article>""")
    return f"""
<section id="selected-field" class="section">
  <div class="section-head">
    <p class="kicker">Selected field</p>
    <h2>Soil, weather and terrain for the field you picked</h2>
    <p class="section-note">The selected field is highlighted on the main map. Each field card starts with its USDA NAIP 2025 dated aerial close-up as landscape context only — not evidence of yield, not a cause of greenness differences and not a spray restriction — then presents terrain, dominant mapped soil components (with a selector for SSURGO-reported drainage class for the dominant mapped component), surface-horizon organic matter and pH survey estimates, and a clipped {cur_year} annual greenness layer as descriptive context. Below the maps, soil and weather diagnostics separate the farm benchmark from the supplied target or 1991–2020 climate normal; soil-context variables (CEC, AWC, texture, bulk density, Ksat) use a farm-median comparison only and keep no target set. The largest single mapped soil map-unit composition metric is kept as technical context in optional field records and the soil validation table. The annual greenness map is visual context separate from the matched-image comparison inputs, which are in optional details together with the {cmp_year} map, pair table and full field record. Terrain slope is not a field diagnostic and remains in the terrain map and technical records only. Dominant mapped soil components, terrain and dated imagery do not prove what caused any difference; edge pixels and uneven observations can still affect the clipped greenness map.</p>
  </div>
  <div class="field-focus-list">
    {"".join(cards)}
  </div>
  {_render_farm_diagnostics_overview(data)}
</section>"""

def render_exploratory_section(data: dict[str, Any]) -> str:
    years = data["comparison_years"]
    suppressed = ", ".join(data["summary"]["suppressed_fields"])
    return f"""
<section id="visuals" class="section">
  <div class="section-head">
    <p class="kicker">Optional detail</p>
    <h2>More detailed charts of the greenness observations</h2>
  </div>
  <figure class="figure-card">
    {render_observation_strip_svg(data)}
    <figcaption>Retained-scene field-mean NDVI observations for all ten fields ({years["comparison"]} and {years["current"]}, Apr–Sep). Circles meet ≥80% full-footprint coverage and are eligible inputs to matching; × marks retained scenes below 80% coverage (not coverage-qualified). Fields with fewer than 6 qualified scenes in either year or fewer than 4 matched pairs are labelled insufficient and suppressed.</figcaption>
  </figure>
  <figure class="figure-card">
    {render_pair_diff_svg(data)}
    <figcaption>Matched-pair differences for the {len(data["summary"]["eligible_fields"])} eligible fields only. Each dot is one same-sensor 2025–2021 pair matched within ±10 days using year-neutral month/day; the diamond and right-hand value are the field median. Suppressed fields ({esc(suppressed)}) are excluded because they lack sufficient comparable observations.</figcaption>
  </figure>
</section>"""


def render_weather_section(data: dict[str, Any]) -> str:
    weather = data.get("weather") or {}
    groups = weather.get("groups") or []
    years = data["comparison_years"]
    summary_cards = []
    seasonal_blocks = []
    for group in groups:
        gid = group["id"]
        summary_cards.append(f"""
    <div class="weather-summary-card">
      <h3>Weather series {esc(gid)} — {group.get("field_count")} field(s)</h3>
      <p>{esc(_weather_plain_summary(group, years))}</p>
      <p class="small"><strong>Fields sharing this weather record:</strong> {esc(", ".join(group.get("fields") or []))}</p>
    </div>""")
        seasonal_rows = []
        seasonal = group.get("seasonal_summary") or {}
        for year_key in sorted(seasonal, key=lambda k: int(k)):
            row = seasonal[year_key]
            highlight = " class=\"highlight-row\"" if int(year_key) in (int(years["current"]), int(years["comparison"])) else ""
            seasonal_rows.append(
                f"<tr{highlight}><th scope=\"row\">{esc(year_key)}</th>"
                f'<td class="num">{row.get("days")}</td>'
                f'<td class="num">{fmt(row.get("gdd_base10"), 1)}</td>'
                f'<td class="num">{row.get("hot_days_ge_30c")} / {row.get("hot_days_ge_35c")}</td>'
                f'<td class="num">{fmt(row.get("precip_mm"), 1)}</td>'
                f'<td class="num">{fmt(row.get("mean_tmax_c"), 2)}</td>'
                f'<td class="num">{fmt(row.get("mean_tmin_c"), 2)}</td></tr>'
            )
        seasonal_blocks.append(f"""
    <div class="weather-seasonal-group">
      <h4>Series {esc(gid)} — {group.get("field_count")} field(s)</h4>
      <p class="small"><strong>Fields:</strong> {esc(", ".join(group.get("fields") or []))}</p>
      <div class="table-wrap">
        <table>
          <caption>Series {esc(gid)} seasonal weather summary, April 1 – September 30 (183 days per season)</caption>
          <thead><tr><th scope="col">Year</th><th scope="col" class="num">Days</th><th scope="col" class="num">GDD base 10 °C</th><th scope="col" class="num">Hot days ≥30 / ≥35 °C</th><th scope="col" class="num">Precip mm</th><th scope="col" class="num">Mean Tmax °C</th><th scope="col" class="num">Mean Tmin °C</th></tr></thead>
          <tbody>{"".join(seasonal_rows)}</tbody>
        </table>
      </div>
    </div>""")
    source_note = weather.get("source_note") or (
        "NASA POWER daily grid-cell weather (~0.5 degree), not on-farm station measurements."
    )
    season_window = weather.get("season_window") or "April 1 - September 30"
    gdd_definition = weather.get("gdd_definition") or "sum(max((Tmax + Tmin)/2 - 10, 0)) in degree-days Celsius"
    return f"""
<section id="weather" class="section">
  <div class="section-head">
    <p class="kicker">Weather in plain English</p>
    <h2>April–September weather at the field locations</h2>
    <p class="section-note">Weather numbers come from a ~0.5° grid cell (NASA POWER), not an on-farm weather station. They are context only and do not establish causation with greenness; seasonal totals also do not rule out shorter dry periods between image dates.</p>
  </div>
  <div class="weather-summary-grid">
    {"".join(summary_cards)}
  </div>
  {render_weather_figure(data)}
  <details class="weather-seasonal-summaries">
    <summary>Seasonal weather summaries by series ({esc(season_window)}; 183 days per season)</summary>
    {"".join(seasonal_blocks)}
    <p class="small">GDD = sum(max((Tmax + Tmin)/2 − 10, 0)) in °C degree-days; hot days count Tmax ≥30 °C and ≥35 °C. Seasonal totals do not capture shorter dry periods between image dates.</p>
  </details>
  <p class="small weather-source-context"><strong>Source context:</strong> {esc(source_note)} Season window: {esc(season_window)} ({weather.get("season_days_expected", 183)} days per season). GDD definition: {esc(gdd_definition)}.</p>
  {weather_figure_scripts(data)}
</section>"""


def render_overviews_section(data: dict[str, Any]) -> str:
    fields = sorted(data["fields"], key=lambda f: f["order"])
    return f"""
<section id="overviews" class="section overviews-section" aria-labelledby="overviews-heading">
  <div class="overviews-head">
    <div>
      <p class="kicker">Optional overviews</p>
      <h2 id="overviews-heading">Crop &amp; weather overview</h2>
      <p class="section-note">Two optional overviews sit at the bottom of the page to keep the main view quieter. Choose one to open it; both start closed.</p>
    </div>
    <div class="overview-toggle" role="group" aria-label="Crop and weather overviews">
      <button type="button" class="overview-toggle-btn" data-overview-target="crop-overview" aria-expanded="false" aria-controls="overview-panel-crop">Crop overview</button>
      <button type="button" class="overview-toggle-btn" data-overview-target="weather" aria-expanded="false" aria-controls="overview-panel-weather">Weather overview</button>
    </div>
  </div>
  <div class="overview-panel" id="overview-panel-crop" data-overview-panel="crop-overview" hidden>
    {_render_crop_overview(fields)}
  </div>
  <div class="overview-panel" id="overview-panel-weather" data-overview-panel="weather" hidden>
    {render_weather_section(data)}
  </div>
</section>"""


def render_soil_section(data: dict[str, Any]) -> str:
    verification = data.get("staging_soil_verification") or {}
    fields = sorted(data["fields"], key=lambda f: f["order"])
    rows = []
    for field in fields:
        soil = field.get("soil") or {}
        legacy = soil.get("legacy_summary") or {}
        warnings = "; ".join(soil.get("warnings") or []) or "—"
        soil_layer = (field.get("layers") or {}).get("soil") or {}
        largest = soil_layer.get("largest_single_map_unit") or {}
        coverage = soil_layer.get("coverage_check") or {}
        surface = soil_layer.get("surface_indicators") or {}
        if largest:
            comp = largest.get("dominant_component") or "—"
            comppct = largest.get("comppct_r")
            comp_note = f" ({fmt(comppct, 0)}%)" if comppct is not None else ""
            largest_html = (
                f"<code>{esc(largest.get('mukey'))}</code> {esc(comp)}{esc(comp_note)}"
                f"<br><span class=\"small\">{fmt(largest.get('share_of_field_pct'), 2)}% of field · "
                f"union coverage {fmt(coverage.get('coverage_pct_of_field'), 4)}% · "
                f"gap {fmt(coverage.get('gap_pct_of_field'), 4)}%</span>"
            )
        else:
            largest_html = "—"
        rows.append(
            f"<tr><th scope=\"row\">{esc(field['field_id'])}</th>"
            f'<td>{esc(soil.get("source_label") or "—")}<br><span class="small">{esc(soil.get("package_status") or "")}</span></td>'
            f'<td class="num">{soil.get("n_mukeys", "—")}</td>'
            f'<td class="num">{soil.get("n_components", "—")}</td>'
            f'<td class="num">{soil.get("n_horizon_rows", "—")}</td>'
            f'<td class="num">{soil.get("n_polygon_features", "—")}</td>'
            f'<td class="num">{soil.get("restrictions_rows", "—")}</td>'
            f'<td>{largest_html}</td>'
            f'<td class="num">{fmt(surface.get("surface_organic_matter_pct"), 2)}%</td>'
            f'<td class="num">{fmt(surface.get("surface_ph_water"), 2)}</td>'
            f'<td class="num">{soil.get("ph_cacl2_missing_rows", "—")} / {soil.get("tabular_rows", "—")}</td>'
            f'<td>{esc(legacy.get("status") or "withheld")} (parsed: no, displayed: no)</td>'
            f'<td class="small">{esc(warnings)}</td></tr>'
        )
    mismatches = verification.get("mismatches") or []
    return f"""
<section id="soil" class="section">
  <div class="section-head">
    <p class="kicker">Optional detail</p>
    <h2>Soil data behind the maps: read-only packages and validation records</h2>
  </div>
  <div class="callout callout-ok">
    <p><strong>Staged package verification:</strong> manifest <code class="path">{esc(verification.get("manifest_path") or "—")}</code> · <strong>{verification.get("files_checked")}/{verification.get("files_declared")}</strong> files hash-matched · all_match: <strong>{verification.get("all_match")}</strong> · mismatches: <strong>{len(mismatches)}</strong> · promotion status: <strong>{esc(verification.get("promotion_status") or "—")}</strong> · manifest SHA-256 <code class="hash">{esc(verification.get("manifest_sha256") or "—")}</code>.</p>
    <p class="small">Seven staged packages (ia-r1…ia-r7) are read-only and were not promoted or copied into farm tables. Three existing live packages (osm-1360316041, osm-1360330526, osm-1360336640) are read as existing read-only inputs and have not passed staging validation; their maps are labelled not validation-gated. Every <code>ssurgo_summary.csv</code> is unvalidated legacy content: its bytes are hashed for provenance only and it is never parsed, decoded or displayed.</p>
    <p class="small">Soil map colors show the dominant mapped soil component for each map-unit polygon; a map unit can contain several components. The largest single mapped soil map unit is one SSURGO <code>mukey</code> polygon group as a share of field boundary area; it can differ from the largest aggregated component-name legend entry because the legend groups polygons by dominant component name. Component names and <code>comppct_r</code> are descriptive labels from the non-legacy soil table; no official <code>muname</code> is available. Missing-value counts in this table are survey-table rows, not field samples or percentages of field area.</p>
  </div>
  <div class="table-wrap">
    <table>
      <caption>Per-field soil structural facts, surface-horizon SSURGO estimates and legacy-summary withholding status; missing-value counts are survey-table rows, not field samples or field-area percentages</caption>
      <thead><tr><th scope="col">Field</th><th scope="col">Source / package status</th><th scope="col" class="num">Map units</th><th scope="col" class="num">Components</th><th scope="col" class="num">Horizon rows</th><th scope="col" class="num">Polygon features</th><th scope="col" class="num">Restriction rows</th><th scope="col">Largest single map unit / coverage</th><th scope="col" class="num">Surface organic matter %</th><th scope="col" class="num">Surface pH (1:1 water)</th><th scope="col" class="num">ph_cacl2 missing / survey rows</th><th scope="col">Legacy summary</th><th scope="col">Validation notes</th></tr></thead>
      <tbody>{"".join(rows)}</tbody>
    </table>
  </div>
  <p class="small"><strong>Surface organic matter and pH columns</strong> are area-weighted means of the shallowest horizon for each mapped map unit's dominant component, computed directly from the non-legacy <code>ssurgo_full.csv</code> columns <code>om_r</code> and <code>ph1to1h2o_r</code> and weighted by clipped map-unit polygon area. They are SSURGO soil-survey estimates, not field soil tests, and do not establish yield, management or causal effects.</p>
  <p class="small">Per-field soil package paths, metadata/validation paths and SHA-256 hashes for every input file (including the withheld legacy summary) are listed in the field detail cards above. The legacy summary SHA-256 values are provenance hashes only; no values from those files appear in this dashboard.</p>
</section>"""


def render_terrain_section(data: dict[str, Any]) -> str:
    fields = sorted(data["fields"], key=lambda f: f["order"])
    rows = []
    for field in fields:
        terrain = field.get("terrain") or {}
        rows.append(
            f"<tr><th scope=\"row\">{esc(field['field_id'])}</th>"
            f'<td>{esc(terrain.get("source_adapter") or "—")}</td>'
            f'<td>{esc(terrain.get("surface_type") or "—")}</td>'
            f'<td class="num">{fmt(terrain.get("nominal_resolution_m"), 1)}</td>'
            f'<td class="num">{fmt(terrain.get("analysis_resolution_m"), 2)}</td>'
            f'<td>{"yes" if terrain.get("fallback") else "no"}</td>'
            f'<td class="num">{fmt(terrain.get("slope_p50_pct"), 2)} / {fmt(terrain.get("slope_p95_pct"), 2)}</td>'
            f'<td class="num">{fmt(terrain.get("elevation_range_m"), 2)}</td>'
            f'<td>{esc(terrain.get("conditioning_status") or "—")}</td>'
            f'<td class="small">{esc(terrain.get("comparability_note") or "—")}</td></tr>'
        )
    fallback = ", ".join(data["summary"].get("terrain_fallback_fields") or [])
    return f"""
<section id="terrain" class="section">
  <div class="section-head">
    <p class="kicker">Optional detail</p>
    <h2>Terrain data behind the maps: sources and resolution differ across fields</h2>
  </div>
  <div class="callout callout-warn">
    <p><strong>Comparability warning:</strong> {esc(fallback or "one field")} uses a Copernicus GLO-30 DSM fallback (~25.8 m analysis grid; nominal 30 m); the other nine fields use a 1 m USGS 3DEP DEM. Do not compare slope or elevation directly between the DSM fallback field and the 1 m DEM fields; a DSM can include vegetation or above-ground features. Conditioning backend status is <code>skipped_backend_unavailable</code>; hydrology products are advisory proxies, not engineered drainage design.</p>
  </div>
  <div class="table-wrap">
    <table>
      <caption>Terrain source, resolution, slope and conditioning status by field</caption>
      <thead><tr><th scope="col">Field</th><th scope="col">Source</th><th scope="col">Surface</th><th scope="col" class="num">Nominal m</th><th scope="col" class="num">Analysis m</th><th scope="col">Fallback</th><th scope="col" class="num">Slope p50 / p95 %</th><th scope="col" class="num">Elev range m</th><th scope="col">Conditioning</th><th scope="col">Comparability note</th></tr></thead>
      <tbody>{"".join(rows)}</tbody>
    </table>
  </div>
</section>"""


def render_interpretation_section(data: dict[str, Any]) -> str:
    summary = data["summary"]
    years = data["comparison_years"]
    cur_year = years["current"]
    cmp_year = years["comparison"]
    groups = (data.get("weather") or {}).get("groups") or []
    weather_bits = [
        f"Series {group['id']} ({group.get('field_count')} field(s)): "
        + _weather_plain_summary(group, years)
        for group in groups
    ]
    weather_text = " ".join(weather_bits)
    med_range = summary.get("eligible_median_range") or [None, None]
    eligible_pairs = [
        (f["ndvi"].get("metric") or {}).get("pair_count", 0)
        for f in data["fields"]
        if f["ndvi"]["status"] == "eligible"
    ]
    pair_min, pair_max = (min(eligible_pairs), max(eligible_pairs)) if eligible_pairs else (0, 0)
    fallback_fields = ", ".join(summary.get("terrain_fallback_fields") or [])
    differs_fields = summary.get("soil_legend_differs_from_single_map_unit_fields")
    if differs_fields is None:
        differs_fields = [
            f["field_id"] for f in data["fields"]
            if (((f.get("layers") or {}).get("soil") or {}).get("legend_comparison") or {}).get("differs_from_aggregated_legend")
        ]
    differs_text = f"{len(differs_fields)} of {len(data['fields'])} fields"
    season_parts = []
    all_more_rainfall = bool(groups)
    for group in groups:
        seasonal = group.get("seasonal_summary") or {}
        cur = seasonal.get(str(cur_year)) or {}
        cmp = seasonal.get(str(cmp_year)) or {}
        if cur.get("precip_mm") is None or cmp.get("precip_mm") is None:
            all_more_rainfall = False
            continue
        if float(cur["precip_mm"]) <= float(cmp["precip_mm"]):
            all_more_rainfall = False
        season_parts.append(
            f"Series {group['id']}: {fmt(cur['precip_mm'], 1)} mm vs {fmt(cmp['precip_mm'], 1)} mm"
        )
    if all_more_rainfall:
        series_word = "both" if len(groups) == 2 else "all"
        rainfall_sentence = (
            f"April–September {cur_year} had more total rainfall than {cmp_year} in "
            f"{series_word} grid-cell weather series ({'; '.join(season_parts)})"
        )
    else:
        rainfall_sentence = (
            "April–September seasonal rainfall totals (grid-cell): "
            + ("; ".join(season_parts) if season_parts else "unavailable")
        )
    eligible_medians = [
        (f["ndvi"].get("metric") or {}).get("median_difference")
        for f in data["fields"]
        if f["ndvi"]["status"] == "eligible"
    ]
    if eligible_medians and all(m is not None and float(m) < 0 for m in eligible_medians):
        eligible_word = _number_word(len(eligible_medians))
        ndvi_sentence = (
            f"For the {eligible_word} eligible fields, the median difference across the matched "
            f"NDVI image pairs was lower in {cur_year} (field medians ranged from "
            f"{signed(min(eligible_medians))} to {signed(max(eligible_medians))}; every field median was negative)."
        )
    elif eligible_medians:
        ndvi_sentence = (
            f"Across the {len(eligible_medians)} eligible fields, median matched-pair NDVI differences "
            f"ranged from {signed(min(eligible_medians))} to {signed(max(eligible_medians))}."
        )
    else:
        ndvi_sentence = "No fields met the eligibility rules for a matched-pair NDVI comparison."
    season_context_callout = (
        '<div class="callout callout-note season-context-callout">'
        f"<p><strong>Rainfall and greenness, kept descriptive:</strong> {esc(rainfall_sentence)}. "
        f"{esc(ndvi_sentence)} This seasonal rainfall comparison does not prove that rainfall caused "
        "the difference in greenness, and it does not rule out shorter dry periods between image "
        "dates in either season.</p>"
        "</div>"
    )
    return f"""
<section id="interpretation" class="section">
  <div class="section-head">
    <p class="kicker">Good to know</p>
    <h2>What this page can and cannot tell you</h2>
    <p class="section-note">These are descriptive comparisons from one earlier year ({years["comparison"]}). Use them to ask better questions about a field, not as conclusions about yield, growth stage or cause.</p>
  </div>
  {season_context_callout}
  <div class="two-col">
    <div class="card">
      <h3>What the comparisons show</h3>
      <ul class="facts">
        <li><strong>{summary["eligible_field_count"]} fields</strong> ({esc(", ".join(summary["eligible_fields"]))}) have enough matched images to compare {years["current"]} with {years["comparison"]}. Their median greenness differences range from <strong>{signed(med_range[0])}</strong> to <strong>{signed(med_range[1])}</strong> (negative means lower NDVI in {years["current"]}).</li>
        <li>Across <strong>{summary["total_matched_pairs"]}</strong> matched image pairs, <strong>{summary["higher_count"]}</strong> were higher in {years["current"]} and <strong>{summary["lower_count"]}</strong> were lower (equal: {summary["equal_count"]}).</li>
        <li><strong>{summary["suppressed_field_count"]} fields</strong> ({esc(", ".join(summary["suppressed_fields"]))}) have insufficient observations, so their comparison is suppressed with explicit reasons instead of being ranked.</li>
        <li><strong>Weather context:</strong> {esc(weather_text)} Weather is grid-cell context only and is not a causal attribution.</li>
      </ul>
    </div>
    <div class="card">
      <h3>Limits and missing data</h3>
      <ul class="facts">
        <li><strong>Iowa demo fields:</strong> these are Iowa demo fields, not fields belonging to a verified single farm; treat them as demonstration fields rather than a verified operation record.</li>
        <li><strong>Small sample:</strong> each comparable field has only {pair_min}–{pair_max} matched pairs against one earlier year ({years["comparison"]}); pairs match the same sensor within ±10 days.</li>
        <li><strong>Not a yield or cause measure:</strong> results are field-mean NDVI scene comparisons and do not support yield, growth-stage, causal or management-effect claims. No pooled multi-year year rank is computed. Seasonal rainfall totals also do not capture shorter dry periods between image dates or prove cause.</li>
        <li><strong>Annual maps vs matched comparison:</strong> the greenness maps are existing per-field annual composite rasters, clipped to the field boundary (center-in-field cells; halo excluded). The matched-pair NDVI comparison uses individual same-sensor scene rasters matched within ±10 days; because the inputs differ, treat the maps as visual context rather than as the calculation behind the median difference.</li>
        <li><strong>Clipped greenness maps still have limits:</strong> clipping removes pixels outside the field, but edge pixels and uneven scene observations can still affect the map. Use each annual map to prompt field questions, not to identify problem areas or causes.</li>
        <li><strong>Crop type:</strong> CDL-mapped crops can differ between the comparison years; NDVI comparisons are descriptive and are not adjusted for crop type.</li>
        <li><strong>Missing images can hide a field:</strong> the ≥80% full-footprint coverage and retention rules can suppress sparse fields. Below-80% retained scenes appear only in the detailed chart inside optional details and are not used for matching.</li>
        <li><strong>Soil limits:</strong> legacy <code>ssurgo_summary.csv</code> files are unvalidated and withheld (hashed only, never parsed or displayed). Staged packages are read-only and not promoted; the three existing live soil packages have not passed staging validation and are labelled not validation-gated. Surface organic matter and pH are area-weighted surface-horizon SSURGO estimates from <code>om_r</code> and <code>ph1to1h2o_r</code> in the non-legacy table, not field soil tests. Missing <code>ph_cacl2</code> and <code>base_sat_pct</code> values limit soil interpretation; missing-value counts are survey-table rows, not field samples or percentages of field area. A soil map unit can contain several components, so colors show the dominant mapped soil component. The largest single mapped soil map unit is the share of field boundary area covered by one SSURGO <code>mukey</code> map-unit polygon group; it can differ from the largest aggregated component-name legend entry (here in {len(differs_fields)} of {len(data["fields"])} fields). Component names and <code>comppct_r</code> are descriptive labels from the non-legacy soil table; no official <code>muname</code> is available.</li>
        <li><strong>Terrain limits:</strong> {esc(fallback_fields or "One field")} uses a Copernicus GLO-30 DSM fallback (~25.8 m analysis grid; nominal 30 m) and is not directly comparable with the 1 m USGS 3DEP DEM on the other nine fields. Terrain conditioning backend is unavailable; hydrology products are advisory proxies only.</li>
        <li><strong>Field diagnostics targets and normals:</strong> each selected-field card shows four approved soil and weather indicators with two separate comparisons — this field vs the farm benchmark, and this field vs the supplied target or climate normal. Surface organic matter ≥ 4.6% is the ISU soil-test “High” interpretation class boundary (not a yield-optimum target), and surface pH ≥ 6.0 is the ISU PM 1688 sufficiency threshold for high-pH subsoil; both are interpretation thresholds for lab soil tests, while dashboard values are SSURGO surface-horizon estimates. Weather targets are 1991–2020 NASA POWER same-grid climate normals, shown as Above/Below/At 30-yr normal rather than meets/misses target; the weather benchmark is still the shared-series 5-year average (2021–2025), not a long-term normal. Additional SSURGO soil context variables (CEC, AWC, texture, bulk density, Ksat) use farm-median comparisons only and keep <em>No target set</em>. Terrain slope is not a field diagnostic and remains in the terrain map and technical records only.</li>
        <li><strong>Overlap is not proof:</strong> if lower greenness lines up with dominant mapped soil components or terrain, treat that overlap as a reason to investigate, not proof of a cause.</li>
      </ul>
    </div>
  </div>
</section>"""


def render_optional_details(data: dict[str, Any], checks: dict[str, Any]) -> str:
    return f"""
<details id="details" class="section optional-details">
  <summary>Optional details for interested readers: methods, file paths, checks and full tables</summary>
  <p class="small">This collapsed section holds the matched-year greenness comparison map and method definition, full per-field technical records (including the 2021 and 2025 clipped annual maps), exploratory charts, soil and terrain validation details, file paths and checks. It also contains the per-field N/P/K data-availability note: no field N/P/K or lab soil-test data are present. The main page above summarizes what matters most.</p>
  {render_greenness_comparison_section(data)}
  {render_metric_section(data)}
  <section id="field-technical" class="section inner-section">
    <div class="section-head">
      <p class="kicker">Optional detail</p>
      <h2>Full per-field records and input details</h2>
    </div>
    {render_technical_field_details(data)}
  </section>
  {render_exploratory_section(data)}
  {render_soil_section(data)}
  {render_terrain_section(data)}
  {render_provenance_section(data, checks)}
</details>"""


def render_provenance_section(data: dict[str, Any], checks: dict[str, Any]) -> str:
    prov = data.get("provenance") or {}
    soil = prov.get("soil") or {}
    ndvi_prov = prov.get("ndvi") or {}
    outputs = prov.get("outputs") or {}
    soil_ver = data.get("staging_soil_verification") or {}
    protected = checks.get("protected_inputs") or {}
    audit = ((checks.get("ndvi_summary") or {}).get("audit_cross_check") or {})
    notes = "".join(f"<li>{esc(n)}</li>" for n in (data.get("notes") or []))
    cdl_rows = "".join(
        f'<li><strong>CDL {esc(year)}:</strong> <code class="path">{esc(info.get("path"))}</code> · SHA-256 <code class="hash">{esc(info.get("sha256"))}</code></li>'
        for year, info in sorted((prov.get("cdl_tables") or {}).items())
    )
    return f"""
<section id="provenance" class="section">
  <div class="section-head">
    <p class="kicker">Optional detail</p>
    <h2>Where the data came from and which checks were run</h2>
  </div>
  <div class="two-col">
    <div class="card">
      <h3>Runtime input paths (recorded, not modified)</h3>
      <ul class="facts">
        <li><strong>Data root:</strong> <code class="path">{esc(prov.get("data_root"))}</code></li>
        <li><strong>Farm boundary:</strong> <code class="path">{esc(prov.get("boundary_path"))}</code></li>
        {cdl_rows}
        <li><strong>Weather table:</strong> <code class="path">{esc((prov.get("weather_table") or {}).get("path"))}</code> · SHA-256 <code class="hash">{esc((prov.get("weather_table") or {}).get("sha256"))}</code></li>
        <li><strong>Field diagnostics targets/normals:</strong> <code class="path">{esc((prov.get("diagnostics_targets") or {}).get("path") or "—")}</code> · available <strong>{esc((prov.get("diagnostics_targets") or {}).get("available"))}</strong> · SHA-256 <code class="hash">{esc((prov.get("diagnostics_targets") or {}).get("sha256") or "—")}</code></li>
        <li><strong>NDVI manifests:</strong> <code class="path">{esc(ndvi_prov.get("manifest_pattern"))}</code></li>
        <li><strong>NDVI rasters root:</strong> <code class="path">{esc(ndvi_prov.get("raster_root"))}</code></li>
        <li><strong>NDVI full-footprint audit CSV:</strong> <code class="path">{esc(ndvi_prov.get("audit_csv"))}</code></li>
        <li><strong>Soil staging root:</strong> <code class="path">{esc(soil.get("staging_root") or "—")}</code></li>
        <li><strong>Soil staging manifest:</strong> <code class="path">{esc(soil.get("staging_manifest_path") or "—")}</code> · promotion status <strong>{esc(soil.get("staging_manifest_promotion_status") or "—")}</strong></li>
        <li><strong>Staged validation reports:</strong> <code class="path">{esc(soil.get("staging_validation_report_path") or "—")}</code> and <code>_validation/&lt;field&gt;.json</code></li>
        <li><strong>Staged fields:</strong> {esc(", ".join(soil.get("staged_fields") or []))}</li>
        <li><strong>Live read-only fields:</strong> {esc(", ".join(soil.get("live_fields") or []))}</li>
        <li><strong>Terrain files:</strong> <code class="path">{esc((prov.get("terrain") or {}).get("source_reference_pattern"))}</code> and <code class="path">{esc((prov.get("terrain") or {}).get("summary_path_pattern"))}</code></li>
        <li><strong>Soil legacy policy:</strong> {esc(soil.get("legacy_summary_policy") or "")}</li>
      </ul>
    </div>
    <div class="card">
      <h3>Checks recorded with this output</h3>
      <ul class="facts">
        <li><strong>Protected input files hashed before/after build:</strong> {protected.get("files_checked", "—")} · unchanged: <strong>{protected.get("all_unchanged")}</strong> · changed: {len(protected.get("changed") or [])}</li>
        <li><strong>Staged soil manifest verified:</strong> {soil_ver.get("files_checked")}/{soil_ver.get("files_declared")} files hash-matched · all_match: <strong>{soil_ver.get("all_match")}</strong> · promotion: <strong>{esc(soil_ver.get("promotion_status"))}</strong></li>
        <li><strong>NDVI audit cross-check:</strong> audit rows {audit.get("rows_in_audit", "—")} · scenes compared {audit.get("compared", "—")} · missing in audit {audit.get("missing_in_audit", "—")} · mismatches {len(audit.get("mismatches") or [])}</li>
        <li><strong>Weather completeness:</strong> {len(data.get("weather", {}).get("season_checks") or [])} field-year season checks, all complete: <strong>{all(bool(c.get("complete")) for c in (data.get("weather", {}).get("season_checks") or []))}</strong></li>
        <li><strong>Outputs:</strong> <code class="path">{esc(outputs.get("dashboard_html"))}</code>, <code class="path">{esc(outputs.get("dashboard_json"))}</code>, <code class="path">{esc(outputs.get("checks_json"))}</code></li>
        <li><strong>Dashboard JSON schema version:</strong> {esc(data.get("schema_version"))} · built: {esc(data.get("generated_utc"))}</li>
      </ul>
      <h4>Policy notes</h4>
      <ul class="facts">{notes}</ul>
    </div>
  </div>
  <p class="footer-note">Generated by <code>scripts/build_dashboard.py</code> and <code>scripts/render_dashboard.py</code> from read-only runtime inputs. This page is self-contained: all styles, scripts, maps and figures are inline and no network requests are made at view time.</p>
</section>"""
