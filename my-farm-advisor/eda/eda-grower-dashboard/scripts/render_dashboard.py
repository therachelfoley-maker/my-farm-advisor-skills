#!/usr/bin/env python3
"""Render the self-contained grower historical dashboard HTML.

Reads ``<out-dir>/data/dashboard.json`` and ``<out-dir>/manifests/checks.json``
produced by ``build_dashboard.py``, writes ``<out-dir>/dashboard.html`` and
merges render checks into ``manifests/checks.json``.  All CSS, JavaScript, the
field map and figures are inline; the page makes no network requests at view
time.

Usage:
    python3 scripts/render_dashboard.py \\
      --out-dir /path/to/workspace/final-project-output/ia-grower
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import html as html_lib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from render_sections import (  # noqa: E402
    render_greenness_comparison_section,
    render_header,
    render_insights_section,
    render_interpretation_section,
    render_map_section,
    render_optional_details,
    render_overviews_section,
    render_selected_field_section,
    render_summary_section,
)
from render_weather import WEATHER_FIGURE_CSS  # noqa: E402

FORBIDDEN_TOKENS = ("PGD", "Persistent Greenness Deviation", "final-project/trial")
AERIAL_USAGE_NOTE = (
    "Dated landscape context only — not evidence of yield, not a cause of "
    "greenness differences and not a spray restriction."
)
BASE64_DATA_URI_RE = re.compile(r"data:image/[A-Za-z0-9.+-]+;base64,[A-Za-z0-9+/=]+")
FORBIDDEN_LEGACY_SUMMARY_KEYS = (
    "avg_om_pct",
    "avg_ph",
    "total_aws_inches",
    "avg_cec",
    "avg_clay_pct",
    "avg_sand_pct",
    "dominant_soil",
    "drainage_class",
    "ph_constraint",
    "erosion_risk",
    "summary_status",
    "summary_notes",
)

CSS = """
:root{--ink:#0f172a;--muted:#475569;--line:#dbe3ee;--panel:#f8fafc;--paper:#fff;--teal:#0f766e;--teal-soft:#ccfbf1;--amber:#b45309;--amber-soft:#fef3c7;--blue:#2563eb;--sans:system-ui,-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;--mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;background:#f1f5f9;color:var(--ink);font-family:var(--sans);font-size:15px;line-height:1.5}
.page{max-width:1220px;margin:0 auto;padding:26px 20px 48px}
h1,h2,h3,h4{line-height:1.2;margin:0 0 .45em}
h1{font-size:clamp(1.55rem,2.8vw,2.2rem);letter-spacing:-.02em}
h2{font-size:clamp(1.2rem,2vw,1.55rem)}
h3{font-size:1.05rem}
h4{font-size:.95rem;margin-top:1rem}
p{margin:.45em 0}
code{font-family:var(--mono);font-size:.86em}
code.path{word-break:break-all;color:#334155}
code.hash{word-break:break-all;color:#334155;font-size:.76em}
.small{font-size:.85rem;color:var(--muted)}
.hero{background:linear-gradient(135deg,#0f172a 0%,#134e4a 100%);color:#f8fafc;border-radius:18px;padding:28px;box-shadow:0 12px 30px rgba(15,23,42,.16)}
.hero h1{color:#fff}
.hero .eyebrow{text-transform:uppercase;letter-spacing:.08em;font-size:.76rem;font-weight:700;color:#99f6e4;margin:0 0 8px}
.hero .lede{color:#e2e8f0;max-width:980px}
.badge-row{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0 18px}
.badge{display:inline-block;border-radius:999px;padding:3px 10px;font-size:.76rem;font-weight:700}
.badge-neutral{background:rgba(255,255,255,.13);color:#f8fafc;border:1px solid rgba(255,255,255,.22)}
.badge-eligible{background:#ccfbf1;color:#115e59;border:1px solid #5eead4}
.badge-insufficient{background:#fef3c7;color:#92400e;border:1px solid #fcd34d}
.stat-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px}
.stat-card{background:rgba(255,255,255,.08);border:1px solid rgba(255,255,255,.15);border-radius:12px;padding:12px 14px}
.stat-label{font-size:.73rem;text-transform:uppercase;letter-spacing:.06em;color:#cbd5e1;font-weight:700}
.stat-value{font-size:1.35rem;font-weight:800;margin:2px 0}
.stat-detail{font-size:.78rem;color:#cbd5e1}
.section{background:var(--paper);border:1px solid var(--line);border-radius:16px;padding:22px 24px;margin-top:20px;box-shadow:0 3px 12px rgba(15,23,42,.04)}
.section-head{margin-bottom:14px}
.kicker{text-transform:uppercase;letter-spacing:.08em;font-size:.73rem;font-weight:800;color:var(--teal);margin:0 0 4px}
.section-note{color:var(--muted);max-width:980px}
.kpi-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(215px,1fr));gap:12px;margin-top:4px}
.kpi-card{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:12px 14px}
.kpi-label{font-size:.72rem;text-transform:uppercase;letter-spacing:.06em;font-weight:800;color:var(--teal)}
.kpi-value{font-size:1.3rem;font-weight:800;line-height:1.25;margin:3px 0}
.kpi-detail{font-size:.8rem;color:var(--muted)}
.kpi-foot{font-size:.82rem;color:var(--muted);margin:10px 0 0;max-width:980px}
.insight-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(310px,1fr));gap:12px;margin-top:4px}
.insight-card{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:12px 15px}
.insight-card h3{margin:0 0 4px;font-size:.98rem}
.insight-card .facts{margin:.3em 0 0;padding-left:1.1em;font-size:.86rem}
.insight-card .facts li{margin:.36em 0}
.insight-wide{grid-column:1/-1}
.metric-explain{background:var(--panel);border:1px solid var(--line);border-left:4px solid var(--teal);border-radius:10px;padding:12px 16px;margin-bottom:16px}
.table-wrap{overflow-x:auto;margin:8px 0 16px;border:1px solid var(--line);border-radius:10px}
table{border-collapse:collapse;width:100%;font-size:.86rem}
caption{caption-side:top;text-align:left;padding:9px 12px;font-weight:700;font-size:.82rem;color:var(--muted);background:var(--panel);border-bottom:1px solid var(--line)}
th,td{padding:7px 10px;border-bottom:1px solid #e8eef5;vertical-align:top;text-align:left}
thead th{background:#eef4f8;font-size:.78rem;text-transform:uppercase;letter-spacing:.03em;color:#334155;position:sticky;top:0}
tbody tr:last-child td,tbody tr:last-child th{border-bottom:0}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.strong{font-weight:800}
tr.highlight-row{background:#f0fdfa}
.detail-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(390px,1fr));gap:18px}
.facts{margin:.35em 0;padding-left:1.15em}
.facts li{margin:.28em 0}
.map-layout{display:grid;grid-template-columns:minmax(0,1.45fr) minmax(260px,.75fr);gap:18px;align-items:start}
.figure-card{margin:14px 0;border:1px solid var(--line);border-radius:12px;background:#fff;padding:10px;overflow-x:auto}
.map-card{margin:0;padding:8px}
.map-svg,.chart-svg{display:block;width:100%;height:auto;max-width:100%}
.map-aerial{pointer-events:none}
.aerial-card{margin:14px 0 0}
.aerial-svg{background:#0f172a}
figcaption{font-size:.82rem;color:var(--muted);padding:8px 6px 4px}
.map-field,.comparison-field{cursor:pointer;outline:none}
.field-casing,.field-shape,.comparison-shape{transition:stroke-width .1s ease,stroke .1s ease,fill .1s ease}
.field-casing,.field-shape{vector-effect:non-scaling-stroke}
.field-casing{fill:none;stroke:#0f172a;stroke-opacity:.8;stroke-width:5;stroke-linejoin:round;pointer-events:none}
.field-shape{fill:transparent;fill-opacity:0;stroke:#4F46E5;stroke-width:3;stroke-linejoin:round;pointer-events:all}
.map-field:hover .field-shape{stroke:#6366F1;stroke-width:3.4}
.map-field.is-selected .field-casing{stroke:#0f172a;stroke-opacity:1;stroke-width:8}
.map-field.is-selected .field-shape{fill:#FFB300;fill-opacity:.22;stroke:#FFB300;stroke-width:4.5}
.map-field:focus-visible .field-casing{stroke:#1d4ed8;stroke-width:5;stroke-dasharray:6 3}
.map-field:focus-visible .field-shape{stroke:#ffffff;stroke-width:3}
.comparison-shape{stroke-width:1.9;vector-effect:non-scaling-stroke}
.comparison-shape.eligible{fill:#99f6e4;stroke:#0f766e}
.comparison-shape.ineligible{fill:#e2e8f0;fill-opacity:.8;stroke:#94a3b8;stroke-dasharray:4 2}
.comparison-field:hover .comparison-shape{filter:brightness(.96)}
.comparison-field.is-selected .comparison-shape{stroke:#0f172a;stroke-width:3.6}
.comparison-field.is-reason-focus .comparison-shape{stroke:#1d4ed8;stroke-width:3.4}
.comparison-field:focus-visible .comparison-shape{stroke:#1d4ed8;stroke-width:3.4}
.map-label{font-size:11.3px;font-weight:700;fill:#0f172a;paint-order:stroke;stroke:#fff;stroke-width:3px;stroke-linejoin:round;pointer-events:none}
.map-leader{stroke:#475569;stroke-width:1.1;stroke-dasharray:2 2;fill:none}
.map-badge-text{pointer-events:none}
.map-side h3{margin-top:8px}
.map-key{border:1px solid var(--line);border-radius:10px;background:var(--panel);padding:10px 12px;margin:10px 0 12px}
.map-key-title{margin:0 0 6px;font-size:.82rem}
.map-key-item{display:flex;align-items:center;gap:8px;margin:.3em 0;font-size:.83rem;color:var(--ink)}
.map-key-label{font-weight:700}
.map-key-swatch{display:inline-block;width:18px;height:12px;border-radius:3px;flex:0 0 auto}
.map-key-selected{background:rgba(255,179,0,.22);border:2px solid #FFB300}
.map-key-unselected{background:transparent;border:2px solid #4F46E5}
.map-key-note{margin:.45em 0 0;color:var(--muted)}
.field-select-btn,.comparison-select-btn{font:inherit;cursor:pointer;border:1px solid #cbd5e1;background:#fff;color:var(--ink);border-radius:9px;padding:6px 11px;font-size:.83rem}
.field-select-btn:hover,.comparison-select-btn:hover{background:#f1f5f9}
.field-select-btn.is-active,.comparison-select-btn.is-active{background:#0f172a;border-color:#0f172a;color:#fff;font-weight:700}
.field-btn-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px;margin-bottom:12px}
.field-select-btn,.comparison-select-btn{display:flex;align-items:center;gap:7px;text-align:left;min-width:0;overflow-wrap:anywhere}
.field-select-btn.is-active .dot,.comparison-select-btn.is-active .dot{border-color:#fff}
.dot{display:inline-block;width:10px;height:10px;border-radius:50%;flex:0 0 auto;border:1.5px solid transparent}
.dot-field{background:#64748b}
.dot-eligible{background:#14b8a6}
.dot-insufficient{background:#f59e0b}
.comparison-side .comparison-status{min-height:2.6em;background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:7px 10px}
.comparison-detail{border:1px solid var(--line);border-radius:10px;padding:12px 14px;margin:10px 0;background:#fff}
.comparison-detail h4{margin-top:0}
.js .comparison-detail:not(.is-active){display:none}
.comparison-detail-ineligible{background:#f8fafc;border-color:#cbd5e1}
.metric-ineligible{background:#f1f5f9;border-color:#cbd5e1}
.metric-ineligible-title{font-weight:800;color:#334155;margin-bottom:4px}
.comparison-reason-list{list-style:none;padding-left:0}
.comparison-reason-item{border:1px solid var(--line);border-radius:8px;padding:7px 10px;margin:6px 0;background:var(--panel)}
.comparison-reason-item.is-reason-focus{background:#eff6ff;border-color:#93c5fd;box-shadow:0 0 0 2px #bfdbfe}
.legend-list{font-size:.83rem;color:var(--muted)}
.detail-heading{margin-top:18px}
.field-detail{border:1px solid var(--line);border-radius:12px;padding:16px 18px;margin:12px 0;background:#fff}
.js .field-detail:not(.is-active){display:none}
.detail-head{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-bottom:6px}
.detail-head h3{margin:0;font-size:1.2rem}
.metric-box{border-radius:10px;padding:11px 14px;margin:12px 0;border:1px solid var(--line)}
.metric-eligible{background:#f0fdfa;border-color:#99f6e4}
.metric-suppressed{background:#fffbeb;border-color:#fde68a}
.metric-main{font-size:1.55rem;font-weight:800;color:#115e59}
.metric-sub{font-size:.82rem;color:var(--muted);font-weight:600;margin-bottom:4px}
.metric-suppressed-title{font-weight:800;color:#92400e;margin-bottom:4px}
details{border:1px solid var(--line);border-radius:9px;padding:7px 10px;margin:8px 0;background:var(--panel)}
summary{cursor:pointer;font-weight:700;font-size:.86rem}
.callout{border-radius:10px;padding:11px 14px;margin:10px 0 14px;border:1px solid var(--line)}
.callout-ok{background:#f0fdfa;border-color:#99f6e4}
.callout-warn{background:#fffbeb;border-color:#fde68a}
.two-col{display:grid;grid-template-columns:repeat(auto-fit,minmax(360px,1fr));gap:16px}
.card{border:1px solid var(--line);border-radius:12px;padding:14px 16px;background:var(--panel)}
.callout-note{background:#eff6ff;border-color:#bfdbfe}
.overlap-callout{margin:14px 0 0}
.weather-summary-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:14px;margin:10px 0 18px}
.weather-summary-card{border:1px solid var(--line);border-radius:12px;padding:14px 16px;background:var(--panel)}
.weather-summary-card h3{margin-bottom:6px}
.weather-chart-heading{margin:8px 0 2px}
.field-focus-list{margin-top:6px}
.field-focus{border:1px solid var(--line);border-radius:12px;padding:16px 18px;margin:12px 0;background:#fff}
.js .field-focus:not(.is-active){display:none}
.field-summary{font-size:.93rem}
.crop-overview{margin:16px 0 4px}
.crop-overview h3{margin-bottom:4px}
.soil-gaps{margin-top:8px;padding-top:8px;border-top:1px solid var(--line)}
.greenness-input-note{margin:.35em 0 .55em}
.focus-veg{margin-top:10px}
.layer-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:14px;margin:14px 0}
.layer-card{border:1px solid var(--line);border-radius:12px;padding:12px;background:var(--panel)}
.layer-card h4{margin-top:0}
.layer-label{font-weight:700;font-size:.86rem;margin:.2em 0 .45em}
.layer-svg{display:block;width:100%;height:auto;max-width:100%;border:1px solid var(--line);border-radius:8px;background:#fff}
.layer-caption{margin:.4em 0 .2em}
.scale-row{display:flex;align-items:center;gap:6px;font-size:.76rem;color:var(--muted)}
.scale-bar{flex:1;height:10px;border-radius:999px;border:1px solid var(--line);background:linear-gradient(90deg,#f7fcf5,#bae4b3,#4ab667,#005a32)}
.inline-metric{border:1px solid #99f6e4;background:#f0fdfa;border-radius:10px;padding:10px 12px;margin:10px 0}
.inline-metric-value{margin:0 0 3px;font-size:.92rem}
.inline-metric-value strong{font-size:1.05rem;color:#115e59}
.soil-surface-indicators{margin:8px 0 10px}
.soil-surface-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:8px}
.soil-surface-card{border:1px solid #99f6e4;background:#f0fdfa;border-radius:10px;padding:9px 11px;min-width:0}
.soil-surface-label{margin:0;font-size:.72rem;line-height:1.25;text-transform:uppercase;letter-spacing:.03em;color:#115e59;font-weight:800}
.soil-surface-value{margin:3px 0 2px;font-size:1.2rem;font-weight:800;color:#0f172a;font-variant-numeric:tabular-nums}
.soil-surface-value span{font-size:.8rem;color:#475569;font-weight:700;margin-left:1px}
.soil-surface-sub{margin:0;font-size:.74rem;color:var(--muted);overflow-wrap:anywhere}
.soil-surface-details{margin:6px 0 10px}
.greenness-boundary{pointer-events:none}
.comparison-status-line{margin-top:8px}
.soil-legend{list-style:none;margin:.5em 0;padding:0;font-size:.82rem}
.soil-legend li{display:flex;align-items:center;gap:6px;margin:.22em 0}
.swatch{width:12px;height:12px;border-radius:3px;border:1px solid #94a3b8;flex:0 0 auto}
.muted{color:var(--muted);margin-left:auto}
.crop-table-wrap{overflow-x:auto;margin:8px 0 6px;border:1px solid var(--line);border-radius:10px}
.crop-table{border-collapse:collapse;width:100%;font-size:.82rem}
.crop-table caption{caption-side:top;text-align:left;padding:9px 12px;font-weight:700;font-size:.79rem;color:var(--muted);background:var(--panel);border-bottom:1px solid var(--line)}
.crop-table th,.crop-table td{padding:7px 9px;border-bottom:1px solid #e8eef5;vertical-align:middle;text-align:left}
.crop-table thead th{background:#eef4f8;font-size:.72rem;text-transform:uppercase;letter-spacing:.03em;color:#334155;position:static}
.crop-table tbody tr:last-child td,.crop-table tbody tr:last-child th{border-bottom:0}
.crop-table tbody th{font-weight:700;white-space:nowrap}
.crop-td{padding:5px 6px;white-space:nowrap}
.crop-chip{display:block;border:1px solid;border-left-width:5px;border-radius:6px;padding:4px 8px;font-weight:700;font-size:.8rem;text-align:left;min-width:72px;white-space:nowrap}
.crop-mini-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(72px,1fr));gap:5px;margin:.35em 0 .2em}
.crop-mini-cell{display:flex;flex-direction:column;gap:2px;min-width:0}
.crop-mini-year{font-size:.66rem;font-weight:800;letter-spacing:.04em;color:var(--muted);text-transform:uppercase}
.field-crop-history{margin:8px 0 4px}
.field-crop-head{display:flex;flex-wrap:wrap;gap:8px 12px;align-items:center;justify-content:space-between}
.field-crop-head p{margin:0}
.field-crop-toggle{display:inline-flex;gap:4px;padding:3px;border:1px solid #cbd5e1;border-radius:10px;background:#fff}
.field-crop-toggle-btn{font:inherit;font-size:.78rem;font-weight:700;cursor:pointer;border:1px solid transparent;border-radius:7px;background:transparent;color:#334155;padding:4px 9px;min-height:32px}
.field-crop-toggle-btn:hover{background:#eef3f9}
.field-crop-toggle-btn.is-active{background:#0f172a;border-color:#0f172a;color:#fff}
.field-crop-toggle-btn[aria-current="true"]{cursor:default}
.field-crop-toggle-btn:focus-visible{outline:3px solid rgba(29,78,216,.35);outline-offset:2px}
.field-crop-panel[hidden]{display:none}
.soil-view-head{display:flex;flex-wrap:wrap;gap:8px 12px;align-items:center;justify-content:space-between}
.soil-view-label{margin:.2em 0 .45em}
.soil-view-switch{display:inline-flex;gap:4px;padding:3px;border:1px solid #cbd5e1;border-radius:10px;background:#fff}
.soil-view-btn{font:inherit;font-size:.78rem;font-weight:700;cursor:pointer;border:1px solid transparent;border-radius:7px;background:transparent;color:#334155;padding:4px 9px;min-height:32px}
.soil-view-btn:hover{background:#eef3f9}
.soil-view-btn.is-active{background:#0f172a;border-color:#0f172a;color:#fff}
.soil-view-btn:focus-visible{outline:3px solid rgba(29,78,216,.35);outline-offset:2px}
.soil-view-panel[hidden],.soil-view-label[hidden]{display:none}
.soil-drainage-legend{margin-top:.45em}
.overviews-section{padding:16px 20px}
.overviews-head{display:flex;flex-wrap:wrap;gap:12px 20px;align-items:center;justify-content:space-between}
.overviews-head h2{margin-bottom:2px}
.overviews-head .section-note{margin:0;max-width:720px}
.overview-toggle{display:inline-flex;flex-wrap:wrap;gap:4px;padding:4px;border:1px solid #cbd5e1;border-radius:12px;background:#fff}
.overview-toggle-btn{font:inherit;font-size:.86rem;font-weight:700;cursor:pointer;border:1px solid transparent;border-radius:8px;background:transparent;color:#334155;padding:7px 14px;min-height:38px}
.overview-toggle-btn:hover{background:#eef3f9}
.overview-toggle-btn.is-active,.overview-toggle-btn[aria-expanded="true"]{background:#0f172a;border-color:#0f172a;color:#fff}
.overview-toggle-btn:focus-visible{outline:3px solid rgba(29,78,216,.35);outline-offset:2px}
.overview-panel[hidden]{display:none}
.overview-panel{margin-top:14px;padding-top:4px;border-top:1px solid var(--line)}
.overview-panel>.section{background:transparent;border:0;box-shadow:none;padding:6px 0 0;margin-top:0;border-radius:0}
.overview-panel .crop-overview{margin:6px 0 0}
.field-weather{margin:16px 0 12px;border:1px solid var(--line);border-radius:12px;padding:14px 16px;background:#fbfdff}
.field-weather-head{display:flex;flex-wrap:wrap;gap:4px 14px;align-items:baseline;justify-content:space-between}
.field-weather-head h4{margin:.1em 0;font-size:1rem}
.field-weather-head .kicker{margin-bottom:2px}
.field-weather-series{margin:0;color:#334155;font-weight:600}
.field-weather-body{display:grid;grid-template-columns:minmax(0,1.45fr) minmax(0,1fr);gap:14px;align-items:start;margin-top:8px}
.field-weather-chart{margin:0;min-width:0;overflow:visible}
.field-weather-svg{display:block;width:100%;height:auto;min-width:0;max-width:100%}
.field-weather-svg text{font-family:inherit}
.field-weather-svg .fw-grid{stroke:#dce4ef;stroke-width:1}
.field-weather-svg .fw-frame{fill:none;stroke:#b7c3d4;stroke-width:1.1}
.field-weather-svg .fw-tick{fill:#536176;font-size:10.5px;font-variant-numeric:tabular-nums}
.field-weather-svg .fw-tick-mark{stroke:#94a3b8;stroke-width:1}
.field-weather-svg .fw-axis-title{font-size:11.5px;font-weight:800}
.field-weather-svg .fw-year{fill:#536176;font-size:12px;font-weight:700}
.field-weather-svg .fw-year.is-current{fill:#0f172a;font-weight:900}
.field-weather-svg .fw-rain-bar{fill:#2563eb;fill-opacity:.72}
.field-weather-svg .fw-gdd-bar{fill:#0f766e;fill-opacity:.72}
.field-weather-svg .fw-line{fill:none;stroke-width:2.2;stroke-linecap:round;stroke-linejoin:round}
.field-weather-svg .fw-line.max{stroke:#c2410c}
.field-weather-svg .fw-line.min{stroke:#6d28d9}
.field-weather-svg .fw-point{stroke:#fff;stroke-width:1.2}
.field-weather-svg .fw-point.max{fill:#c2410c}
.field-weather-svg .fw-point.min{fill:#6d28d9}
.field-weather-legend{display:flex;flex-wrap:wrap;gap:5px 12px;margin:6px 0 0;color:#45536a;font-size:.78rem}
.field-weather-legend .key{display:inline-flex;align-items:center;gap:5px}
.fw-key{display:inline-block;flex:none}
.fw-rain{width:12px;height:10px;background:#2563eb;border-radius:2px}
.fw-gdd{width:12px;height:10px;background:#0f766e;border-radius:2px}
.fw-temp{position:relative;width:19px;height:9px;border-top:2px solid currentColor}
.fw-temp::after{content:"";position:absolute;left:6px;top:1px;width:7px;height:7px;background:currentColor}
.fw-temp.max{color:#c2410c}
.fw-temp.max::after{border-radius:50%}
.fw-temp.min{color:#6d28d9}
.fw-temp.min::after{border-radius:1px;transform:rotate(45deg)}
.field-weather-table-wrap{margin:0;min-width:0;max-width:100%;overflow:visible;border:1px solid var(--line);border-radius:10px}
.field-weather-table{font-size:.78rem;width:100%;min-width:0}
.field-weather-table caption{font-size:.75rem;padding:7px 9px}
.field-weather-table th,.field-weather-table td{padding:6px 6px}
.field-weather-table thead th{font-size:.68rem;position:static;white-space:normal;line-height:1.15}
.field-weather-link{margin-top:10px;font:inherit;font-size:.83rem;font-weight:700;color:#0f766e;background:#f0fdfa;border:1px solid #99f6e4;border-radius:8px;padding:7px 11px;min-height:36px;cursor:pointer}
.field-weather-link:hover{background:#ccfbf1}
.field-weather-link:focus-visible{outline:3px solid rgba(29,78,216,.35);outline-offset:2px}
.field-weather-note{margin:6px 0 0}
.field-diagnostics{margin:16px 0 12px;border:1px solid var(--line);border-radius:12px;padding:14px 16px;background:#f8fafc;min-width:0}
.field-diagnostics-head h4{margin:.1em 0 4px;font-size:1rem}
.field-diagnostics-head .small{margin:.2em 0 0}
.diag-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin-top:10px}
.diag-card{border:1px solid #cbd5e1;border-radius:10px;background:#fff;padding:10px 12px;min-width:0}
.diag-card-head{display:flex;gap:8px;justify-content:space-between;align-items:flex-start}
.diag-group-tag{margin:0;font-size:.68rem;text-transform:uppercase;letter-spacing:.05em;font-weight:800;color:#475569}
.diag-label{margin:2px 0 0;font-size:.9rem}
.diag-value{margin:0;font-size:1.05rem;font-weight:800;white-space:nowrap;font-variant-numeric:tabular-nums}
.diag-compare-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin-top:8px}
.diag-compare{border:1px solid var(--line);border-radius:8px;padding:8px;min-width:0;background:#fff;overflow-wrap:anywhere}
.diag-compare-label{margin:0;font-size:.68rem;text-transform:uppercase;letter-spacing:.04em;font-weight:800;color:#475569}
.diag-compare-value{margin:2px 0;font-size:.95rem;font-weight:800;color:#0f172a}
.diag-compare-meta{margin:0 0 5px;font-size:.72rem;line-height:1.25;color:var(--muted)}
.diag-status{display:inline-block;border:1px solid #cbd5e1;border-radius:999px;padding:2px 7px;font-size:.7rem;font-weight:800;background:#f8fafc;color:#334155;line-height:1.3}
.diag-status-meets_target,.diag-status-above_normal{background:#ecfdf5;border-color:#6ee7b7;color:#065f46}
.diag-status-below_target,.diag-status-below_normal{background:#fff7ed;border-color:#fdba74;color:#9a3412}
.diag-status-above_median,.diag-status-above_average{background:#eff6ff;border-color:#93c5fd;color:#1e3a8a}
.diag-status-below_median,.diag-status-below_average{background:#fefce8;border-color:#fde047;color:#713f12}
.diag-status-at_median,.diag-status-at_average{background:#f1f5f9;border-color:#cbd5e1;color:#334155}
.diag-status-not_compared,.diag-status-no_target_set{background:#f1f5f9;border-color:#cbd5e1;color:#475569}
.diag-comparability{margin:6px 0 0;font-size:.74rem;line-height:1.3;color:#7c2d12;background:#fff7ed;border:1px solid #fed7aa;border-radius:7px;padding:5px 7px;overflow-wrap:anywhere}
.diag-caveat{margin:6px 0 0;line-height:1.35;overflow-wrap:anywhere}
.diag-notes{margin:6px 0 0;padding:6px 8px;border:1px solid var(--line);border-radius:8px;background:var(--panel)}
.diag-notes summary{font-size:.76rem}
.field-focus:focus-visible{outline:3px solid rgba(29,78,216,.45);outline-offset:2px}
.diag-gauge{margin:8px 0 4px;min-width:0}
.diag-gauge-track{position:relative;height:16px;border:1px solid #cbd5e1;border-radius:999px;background:#e2e8f0;min-width:0;margin:10px 0 8px}
.diag-gauge-value{display:block;height:100%;border-radius:999px;background:linear-gradient(90deg,#5eead4,#0f766e)}
.diag-gauge-marker{position:absolute;top:-4px;bottom:-4px;width:2px;transform:translateX(-1px);border-radius:1px}
.diag-gauge-median{background:#0f172a}
.diag-gauge-target{background:#dc2626;border-left:1px dashed #fff}
.diag-gauge-key{display:flex;flex-wrap:wrap;gap:4px 10px;font-size:.68rem;color:#475569;align-items:center}
.diag-gauge-key-item{display:inline-flex;align-items:center;gap:4px;min-width:0;overflow-wrap:anywhere}
.key-value{width:12px;height:8px;border-radius:2px;background:#0f766e;display:inline-block}
.key-median{width:2px;height:11px;background:#0f172a;display:inline-block}
.key-target{width:2px;height:11px;background:#dc2626;display:inline-block}
.diag-gauge-scale{margin:4px 0 0}
.diag-status-row{display:flex;flex-wrap:wrap;gap:5px 9px;align-items:center;margin-top:7px}
.diag-status-wrap{display:inline-flex;align-items:center;gap:4px;flex-wrap:wrap;min-width:0}
.diag-status-prefix{font-size:.66rem;text-transform:uppercase;letter-spacing:.03em;font-weight:800;color:#475569}
.diag-context-sentence{margin:6px 0 0;line-height:1.3}
.diag-weather-bars{display:flex;flex-direction:column;gap:5px;margin:8px 0 4px;min-width:0}
.diag-weather-bar-row{display:grid;grid-template-columns:minmax(92px,1.15fr) minmax(0,2fr) minmax(64px,auto);gap:6px;align-items:center;font-size:.72rem;min-width:0}
.diag-weather-bar-label{color:#475569;font-weight:600;line-height:1.15}
.diag-weather-bar-track{display:block;height:12px;border-radius:999px;background:#e2e8f0;overflow:hidden;min-width:0}
.diag-weather-bar{display:block;height:100%;border-radius:999px}
.diag-weather-bar-number{color:#0f172a;font-weight:800;font-variant-numeric:tabular-nums;text-align:right;overflow-wrap:anywhere}
.diag-weather-bar-current{background:#0f766e}
.diag-weather-bar-average{background:#2563eb}
.diag-weather-bar-normal{background:#d97706}
.diag-context{margin-top:12px;padding-top:12px;border-top:1px solid #cbd5e1;min-width:0}
.diag-context-head h5{margin:0 0 3px;font-size:.9rem}
.diag-context-head .small{margin:.2em 0 0}
.soil-context-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,205px),1fr));gap:9px;margin-top:9px}
.soil-context-item{border:1px solid var(--line);border-radius:9px;padding:9px 10px;background:#fff;min-width:0}
.soil-context-item-head{display:flex;flex-wrap:wrap;gap:4px 8px;justify-content:space-between;align-items:baseline}
.soil-context-item-label{font-size:.74rem;font-weight:800;color:#334155}
.soil-context-item-value{font-size:.88rem;font-weight:800;font-variant-numeric:tabular-nums;color:#0f172a}
.soil-context-track{margin:6px 0 6px;height:12px}
.soil-context-item-meta{display:flex;flex-wrap:wrap;gap:4px 6px;align-items:center}
.soil-context-item-meta .small{flex-basis:100%;margin:0;overflow-wrap:anywhere}
.soil-texture{margin-top:11px;min-width:0}
.soil-context-subhead{margin:0 0 5px;font-size:.78rem;color:#334155}
.texture-stack{display:flex;height:18px;border-radius:999px;overflow:hidden;border:1px solid #cbd5e1;background:#e2e8f0;margin:5px 0 7px}
.texture-segment{display:block;height:100%}
.texture-legend{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,190px),1fr));gap:5px 10px;font-size:.72rem}
.texture-legend-item{display:flex;flex-wrap:wrap;gap:4px 6px;align-items:center;min-width:0;overflow-wrap:anywhere}
.texture-swatch{width:10px;height:10px;border-radius:2px;flex:none}
.farm-diagnostics-overview{margin:16px 0 14px;border:1px solid var(--line);border-radius:12px;padding:14px 16px;background:#f8fafc;min-width:0}
.farm-diag-head h3{margin:.1em 0 4px;font-size:1.02rem}
.farm-matrix-heading{margin:15px 0 4px;font-size:.94rem}
.farm-matrix-wrap{margin:6px 0 12px;min-width:0;max-width:100%;overflow-x:auto}
.farm-matrix{width:100%;min-width:0;table-layout:fixed;font-size:.76rem}
.farm-matrix th,.farm-matrix td{padding:7px 7px;white-space:normal;overflow-wrap:anywhere;vertical-align:top}
.farm-matrix thead th{position:static;font-size:.67rem;line-height:1.15}
.farm-matrix tbody th{font-weight:700}
.farm-diag-select{font:inherit;font-size:.78rem;font-weight:800;color:#1d4ed8;background:#eff6ff;border:1px solid #bfdbfe;border-radius:7px;padding:4px 7px;min-height:32px;cursor:pointer;max-width:100%;text-align:left;overflow-wrap:anywhere}
.farm-diag-select:hover{background:#dbeafe}
.farm-diag-select:focus-visible{outline:3px solid rgba(29,78,216,.35);outline-offset:2px}
.farm-cell{display:flex;flex-direction:column;gap:3px;min-width:0}
.farm-value{font-weight:800;font-variant-numeric:tabular-nums;color:#0f172a}
.farm-chips{display:flex;flex-wrap:wrap;gap:4px;min-width:0}
.farm-chip{display:inline-block;border:1px solid #cbd5e1;border-radius:999px;padding:2px 6px;font-size:.64rem;font-weight:700;line-height:1.25;background:#fff;color:#334155;overflow-wrap:anywhere}
.farm-chip-benchmark{border-style:solid}
.farm-chip-target,.farm-chip-normal{border-style:dashed}
.farm-chip-meets_target,.farm-chip-above_normal{background:#ecfdf5;border-color:#6ee7b7;color:#065f46}
.farm-chip-below_target,.farm-chip-below_normal{background:#fff7ed;border-color:#fdba74;color:#9a3412}
.farm-chip-above_median,.farm-chip-above_average{background:#eff6ff;border-color:#93c5fd;color:#1e3a8a}
.farm-chip-below_median,.farm-chip-below_average{background:#fefce8;border-color:#fde047;color:#713f12}
.farm-chip-at_median,.farm-chip-at_average,.farm-chip-not_compared,.farm-chip-no_target_set{background:#f1f5f9;border-color:#cbd5e1;color:#475569}
.farm-texture-item{display:flex;flex-wrap:wrap;gap:3px 5px;align-items:center;margin:2px 0}
.farm-texture-item .farm-chip{font-size:.62rem}
.weather-seasonal-summaries{margin-top:16px}
.weather-seasonal-summaries>summary{font-size:.92rem}
.weather-seasonal-group{margin:12px 0 4px}
.weather-seasonal-group h4{margin:0 0 4px}
.weather-source-context{margin-top:12px}
.optional-details{padding:16px 20px}
.optional-details>summary{font-size:1rem;padding:4px 2px}
.optional-details .section{background:transparent;border:0;box-shadow:none;padding:16px 0 4px;margin-top:14px;border-top:1px solid var(--line);border-radius:0}
.optional-details .inner-section{padding-top:4px}
.footer-note{font-size:.82rem;color:var(--muted);margin-top:14px;border-top:1px solid var(--line);padding-top:10px}
@media (max-width:980px){.field-weather-body{grid-template-columns:minmax(0,1fr)}}
@media (max-width:720px){
  .farm-matrix thead{display:none}
  .farm-matrix,.farm-matrix tbody,.farm-matrix tr,.farm-matrix th,.farm-matrix td{display:block;width:100%}
  .farm-matrix tr{border:1px solid var(--line);border-radius:9px;margin:8px 0;padding:8px 10px;background:#fff}
  .farm-matrix tbody th,.farm-matrix td{border:0;padding:4px 0;display:grid;grid-template-columns:minmax(108px,.9fr) minmax(0,1.4fr);gap:8px;align-items:start;text-align:left}
  .farm-matrix tbody th::before,.farm-matrix td::before{content:attr(data-label);font-size:.67rem;font-weight:800;color:#475569;text-transform:uppercase;letter-spacing:.03em}
  .farm-matrix-wrap{overflow:visible;border:0;border-radius:0}
}
@media (max-width:560px){
  .diag-grid{grid-template-columns:minmax(0,1fr)}
  .diag-compare-grid{grid-template-columns:minmax(0,1fr)}
  .diag-weather-bar-row{grid-template-columns:minmax(0,1fr) minmax(0,1.6fr) minmax(52px,auto)}
}
@media (max-width:860px){.map-layout{grid-template-columns:1fr}.detail-grid{grid-template-columns:1fr}.page{padding:14px 12px 32px}.section{padding:16px 14px}}
@media print{body{background:#fff}.section,.hero{box-shadow:none}.js .field-detail:not(.is-active),.js .field-focus:not(.is-active){display:none}}
"""
CSS += WEATHER_FIGURE_CSS

JS = """
(function () {
  var mapSvg = document.getElementById('field-map-svg');
  var groups = mapSvg ? Array.prototype.slice.call(mapSvg.querySelectorAll('.map-field')) : [];
  var buttons = Array.prototype.slice.call(document.querySelectorAll('.field-select-btn'));
  var details = Array.prototype.slice.call(document.querySelectorAll('.field-detail'));
  var focusCards = Array.prototype.slice.call(document.querySelectorAll('.field-focus'));
  var soilViews = Array.prototype.slice.call(document.querySelectorAll('.soil-view'));
  var overviewButtons = Array.prototype.slice.call(document.querySelectorAll('.overview-toggle-btn'));
  var overviewPanels = Array.prototype.slice.call(document.querySelectorAll('.overview-panel'));
  var fieldWeatherLinks = Array.prototype.slice.call(document.querySelectorAll('.field-weather-link'));
  var cropOverviewLinks = Array.prototype.slice.call(document.querySelectorAll('.field-crop-overview-link'));
  var farmDiagButtons = Array.prototype.slice.call(document.querySelectorAll('.farm-diag-select'));
  var farmDiagRows = Array.prototype.slice.call(document.querySelectorAll('.farm-diag-row'));
  var comparisonSvg = document.getElementById('comparison-map-svg');
  var comparisonGroups = comparisonSvg ? Array.prototype.slice.call(comparisonSvg.querySelectorAll('.comparison-field')) : [];
  var comparisonButtons = Array.prototype.slice.call(document.querySelectorAll('.comparison-select-btn'));
  var comparisonDetails = Array.prototype.slice.call(document.querySelectorAll('.comparison-detail'));
  var comparisonReasons = Array.prototype.slice.call(document.querySelectorAll('.comparison-reason-item'));
  var comparisonStatus = document.getElementById('comparison-status');

  function selectField(fid) {
    if (!fid) { return; }
    groups.forEach(function (g) {
      var on = g.getAttribute('data-field-id') === fid;
      g.classList.toggle('is-selected', on);
      g.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    buttons.forEach(function (b) {
      var on = b.getAttribute('data-field-id') === fid;
      b.classList.toggle('is-active', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    details.forEach(function (d) {
      var on = d.getAttribute('data-field-id') === fid;
      d.classList.toggle('is-active', on);
    });
    focusCards.forEach(function (d) {
      var on = d.getAttribute('data-field-id') === fid;
      d.classList.toggle('is-active', on);
    });
  }

  function focusFarmField(fid) {
    if (!fid) { return; }
    selectField(fid);
    var card = document.getElementById('field-focus-' + fid);
    if (!card) { return; }
    if (typeof card.focus === 'function') { card.focus({ preventScroll: true }); }
    if (typeof card.scrollIntoView === 'function') {
      card.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  }

  function selectComparisonField(fid) {
    if (!fid) { return; }
    var chosen = null;
    comparisonGroups.forEach(function (g) {
      if (g.getAttribute('data-field-id') === fid) { chosen = g; }
    });
    if (!chosen) { return; }
    var chosenStatus = chosen.getAttribute('data-status');
    var chosenEligible = chosenStatus === 'eligible';
    comparisonGroups.forEach(function (g) {
      var isChosen = g === chosen;
      var isEligible = g.getAttribute('data-status') === 'eligible';
      if (isEligible) {
        var on = isChosen && chosenEligible;
        g.classList.toggle('is-selected', on);
        g.setAttribute('aria-pressed', on ? 'true' : 'false');
        g.classList.remove('is-reason-focus');
      } else {
        g.classList.remove('is-selected');
        g.classList.toggle('is-reason-focus', isChosen && !chosenEligible);
      }
    });
    comparisonButtons.forEach(function (b) {
      var on = chosenEligible && b.getAttribute('data-field-id') === fid;
      b.classList.toggle('is-active', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    comparisonDetails.forEach(function (d) {
      var on = d.getAttribute('data-field-id') === fid;
      d.classList.toggle('is-active', on);
    });
    comparisonReasons.forEach(function (r) {
      var on = !chosenEligible && r.getAttribute('data-reason-field') === fid;
      r.classList.toggle('is-reason-focus', on);
    });
    if (comparisonStatus) {
      comparisonStatus.textContent = chosen.getAttribute('data-selection-message') || '';
    }
  }

  function setOverviewPanel(target) {
    overviewButtons.forEach(function (b) {
      var on = !!target && b.getAttribute('data-overview-target') === target;
      b.classList.toggle('is-active', on);
      b.setAttribute('aria-expanded', on ? 'true' : 'false');
    });
    overviewPanels.forEach(function (p) {
      p.hidden = !target || p.getAttribute('data-overview-panel') !== target;
    });
  }

  function setupSoilView(viewEl) {
    var buttons = Array.prototype.slice.call(viewEl.querySelectorAll('.soil-view-btn'));
    var panels = Array.prototype.slice.call(viewEl.querySelectorAll('.soil-view-panel'));
    var labels = Array.prototype.slice.call(viewEl.querySelectorAll('.soil-view-label'));
    var svg = viewEl.querySelector('.layer-svg');
    var img = svg ? svg.querySelector('image') : null;
    var title = svg ? svg.querySelector('title') : null;
    var componentSrc = img ? img.getAttribute('href') : '';
    function applyView(view) {
      viewEl.setAttribute('data-soil-view', view);
      buttons.forEach(function (b) {
        var on = b.getAttribute('data-soil-view-target') === view;
        b.classList.toggle('is-active', on);
        b.setAttribute('aria-pressed', on ? 'true' : 'false');
      });
      panels.forEach(function (p) {
        p.hidden = p.getAttribute('data-soil-view-panel') !== view;
      });
      labels.forEach(function (l) {
        l.hidden = l.getAttribute('data-soil-view-label') !== view;
      });
      if (svg && img) {
        var drainageSrc = svg.getAttribute('data-drainage-src') || '';
        var src = view === 'drainage' ? drainageSrc : componentSrc;
        if (src) { img.setAttribute('href', src); }
        var labelAttr = view === 'drainage' ? 'data-drainage-label' : 'data-component-label';
        var label = svg.getAttribute(labelAttr) || '';
        if (label) {
          svg.setAttribute('aria-label', label);
          if (title) { title.textContent = label; }
        }
      }
    }
    buttons.forEach(function (b) {
      b.addEventListener('click', function () {
        applyView(b.getAttribute('data-soil-view-target') || 'component');
      });
    });
    applyView('component');
  }

  groups.forEach(function (g) {
    var fid = g.getAttribute('data-field-id');
    g.addEventListener('click', function () { selectField(fid); });
    g.addEventListener('keydown', function (event) {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        selectField(fid);
      }
    });
  });
  buttons.forEach(function (b) {
    b.addEventListener('click', function () { selectField(b.getAttribute('data-field-id')); });
  });
  comparisonGroups.forEach(function (g) {
    var fid = g.getAttribute('data-field-id');
    g.addEventListener('click', function () { selectComparisonField(fid); });
    g.addEventListener('keydown', function (event) {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        selectComparisonField(fid);
      }
    });
    g.addEventListener('focus', function () {
      if (g.getAttribute('data-status') !== 'eligible') {
        selectComparisonField(fid);
      }
    });
  });
  comparisonButtons.forEach(function (b) {
    b.addEventListener('click', function () {
      selectComparisonField(b.getAttribute('data-field-id'));
    });
  });
  farmDiagButtons.forEach(function (b) {
    b.addEventListener('click', function (event) {
      if (event && typeof event.stopPropagation === 'function') { event.stopPropagation(); }
      focusFarmField(b.getAttribute('data-field-id'));
    });
  });
  farmDiagRows.forEach(function (row) {
    row.addEventListener('click', function () {
      focusFarmField(row.getAttribute('data-field-id'));
    });
  });
  soilViews.forEach(setupSoilView);
  overviewButtons.forEach(function (b) {
    b.addEventListener('click', function () {
      var target = b.getAttribute('data-overview-target') || '';
      var isOpen = b.getAttribute('aria-expanded') === 'true';
      setOverviewPanel(isOpen ? null : target);
    });
  });
  cropOverviewLinks.forEach(function (link) {
    link.addEventListener('click', function () {
      setOverviewPanel('crop-overview');
      var heading = document.getElementById('crop-overview-heading');
      if (heading && typeof heading.focus === 'function') {
        heading.focus({ preventScroll: true });
      }
      var panel = document.getElementById('overview-panel-crop');
      if (panel && typeof panel.scrollIntoView === 'function') {
        panel.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }
    });
  });
  fieldWeatherLinks.forEach(function (link) {
    link.addEventListener('click', function () {
      var series = link.getAttribute('data-weather-series') || '';
      setOverviewPanel('weather');
      var controller = (typeof window !== 'undefined' && window.WeatherFigureController)
        ? window.WeatherFigureController
        : null;
      if (controller && typeof controller.setSeries === 'function' && series) {
        controller.setSeries(series);
      }
      var panel = document.getElementById('overview-panel-weather');
      var heading = document.getElementById('weather-figure-heading');
      if (heading && typeof heading.focus === 'function') {
        heading.focus({ preventScroll: true });
      }
      if (panel && typeof panel.scrollIntoView === 'function') {
        panel.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }
    });
  });

  var initialButton = document.querySelector('.field-select-btn.is-active') || buttons[0];
  if (initialButton) { selectField(initialButton.getAttribute('data-field-id')); }
  var initialComparison = document.querySelector('.comparison-select-btn.is-active') || comparisonButtons[0];
  if (initialComparison) { selectComparisonField(initialComparison.getAttribute('data-field-id')); }
})();
"""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def strip_base64_data_uris(text: str) -> str:
    """Remove base64 image payloads before scanning HTML text for guardrail tokens."""
    return BASE64_DATA_URI_RE.sub("data:image/...;base64,[stripped]", text)


def load_aerial_context(out_dir: Path, data: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Read and hash-verify local dated NAIP imagery and attach base64 data URIs.

    Reads only ``<out-dir>/data/aerial_context.json`` and local files under
    ``<out-dir>/assets/aerial/``.  Never fetches the network or changes
    ``dashboard.json``.
    """
    manifest_path = out_dir / "data" / "aerial_context.json"
    if not manifest_path.is_file():
        raise SystemExit(
            f"aerial_context.json not found: {manifest_path}; run scripts/fetch_aerial_context.py first"
        )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    issues: list[str] = []
    if (manifest.get("source") or {}).get("imagery_year") != 2025:
        issues.append("source.imagery_year is not 2025")
    if (manifest.get("license") or {}).get("status") != "public_domain_unrestricted_use":
        issues.append("license status is not public_domain_unrestricted_use")
    if manifest.get("usage_note") != AERIAL_USAGE_NOTE:
        issues.append("usage note does not match the approved context-only statement")
    attribution = manifest.get("attribution") or ""
    if "USDA Farm Service Agency" not in attribution or "National Agriculture Imagery Program (NAIP)" not in attribution:
        issues.append("attribution missing USDA FSA/NAIP wording")

    root = out_dir.resolve()
    files_verification: list[dict[str, Any]] = []
    base64_chars = 0

    def attach(record: dict[str, Any], *, expected_id: str) -> None:
        nonlocal base64_chars
        rid = record.get("id")
        if rid != expected_id:
            issues.append(f"{expected_id}: unexpected id {rid!r}")
            return
        dates = record.get("acquisition_dates") or []
        if not dates or any(not str(d).startswith("2025-") for d in dates):
            issues.append(f"{expected_id}: acquisition dates are not all 2025 ({dates})")
        if any(item.get("year") != 2025 for item in (record.get("catalog_items") or [])):
            issues.append(f"{expected_id}: catalog contains non-2025 items")
        rel = record.get("file") or ""
        file_path = (out_dir / rel).resolve()
        if not rel or not file_path.is_relative_to(root):
            issues.append(f"{expected_id}: missing or unsafe image path {rel!r}")
            return
        if not file_path.is_file():
            issues.append(f"{expected_id}: image file missing {rel}")
            return
        raw = file_path.read_bytes()
        webp = record.get("webp") or {}
        if len(raw) != webp.get("bytes"):
            issues.append(f"{expected_id}: file bytes {len(raw)} != manifest {webp.get('bytes')}")
        actual_sha = sha256_bytes(raw)
        if actual_sha != webp.get("sha256"):
            issues.append(f"{expected_id}: sha256 mismatch")
        if raw[:4] != b"RIFF" or raw[8:12] != b"WEBP":
            issues.append(f"{expected_id}: file is not a WebP container")
        encoded = base64.b64encode(raw).decode("ascii")
        base64_chars += len(encoded)
        record["data_uri"] = "data:image/webp;base64," + encoded
        files_verification.append(
            {
                "id": expected_id,
                "file": rel,
                "bytes": len(raw),
                "sha256": actual_sha,
            }
        )

    overview = manifest.get("overview") or {}
    attach(overview, expected_id="field-map-aerial")
    field_ids = [f["field_id"] for f in sorted(data.get("fields") or [], key=lambda f: f.get("order", 0))]
    closeups = manifest.get("closeups") or {}
    if sorted(closeups) != sorted(field_ids):
        issues.append(f"closeup ids {sorted(closeups)} do not match fields {sorted(field_ids)}")
    for fid in field_ids:
        record = closeups.get(fid)
        if not record:
            issues.append(f"{fid}: closeup missing")
            continue
        attach(record, expected_id=f"aerial-{fid}")

    if issues:
        raise SystemExit("Aerial context verification failed: " + "; ".join(issues))

    verification = {
        "manifest_path": str(manifest_path),
        "manifest_sha256": sha256_file(manifest_path),
        "source": (manifest.get("source") or {}).get("name"),
        "imagery_year": (manifest.get("source") or {}).get("imagery_year"),
        "license_status": (manifest.get("license") or {}).get("status"),
        "attribution": attribution,
        "usage_note": manifest.get("usage_note"),
        "files_verified": len(files_verification),
        "embedded_data_uri_count": len(files_verification),
        "base64_chars": base64_chars,
        "total_webp_bytes": sum(item["bytes"] for item in files_verification),
        "overview": {
            "file": overview.get("file"),
            "acquisition_dates": overview.get("acquisition_dates"),
            "mosaic_seam": overview.get("mosaic_seam"),
            "bytes": (overview.get("webp") or {}).get("bytes"),
        },
        "closeups": {
            fid: {
                "file": closeups[fid].get("file"),
                "acquisition_dates": closeups[fid].get("acquisition_dates"),
                "mosaic_seam": closeups[fid].get("mosaic_seam"),
                "bytes": (closeups[fid].get("webp") or {}).get("bytes"),
            }
            for fid in field_ids
        },
        "files": files_verification,
    }
    return manifest, verification


def build_html(data: dict[str, Any], checks: dict[str, Any], aerial: dict[str, Any] | None = None) -> str:
    sections = [
        render_header(data),
        render_summary_section(data),
        render_insights_section(data),
        render_map_section(data, aerial),
        render_selected_field_section(data, aerial),
        render_interpretation_section(data),
        render_overviews_section(data),
        render_optional_details(data, checks),
    ]
    nav = (
        '<nav class="section" aria-label="Dashboard sections" style="padding:10px 16px">'
        + " · ".join(
            f'<a href="#{anchor}" style="color:#0f766e;font-weight:700;text-decoration:none">{label}</a>'
            for anchor, label in (
                ("summary", "Summary"),
                ("insights", "What stands out"),
                ("map", "Field map"),
                ("selected-field", "Selected field"),
                ("interpretation", "Good to know"),
                ("overviews", "Crop & weather overview"),
                ("details", "Optional details"),
            )
        )
        + "</nav>"
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Iowa demo fields ({data.get("grower")} / {data.get("farm")}) — soil, weather and terrain dashboard, {data["comparison_years"]["current"]}</title>
<meta name="description" content="Self-contained offline soil, terrain and weather context for Iowa demo fields: farm-median comparisons, supplied targets and 1991–2020 climate normals, and descriptive observations only.">
<script>document.documentElement.classList.add('js');</script>
<style>{CSS}</style>
</head>
<body>
<div class="page">
{"".join(sections[:1])}
{nav}
{"".join(sections[1:])}
</div>
<script>{JS}</script>
</body>
</html>
"""


DIAGNOSTIC_SLOPE_IDS = ("terrain_slope_p50_pct", "terrain_slope_p95_pct")


def _check(name: str, passed: bool, detail: str) -> dict[str, Any]:
    return {"name": name, "passed": bool(passed), "detail": detail}


def render_checks(
    data: dict[str, Any],
    checks: dict[str, Any],
    html_text: str,
    html_path: Path,
    html_bytes: bytes,
    json_path: Path,
    before_json_sha: str,
    aerial: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    fields = data.get("fields") or []
    field_ids = [f["field_id"] for f in fields]
    eligible = data["summary"]["eligible_fields"]
    suppressed = data["summary"]["suppressed_fields"]
    checks_out: list[dict[str, Any]] = []

    checks_out.append(_check(
        "render_html_written",
        html_path.is_file() and html_path.stat().st_size == len(html_bytes) and len(html_bytes) > 1000,
        f"{html_path} ({len(html_bytes)} bytes)",
    ))
    expected_json_sha = checks.get("dashboard_json_sha256")
    checks_out.append(_check(
        "render_input_matches_build_hash",
        bool(expected_json_sha and expected_json_sha == before_json_sha and json_path.is_file()),
        f"dashboard.json sha256={before_json_sha}; build record={expected_json_sha}",
    ))

    external_patterns = [
        (r"<script[^>]*\bsrc\s*=", "external script tag"),
        (r"<link\b", "link tag"),
        (r"<img\b", "image tag (external or file)"),
        (r"@import", "CSS @import"),
        (r"url\(\s*['\"]?(?:https?:)?//", "CSS remote url()"),
        (r"https?://", "http(s) URL"),
    ]
    external_hits = [label for pattern, label in external_patterns if re.search(pattern, html_text, re.I)]
    has_inline_style = "<style>" in html_text and "</style>" in html_text
    has_inline_script = html_text.count("<script>") >= 2 and "</script>" in html_text
    checks_out.append(_check(
        "render_self_contained_no_network",
        not external_hits and has_inline_style and has_inline_script,
        f"external hits={external_hits}; inline style={has_inline_style}; inline scripts={html_text.count('<script>')}",
    ))

    map_blocks = re.findall(r'<g class="map-field[^>]*data-field-id="[^"]+"[^>]*>', html_text)
    map_ids = re.findall(r'<g class="map-field[^\n]*?data-field-id="([^"]+)"', html_text)
    map_ok = len(map_ids) == len(field_ids) and set(map_ids) == set(field_ids)
    selection_main_map_ok = (
        len(re.findall(r'class="field-casing"', html_text)) == len(field_ids)
        and len(re.findall(r'class="field-shape"', html_text)) == len(field_ids)
        and 'data-status=' not in "".join(map_blocks)
        and 'stroke:#FFB300' in html_text
        and 'fill:#FFB300' in html_text
        and 'stroke:#4F46E5' in html_text
        and 'stroke:#6366F1' in html_text
        and 'field-casing{fill:none;stroke:#0f172a' in html_text
    )
    keyboard_main_map_ok = all(
        'tabindex="0"' in block and 'role="button"' in block for block in map_blocks
    )
    map_section = (
        html_text[html_text.find('id="map"'):html_text.find('id="selected-field"')]
        if html_text.find('id="map"') != -1
        and html_text.find('id="selected-field"') > html_text.find('id="map"')
        else ""
    )
    map_svg_match = re.search(r'<svg id="field-map-svg".*?</svg>', html_text, re.S)
    main_map_svg = map_svg_match.group(0) if map_svg_match else ""
    map_key_ok = (
        bool(main_map_svg)
        and 'class="map-legend"' not in main_map_svg
        and 'class="map-key"' in map_section
        and "Map key" in map_section
        and "Selected field — amber outline and wash" in map_section
        and "Unselected — indigo outline, no fill" in map_section
        and f"All {len(field_ids)} fields selectable · status on separate comparison map" in map_section
    )
    suppressed_listed = all(fid in html_text for fid in suppressed) and "Insufficient observations" in html_text
    checks_out.append(_check(
        "render_map_all_fields_labelled",
        map_ok
        and len(map_blocks) == len(field_ids)
        and selection_main_map_ok
        and keyboard_main_map_ok
        and map_key_ok
        and suppressed_listed,
        (
            f"map groups={len(map_blocks)} ids={len(map_ids)}; amber/indigo selection styling={selection_main_map_ok}; "
            f"keyboard focusable={keyboard_main_map_ok}; side-panel key moved out of SVG={map_key_ok}; "
            f"suppressed listed elsewhere={suppressed_listed}"
        ),
    ))

    comparison_blocks = {
        m.group(1): m.group(0)
        for m in re.finditer(
            r'<g class="comparison-field[^"]*"[^>]*data-field-id="([^"]+)"[^>]*>',
            html_text,
        )
    }
    comparison_ok = (
        len(comparison_blocks) == len(field_ids)
        and set(comparison_blocks) == set(field_ids)
        and 'id="comparison-map-svg"' in html_text
        and all(
            'comparison-field eligible' in comparison_blocks[fid]
            and 'tabindex="0"' in comparison_blocks[fid]
            and 'role="button"' in comparison_blocks[fid]
            and 'aria-pressed=' in comparison_blocks[fid]
            for fid in eligible
        )
    )
    comparison_grey_ok = True
    comparison_keyboard_ok = True
    for fid in suppressed:
        block = comparison_blocks.get(fid, "")
        fld = next(f for f in fields if f["field_id"] == fid)
        reasons = fld["ndvi"].get("suppression_reasons") or []
        if not (
            "comparison-field ineligible" in block
            and 'tabindex="0"' in block
            and 'role="button"' in block
            and 'aria-disabled="true"' in block
            and f'aria-describedby="comparison-reason-{fid}"' in block
            and all(html_lib.escape(reason, quote=True) in block for reason in reasons)
        ):
            comparison_keyboard_ok = False
        reason_item = re.search(
            rf'<li class="comparison-reason-item" id="comparison-reason-{re.escape(fid)}".*?</li>',
            html_text,
            re.S,
        )
        if not reason_item or not all(html_lib.escape(reason, quote=True) in reason_item.group(0) for reason in reasons):
            comparison_grey_ok = False
    comparison_grey_ok = (
        comparison_grey_ok
        and html_text.count('class="comparison-shape ineligible"') == len(suppressed)
        and html_text.count('class="comparison-shape eligible"') == len(eligible)
        and len(re.findall(r'class="comparison-reason-item"', html_text)) == len(suppressed)
    )
    comparison_controls_ok = (
        len(re.findall(r'class="comparison-select-btn', html_text)) == len(eligible)
        and len(re.findall(r'<article class="comparison-detail', html_text)) == len(field_ids)
        and "addEventListener('focus'" in html_text
        and ".comparison-field" in html_text
        and "selectComparisonField(fid)" in html_text
    )
    checks_out.append(_check(
        "render_comparison_map_and_accessibility",
        comparison_ok and comparison_grey_ok and comparison_keyboard_ok and comparison_controls_ok,
        (
            f"comparison groups={len(comparison_blocks)} eligible={len(eligible)} suppressed={len(suppressed)}; "
            f"eligible selectable={comparison_ok}; grey reasons/button list ok={comparison_grey_ok}; "
            f"keyboard reasons/describedby/focus ok={comparison_keyboard_ok}; controls ok={comparison_controls_ok}"
        ),
    ))

    metric_text_ok = (
        "Median matched-pair field-mean NDVI difference" in html_text
        and "Definition:" in html_text
        and "Eligibility gates:" in html_text
        and "at least 6 retained scenes" in html_text
        and "at least 4 matched pairs" in html_text
        and "at least 3 distinct calendar months" in html_text
        and "80% full-footprint coverage" in html_text
    )
    details_cards = re.findall(r'<article class="field-detail[^"]*" data-field-id="([^"]+)"', html_text)
    suppressed_reasons_present = True
    for fid in suppressed:
        fld = next(f for f in fields if f["field_id"] == fid)
        for reason in fld["ndvi"].get("suppression_reasons") or []:
            if reason.replace("—", "-") not in html_text and reason not in html_text:
                suppressed_reasons_present = False
    checks_out.append(_check(
        "render_metric_and_field_details",
        metric_text_ok
        and sorted(details_cards) == sorted(field_ids)
        and all(fid in html_text for fid in eligible)
        and suppressed_reasons_present,
        f"metric text ok={metric_text_ok}; field detail cards={len(details_cards)}; suppressed reasons present={suppressed_reasons_present}",
    ))

    obs_idx = html_text.find('id="observation-strip-svg"')
    pair_idx = html_text.find('id="matched-pair-diff-svg"')
    obs_ok = obs_idx != -1
    pair_ok = pair_idx != -1
    strip_panels = len(re.findall(r'<g class="strip-panel" data-field-id="', html_text))
    diff_rows = re.findall(
        r'<g class="diff-row" data-field-id="([^"]+)"',
        html_text[pair_idx:] if pair_idx != -1 else "",
    )
    diff_ok = sorted(diff_rows) == sorted(eligible)
    checks_out.append(_check(
        "render_exploratory_svgs",
        obs_ok and pair_ok and strip_panels == len(field_ids) and diff_ok,
        f"observation_strip={obs_ok} panels={strip_panels}; matched_pair_diff={pair_ok} rows={diff_rows}",
    ))

    weather = data.get("weather") or {}
    weather_ok = True
    weather_details = []
    for group in weather.get("groups") or []:
        gid = group["id"]
        series_ok = f'class="series-btn" data-series="{gid}"' in html_text
        fields_ok = all(fid in html_text for fid in group.get("fields") or [])
        seasonal_ok = f"Series {gid} seasonal weather summary, April 1 – September 30" in html_text
        group_ok = series_ok and fields_ok and seasonal_ok
        weather_ok = weather_ok and group_ok
        weather_details.append(f"series {gid}: button={series_ok}, fields={fields_ok}, seasonal_summary={seasonal_ok}")
    weather_figure_ok = (
        html_text.count('id="weather-figure"') == 1
        and html_text.count('id="weather-svg"') == 1
        and html_text.count('id="monthly-table"') == 1
        and html_text.count('id="weather-data"') == 1
        and 'id="year-primary"' in html_text
        and 'id="year-compare"' in html_text
        and 'id="month-readout"' in html_text
        and 'id="month-picker"' in html_text
        and '<option value="none">No comparison</option>' in html_text
        and 'Series A weather for 2025 compared with 2021, April to September' in html_text
        and 'Monthly weather values for series A (9 fields), 2025 compared with 2021' in html_text
        and 'WeatherFigure.init' in html_text
        and 'class="weather-tab' not in html_text
        and '<article class="weather-panel' not in html_text
        and 'Weather charts and tables' not in html_text
    )
    season_checks = weather.get("season_checks") or []
    seasons_ok = bool(season_checks) and all(bool(c.get("complete")) for c in season_checks)
    checks_out.append(_check(
        "render_weather_view",
        weather_ok and weather_figure_ok and seasons_ok and len(weather.get("groups") or []) >= 1,
        "; ".join(weather_details)
        + f"; interactive figure={weather_figure_ok}; season checks complete={seasons_ok} ({len(season_checks)})",
    ))

    focus_articles_raw = {
        match.group(1): match.group(0)
        for match in re.finditer(
            r'<article class="field-focus[^"]*"[^>]*data-field-id="([^"]+)"[^>]*>.*?</article>',
            html_text,
            re.S,
        )
    }
    detail_articles_raw = {
        match.group(1): match.group(0)
        for match in re.finditer(
            r'<article class="field-detail[^"]*" data-field-id="([^"]+)"[^>]*>.*?</article>',
            html_text,
            re.S,
        )
    }
    overview_idx = html_text.find('id="overviews"')
    details_idx = html_text.find('id="details"')
    overview_slice = (
        html_text[overview_idx:details_idx]
        if overview_idx != -1 and details_idx > overview_idx
        else ""
    )
    overview_toggle_ok = (
        bool(overview_slice)
        and len(re.findall(r'class="overview-toggle-btn"', overview_slice)) == 2
        and 'data-overview-target="crop-overview"' in overview_slice
        and 'data-overview-target="weather"' in overview_slice
        and overview_slice.count('aria-expanded="false"') == 2
        and 'aria-controls="overview-panel-crop"' in overview_slice
        and 'aria-controls="overview-panel-weather"' in overview_slice
        and 'id="overview-panel-crop" data-overview-panel="crop-overview" hidden' in overview_slice
        and 'id="overview-panel-weather" data-overview-panel="weather" hidden' in overview_slice
        and 'id="crop-overview"' in overview_slice
        and 'id="weather"' in overview_slice
    )
    weather_groups_by_id = {g["id"]: g for g in (weather.get("groups") or [])}
    field_weather_issues: list[str] = []
    for fld in fields:
        fid = fld["field_id"]
        article = focus_articles_raw.get(fid, "")
        group = weather_groups_by_id.get(fld.get("weather_group"))
        if not article or not group:
            field_weather_issues.append(f"{fid}: focus card or weather group missing")
            continue
        gid = group["id"]
        count = int(group.get("field_count") or len(group.get("fields") or []))
        shared_note = (
            f"Shared grid-cell weather series {gid} — identical for {count} of {len(fields)} fields."
            if count > 1
            else f"Grid-cell weather series {gid} — only this field uses this series."
        )
        if 'class="field-weather"' not in article:
            field_weather_issues.append(f"{fid}: field weather block missing")
        if "Weather over the years, 2021–2025" not in article:
            field_weather_issues.append(f"{fid}: field weather heading missing")
        if shared_note not in article:
            field_weather_issues.append(f"{fid}: shared-series note missing")
        if f'id="field-weather-svg-{fid}"' not in article:
            field_weather_issues.append(f"{fid}: field weather chart missing")
        if article.count('class="fw-rain-bar"') != 5 or article.count('class="fw-gdd-bar"') != 5:
            field_weather_issues.append(f"{fid}: five-year rainfall/GDD bars missing")
        if article.count('class="fw-point max"') != 5 or article.count('class="fw-point min"') != 5:
            field_weather_issues.append(f"{fid}: five-year Tmax/Tmin markers missing")
        if f'data-weather-series="{gid}" aria-controls="overview-panel-weather"' not in article:
            field_weather_issues.append(f"{fid}: monthly weather link missing")
        if f"Series {gid} seasonal weather, April–September, 2021–2025" not in article:
            field_weather_issues.append(f"{fid}: field weather table caption missing")
    weather_layout_ok = (
        ".field-weather-chart{margin:0;min-width:0;overflow:visible}" in html_text
        and ".field-weather-svg{display:block;width:100%;height:auto;min-width:0;max-width:100%}" in html_text
        and ".field-weather-table-wrap{margin:0;min-width:0;max-width:100%;overflow:visible;" in html_text
        and ".field-weather-table{font-size:.78rem;width:100%;min-width:0}" in html_text
        and ".field-weather-table thead th{font-size:.68rem;position:static;white-space:normal;line-height:1.15}" in html_text
        and "min-width:520px" not in html_text
        and "min-width:370px" not in html_text
        and "grid-template-columns:minmax(0,1.45fr) minmax(0,1fr)" in html_text
        and "grid-template-columns:minmax(0,1fr)" in html_text
    )
    checks_out.append(_check(
        "render_overviews_and_field_weather",
        overview_toggle_ok and not field_weather_issues and weather_layout_ok and len(focus_articles_raw) == len(fields),
        (
            f"bottom overview toggle ok={overview_toggle_ok}; per-field weather blocks ok={not field_weather_issues}; "
            f"no-horizontal-scroll weather layout ok={weather_layout_ok}; issues={field_weather_issues[:5]}"
        ),
    ))

    overview_match = re.search(
        r'<section class="crop-overview" id="crop-overview".*?</section>',
        html_text,
        re.S,
    )
    overview_html = overview_match.group(0) if overview_match else ""
    crop_issues: list[str] = []
    if not overview_html or 'class="crop-table crop-table-tinted"' not in overview_html:
        crop_issues.append("tinted overview table missing")
    if html_text.count('class="crop-table crop-table-tinted"') != 1:
        crop_issues.append("expected one shared crop overview table in static HTML")
    if '<th scope="col">Sequence</th>' in html_text:
        crop_issues.append("separate sequence column still present")
    if " → " in html_text:
        crop_issues.append("arrow crop sequence still present")
    if "#FBF1D6" not in html_text or "#E1F0E5" not in html_text:
        crop_issues.append("crop tint colors missing")
    if "Same mapped crop" in html_text:
        crop_issues.append("redundant per-field same-crop wording still present")
    crop_type_caveat = (
        "CDL-mapped crops can differ between the comparison years; "
        "NDVI comparisons are descriptive and are not adjusted for crop type."
    )
    if crop_type_caveat not in html_text:
        crop_issues.append("crop-type limitation caveat missing")
    for fid in field_ids:
        article = focus_articles_raw.get(fid, "")
        if 'crop-chip' not in article:
            crop_issues.append(f"{fid}: focus crop chips missing")
        if 'crop-mini-grid' not in article:
            crop_issues.append(f"{fid}: focus crop grid missing")
        if 'crop-chip' not in detail_articles_raw.get(fid, ""):
            crop_issues.append(f"{fid}: technical crop chips missing")
        if f'class="field-crop-history" data-field-id="{fid}" data-crop-view="field"' not in article:
            crop_issues.append(f"{fid}: selected-field crop view wrapper missing")
        if (
            f'<span class="field-crop-toggle-btn is-active" aria-current="true">This field</span>'
            not in article
        ):
            crop_issues.append(f"{fid}: This field crop view label missing")
        if (
            f'class="field-crop-toggle-btn field-crop-overview-link" '
            f'data-crop-overview-target="crop-overview" '
            f'aria-controls="overview-panel-crop">Whole farm</button>'
            not in article
        ):
            crop_issues.append(f"{fid}: Whole farm crop overview button missing")
        if 'class="field-crop-whole-table" data-crop-whole-table' in article:
            crop_issues.append(f"{fid}: old whole-farm table placeholder still present")
        if f'id="field-crop-whole-{fid}"' in article:
            crop_issues.append(f"{fid}: old hidden whole-farm panel still present")
        if 'data-crop-view-target="whole-farm"' in article:
            crop_issues.append(f"{fid}: old whole-farm clone toggle still present")
    checks_out.append(_check(
        "render_crop_history_option1",
        not crop_issues and bool(overview_html),
        (
            "tinted text cells in overview/focus/technical cards; one shared bottom crop table; "
            f"Whole farm button opens/jumps to Crop overview; crop caveat present; issues={crop_issues[:5]}"
        ),
    ))

    drainage_label = "SSURGO-reported drainage class for the dominant mapped component"
    soil_drainage_issues: list[str] = []
    for fld in fields:
        fid = fld["field_id"]
        article = focus_articles_raw.get(fid, "")
        drainage = (fld.get("layers", {}).get("soil") or {}).get("drainage") or {}
        if not article:
            soil_drainage_issues.append(f"{fid}: focus card missing")
            continue
        if f'data-soil-view="component"' not in article:
            soil_drainage_issues.append(f"{fid}: soil view wrapper missing")
        if 'data-drainage-src="data:image/png,' not in article:
            soil_drainage_issues.append(f"{fid}: drainage image data URI missing")
        if drainage_label not in article:
            soil_drainage_issues.append(f"{fid}: required drainage view label missing")
        if 'data-soil-view-panel="drainage" hidden' not in article:
            soil_drainage_issues.append(f"{fid}: drainage panel not hidden by default")
        if 'class="soil-view-btn is-active" data-soil-view-target="component"' not in article:
            soil_drainage_issues.append(f"{fid}: component view not default")
        expected_classes = [item.get("name") for item in (drainage.get("legend") or [])]
        if not expected_classes or len(expected_classes) != drainage.get("n_classes"):
            soil_drainage_issues.append(f"{fid}: drainage classes missing in data")
        for name in expected_classes:
            if html_lib.escape(name, quote=True) not in article:
                soil_drainage_issues.append(f"{fid}: drainage class {name} missing from card")
        if "not measured leaching risk" not in article or "field ranking" not in article:
            soil_drainage_issues.append(f"{fid}: drainage limitation wording missing")
    checks_out.append(_check(
        "render_soil_drainage_selector",
        not soil_drainage_issues and len(focus_articles_raw) == len(fields),
        f"per-field component default with additive drainage selector; issues={soil_drainage_issues[:5]}",
    ))

    verification = data.get("staging_soil_verification") or {}
    soil_ok = (
        (verification.get("manifest_path") or "") in html_text
        and f"{verification.get('files_checked')}/{verification.get('files_declared')}" in html_text
        and str(verification.get("promotion_status")) in html_text
        and all((f["soil"].get("package_path") or "") in html_text for f in fields)
        and all(
            all((item.get("path") or "") in html_text for item in (f["soil"].get("input_files") or []))
            for f in fields
        )
        and all(
            (f["soil"].get("legacy_summary") or {}).get("status", "withheld") in html_text
            for f in fields
        )
        and "hashed only" in html_text
        and "not parsed or displayed" in html_text
    )
    checks_out.append(_check(
        "render_soil_provenance",
        soil_ok,
        "staged manifest verification, all soil package/input paths, legacy withheld status present in HTML",
    ))

    terrain = data.get("provenance", {}).get("terrain") or {}
    terrain_ok = (
        "Copernicus GLO-30 DSM" in html_text
        and "1 m USGS 3DEP DEM" in html_text
        and "~25.8 m analysis grid" in html_text
        and "skipped_backend_unavailable" in html_text
        and all(fid in html_text for fid in data["summary"].get("terrain_fallback_fields") or [])
        and len(re.findall(r"<tr><th scope=\"row\">[^<]+</th><td>(?:Copernicus GLO-30 DSM|USGS TNM 3DEP)</td>", html_text)) >= len(fields)
    )
    checks_out.append(_check(
        "render_terrain_warning",
        terrain_ok,
        f"fallback fields={terrain.get('fallback_fields')}; comparability warning present={terrain_ok}",
    ))

    lower_html = strip_base64_data_uris(html_text).lower()
    forbidden_hits = [tok for tok in FORBIDDEN_TOKENS if tok.lower() in lower_html]
    forbidden_key_hits = [key for key in FORBIDDEN_LEGACY_SUMMARY_KEYS if key.lower() in lower_html]
    guardrail_ok = (
        "no yield, growth-stage or causal claims" in lower_html
        or "no yield, growth-stage or causal" in lower_html
    )
    checks_out.append(_check(
        "render_content_exclusions_html",
        not forbidden_hits and not forbidden_key_hits and guardrail_ok,
        f"forbidden tokens={forbidden_hits}; forbidden legacy keys={forbidden_key_hits}; guardrail text={guardrail_ok}",
    ))

    js_ok = all(
        needle in html_text
        for needle in (
            "addEventListener('click'",
            "addEventListener('keydown'",
            "addEventListener('focus'",
            "selectField(fid)",
            "selectComparisonField(fid)",
            "setupSoilView",
            "setOverviewPanel",
            "WeatherFigureController",
            "data-drainage-src",
            "WeatherFigure.init",
            ".map-field",
            ".field-select-btn",
            ".comparison-field",
            ".comparison-select-btn",
            ".soil-view-btn",
            ".field-crop-overview-link",
            "crop-overview-heading",
            ".overview-toggle-btn",
            ".field-weather-link",
            ".series-btn",
        )
    )
    controls_ok = (
        len(re.findall(r'class="field-select-btn', html_text)) == len(field_ids)
        and len(re.findall(r'class="comparison-select-btn', html_text)) == len(eligible)
        and len(re.findall(r'<article class="comparison-detail', html_text)) == len(field_ids)
        and len(re.findall(r'class="filter-btn', html_text)) == 0
        and len(re.findall(r'class="soil-view-btn', html_text)) == 2 * len(fields)
        and len(re.findall(r'class="[^"]*field-crop-overview-link\b', html_text)) == len(fields)
        and len(re.findall(r'class="field-crop-panel', html_text)) == len(fields)
        and len(re.findall(r'class="weather-figure"', html_text)) == 1
        and len(re.findall(r'class="overview-toggle-btn', html_text)) == 2
        and len(re.findall(r'class="field-weather-link', html_text)) == len(fields)
        and 'class="weather-tab' not in html_text
        and '<article class="weather-panel' not in html_text
    )
    checks_out.append(_check(
        "render_interactions_wired",
        js_ok and controls_ok,
        f"inline JS handlers present={js_ok}; controls present={controls_ok}",
    ))

    sections_ok = all(
        marker in html_text
        for marker in (
            'id="summary"', 'id="insights"', 'id="metric"', 'id="map"', 'id="greenness-comparison"', 'id="visuals"',
            'id="weather"', 'id="soil"', 'id="terrain"', 'id="interpretation"', 'id="provenance"',
            "Protected input files hashed before/after build",
            "unchanged: <strong>True</strong>",
            "NDVI audit cross-check",
        )
    )
    checks_out.append(_check(
        "render_sections_and_provenance",
        sections_ok,
        "all required sections plus protected-input and NDVI audit provenance present",
    ))

    main_order = [
        html_text.find(marker)
        for marker in (
            'id="map"',
            'id="selected-field"',
            'id="interpretation"',
            'id="overviews"',
            'id="details"',
        )
    ]
    order_ok = all(index != -1 for index in main_order) and main_order == sorted(main_order)
    details_tag = re.search(r'<details\b[^>]*\bid="details"[^>]*>', html_text)
    details_collapsed = bool(details_tag) and not re.search(r'\bopen\b', details_tag.group(0))
    details_index = html_text.find('id="details"')
    overview_index = html_text.find('id="overviews"')
    overview_contains_both = all(
        overview_index < html_text.find(marker) < details_index
        for marker in ('id="crop-overview"', 'id="weather"')
    )
    overview_closed = (
        'id="overview-panel-crop" data-overview-panel="crop-overview" hidden' in html_text
        and 'id="overview-panel-weather" data-overview-panel="weather" hidden' in html_text
    )
    technical_in_details = all(
        html_text.find(f'id="{sid}"') > details_index
        for sid in ("greenness-comparison", "metric", "field-technical", "visuals", "soil", "terrain", "provenance")
    )
    plain_headings_ok = all(
        phrase in html_text
        for phrase in (
            "Key indicators at a glance",
            "What stands out",
            "Pick a field for its soil, weather and terrain context",
            "Crop &amp; weather overview",
            "2021–2025 greenness comparison by field",
            "April–September weather at the field locations",
            "Soil, weather and terrain for the field you picked",
            "What this page can and cannot tell you",
            "Optional details for interested readers",
        )
    )
    overlap_ok = "overlap is a reason to investigate, not proof of a cause" in lower_html
    checks_out.append(_check(
        "render_plain_layout_and_optional_details",
        order_ok
        and details_collapsed
        and overview_contains_both
        and overview_closed
        and technical_in_details
        and plain_headings_ok
        and overlap_ok,
        (
            f"main order ok={order_ok} (map, selected-field, interpretation, overviews, details); "
            f"overviews contain crop+weather={overview_contains_both}, closed by default={overview_closed}; "
            f"optional details collapsed={details_collapsed}; technical sections inside details={technical_in_details}; "
            f"plain headings={plain_headings_ok}; overlap callout={overlap_ok}"
        ),
    ))

    focus_articles = {
        match.group(1): match.group(0)
        for match in re.finditer(
            r'<article class="field-focus[^"]*"[^>]*data-field-id="([^"]+)"[^>]*>.*?</article>',
            html_text,
            re.S,
        )
    }
    detail_articles = {
        match.group(1): match.group(0)
        for match in re.finditer(
            r'<article class="field-detail[^"]*" data-field-id="([^"]+)"[^>]*>.*?</article>',
            html_text,
            re.S,
        )
    }
    layer_issues: list[str] = []
    for fld in fields:
        fid = fld["field_id"]
        article = focus_articles.get(fid, "")
        detail_article = detail_articles.get(fid, "")
        if not article:
            layer_issues.append(f"{fid}: focus article missing")
            continue
        for layer_name in ("greenness", "soil", "terrain"):
            if f'layer-{layer_name}-{fid}' not in article:
                layer_issues.append(f"{fid}: {layer_name} map missing")
        if "greenness-boundary" not in article:
            layer_issues.append(f"{fid}: clipped greenness field outline missing")
        if "clipped to the field boundary" not in article:
            layer_issues.append(f"{fid}: clipped greenness caption missing")
        if "Edge pixels and uneven observations can still affect the map" not in article:
            layer_issues.append(f"{fid}: clipped greenness edge/uneven observation note missing")
        if "not to identify problem areas or causes" not in article:
            layer_issues.append(f"{fid}: greenness map question-prompt limitation missing")
        if "Usable observations per field pixel" not in article or "halo cells" not in article:
            layer_issues.append(f"{fid}: greenness observation details missing")
        if "Largest single mapped soil map unit:" in article or "soil-metric-main" in article:
            layer_issues.append(f"{fid}: largest single mapped soil map unit must be demoted out of main soil card")
        surface = ((fld.get("layers") or {}).get("soil") or {}).get("surface_indicators") or {}
        if not surface.get("available"):
            layer_issues.append(f"{fid}: surface organic matter/pH indicators missing from data")
        else:
            om_text = f"{float(surface['surface_organic_matter_pct']):.2f}"
            ph_text = f"{float(surface['surface_ph_water']):.2f}"
            if 'class="soil-surface-indicators"' not in article:
                layer_issues.append(f"{fid}: surface indicator tiles missing")
            if f'class="soil-surface-value">{om_text}<span>%</span>' not in article:
                layer_issues.append(f"{fid}: surface organic matter value missing")
            if f'class="soil-surface-value">{ph_text}</p>' not in article:
                layer_issues.append(f"{fid}: surface pH value missing")
            if "Organic matter, surface horizon" not in article:
                layer_issues.append(f"{fid}: surface organic matter label missing")
            if "pH, 1:1 water, surface horizon" not in article:
                layer_issues.append(f"{fid}: surface pH label missing")
            if "How the surface organic matter and pH estimates are calculated" not in article:
                layer_issues.append(f"{fid}: surface indicator calculation details missing")
            if "SSURGO soil-survey estimate, not a field soil test" not in article:
                layer_issues.append(f"{fid}: surface indicator caveat missing")
            if detail_article and "Surface-horizon indicators (SSURGO survey estimate, not field soil tests):" not in detail_article:
                layer_issues.append(f"{fid}: surface indicators missing from technical details")
            if detail_article and ph_text not in detail_article:
                layer_issues.append(f"{fid}: surface pH value missing from technical details")
        if not detail_article:
            layer_issues.append(f"{fid}: technical field detail missing")
        else:
            if f'layer-greenness-pair-{fid}' not in detail_article:
                layer_issues.append(f"{fid}: clipped greenness pair map missing from technical details")
            if "Clipped annual greenness composite maps" not in detail_article:
                layer_issues.append(f"{fid}: clipped pair map caption missing")
            if detail_article.count("<image ") != 2:
                layer_issues.append(f"{fid}: expected 2 clipped annual map images in technical details")
            if "Largest single mapped soil map unit:" not in detail_article:
                layer_issues.append(f"{fid}: soil metric missing from technical details")
            if not re.search(r"Largest single mapped soil map unit: <strong>[0-9.]+% of field</strong>", detail_article):
                layer_issues.append(f"{fid}: largest single mapped soil map unit share missing from technical details")
            if "Calculation, coverage, joins and limitations" not in detail_article:
                layer_issues.append(f"{fid}: soil metric expandable details missing from technical details")
        expected_soil_label = (
            "Validated read-only soil map"
            if fld["soil"].get("source_kind") == "staged_not_promoted"
            else "Existing soil map — not validation-gated"
        )
        if expected_soil_label not in article:
            layer_issues.append(f"{fid}: soil label missing or wrong")
        if fld["soil"].get("source_kind") == "live_existing_read_only":
            if "has not passed the staging validation" not in article:
                layer_issues.append(f"{fid}: existing live soil validation warning missing")
        if "Soil-data gaps:" not in article or "Missing-value counts are SSURGO survey-table rows" not in article:
            layer_issues.append(f"{fid}: plain-language soil gap note missing")
        if "CDL-mapped crops" not in article or "not confirmed grower records" not in article:
            layer_issues.append(f"{fid}: CDL crop-history labeling missing")
        if "Annual maps use different inputs from the matched-image comparison" not in article:
            layer_issues.append(f"{fid}: annual greenness map input distinction missing")
        if fld["layers"]["terrain"].get("fallback"):
            if "Coarse fallback terrain model — not directly comparable to the 1 m fields" not in article:
                layer_issues.append(f"{fid}: coarse fallback terrain warning missing")
        if article.count("<image ") != 4:
            layer_issues.append(
                f"{fid}: expected 4 inline images in focus card (clipped greenness + soil + terrain + dated aerial close-up)"
            )
        if fld["ndvi"]["status"] == "suppressed":
            reasons = fld["ndvi"].get("suppression_reasons") or []
            for reason in reasons:
                if reason not in detail_article and reason not in html_text:
                    layer_issues.append(f"{fid}: suppression reason missing from technical record")
    checks_out.append(_check(
        "render_field_layers_and_callout",
        not layer_issues and len(focus_articles) == len(fields) and len(detail_articles) == len(fields),
        (
            f"focus cards={len(focus_articles)} technical detail cards={len(detail_articles)}; per-field clipped greenness, "
            f"soil metric, terrain, dated aerial close-up and labels ok={not layer_issues}; issues={layer_issues[:5]}"
        ),
    ))

    surface_availability_ok = all(
        bool((((f.get("layers") or {}).get("soil") or {}).get("surface_indicators") or {}).get("available"))
        for f in fields
    )
    surface_issues: list[str] = []
    soil_section_match = re.search(r'<section id="soil".*?</section>', html_text, re.S)
    soil_section_html = soil_section_match.group(0) if soil_section_match else ""
    if not surface_availability_ok:
        surface_issues.append("not all fields have surface organic matter and pH indicators")
    if "Surface organic matter %" not in soil_section_html or "Surface pH (1:1 water)" not in soil_section_html:
        surface_issues.append("soil overview table indicator columns missing")
    if "Surface organic matter and pH columns" not in soil_section_html:
        surface_issues.append("soil overview indicator caveat missing")
    for fld in fields:
        surface = ((fld.get("layers") or {}).get("soil") or {}).get("surface_indicators") or {}
        if not surface.get("available"):
            continue
        om_text = f"{float(surface['surface_organic_matter_pct']):.2f}%"
        ph_text = f"{float(surface['surface_ph_water']):.2f}"
        if f'<td class="num">{om_text}</td>' not in soil_section_html:
            surface_issues.append(f"{fld['field_id']}: soil section organic matter value missing")
        if f'<td class="num">{ph_text}</td>' not in soil_section_html:
            surface_issues.append(f"{fld['field_id']}: soil section pH value missing")
    checks_out.append(_check(
        "render_soil_surface_indicators",
        surface_availability_ok and not surface_issues,
        f"per-field surface organic matter and pH tiles/table/caveat; issues={surface_issues[:5]}",
    ))

    aerial = aerial or {}
    overview = aerial.get("overview") or {}
    closeups = aerial.get("closeups") or {}
    usage_note = aerial.get("usage_note") or ""
    attribution = aerial.get("attribution") or ""
    comparison_idx = html_text.find('id="greenness-comparison"')
    metric_idx = html_text.find('id="metric"')
    map_idx = html_text.find('id="map"')
    selected_idx = html_text.find('id="selected-field"')
    comparison_slice = (
        html_text[comparison_idx:metric_idx]
        if comparison_idx != -1 and metric_idx > comparison_idx
        else ""
    )
    map_slice = (
        html_text[map_idx:selected_idx]
        if map_idx != -1 and selected_idx > map_idx
        else ""
    )
    aerial_issues: list[str] = []
    if usage_note != AERIAL_USAGE_NOTE:
        aerial_issues.append("usage note does not match approved context-only wording")
    if "USDA Farm Service Agency" not in attribution or "National Agriculture Imagery Program (NAIP)" not in attribution:
        aerial_issues.append("attribution missing USDA FSA/NAIP wording")
    if not overview.get("data_uri"):
        aerial_issues.append("overview data URI missing")
    if 'id="field-map-aerial"' not in map_slice:
        aerial_issues.append("overview image missing from main map")
    elif map_slice.find('id="field-map-aerial"') > map_slice.find('<g class="map-field'):
        aerial_issues.append("overview image must sit beneath field boundaries")
    if map_slice.count("data:image/webp;base64,") != 1:
        aerial_issues.append(f"main map WebP count {map_slice.count('data:image/webp;base64,')} != 1")
    if usage_note not in map_slice:
        aerial_issues.append("context-only usage note missing from map caption")
    if attribution not in map_slice:
        aerial_issues.append("NAIP attribution missing from map caption")
    if "aerial" in comparison_slice.lower() or "<image" in comparison_slice or "data:image/" in comparison_slice:
        aerial_issues.append("comparison map section must remain imagery-free")
    if html_text.count("data:image/webp;base64,") != 1 + len(fields):
        aerial_issues.append(
            f"embedded WebP count {html_text.count('data:image/webp;base64,')} != {1 + len(fields)}"
        )
    for fld in fields:
        fid = fld["field_id"]
        article = focus_articles.get(fid, "")
        record = closeups.get(fid) or {}
        if f'id="aerial-{fid}"' not in article:
            aerial_issues.append(f"{fid}: aerial close-up missing")
        if article.count("<image ") != 4:
            aerial_issues.append(f"{fid}: expected 4 inline images in focus card")
        if usage_note not in article:
            aerial_issues.append(f"{fid}: context-only usage note missing")
        if attribution not in article:
            aerial_issues.append(f"{fid}: NAIP attribution missing")
        dates = record.get("acquisition_dates") or []
        if not dates or any(not str(d).startswith("2025-") for d in dates):
            aerial_issues.append(f"{fid}: acquisition dates missing or not 2025")
        for date_text in dates:
            if date_text not in article:
                aerial_issues.append(f"{fid}: acquisition date {date_text} missing")
        if record.get("mosaic_seam") and "date seam" not in article:
            aerial_issues.append(f"{fid}: mosaic seam note missing")
    overview_dates = overview.get("acquisition_dates") or []
    if not overview_dates or any(not str(d).startswith("2025-") for d in overview_dates):
        aerial_issues.append("overview acquisition dates missing or not 2025")
    for date_text in overview_dates:
        if date_text not in map_slice:
            aerial_issues.append(f"overview acquisition date {date_text} missing from map caption")
    if overview.get("mosaic_seam") and "date seam" not in map_slice:
        aerial_issues.append("overview mosaic seam note missing from map caption")
    checks_out.append(_check(
        "render_aerial_context_imagery",
        not aerial_issues and len(closeups) == len(fields),
        (
            f"webp images embedded={html_text.count('data:image/webp;base64,')} "
            f"(overview 1 + close-ups {len(closeups)}); context-only labels and attribution ok="
            f"{not aerial_issues}; comparison map imagery-free="
            f"{'aerial' not in comparison_slice.lower()}; issues={aerial_issues[:5]}"
        ),
    ))

    cur_year = data["comparison_years"]["current"]
    cmp_year = data["comparison_years"]["comparison"]
    lower_html = strip_base64_data_uris(html_text).lower()
    improved_copy_ok = (
        "Iowa demo fields" in html_text
        and f"Iowa demo fields ({data.get('grower')} / {data.get('farm')}) — soil, weather and terrain dashboard, {cur_year}" in html_text
        and "Self-contained offline soil, terrain and weather context for Iowa demo fields" in html_text
        and f"<h1>Iowa demo fields in {cur_year}: soil, weather and terrain context</h1>" in html_text
        and "not fields belonging to a verified single farm" in html_text
        and "not confirmed grower records" in html_text
        and 'id="crop-overview"' in html_text
        and "dominant mapped soil components" in html_text
        and "A map unit can contain several components" in html_text
        and "has not passed the staging validation" in html_text
        and "soil types" not in lower_html
        and "soil-type" not in lower_html
        and f"April–September {cur_year} had more total rainfall than {cmp_year}" in html_text
        and "median difference across the matched NDVI image pairs was lower" in html_text
        and "does not prove that rainfall caused" in html_text
        and "does not rule out shorter dry periods" in html_text
        and "Annual maps use different inputs from the matched-image comparison" in html_text
        and "individual same-sensor scene rasters" in html_text
        and "Largest single mapped soil map unit:" in html_text
        and "Edge pixels and uneven observations can still affect the map" in html_text
        and "not to identify problem areas or causes" in html_text
        and "selected-field" in html_text
        and "Same mapped crop" not in html_text
        and "CDL-mapped crops can differ between the comparison years; NDVI comparisons are descriptive and are not adjusted for crop type."
        in html_text
    )
    checks_out.append(_check(
        "render_improved_copy_and_safeguards",
        improved_copy_ok,
        (
            "Iowa demo framing, CDL crop history/overview, dominant mapped soil component copy, "
            "survey-row soil gaps, staged-validation warning, rainfall/NDVI caveat, and annual-map "
            f"input distinction present={improved_copy_ok}"
        ),
    ))

    diag_issues: list[str] = []
    diag_expected_statuses = {
        "surface_organic_matter_pct": ("meets_target", "below_target", "no_target_set"),
        "surface_ph_water": ("meets_target", "below_target", "no_target_set"),
        "weather_precip_mm": ("above_normal", "below_normal", "at_normal", "no_target_set"),
        "weather_gdd_base10": ("above_normal", "below_normal", "at_normal", "no_target_set"),
    }
    diag_expected_benchmark = {
        "soil": ("above_median", "below_median", "at_median", "not_compared"),
        "weather": ("above_average", "below_average", "at_average", "not_compared"),
    }
    expected_diag_ids = [
        "surface_organic_matter_pct",
        "surface_ph_water",
        "weather_precip_mm",
        "weather_gdd_base10",
    ]
    if ".field-diagnostics{" not in html_text or ".diag-grid{" not in html_text:
        diag_issues.append("diagnostics CSS missing")
    if ".field-diagnostics{" in html_text and "overflow-x:auto" in html_text.split(".field-diagnostics{", 1)[1].split("}", 1)[0]:
        diag_issues.append("diagnostics block must not use horizontal scrolling")
    if ".diag-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));" not in html_text:
        diag_issues.append("diagnostics grid must be a 2-column grid (2 blocks above 2 blocks)")
    if ".diag-grid{grid-template-columns:minmax(0,1fr)}" not in html_text:
        diag_issues.append("diagnostics grid narrow-screen stack rule missing")
    for required_css in (
        ".diag-gauge-track{",
        ".diag-gauge-marker{",
        ".diag-weather-bars{",
        ".soil-context-grid{",
        ".texture-stack{",
        ".farm-diagnostics-overview{",
        ".farm-matrix{",
        ".farm-chip{",
    ):
        if required_css not in html_text:
            diag_issues.append(f"visual CSS missing: {required_css}")

    farm_overview_match = re.search(
        r'<section class="farm-diagnostics-overview".*?</section>', html_text, re.S
    )
    farm_overview_html = farm_overview_match.group(0) if farm_overview_match else ""
    if not farm_overview_html:
        diag_issues.append("farm-wide diagnostics overview missing")
    else:
        if 'id="farm-diagnostics-overview"' not in farm_overview_html:
            diag_issues.append("farm-wide overview id missing")
        if "farm-approved-matrix" not in farm_overview_html or "farm-soil-context-matrix" not in farm_overview_html:
            diag_issues.append("farm-wide approved/context matrices missing")
        if farm_overview_html.count('class="farm-diag-row') != 2 * len(fields):
            diag_issues.append("farm-wide matrix row count mismatch")
        if farm_overview_html.count('class="farm-diag-select"') != 2 * len(fields):
            diag_issues.append("farm-wide select buttons count mismatch")
        for fid in field_ids:
            if farm_overview_html.count(f'class="farm-diag-select" data-field-id="{fid}"') != 2:
                diag_issues.append(f"{fid}: farm-wide select buttons missing")
        for text in (
            "Farm benchmark statuses and target/climate-normal statuses are kept separate",
            "Soil context variables — farm median only",
            "No target set",
            "CEC (cmol(+)/kg)",
            "AWC (cm/cm)",
            "Texture (clay / sand / silt)",
            "Bulk density (g/cm³)",
            "Ksat (cm/hr)",
        ):
            if text not in farm_overview_html:
                diag_issues.append(f"farm-wide overview text missing: {text}")
        if farm_overview_html.count("farm-chip") < 2 * len(fields) * 4:
            diag_issues.append("farm-wide status chips missing")
        if "Target:" not in farm_overview_html or "Normal:" not in farm_overview_html or "Farm:" not in farm_overview_html:
            diag_issues.append("farm-wide status chip prefixes missing")
        if "N/P/K" in farm_overview_html:
            diag_issues.append("N/P/K note must not appear in farm-wide overview")
    selected_idx = html_text.find('id="selected-field"')
    field_list_idx = html_text.find('class="field-focus-list"', selected_idx if selected_idx != -1 else 0)
    farm_idx = html_text.find('class="farm-diagnostics-overview"', selected_idx if selected_idx != -1 else 0)
    if selected_idx == -1 or farm_idx == -1 or field_list_idx == -1 or not (selected_idx < field_list_idx < farm_idx):
        diag_issues.append("farm-wide overview must sit below selected-field cards inside selected-field section")

    for fld in fields:
        fid = fld["field_id"]
        article = focus_articles.get(fid, "")
        if f'id="field-focus-{fid}"' not in article or 'tabindex="-1"' not in article:
            diag_issues.append(f"{fid}: focusable field card id/tabindex missing")
        if "N/P/K" in article or "N/P/K" in article.upper():
            diag_issues.append(f"{fid}: N/P/K note must not appear in selected-field card")
        diag_section_match = re.search(
            r'<section class="field-diagnostics"[^>]*>.*?</section>',
            article,
            re.S,
        )
        if not diag_section_match:
            diag_issues.append(f"{fid}: diagnostics section missing")
            continue
        diag_section = diag_section_match.group(0)
        if "Two comparisons are shown separately" not in diag_section:
            diag_issues.append(f"{fid}: separate comparison explanation missing")
        cards = []
        for chunk in re.split(r'(?=<div class="diag-card )', diag_section)[1:]:
            card_head = re.match(
                r'<div class="diag-card diag-card-([^"]+)" data-diagnostic-id="([^"]+)" data-diagnostic-group="([^"]+)" data-benchmark-status="([^"]+)" data-target-status="([^"]+)">',
                chunk,
            )
            if card_head:
                cards.append(card_head.groups() + (chunk,))
        card_ids = [c[1] for c in cards]
        if card_ids != expected_diag_ids:
            diag_issues.append(f"{fid}: diagnostics card ids mismatch ({card_ids})")
            continue
        for card_group, iid, group, bstatus, tstatus, body in cards:
            if group not in ("soil", "weather") or card_group != group:
                diag_issues.append(f"{fid}/{iid}: group {group} invalid")
            if "Farm benchmark" not in body or "Target / climate normal" not in body:
                diag_issues.append(f"{fid}/{iid}: separate comparison columns missing")
            if bstatus not in diag_expected_benchmark.get(group, ()):
                diag_issues.append(f"{fid}/{iid}: benchmark status {bstatus} invalid")
            if tstatus not in diag_expected_statuses.get(iid, ()):
                diag_issues.append(f"{fid}/{iid}: target status {tstatus} invalid")
            if "diag-status-wrap" not in body or "Farm benchmark" not in body:
                diag_issues.append(f"{fid}/{iid}: separate status chips missing")
            if group == "soil":
                if 'class="diag-gauge"' not in body:
                    diag_issues.append(f"{fid}/{iid}: soil gauge bar missing")
                if "diag-gauge-median" not in body or "diag-gauge-target" not in body:
                    diag_issues.append(f"{fid}/{iid}: gauge farm median/target marker missing")
                if "This field" not in body or "Farm median" not in body:
                    diag_issues.append(f"{fid}/{iid}: gauge legend missing")
            if group == "weather":
                if 'class="diag-weather-bars"' not in body:
                    diag_issues.append(f"{fid}/{iid}: weather three-bar panel missing")
                for label in ("2025 (this field)", "5-yr average (2021–2025)", "1991–2020 normal"):
                    if label not in body:
                        diag_issues.append(f"{fid}/{iid}: weather bar row {label} missing")
                if tstatus != "no_target_set":
                    if tstatus not in ("above_normal", "below_normal", "at_normal"):
                        diag_issues.append(f"{fid}/{iid}: weather target should use Above/Below/At 30-yr normal")
                    if "30-yr normal" not in body:
                        diag_issues.append(f"{fid}/{iid}: 30-yr normal wording missing")
            if "diag-context-sentence" not in body or not body.split('class="diag-context-sentence">', 1)[-1].split("</p>", 1)[0].strip():
                diag_issues.append(f"{fid}/{iid}: cautious context sentence missing")
        if 'class="diag-context"' not in diag_section:
            diag_issues.append(f"{fid}: soil context block missing")
        else:
            context_section = diag_section[diag_section.find('class="diag-context"'):]
            expected_context_ids = [
                "soil_cec7", "soil_awc", "soil_clay_pct", "soil_sand_pct",
                "soil_silt_pct", "soil_bulk_density_g_cm3", "soil_ksat_cm_hr",
            ]
            for cid in expected_context_ids:
                if f'data-context-id="{cid}"' not in context_section:
                    diag_issues.append(f"{fid}: soil context indicator {cid} missing")
            if 'class="texture-stack"' not in context_section:
                diag_issues.append(f"{fid}: stacked texture bar missing")
            if context_section.count('data-target-status="no_target_set"') < 4:
                diag_issues.append(f"{fid}: soil context target status not no_target_set")
            if "No target set" not in context_section:
                diag_issues.append(f"{fid}: soil context no-target wording missing")
            if "Farm median" not in context_section or "diag-gauge-median" not in context_section:
                diag_issues.append(f"{fid}: soil context farm-median marker/key missing")
        detail_article = detail_articles.get(fid, "")
        if detail_article:
            if 'class="nutrient-data-unavailable"' not in detail_article or "N/P/K field data unavailable" not in detail_article:
                diag_issues.append(f"{fid}: N/P/K unavailable note missing from technical record")
            if "Soil context (SSURGO surface-horizon survey estimates; farm-median benchmark only, no target set)" not in detail_article:
                diag_issues.append(f"{fid}: soil context missing from technical record")

    details_marker = html_text.find('id="details"')
    main_page_html = html_text[:details_marker] if details_marker != -1 else html_text
    if "N/P/K" in main_page_html:
        diag_issues.append("N/P/K note must appear only inside technical details")
    if details_marker == -1 or "N/P/K field data unavailable" not in html_text[details_marker:]:
        diag_issues.append("N/P/K unavailable note missing from details#details")
    if html_text.count('class="nutrient-data-unavailable"') != len(fields):
        diag_issues.append("N/P/K note should appear once in each per-field technical record")

    checks_out.append(_check(
        "render_field_diagnostics",
        not diag_issues,
        (
            f"farm-wide approved+context matrices and {sum(1 for f in fields if 'field-diagnostics' in focus_articles.get(f['field_id'], ''))}/{len(fields)} "
            "per-field diagnostics sections; four indicators each (soil gauge bars, weather three-bar panels); "
            "soil context bars + stacked texture bar with farm-median only/no target; separate benchmark and "
            f"target/normal status chips; N/P/K note only in technical details; issues={diag_issues[:5]}"
        ),
    ))
    return checks_out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()
    out_dir = Path(args.out_dir).expanduser().resolve()
    json_path = out_dir / "data" / "dashboard.json"
    checks_path = out_dir / "manifests" / "checks.json"
    html_path = out_dir / "dashboard.html"
    if not json_path.is_file():
        raise SystemExit(f"dashboard.json not found: {json_path}")
    if not checks_path.is_file():
        raise SystemExit(f"checks.json not found: {checks_path}; run build_dashboard.py first")

    before_json_sha = sha256_file(json_path)
    data = json.loads(json_path.read_text(encoding="utf-8"))
    checks = json.loads(checks_path.read_text(encoding="utf-8"))

    aerial, aerial_verification = load_aerial_context(out_dir, data)
    html_text = build_html(data, checks, aerial=aerial)
    html_bytes = html_text.encode("utf-8")
    html_path.write_text(html_text, encoding="utf-8")

    render_results = render_checks(
        data, checks, html_text, html_path, html_bytes, json_path, before_json_sha,
        aerial=aerial,
    )
    after_json_sha = sha256_file(json_path)

    base_checks = [
        c for c in (checks.get("checks") or [])
        if not str(c.get("name", "")).startswith("render_")
    ]
    all_checks = base_checks + render_results
    render_sha = sha256_file(html_path)
    checks["checks"] = all_checks
    checks["all_passed"] = all(bool(c.get("passed")) for c in all_checks)
    checks["dashboard_html_path"] = str(html_path)
    checks["dashboard_html_bytes"] = len(html_bytes)
    checks["dashboard_html_sha256"] = render_sha
    checks["aerial_context"] = aerial_verification
    checks["render"] = {
        "generated_utc": utc_now_iso(),
        "renderer": "scripts/render_dashboard.py",
        "html_path": str(html_path),
        "html_bytes": len(html_bytes),
        "html_sha256": render_sha,
        "dashboard_json_sha256_before": before_json_sha,
        "dashboard_json_sha256_after": after_json_sha,
        "checks": render_results,
        "all_passed": all(bool(c.get("passed")) for c in render_results),
    }
    checks_path.write_text(json.dumps(checks, indent=2) + "\n", encoding="utf-8")

    print(f"wrote {html_path} ({len(html_bytes)} bytes)")
    print(f"updated {checks_path}")
    failed = [c for c in render_results if not c["passed"]]
    if failed:
        for check in failed:
            print(f"RENDER CHECK FAILED: {check['name']}: {check['detail']}", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
