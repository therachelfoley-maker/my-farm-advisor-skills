"""Inline SVG image wrappers for field layer maps (stdlib only)."""

from __future__ import annotations

from typing import Any

from render_charts import esc


def render_aerial_closeup_svg(record: dict[str, Any], field_id: str) -> str:
    """Render one dated NAIP close-up with its overlaid field boundary."""
    image_uri = record.get("data_uri")
    path_d = record.get("boundary_path_d")
    if not image_uri or not path_d:
        return ""
    width = int((record.get("display_size") or {}).get("width") or 900)
    height = int((record.get("display_size") or {}).get("height") or 900)
    dates = ", ".join(record.get("acquisition_dates") or [])
    seam_text = " with a date seam between tiles" if record.get("mosaic_seam") else ""
    label = (
        f"{field_id} USDA NAIP 2025 dated landscape-context aerial close-up with field boundary overlay, "
        f"acquired {dates}{seam_text}; not evidence of yield, not a cause of greenness differences and not a spray restriction"
    )
    return (
        f'<svg id="{esc(record.get("id") or f"aerial-{field_id}")}" class="layer-svg aerial-svg" '
        f'viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" '
        f'aria-label="{esc(label)}">'
        f"<title>{esc(label)}</title>"
        f'<image class="aerial-image" href="{image_uri}" x="0" y="0" width="{width}" height="{height}" '
        f'preserveAspectRatio="none"/>'
        f'<path class="aerial-boundary-shadow" d="{esc(path_d)}" fill="none" stroke="#0f172a" '
        f'stroke-width="8" stroke-opacity="0.88" stroke-linejoin="round"/>'
        f'<path class="aerial-boundary" d="{esc(path_d)}" fill="none" stroke="#facc15" '
        f'stroke-width="3.5" stroke-linejoin="round"/>'
        f"</svg>"
    )


def render_layer_image_svg(
    layer: dict[str, Any],
    *,
    svg_id: str,
    aria_label: str,
    max_width: int = 300,
    max_height: int = 230,
    extra_attrs: str = "",
) -> str:
    """Render one inline, offline layer image with a stable accessible label."""
    if not layer.get("available") or not layer.get("image"):
        return ""
    width = int(layer.get("width") or max_width)
    height = int(layer.get("height") or max_height)
    scale = min(max_width / max(width, 1), max_height / max(height, 1))
    display_w = max(1, round(width * scale, 1))
    display_h = max(1, round(height * scale, 1))
    image_uri = layer["image"]
    return (
        f'<svg id="{esc(svg_id)}" class="layer-svg" viewBox="0 0 {display_w} {display_h}" '
        f'width="{display_w}" height="{display_h}" role="img" aria-label="{esc(aria_label)}"{extra_attrs}>'
        f"<title>{esc(aria_label)}</title>"
        f'<image href="{image_uri}" x="0" y="0" width="{display_w}" height="{display_h}" '
        f'preserveAspectRatio="xMidYMid meet"/>'
        f"</svg>"
    )


def render_greenness_single_svg(field: dict[str, Any], year: int | str) -> str:
    """Render one field-clipped annual greenness composite with its outline."""
    fid = field["field_id"]
    greenness = (field.get("layers") or {}).get("greenness") or {}
    year_layer = (greenness.get("years") or {}).get(str(year)) or {}
    if not year_layer.get("available") or not year_layer.get("image"):
        return ""
    width = int(year_layer.get("width") or 200)
    height = int(year_layer.get("height") or 200)
    outline = year_layer.get("outline_path") or ""
    outline_svg = (
        f'<path class="greenness-boundary" d="{esc(outline)}" fill="none" stroke="#0f172a" '
        f'stroke-width="1.8" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>'
        if outline
        else ""
    )
    label = (
        f"{fid} {year} annual greenness composite map clipped to the field boundary "
        "(visual context, separate from matched-pair scene inputs)"
    )
    return (
        f'<svg id="layer-greenness-{esc(fid)}" class="layer-svg layer-svg-greenness" '
        f'viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" '
        f'aria-label="{esc(label)}"><title>{esc(label)}</title>'
        f'<image href="{year_layer["image"]}" x="0" y="0" width="{width}" height="{height}" '
        f'preserveAspectRatio="xMidYMid meet"/>{outline_svg}</svg>'
    )


def render_greenness_pair_svg(field: dict[str, Any], years: dict[str, int]) -> str:
    """Render the field's clipped annual greenness composite maps side by side."""
    fid = field["field_id"]
    greenness = (field.get("layers") or {}).get("greenness") or {}
    year_layers = greenness.get("years") or {}
    if not greenness.get("available"):
        return ""
    current_year = str(years["current"])
    comparison_year = str(years["comparison"])
    items = []
    for year_key, x_pos in ((current_year, 4.0), (comparison_year, 164.0)):
        year_layer = year_layers.get(year_key) or {}
        if not year_layer.get("available") or not year_layer.get("image"):
            continue
        width = int(year_layer.get("width") or 200)
        height = int(year_layer.get("height") or 200)
        scale = min(148.0 / max(width, 1), 148.0 / max(height, 1))
        display_w = round(width * scale, 1)
        display_h = round(height * scale, 1)
        offset_x = x_pos + (152.0 - display_w) / 2.0
        offset_y = 6.0 + (148.0 - display_h) / 2.0
        outline_svg = ""
        if year_layer.get("outline_path"):
            outline_svg = (
                f'<g transform="translate({offset_x:.1f} {offset_y:.1f}) '
                f'scale({display_w / max(width, 1):.5f} {display_h / max(height, 1):.5f})">'
                f'<path class="greenness-boundary" d="{esc(year_layer["outline_path"])}" fill="none" '
                f'stroke="#0f172a" stroke-width="1.8" stroke-linejoin="round" '
                f'vector-effect="non-scaling-stroke"/></g>'
            )
        items.append(
            f'<rect x="{x_pos:.1f}" y="2" width="152" height="156" rx="7" '
            f'fill="#f8fafc" stroke="#e2e8f0"/>'
            f'<image href="{year_layer["image"]}" x="{offset_x:.1f}" y="{offset_y:.1f}" '
            f'width="{display_w}" height="{display_h}" preserveAspectRatio="xMidYMid meet"/>'
            f'{outline_svg}'
        )
    label = (
        f"{fid} clipped annual greenness composite maps for {years['current']} and {years['comparison']} "
        "on the same color scale (visual context, separate from matched-pair scene inputs)"
    )
    return (
        f'<svg id="layer-greenness-pair-{esc(fid)}" class="layer-svg layer-svg-pair" '
        f'viewBox="0 0 320 160" width="320" height="160" role="img" '
        f'aria-label="{esc(label)}"><title>{esc(label)}</title>{"".join(items)}</svg>'
    )
