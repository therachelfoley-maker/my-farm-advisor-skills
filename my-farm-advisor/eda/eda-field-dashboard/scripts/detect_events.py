#!/usr/bin/env python3
"""Detect weather and NDVI events for each field-year, with evidence strings.

Reads only the curated inputs under ``<example>/inputs/<field>/<year>/`` and
writes two tables under ``<example>/output/tables/``:

    events_<field>.csv        one row per annotated event
    year_summary_<field>.csv  one row per field-year with season totals

Thresholds (all documented in GUIDE.md):

  heat           Tmax >= 30 C, at least 3 consecutive days
  extreme heat   Tmax >= 35 C, every occurrence
  cool           Tmin <= 10 C, at least 3 consecutive days
  chilling       Tmin <= 4 C, at least 3 consecutive days
  frost          Tmin <= 0 C, every occurrence (single days included)
  heavy rain     PRECTOTCORR >= 25 mm/day, every occurrence
  extreme rain   PRECTOTCORR >= 50 mm/day, every occurrence
  dry spell      ETCCDI CDD: >= 14 consecutive days with < 1 mm/day
  local dry      >= 14 consecutive days with < 2 mm/day (secondary flag)
  NDVI green-up  first retained NDVI >= base + 0.20 * (peak - base)
  NDVI senescence first retained NDVI after peak <= peak - 0.30 * (peak - base)
  NDVI peak      maximum retained NDVI

Usage:
    python3 scripts/detect_events.py --field osm-1499317763
"""

from __future__ import annotations

import argparse
import csv
import json
import os
from datetime import date

SKILL_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DEFAULT_EXAMPLE = os.path.join(SKILL_ROOT, "examples", "assignment-3")

HEAT_C = 30.0
HEAT_EXTREME_C = 35.0
COOL_C = 10.0
CHILL_C = 4.0
FROST_C = 0.0
MIN_RUN_DAYS = 3
HEAVY_MM = 25.0
EXTREME_MM = 50.0
DRY_MM = 1.0          # ETCCDI CDD parameter
DRY_LOCAL_MM = 2.0    # secondary agronomic flag
DRY_DAYS = 14
NDVI_UP_FRAC = 0.20
NDVI_DOWN_FRAC = 0.30
GAP_WARN_DAYS = 30

EVENT_FIELDS = ["field_id", "year", "event_type", "start", "end", "days",
                "metric", "value", "threshold", "unit", "confidence", "evidence"]


def d(s):
    return date.fromisoformat(s)


def runs(dates):
    """Group sorted dates into consecutive runs -> [(start, end, days)]."""
    out, start, prev = [], None, None
    for cur in dates:
        if start is None:
            start = prev = cur
            continue
        if (cur - prev).days == 1:
            prev = cur
            continue
        out.append((start, prev, (prev - start).days + 1))
        start = prev = cur
    if start is not None:
        out.append((start, prev, (prev - start).days + 1))
    return out


def detect_weather(rows, field, year):
    events = []
    dates = [d(r["date"]) for r in rows]
    tmax = [float(r["T2M_MAX_C"]) for r in rows]
    tmin = [float(r["T2M_MIN_C"]) for r in rows]
    prec = [float(r["PRECTOTCORR_mm"]) for r in rows]
    by_date = {d(r["date"]): r for r in rows}

    def add(event_type, start, end, days, metric, value, threshold, unit,
            confidence, evidence):
        events.append({
            "field_id": field, "year": year, "event_type": event_type,
            "start": start.isoformat(), "end": end.isoformat(), "days": days,
            "metric": metric, "value": value, "threshold": threshold,
            "unit": unit, "confidence": confidence, "evidence": evidence,
        })

    # --- heat -------------------------------------------------------------
    hot_dates = [dt for dt, t in zip(dates, tmax) if t >= HEAT_C]
    for a, b, n in runs(hot_dates):
        if n < MIN_RUN_DAYS:
            continue
        window = [t for dt, t in zip(dates, tmax) if a <= dt <= b]
        peak = max(window)
        peak_dt = [dt for dt, t in zip(dates, tmax) if a <= dt <= b and t == peak][0]
        add("heat", a, b, n, "T2M_MAX", round(peak, 1), HEAT_C, "degC", "high",
            f"Tmax >= {HEAT_C:.0f} C for {n} consecutive days; peak {peak:.1f} C "
            f"on {peak_dt.isoformat()}")

    # --- extreme heat (every occurrence, grouped) --------------------------
    xhot = [dt for dt, t in zip(dates, tmax) if t >= HEAT_EXTREME_C]
    for a, b, n in runs(xhot):
        window = [t for dt, t in zip(dates, tmax) if a <= dt <= b]
        peak = max(window)
        add("extreme_heat", a, b, n, "T2M_MAX", round(peak, 1), HEAT_EXTREME_C,
            "degC", "high",
            f"Tmax >= {HEAT_EXTREME_C:.0f} C for {n} day{'s' if n > 1 else ''}; "
            f"peak {peak:.1f} C")

    # --- cool / chilling --------------------------------------------------
    for event_type, thr in (("cool", COOL_C), ("chilling", CHILL_C)):
        cold = [dt for dt, t in zip(dates, tmin) if t <= thr]
        for a, b, n in runs(cold):
            if n < MIN_RUN_DAYS:
                continue
            window = [t for dt, t in zip(dates, tmin) if a <= dt <= b]
            low = min(window)
            add(event_type, a, b, n, "T2M_MIN", round(low, 1), thr, "degC", "high",
                f"Tmin <= {thr:.0f} C for {n} consecutive days; minimum {low:.1f} C")

    # --- frost (every occurrence, single days included) -------------------
    frost = [dt for dt, t in zip(dates, tmin) if t <= FROST_C]
    for a, b, n in runs(frost):
        window = [t for dt, t in zip(dates, tmin) if a <= dt <= b]
        low = min(window)
        add("frost", a, b, n, "T2M_MIN", round(low, 1), FROST_C, "degC",
            "high" if n == 1 else "high",
            f"Tmin <= 0 C for {n} day{'s' if n > 1 else ''}; minimum {low:.1f} C")

    # --- heavy rain -------------------------------------------------------
    for dt, p in zip(dates, prec):
        if p >= EXTREME_MM:
            add("extreme_rain", dt, dt, 1, "PRECTOTCORR", round(p, 1), EXTREME_MM,
                "mm", "medium",
                f"{p:.1f} mm in one day (grid-cell); >= {EXTREME_MM:.0f} mm extreme threshold")
        elif p >= HEAVY_MM:
            add("heavy_rain", dt, dt, 1, "PRECTOTCORR", round(p, 1), HEAVY_MM,
                "mm", "medium",
                f"{p:.1f} mm in one day (grid-cell); >= {HEAVY_MM:.0f} mm heavy threshold")

    # --- dry spells -------------------------------------------------------
    cdd_max = (0, None, None, 0.0)
    for thr, event_type in ((DRY_MM, "dry_spell"), (DRY_LOCAL_MM, "dry_spell_local")):
        dry = [dt for dt, p in zip(dates, prec) if p < thr]
        longest = (0, None, None)
        for a, b, n in runs(dry):
            if n > longest[0]:
                longest = (n, a, b)
        if thr == DRY_MM:
            n, a, b = longest
            total = sum(p for dt, p in zip(dates, prec) if a and a <= dt <= b)
            cdd_max = (n, a, b, total)
        if longest[0] >= DRY_DAYS:
            n, a, b = longest
            total = sum(p for dt, p in zip(dates, prec) if a <= dt <= b)
            add(event_type, a, b, n, "PRECTOTCORR_sum", round(total, 1), thr, "mm",
                "high",
                f"{n} consecutive days with < {thr:g} mm/day; {total:.1f} mm total "
                f"({'ETCCDI CDD' if thr == DRY_MM else 'local agronomic flag'})")

    summary = {
        "tmax_max": round(max(tmax), 1),
        "tmin_min": round(min(tmin), 1),
        "hot30_days": sum(1 for t in tmax if t >= HEAT_C),
        "hot32_days": sum(1 for t in tmax if t >= 32),
        "hot35_days": sum(1 for t in tmax if t >= HEAT_EXTREME_C),
        "cool10_days": sum(1 for t in tmin if t <= COOL_C),
        "cool4_days": sum(1 for t in tmin if t <= CHILL_C),
        "frost_days": sum(1 for t in tmin if t <= FROST_C),
        "heavy25_days": sum(1 for p in prec if p >= HEAVY_MM),
        "heavy50_days": sum(1 for p in prec if p >= EXTREME_MM),
        "cdd_max_run": cdd_max[0],
        "cdd_max_start": cdd_max[1].isoformat() if cdd_max[1] else "",
        "cdd_max_end": cdd_max[2].isoformat() if cdd_max[2] else "",
        "cdd_max_total_mm": round(cdd_max[3], 1),
        "precip_mm": round(sum(prec), 1),
        "gdd_uncapped": float(rows[-1]["cum_gdd_base10"]),
        "gdd_capped": float(rows[-1]["cum_gdd_capped_base10"]),
    }
    return events, summary


def detect_ndvi(rows, field, year):
    """Amplitude-relative phenology with sensor-outlier protection.

    A single cross-sensor observation can sit far above the rest of the series
    (2025: Landsat 0.85 vs Sentinel 0.61). Using the raw maximum as the peak
    would then place "senescence" a few days after that scene. Instead the
    threshold baseline uses the mean of the two highest retained values, which
    damps a lone outlier; the raw maximum is still reported.
    """
    events = []
    kept = [r for r in rows if r["retained"] == "yes"]
    kept.sort(key=lambda r: r["date"])
    if len(kept) < 2:
        return events, {}

    def add(event_type, dt, metric, value, threshold, confidence, evidence):
        events.append({
            "field_id": field, "year": year, "event_type": event_type,
            "start": dt.isoformat(), "end": dt.isoformat(), "days": 1,
            "metric": metric, "value": value, "threshold": threshold,
            "unit": "NDVI", "confidence": confidence, "evidence": evidence,
        })

    vals = [(d(r["date"]), float(r["ndvi_mean"]), r) for r in kept]
    early = [v for v in vals if v[0] < date(year, 6, 15)]
    base = min(v[1] for v in (early or vals))
    base_idx = next(i for i, v in enumerate(vals) if v[1] == base)

    ranked = sorted(vals, key=lambda v: v[1], reverse=True)
    top = ranked[:2]
    peak_ref = sum(v[1] for v in top) / len(top)
    peak_dt, peak_val, peak_rec = top[0]
    amp = peak_ref - base
    up_thr = base + NDVI_UP_FRAC * amp
    down_thr = peak_ref - NDVI_DOWN_FRAC * amp

    def bracket(idx):
        """Gap and sensor change for the crossing at vals[idx]."""
        cur = vals[idx]
        prev = vals[idx - 1] if idx > 0 else None
        gap = (cur[0] - prev[0]).days if prev else None
        mixed = bool(prev) and prev[2]["sensor"] != cur[2]["sensor"]
        if gap is not None and gap <= 14 and not mixed:
            conf = "high"
        elif gap is not None and gap <= 30 and not mixed:
            conf = "medium"
        elif gap is not None and gap <= 14:
            conf = "medium"
        else:
            conf = "low"
        note = f"bracketed {gap} d" if gap is not None else "first scene"
        if mixed:
            note += f", sensor change {prev[2]['sensor']}->{cur[2]['sensor']}"
        return conf, note

    add("ndvi_peak", peak_dt, "ndvi", round(peak_val, 3), round(peak_ref, 3), "high",
        f"observed peak NDVI {peak_val:.2f} on {peak_dt.isoformat()} "
        f"({peak_rec['sensor']}, {peak_rec['platform']}); threshold baseline "
        f"{peak_ref:.2f} = mean of two highest values")

    # Green-up: first rise above the threshold AFTER the seasonal minimum.
    green = next(((i, v) for i, v in enumerate(vals)
                  if i > base_idx and v[1] >= up_thr), None)
    if green:
        i, (gdt, gval, grec) = green
        conf, note = bracket(i)
        add("ndvi_greenup", gdt, "ndvi", round(gval, 3), round(up_thr, 3), conf,
            f"first NDVI after the seasonal minimum >= {up_thr:.2f} "
            f"(base {base:.2f} + {NDVI_UP_FRAC:.0%} of {amp:.2f} amplitude); "
            f"{gval:.2f} on {gdt.isoformat()} ({grec['sensor']}); {note}")

    # Senescence: at least 21 d after the peak, below threshold, and sustained
    # by the next scene (or it is the final scene of the season).
    peak_idx = next(i for i, v in enumerate(vals) if v[0] == peak_dt and v[1] == peak_val)
    sen = None
    for i in range(peak_idx + 1, len(vals)):
        dt, val, _ = vals[i]
        if (dt - peak_dt).days < 21 or val > down_thr:
            continue
        confirmed = i == len(vals) - 1 or vals[i + 1][1] <= down_thr
        if confirmed:
            sen = (i, vals[i])
            break
    if sen:
        i, (sdt, sval, srec) = sen
        conf, note = bracket(i)
        if i == len(vals) - 1:
            conf = "low"
            note += ", final scene of season"
        if srec["sensor"] != peak_rec["sensor"]:
            note += f", peak sensor {peak_rec['sensor']} vs {srec['sensor']}"
        add("ndvi_senescence", sdt, "ndvi", round(sval, 3), round(down_thr, 3), conf,
            f"first sustained NDVI after peak <= {down_thr:.2f} "
            f"(baseline {peak_ref:.2f} - {NDVI_DOWN_FRAC:.0%} of {amp:.2f}); "
            f"{sval:.2f} on {sdt.isoformat()} ({srec['sensor']}); {note}")

    # Fixed-threshold crossings, reported for transparency.
    gfix = next((v for v in vals if v[1] >= 0.30), None)
    if gfix:
        add("ndvi_greenup_fixed", gfix[0], "ndvi", round(gfix[1], 3), 0.30, "high",
            f"first NDVI >= 0.30 (fixed threshold) was {gfix[1]:.2f} on "
            f"{gfix[0].isoformat()} ({gfix[2]['sensor']})")
    sfix = next((v for v in vals if v[0] > peak_dt and v[1] <= 0.50), None)
    if sfix:
        add("ndvi_senescence_fixed", sfix[0], "ndvi", round(sfix[1], 3), 0.50,
            "high",
            f"first NDVI after peak <= 0.50 (fixed threshold) was {sfix[1]:.2f} on "
            f"{sfix[0].isoformat()} ({sfix[2]['sensor']})")

    # Longest gap, annotated as an uncertainty event.
    gaps = [((vals[i + 1][0] - vals[i][0]).days, vals[i], vals[i + 1])
            for i in range(len(vals) - 1)]
    gmax, gprev, gnext = max(gaps, key=lambda g: g[0])
    if gmax > GAP_WARN_DAYS:
        add("ndvi_gap", gprev[0], "gap_days", gmax, GAP_WARN_DAYS, "n/a",
            f"{gmax} d without a retained scene ({gprev[0].isoformat()} to "
            f"{gnext[0].isoformat()}); events inside this window are bracketed, "
            f"not observed")

    cross = []
    for i, a in enumerate(vals):
        for b in vals[i + 1:]:
            if (b[0] - a[0]).days > 5:
                break
            if a[2]["sensor"] != b[2]["sensor"]:
                cross.append(abs(a[1] - b[1]))
    return events, {
        "ndvi_base": round(base, 3),
        "ndvi_peak": round(peak_val, 3),
        "ndvi_peak_date": peak_dt.isoformat(),
        "ndvi_peak_ref": round(peak_ref, 3),
        "ndvi_peak_sensor": peak_rec["sensor"],
        "ndvi_amplitude": round(amp, 3),
        "ndvi_greenup_thr": round(up_thr, 3),
        "ndvi_senescence_thr": round(down_thr, 3),
        "ndvi_max_gap": gmax,
        "ndvi_max_gap_start": gprev[0].isoformat(),
        "ndvi_max_gap_end": gnext[0].isoformat(),
        "cross_sensor_max_delta": round(max(cross), 2) if cross else "",
        "cross_sensor_median_delta":
            round(sorted(cross)[len(cross) // 2], 2) if cross else "",
    }


def load_year(example, field, year):
    base = os.path.join(example, "inputs", field, str(year))
    meta = json.load(open(os.path.join(base, "field_year.json")))
    cdl = list(csv.DictReader(open(os.path.join(base, f"cdl_{year}_{field}.csv"))))
    ndvi = list(csv.DictReader(open(os.path.join(base, f"ndvi_seasonal_{year}.csv"))))
    weather = list(csv.DictReader(open(os.path.join(base, f"weather_seasonal_{year}.csv"))))
    return meta, cdl, ndvi, weather


def usable(meta, summary):
    kept = meta["ndvi_scenes_kept"]
    flags = []
    ok = True
    if kept < 6:
        ok = False
        flags.append(f"only {kept} retained NDVI scenes")
    if meta["weather_days"] != meta["weather_expected_days"]:
        ok = False
        flags.append(f"{meta['weather_days']}/{meta['weather_expected_days']} weather days")
    if meta["crop_pct"] < 80:
        flags.append(f"CDL purity {meta['crop_pct']:.1f}% (<80%)")
    if summary.get("ndvi_max_gap", 0) > 40:
        flags.append(f"NDVI gap {summary['ndvi_max_gap']} d (>40 d)")
    if summary.get("cross_sensor_max_delta", "") != "" and \
            float(summary["cross_sensor_max_delta"]) >= 0.20:
        flags.append(f"cross-sensor NDVI offset {summary['cross_sensor_max_delta']:.2f}")
    if summary.get("hot35_days", 0) == 0:
        flags.append("no day >= 35 C")
    if summary.get("cdd_max_run", 0) < DRY_DAYS:
        flags.append(f"no ETCCDI dry spell (max CDD {summary['cdd_max_run']} d)")
    return "yes" if ok else "no", "; ".join(flags)


SUMMARY_FIELDS = [
    "field_id", "year", "crop_name", "crop_pct", "area_acres", "usable", "flags",
    "season_days", "gdd_uncapped", "gdd_capped", "gdd_cap_delta", "precip_mm",
    "tmax_max", "tmin_min", "hot30_days", "hot32_days", "hot35_days",
    "cool10_days", "cool4_days", "frost_days", "heavy25_days", "heavy50_days",
    "cdd_max_run", "cdd_max_start", "cdd_max_end", "cdd_max_total_mm",
    "ndvi_scenes_raw", "ndvi_scenes_kept", "ndvi_sentinel_kept",
    "ndvi_landsat_kept", "ndvi_max_gap", "ndvi_max_gap_start",
    "ndvi_max_gap_end", "cross_sensor_max_delta", "cross_sensor_median_delta",
    "ndvi_base", "ndvi_peak", "ndvi_peak_date", "ndvi_peak_ref",
    "ndvi_peak_sensor", "ndvi_amplitude", "ndvi_greenup_thr",
    "ndvi_senescence_thr",
]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--field", default="osm-1499317763")
    ap.add_argument("--example", default=DEFAULT_EXAMPLE)
    args = ap.parse_args()

    inputs = os.path.join(args.example, "inputs", args.field)
    if not os.path.isdir(inputs):
        raise SystemExit(f"no inputs for {args.field} under {inputs}")
    years = sorted(int(y) for y in os.listdir(inputs)
                   if y.isdigit() and
                   os.path.exists(os.path.join(inputs, y, "field_year.json")))

    all_events, summaries = [], []
    for year in years:
        meta, cdl, ndvi, weather = load_year(args.example, args.field, year)
        wx_events, wx_sum = detect_weather(weather, args.field, year)
        nd_events, nd_sum = detect_ndvi(ndvi, args.field, year)
        merged = {**wx_sum, **nd_sum}
        usable_flag, flags = usable(meta, merged)
        row = {
            "field_id": args.field,
            "year": year,
            "crop_name": meta["crop_name"],
            "crop_pct": meta["crop_pct"],
            "area_acres": meta["area_acres"],
            "usable": usable_flag,
            "flags": flags,
            "season_days": meta["weather_days"],
            "gdd_uncapped": wx_sum["gdd_uncapped"],
            "gdd_capped": wx_sum["gdd_capped"],
            "gdd_cap_delta": round(wx_sum["gdd_uncapped"] - wx_sum["gdd_capped"], 1),
            **{k: v for k, v in merged.items() if k not in ("gdd_uncapped", "gdd_capped")},
            "ndvi_scenes_raw": meta["ndvi_scenes_raw"],
            "ndvi_scenes_kept": meta["ndvi_scenes_kept"],
            "ndvi_sentinel_kept": meta["ndvi_sentinel_kept"],
            "ndvi_landsat_kept": meta["ndvi_landsat_kept"],
        }
        summaries.append({k: row.get(k, "") for k in SUMMARY_FIELDS})
        all_events.extend(wx_events + nd_events)
        print(f"{year}: {len(wx_events) + len(nd_events)} events | usable={usable_flag} "
              f"| {flags or 'no flags'}")

    out_dir = os.path.join(args.example, "output", "tables")
    os.makedirs(out_dir, exist_ok=True)

    all_events.sort(key=lambda e: (e["year"], e["start"], e["event_type"]))
    ev_path = os.path.join(out_dir, f"events_{args.field}.csv")
    with open(ev_path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=EVENT_FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(all_events)

    sum_path = os.path.join(out_dir, f"year_summary_{args.field}.csv")
    with open(sum_path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=SUMMARY_FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(summaries)

    print(f"wrote {ev_path} ({len(all_events)} rows)")
    print(f"wrote {sum_path} ({len(summaries)} rows)")


if __name__ == "__main__":
    main()
