#!/usr/bin/env python3
"""Render one four-panel seasonal figure per usable field-year.

Panels, all on a shared April 1 - September 30 date axis:

  1. NDVI by sensor, with amplitude-relative green-up / peak / senescence
  2. daily precipitation, with heavy and extreme rain marked
  3. daily Tmin / Tmax, with heat and frost runs shaded
  4. cumulative GDD, uncapped and capped variants

Annotations come from ``output/tables/events_<field>.csv`` so the figure and the
event table cannot disagree.

Requires matplotlib (runtime venv). Reads only curated inputs and event tables.

Usage:
    "$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
        scripts/render_year_panels.py --field osm-1499317763
"""

from __future__ import annotations

import argparse
import csv
import json
import os
from datetime import date

SKILL_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DEFAULT_EXAMPLE = os.path.join(SKILL_ROOT, "examples", "assignment-3")

INK = "#1f2933"
GREY = "#6b7684"
RULE = "#d8dee6"
BLUE = "#2b5d9e"
ORANGE = "#c47f17"
RED = "#b23b2e"
DARK_RED = "#7a1f16"
GREEN = "#2f7d4f"
BROWN = "#8a5a2b"

SENSOR_STYLE = {
    "sentinel": dict(color=BLUE, marker="o", label="Sentinel-2"),
    "landsat": dict(color=ORANGE, marker="^", label="Landsat"),
}


def load(example, field, year):
    base = os.path.join(example, "inputs", field, str(year))
    meta = json.load(open(os.path.join(base, "field_year.json")))
    ndvi = list(csv.DictReader(open(os.path.join(base, f"ndvi_seasonal_{year}.csv"))))
    wx = list(csv.DictReader(open(os.path.join(base, f"weather_seasonal_{year}.csv"))))
    ev_path = os.path.join(example, "output", "tables", f"events_{field}.csv")
    events = list(csv.DictReader(open(ev_path))) if os.path.exists(ev_path) else []
    events = [e for e in events if int(e["year"]) == year]
    return meta, ndvi, wx, events


def pick(events, etype):
    return [e for e in events if e["event_type"] == etype]


def note(ax, x, y, text, color, offset=(0, 12), ha="center", va="bottom"):
    ax.annotate(
        text, xy=(x, y), xytext=offset, textcoords="offset points",
        fontsize=7.0, color=color, ha=ha, va=va, annotation_clip=False,
        bbox=dict(boxstyle="round,pad=0.24", fc="white", ec=color, lw=0.6, alpha=0.92),
        arrowprops=dict(arrowstyle="-", color=color, lw=0.6, shrinkA=0, shrinkB=3),
    )


def render(example, field, year, out_dir):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch

    meta, ndvi, wx, events = load(example, field, year)
    dates = [date.fromisoformat(r["date"]) for r in wx]
    tmax = [float(r["T2M_MAX_C"]) for r in wx]
    tmin = [float(r["T2M_MIN_C"]) for r in wx]
    prec = [float(r["PRECTOTCORR_mm"]) for r in wx]
    cum_gdd = [float(r["cum_gdd_base10"]) for r in wx]
    cum_gdd_capped = [float(r["cum_gdd_capped_base10"]) for r in wx]

    kept = sorted((r for r in ndvi if r["retained"] == "yes"), key=lambda r: r["date"])
    dropped = [r for r in ndvi if r["retained"] != "yes"]

    fig, axes = plt.subplots(
        4, 1, figsize=(13.0, 12.6), sharex=True,
        gridspec_kw=dict(height_ratios=[3.3, 2.1, 3.0, 2.2], hspace=0.13),
    )
    ax_ndvi, ax_rain, ax_temp, ax_gdd = axes

    x0, x1 = date(year, 4, 1), date(year, 9, 30)
    ax_gdd.set_xlim(x0, x1)
    ax_gdd.xaxis.set_major_locator(mdates.MonthLocator())
    ax_gdd.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
    ax_gdd.xaxis.set_minor_locator(mdates.DayLocator(bymonthday=(1, 15)))

    for ax in axes:
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.grid(True, axis="y", alpha=0.25, lw=0.6)
        ax.tick_params(axis="both", labelsize=8, colors=INK)

    # ---------------------------------------------------------------- NDVI ---
    ax = ax_ndvi
    vals = [(date.fromisoformat(r["date"]), float(r["ndvi_mean"]), r) for r in kept]

    for a, b in zip(vals, vals[1:]):
        mixed = a[2]["sensor"] != b[2]["sensor"]
        ax.plot([a[0], b[0]], [a[1], b[1]],
                color=GREY if mixed else BLUE,
                ls=(0, (1, 2)) if mixed else "-",
                lw=1.0 if mixed else 1.4, alpha=0.55, zorder=1)

    for sensor, style in SENSOR_STYLE.items():
        pts = [(v[0], v[1]) for v in vals if v[2]["sensor"] == sensor]
        if pts:
            ax.scatter([p[0] for p in pts], [p[1] for p in pts],
                       s=58, marker=style["marker"], color=style["color"],
                       edgecolor="white", linewidth=1.2, zorder=3,
                       label=style["label"])

    if dropped:
        ax.scatter([date.fromisoformat(r["date"]) for r in dropped],
                   [float(r["ndvi_mean"]) for r in dropped],
                   s=26, marker="x", color=GREY, linewidth=1.0, alpha=0.75, zorder=2,
                   label="dropped scene")

    green = pick(events, "ndvi_greenup")
    peak = pick(events, "ndvi_peak")
    sen = pick(events, "ndvi_senescence")

    if peak:
        thr = float(peak[0]["threshold"])
        ax.axhline(thr, color=ORANGE, lw=0.8, ls=(0, (4, 3)), alpha=0.8)
        ax.text(date(year, 9, 22), thr, f"peak baseline {thr:.2f}", color=ORANGE,
                fontsize=7, va="bottom", ha="right")
    for e, colour, label in ((green[0] if green else None, GREEN, "green-up"),
                             (sen[0] if sen else None, BROWN, "senescence")):
        if not e:
            continue
        y = float(e["threshold"]) if e["threshold"] else float(e["value"])
        ax.axhline(y, color=colour, lw=0.8, ls=(0, (2, 3)), alpha=0.8)
        ax.text(date(year, 4, 3), y, f"{label} {y:.2f}", color=colour,
                fontsize=7, va="bottom", ha="left")

    if green:
        note(ax, date.fromisoformat(green[0]["start"]), float(green[0]["value"]),
             f"green-up\n{green[0]['start'][5:]}\nNDVI {float(green[0]['value']):.2f}",
             GREEN, offset=(0, 14), ha="left")
    if peak:
        note(ax, date.fromisoformat(peak[0]["start"]), float(peak[0]["value"]),
             f"peak {float(peak[0]['value']):.2f}\n{peak[0]['start'][5:]}",
             ORANGE, offset=(0, 12))
    if sen:
        note(ax, date.fromisoformat(sen[0]["start"]), float(sen[0]["value"]),
             f"senescence\n{sen[0]['start'][5:]}\nNDVI {float(sen[0]['value']):.2f}",
             BROWN, offset=(-18, 16), ha="right")

    ax.set_ylabel("NDVI", fontsize=9)
    ax.set_ylim(-0.05, 1.02)
    ax.set_title("Canopy greenness (NDVI, zonal mean inside field)",
                 fontsize=10, fontweight="semibold", loc="left", color=INK)
    ax.legend(loc="upper left", fontsize=7.5, frameon=True, framealpha=0.9,
              edgecolor=RULE, ncol=3, borderpad=0.4)

    # ------------------------------------------------------------ rainfall ---
    ax = ax_rain
    colours = [DARK_RED if p >= 50 else RED if p >= 25 else BLUE for p in prec]
    alphas = [0.95 if p >= 25 else 0.55 for p in prec]
    ax.bar(dates, prec, width=0.8, color=colours, alpha=0.55, linewidth=0)
    for dt, p, c, a in zip(dates, prec, colours, alphas):
        if p >= 25:
            ax.bar([dt], [p], width=0.8, color=c, alpha=a, linewidth=0)

    dry = pick(events, "dry_spell")
    for e in dry:
        ax.axvspan(date.fromisoformat(e["start"]), date.fromisoformat(e["end"]),
                   color=ORANGE, alpha=0.10, lw=0, zorder=0)
        mid = date.fromisoformat(e["start"]) + (
            date.fromisoformat(e["end"]) - date.fromisoformat(e["start"])) / 2
        ax.text(mid, ax.get_ylim()[1] * 0.86, f"CDD {e['days']} d",
                ha="center", va="bottom", fontsize=7, color=BROWN,
                bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=0.75))
    # Secondary agronomic flag (<2 mm) is hatched, and only shown when it is
    # not already covered by an ETCCDI CDD event.
    local = [] if dry else pick(events, "dry_spell_local")
    for e in local:
        ax.axvspan(date.fromisoformat(e["start"]), date.fromisoformat(e["end"]),
                   facecolor="none", hatch="///", edgecolor=BROWN,
                   alpha=0.25, lw=0, zorder=0)
        mid = date.fromisoformat(e["start"]) + (
            date.fromisoformat(e["end"]) - date.fromisoformat(e["start"])) / 2
        ax.text(mid, ax.get_ylim()[1] * 0.86, f"dry {e['days']} d\n<2 mm",
                ha="center", va="bottom", fontsize=6.5, color=BROWN,
                bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=0.75))

    heavy = sorted((e for e in events if e["event_type"] in ("heavy_rain", "extreme_rain")),
                   key=lambda e: float(e["value"]), reverse=True)
    if heavy:
        e = heavy[0]
        note(ax, date.fromisoformat(e["start"]), float(e["value"]),
             f"{float(e['value']):.0f} mm\n{e['start'][5:]}", RED, offset=(0, 8))

    ax.set_ylabel("mm / day", fontsize=9)
    ax.set_ylim(0, max(prec) * 1.32 if prec else 1)
    ax.set_title("Daily precipitation", fontsize=10, fontweight="semibold",
                 loc="left", color=INK)
    ax.legend(handles=[
        Patch(color=BLUE, alpha=0.55, label="< 25 mm"),
        Patch(color=RED, alpha=0.95, label=">= 25 mm heavy"),
        Patch(color=DARK_RED, alpha=0.95, label=">= 50 mm extreme"),
    ], loc="upper left", fontsize=7.5, frameon=True, framealpha=0.9,
        edgecolor=RULE, ncol=3, borderpad=0.4)

    # ----------------------------------------------------------- temperature ---
    ax = ax_temp
    ax.plot(dates, tmax, color=RED, lw=1.1, label="Tmax")
    ax.plot(dates, tmin, color=BLUE, lw=1.1, label="Tmin")

    for e in pick(events, "heat"):
        ax.axvspan(date.fromisoformat(e["start"]), date.fromisoformat(e["end"]),
                   color=RED, alpha=0.10, lw=0, zorder=0)
    for e in pick(events, "frost"):
        ax.axvspan(date.fromisoformat(e["start"]),
                   date.fromisoformat(e["end"]),
                   color=BLUE, alpha=0.16, lw=0, zorder=0)

    for y, colour, style in ((30, RED, (0, (5, 3))), (35, DARK_RED, (0, (1, 2))),
                             (10, BLUE, (0, (5, 3))), (4, BLUE, (0, (1, 2))),
                             (0, "#0b3d6b", "-")):
        ax.axhline(y, color=colour, lw=0.7, ls=style, alpha=0.65)

    heat = pick(events, "heat")
    if heat:
        e = max(heat, key=lambda e: int(e["days"]))
        mid = date.fromisoformat(e["start"]) + (
            date.fromisoformat(e["end"]) - date.fromisoformat(e["start"])) / 2
        note(ax, mid, max(tmax), f"heat {e['days']} d\npeak {float(e['value']):.1f} C",
             RED, offset=(0, 10))
    xh = pick(events, "extreme_heat")
    if xh:
        e = max(xh, key=lambda e: float(e["value"]))
        note(ax, date.fromisoformat(e["start"]), float(e["value"]),
             f"{float(e['value']):.1f} C", DARK_RED, offset=(12, -12), ha="left",
             va="top")
    frost = pick(events, "frost")
    if frost:
        e = min(frost, key=lambda e: float(e["value"]))
        note(ax, date.fromisoformat(e["start"]), float(e["value"]),
             f"frost {float(e['value']):.1f} C", "#0b3d6b",
             offset=(12, 6), ha="left")

    ax.set_ylabel("degrees C", fontsize=9)
    ax.set_ylim(min(min(tmin) - 2.0, -1.5), max(max(tmax), 35.0) + 1.8)
    ax.set_title("Daily temperature  (dashed 30/35 C heat, 10/4 C cool; solid 0 C frost)",
                 fontsize=10, fontweight="semibold", loc="left", color=INK)
    ax.legend(loc="upper left", fontsize=7.5, frameon=True, framealpha=0.9,
              edgecolor=RULE, ncol=2, borderpad=0.4)

    # ------------------------------------------------------------------ GDD ---
    ax = ax_gdd
    ax.plot(dates, cum_gdd, color=ORANGE, lw=2.0, label="uncapped (primary)")
    ax.plot(dates, cum_gdd_capped, color=BROWN, lw=1.3, ls=(0, (5, 3)),
            label="capped: Tmax<=30, Tmin>=10")
    ax.annotate(f"{cum_gdd[-1]:,.0f}", xy=(dates[-1], cum_gdd[-1]),
                xytext=(0, 8), textcoords="offset points",
                color=ORANGE, fontsize=8, fontweight="semibold",
                ha="right", va="bottom", annotation_clip=False)
    ax.annotate(f"{cum_gdd_capped[-1]:,.0f}", xy=(dates[-1], cum_gdd_capped[-1]),
                xytext=(0, -12), textcoords="offset points",
                color=BROWN, fontsize=8, ha="right", va="top",
                annotation_clip=False)
    ax.set_ylabel("GDD, base 10 C\n(degree-days)", fontsize=9)
    ax.set_ylim(0, max(cum_gdd) * 1.12)
    ax.set_title("Cumulative growing degree days", fontsize=10,
                 fontweight="semibold", loc="left", color=INK)
    ax.legend(loc="lower right", fontsize=7.5, frameon=True, framealpha=0.9,
              edgecolor=RULE, borderpad=0.4)
    ax.set_xlabel("Month (shared axis, April 1 - September 30)", fontsize=9)

    for ax in (ax_ndvi, ax_rain, ax_temp):
        plt.setp(ax.get_xticklabels(), visible=False)

    # --------------------------------------------------------------- titles ---
    fig.suptitle(
        f"Field {field} — {year} {meta['crop_name']}",
        x=0.07, y=0.975, ha="left", fontsize=16, fontweight="bold", color=INK,
    )
    fig.text(
        0.07, 0.948,
        f"Apr 1 – Sep 30  ·  CDL {meta['crop_pct']:.1f}% {meta['crop_name']}  ·  "
        f"{meta['gdd_uncapped']:,.0f} GDD °C-days  ·  {meta['precip_mm']:,.0f} mm  ·  "
        f"{meta['ndvi_scenes_kept']} NDVI scenes "
        f"({meta['ndvi_sentinel_kept']} Sentinel-2 / {meta['ndvi_landsat_kept']} Landsat)",
        ha="left", fontsize=9.5, color=GREY,
    )
    fig.text(
        0.07, 0.012,
        "Weather: NASA POWER grid cell (~0.5°), not an on-farm station.  CDL: USDA 30 m modelled label, not ground truth.  "
        "NDVI: field zonal mean; scenes with <500 valid px dropped; Landsat within ±3 d of Sentinel-2 dropped.  "
        "Dotted NDVI segments join different sensors and are acquisition differences, not crop change.",
        ha="left", fontsize=7.0, color=GREY, wrap=True,
    )
    fig.subplots_adjust(left=0.075, right=0.985, top=0.925, bottom=0.075)

    os.makedirs(out_dir, exist_ok=True)
    stem = os.path.join(out_dir, f"{field}_{year}_four_panel")
    fig.savefig(stem + ".png", dpi=200, bbox_inches="tight", facecolor="white")
    fig.savefig(stem + ".pdf", bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"{year}: wrote {stem}.png and .pdf")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--field", default="osm-1499317763")
    ap.add_argument("--example", default=DEFAULT_EXAMPLE)
    ap.add_argument("--years", nargs="+", type=int, default=None)
    ap.add_argument("--all-years", action="store_true",
                    help="render every year present, regardless of the usable flag")
    args = ap.parse_args()

    inputs = os.path.join(args.example, "inputs", args.field)
    if not os.path.isdir(inputs):
        raise SystemExit(f"no inputs for {args.field} under {inputs}")
    years = args.years or sorted(int(y) for y in os.listdir(inputs)
                                 if y.isdigit() and
                                 os.path.exists(os.path.join(inputs, y, "field_year.json")))

    summary_path = os.path.join(args.example, "output", "tables",
                                f"year_summary_{args.field}.csv")
    usable = {}
    if os.path.exists(summary_path):
        usable = {int(r["year"]): r["usable"]
                  for r in csv.DictReader(open(summary_path))}

    out_dir = os.path.join(args.example, "output", "figures")
    rendered = 0
    for year in years:
        if not args.all_years and usable and usable.get(year) == "no":
            print(f"{year}: skipped (usable=no)")
            continue
        render(args.example, args.field, year, out_dir)
        rendered += 1
    print(f"rendered {rendered} of {len(years)} field-years")


if __name__ == "__main__":
    main()
