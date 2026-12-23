#!/usr/bin/env python3
"""Render a multi-year HTML dashboard for one field.

Reads curated inputs from ``<example>/inputs/<field>/<year>/`` plus the tables
written by ``detect_events.py``, and writes ``<example>/output/dashboard.html``.
Standard library only: no network, no JS libraries, no raster or pandas imports.

The four-panel PNG/PDF figures written by ``render_year_panels.py`` are embedded
by relative path, so the page works offline as long as ``output/figures/`` sits
next to it.

Usage:
    python3 scripts/render_dashboard.py --field osm-1499317763
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import os

SKILL_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DEFAULT_EXAMPLE = os.path.join(SKILL_ROOT, "examples", "assignment-3")

INK = "#1f2933"
GREY = "#6b7684"
RULE = "#d8dee6"
BLUE = "#2b5d9e"
ORANGE = "#c47f17"
RED = "#b23b2e"
GREEN = "#2f7d4f"
BROWN = "#8a5a2b"

TYPE_COLOUR = {
    "heat": RED, "extreme_heat": RED, "cool": BLUE, "chilling": BLUE,
    "frost": "#0b3d6b", "heavy_rain": BLUE, "extreme_rain": RED,
    "dry_spell": BROWN, "dry_spell_local": BROWN,
    "ndvi_greenup": GREEN, "ndvi_peak": ORANGE, "ndvi_senescence": BROWN,
    "ndvi_gap": GREY,
}

TYPE_LABEL = {
    "heat": "heat", "extreme_heat": "extreme heat", "cool": "cool",
    "chilling": "chilling", "frost": "frost", "heavy_rain": "heavy rain",
    "extreme_rain": "extreme rain", "dry_spell": "dry spell (CDD)",
    "dry_spell_local": "dry spell (<2 mm)", "ndvi_greenup": "NDVI green-up",
    "ndvi_peak": "NDVI peak", "ndvi_senescence": "NDVI senescence",
    "ndvi_gap": "NDVI gap", "ndvi_greenup_fixed": "green-up (0.30 fixed)",
    "ndvi_senescence_fixed": "senescence (0.50 fixed)",
}


def esc(s):
    return html.escape(str(s), quote=True)


def load_years(example, field):
    inputs = os.path.join(example, "inputs", field)
    if not os.path.isdir(inputs):
        raise SystemExit(f"no inputs for {field} under {inputs}")
    years = sorted(int(y) for y in os.listdir(inputs)
                   if y.isdigit() and
                   os.path.exists(os.path.join(inputs, y, "field_year.json")))
    return inputs, years


def load_year(inputs, field, year):
    base = os.path.join(inputs, str(year))
    meta = json.load(open(os.path.join(base, "field_year.json")))
    cdl = list(csv.DictReader(open(os.path.join(base, f"cdl_{year}_{field}.csv"))))
    ndvi = list(csv.DictReader(open(os.path.join(base, f"ndvi_seasonal_{year}.csv"))))
    wx = list(csv.DictReader(open(os.path.join(base, f"weather_seasonal_{year}.csv"))))
    return meta, cdl, ndvi, wx


def load_table(path):
    return list(csv.DictReader(open(path))) if os.path.exists(path) else []


def key_events(events):
    """A short, non-redundant set for the headline list."""
    picks = []
    for etype in ("ndvi_greenup", "ndvi_peak", "ndvi_senescence"):
        picks += [e for e in events if e["event_type"] == etype]
    heat = [e for e in events if e["event_type"] == "heat"]
    if heat:
        picks.append(max(heat, key=lambda e: int(e["days"])))
    picks += [e for e in events if e["event_type"] == "extreme_heat"]
    dry = [e for e in events if e["event_type"] in ("dry_spell", "dry_spell_local")]
    picks += dry
    rain = [e for e in events if e["event_type"] in ("heavy_rain", "extreme_rain")]
    if rain:
        picks.append(max(rain, key=lambda e: float(e["value"])))
    frost = [e for e in events if e["event_type"] == "frost"]
    if frost:
        picks.append(min(frost, key=lambda e: float(e["value"])))
    gap = [e for e in events if e["event_type"] == "ndvi_gap"]
    picks += gap
    seen, out = set(), []
    for e in picks:
        k = (e["event_type"], e["start"], e["value"])
        if k not in seen:
            seen.add(k)
            out.append(e)
    out.sort(key=lambda e: (e["start"], e["event_type"]))
    return out


def event_row(e):
    colour = TYPE_COLOUR.get(e["event_type"], GREY)
    label = TYPE_LABEL.get(e["event_type"], e["event_type"])
    when = e["start"] if e["start"] == e["end"] else f"{e['start']} → {e['end']}"
    conf = e["confidence"]
    conf_style = {"high": "", "medium": "opacity:.75", "low": "opacity:.55"}.get(conf, "")
    return (
        f"<tr style='{conf_style}'><td><span class='dot' style='background:{colour}'></span>{esc(label)}</td>"
        f"<td>{esc(when)}</td><td class='num'>{esc(e['days'])}</td>"
        f"<td class='num'>{esc(e['value'])}{' ' + esc(e['unit']) if e['unit'] else ''}</td>"
        f"<td>{esc(conf)}</td><td class='evidence'>{esc(e['evidence'])}</td></tr>"
    )


def year_section(meta, ndvi, events, summary, field, example):
    year = meta["year"]
    kept = [r for r in ndvi if r["retained"] == "yes"]
    peak = max(kept, key=lambda r: float(r["ndvi_mean"]))
    fig_png = f"figures/{field}_{year}_four_panel.png"
    fig_pdf = f"figures/{field}_{year}_four_panel.pdf"
    have_fig = os.path.exists(os.path.join(example, "output", fig_png))
    usable = summary.get("usable", "yes")
    badge = (f"<span class='badge ok'>usable</span>" if usable == "yes"
             else f"<span class='badge warn'>check data</span>")
    flags = [f for f in summary.get("flags", "").split("; ") if f]

    key = "".join(
        f"<li><span class='dot' style='background:{TYPE_COLOUR.get(e['event_type'], GREY)}'></span>"
        f"<strong>{esc(TYPE_LABEL.get(e['event_type'], e['event_type']))}</strong> "
        f"{esc(e['start'])}{' → ' + esc(e['end']) if e['start'] != e['end'] else ''} — "
        f"{esc(e['evidence'])}</li>"
        for e in key_events(events)
    )

    all_rows = "".join(event_row(e) for e in events)

    ndvi_rows = "".join(
        f"<tr><td>{esc(r['date'])}</td><td>{esc(r['sensor'].title())}</td>"
        f"<td>{esc(r['platform'])}</td>"
        f"<td class='num'>{float(r['ndvi_mean']):.3f}</td>"
        f"<td class='num'>{int(r['valid_px']):,}</td>"
        f"<td class='num'>{float(r['cloud_cover_pct']):.1f}%</td></tr>"
        for r in sorted(kept, key=lambda r: r["date"])
    )
    dropped_rows = "".join(
        f"<tr><td>{esc(r['date'])}</td><td>{esc(r['sensor'].title())}</td>"
        f"<td class='num'>{int(r['valid_px']):,}</td><td>{esc(r['note'])}</td></tr>"
        for r in ndvi if r["retained"] != "yes"
    )

    fig_html = (
        f"<figure><img src='{esc(fig_png)}' alt='Four-panel seasonal figure for {esc(field)} {year}'>"
        f"<figcaption>Four-panel overview. "
        f"<a href='{esc(fig_pdf)}'>PDF (vector)</a> · "
        f"<a href='{esc(fig_png)}'>PNG (200 dpi)</a></figcaption></figure>"
        if have_fig else
        "<p class='muted'>Four-panel figure not generated yet. Run "
        "<code>scripts/render_year_panels.py</code>.</p>"
    )

    flag_html = ("<p class='flags'>" + " · ".join(esc(f) for f in flags) + "</p>"
                 if flags else "")

    return f"""
<section class="year" id="y{year}">
  <div class="year-head">
    <h2>{year} — {esc(meta['crop_name'])} {badge}</h2>
    <p class="sub">CDL {meta['crop_pct']:.1f}% {esc(meta['crop_name'])} ·
      {meta['gdd_uncapped']:,.0f} GDD °C-days (capped {meta['gdd_capped']:,.0f}) ·
      {meta['precip_mm']:,.0f} mm · {meta['ndvi_scenes_kept']} NDVI scenes
      ({meta['ndvi_sentinel_kept']} Sentinel-2 / {meta['ndvi_landsat_kept']} Landsat)</p>
    {flag_html}
  </div>
  {fig_html}
  <div class="grid2">
    <div class="panel">
      <h3>Key events</h3>
      <ul class="events">{key}</ul>
    </div>
    <div class="panel">
      <h3>Season summary</h3>
      <table class="kv">
        <tr><th>Peak NDVI</th><td>{float(peak['ndvi_mean']):.2f} on {esc(peak['date'])} ({esc(peak['sensor'])})</td></tr>
        <tr><th>Green-up threshold</th><td>{esc(summary.get('ndvi_greenup_thr',''))}</td></tr>
        <tr><th>Senescence threshold</th><td>{esc(summary.get('ndvi_senescence_thr',''))}</td></tr>
        <tr><th>Longest NDVI gap</th><td>{esc(summary.get('ndvi_max_gap',''))} d
          ({esc(summary.get('ndvi_max_gap_start',''))} → {esc(summary.get('ndvi_max_gap_end',''))})</td></tr>
        <tr><th>Cross-sensor Δ</th><td>max {esc(summary.get('cross_sensor_max_delta',''))},
          median {esc(summary.get('cross_sensor_median_delta',''))} NDVI</td></tr>
        <tr><th>CDD (&lt;1 mm)</th><td>{esc(summary.get('cdd_max_run',''))} d
          {('(' + esc(summary['cdd_max_start']) + ' → ' + esc(summary['cdd_max_end']) + ')') if summary.get('cdd_max_start') else ''}</td></tr>
        <tr><th>Hot days</th><td>≥30 °C {esc(summary.get('hot30_days',''))} ·
          ≥32 °C {esc(summary.get('hot32_days',''))} · ≥35 °C {esc(summary.get('hot35_days',''))}</td></tr>
        <tr><th>Frost days</th><td>{esc(summary.get('frost_days',''))} (Tmin ≤ 0 °C)</td></tr>
        <tr><th>Heavy rain</th><td>≥25 mm {esc(summary.get('heavy25_days',''))} d ·
          ≥50 mm {esc(summary.get('heavy50_days',''))} d</td></tr>
      </table>
    </div>
  </div>
  <div class="panel">
    <details><summary>All detected events ({len(events)})</summary>
      <table class="events-table">
        <thead><tr><th>Event</th><th>Dates</th><th class="num">Days</th>
        <th class="num">Value</th><th>Conf.</th><th>Evidence</th></tr></thead>
        <tbody>{all_rows}</tbody>
      </table>
    </details>
    <details><summary>Retained NDVI scenes ({len(kept)})</summary>
      <table><thead><tr><th>Date</th><th>Sensor</th><th>Platform</th>
      <th class="num">NDVI</th><th class="num">Valid px</th><th class="num">Cloud</th></tr></thead>
      <tbody>{ndvi_rows}</tbody></table>
    </details>
    <details><summary>Dropped NDVI scenes ({len(ndvi) - len(kept)})</summary>
      <table><thead><tr><th>Date</th><th>Sensor</th><th class="num">Valid px</th><th>Reason</th></tr></thead>
      <tbody>{dropped_rows}</tbody></table>
    </details>
  </div>
</section>"""


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--field", default="osm-1499317763")
    ap.add_argument("--example", default=DEFAULT_EXAMPLE)
    args = ap.parse_args()

    example = os.path.abspath(args.example)
    inputs, years = load_years(example, args.field)
    tables = os.path.join(example, "output", "tables")
    events_all = load_table(os.path.join(tables, f"events_{args.field}.csv"))
    summary_all = {int(r["year"]): r
                   for r in load_table(os.path.join(tables, f"year_summary_{args.field}.csv"))}

    sections, summary_rows = [], []
    first_meta = None
    for year in years:
        meta, cdl, ndvi, wx = load_year(inputs, args.field, year)
        first_meta = first_meta or meta
        events = [e for e in events_all if int(e["year"]) == year]
        summary = summary_all.get(year, {})
        sections.append(year_section(meta, ndvi, events, summary, args.field, example))
        usable = summary.get("usable", "yes")
        if usable == "yes":
            badge_html = '<span class="badge ok">usable</span>'
        else:
            badge_html = '<span class="badge warn">check</span>'
        summary_rows.append(
            f"<tr><td><a href='#y{year}'>{year}</a></td>"
            f"<td>{esc(meta['crop_name'])}</td>"
            f"<td class='num'>{meta['crop_pct']:.1f}%</td>"
            f"<td class='num'>{meta['gdd_uncapped']:,.0f}</td>"
            f"<td class='num'>{meta['gdd_capped']:,.0f}</td>"
            f"<td class='num'>{meta['precip_mm']:,.0f}</td>"
            f"<td class='num'>{meta['ndvi_sentinel_kept']}S / {meta['ndvi_landsat_kept']}L</td>"
            f"<td class='num'>{esc(summary.get('ndvi_max_gap',''))}</td>"
            f"<td class='num'>{esc(summary.get('cdd_max_run',''))}</td>"
            f"<td>{badge_html}</td></tr>"
        )

    m = first_meta
    n_years = len(years)
    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(args.field)} — seasonal field dashboard</title>
<style>
  :root {{ color-scheme: light; }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
         color: {INK}; background: #f4f6f8; line-height: 1.45; }}
  header {{ background: #fff; border-bottom: 1px solid {RULE}; padding: 22px 28px; }}
  header h1 {{ margin: 0 0 4px; font-size: 22px; }}
  header p {{ margin: 0; color: #5b6672; font-size: 14px; }}
  main {{ max-width: 1180px; margin: 0 auto; padding: 22px 20px 40px; }}
  .panel {{ background: #fff; border: 1px solid {RULE}; border-radius: 8px; padding: 16px 18px; margin-bottom: 16px; }}
  .panel h3 {{ margin: 0 0 10px; font-size: 14px; }}
  .year {{ margin: 30px 0 10px; scroll-margin-top: 12px; }}
  .year-head h2 {{ margin: 0 0 2px; font-size: 18px; }}
  .year-head .sub {{ margin: 0; color: {GREY}; font-size: 13px; }}
  .flags {{ margin: 6px 0 0; font-size: 12px; color: {BROWN}; }}
  figure {{ margin: 14px 0 16px; }}
  figure img {{ width: 100%; height: auto; border: 1px solid {RULE}; border-radius: 6px; background: #fff; }}
  figcaption {{ font-size: 12px; color: {GREY}; margin-top: 6px; }}
  .grid2 {{ display: grid; grid-template-columns: 1.1fr 1fr; gap: 16px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{ text-align: left; padding: 6px 8px; border-bottom: 1px solid {RULE}; vertical-align: top; }}
  th {{ font-size: 11px; text-transform: uppercase; letter-spacing: .05em; color: {GREY}; }}
  td.num {{ text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }}
  td.evidence {{ font-size: 12px; color: #3d4752; }}
  table.kv th {{ width: 40%; text-transform: none; letter-spacing: 0; font-size: 12px; color: {GREY}; }}
  table.kv td {{ font-size: 12.5px; }}
  ul.events {{ list-style: none; padding: 0; margin: 0; font-size: 12.5px; }}
  ul.events li {{ padding: 5px 0; border-bottom: 1px solid {RULE}; }}
  .dot {{ display: inline-block; width: 8px; height: 8px; border-radius: 50%; margin-right: 6px; }}
  .badge {{ font-size: 11px; font-weight: 600; padding: 2px 7px; border-radius: 10px; vertical-align: middle; }}
  .badge.ok {{ background: #e6f2ea; color: #23603c; }}
  .badge.warn {{ background: #fbeedc; color: #8a5a1b; }}
  details {{ margin-top: 8px; }}
  summary {{ cursor: pointer; font-size: 13px; font-weight: 600; padding: 4px 0; }}
  .muted {{ color: {GREY}; font-size: 13px; }}
  footer {{ max-width: 1180px; margin: 0 auto; padding: 0 20px 34px; font-size: 12px; color: {GREY}; }}
  code {{ font-size: 11.5px; }}
  @media (max-width: 860px) {{ .grid2 {{ grid-template-columns: 1fr; }} }}
</style>
</head>
<body>
<header>
  <h1>Field {esc(args.field)} — seasonal dashboard</h1>
  <p>{esc(m['grower_slug'])} / {esc(m['farm_slug'])} · {esc(m['state'])} · {m['area_acres']} acres ·
     {n_years} seasons (2021–2025) · season Apr 1 – Sep 30</p>
</header>
<main>
  <section class="panel">
    <h3>Field-years at a glance</h3>
    <table>
      <thead><tr><th>Year</th><th>CDL crop</th><th class="num">CDL %</th>
      <th class="num">GDD uncapped</th><th class="num">GDD capped</th>
      <th class="num">Precip mm</th><th class="num">NDVI scenes</th>
      <th class="num">Max gap d</th><th class="num">CDD d</th><th>Status</th></tr></thead>
      <tbody>{''.join(summary_rows)}</tbody>
    </table>
  </section>
  {''.join(sections)}
</main>
<footer>
  Inputs: <code>inputs/{esc(args.field)}/&lt;year&gt;/</code> ·
  Figures: <code>output/figures/</code> · Tables: <code>output/tables/</code>.<br>
  NDVI is a per-scene zonal mean inside the field boundary; scenes with fewer than 500 valid pixels are dropped,
  and a Landsat scene within ±3 days of a valid Sentinel-2 scene is replaced by Sentinel-2.
  CDL is a 30 m modelled label, not ground truth. Weather is NASA POWER grid-cell data (~0.5°), not an on-farm station.
  GDD base 10 °C; capped variant caps Tmax at 30 °C. Dry spells follow ETCCDI CDD (&lt;1 mm/day); a &lt;2 mm/day
  14-day agronomic flag is reported separately. NDVI green-up and senescence are amplitude-relative, not fixed thresholds.
</footer>
</body>
</html>
"""
    # anchor ids are emitted inside each year section

    out_dir = os.path.join(example, "output")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "dashboard.html")
    with open(path, "w") as fh:
        fh.write(html_doc)
    print(f"wrote {path} ({len(html_doc):,} bytes, {n_years} years)")


if __name__ == "__main__":
    main()
