# Local Instructions

## Purpose

This folder owns the single-field, multi-year seasonal dashboard workflow:

1. input publishing from the runtime,
2. event detection,
3. one four-panel PNG+PDF per usable year,
4. a multi-year HTML index.

## Safe edit scope

Edits stay in this folder and its children unless the user explicitly asks for a
broader skill change. Do not change the parent `SKILL.md`, sibling EDA workflows
or root policy from a subskill task.

## Read nearby docs first

Read `GUIDE.md` first; it holds the threshold table and season reasoning. Reuse
the season definition and CDL vocabulary from `../eda-field-level/GUIDE.md`
rather than inventing new ones.

## Runtime rule

Never commit raw boundaries, weather tables, CDL tables or rasters. The runtime
lives under `$DATA_PIPELINE_DATA_ROOT`; `scripts/build_inputs.py` is the only
path from the runtime into this repository. It must stay deterministic:
rerunning it reproduces the committed inputs byte for byte.

## Script boundaries

| Script | May import | Must not |
| --- | --- | --- |
| `build_inputs.py` | geopandas, rasterio, numpy (runtime venv) | write outside `--out/inputs` |
| `detect_events.py` | standard library | read the runtime or raster files |
| `render_year_panels.py` | matplotlib (runtime venv), standard library | read the runtime; recompute event rules |
| `render_dashboard.py` | standard library | import matplotlib/pandas/rasterio; fetch the network |

`render_year_panels.py` is the **only** script allowed to import matplotlib.
`detect_events.py` owns the thresholds; the figure script must draw what the
event table says instead of re-deriving events.

## Input and output rules

- Committed inputs go under `examples/<assignment>/inputs/<field>/<year>/` and
  stay small (a few hundred rows per year).
- Generated output goes under `examples/<assignment>/output/` only:
  `figures/`, `tables/`, `dashboard.html`.
- Do not add PNG/PDF/tables anywhere else in the skill tree.
- If a raw payload would exceed the size budget, keep it in the runtime and
  commit only the derived inputs.

## Figure gate

Every regenerated figure is vision-reviewed before it is called done:

- no empty or half-covered panel; sparse areas carry a number in the caption;
- annotations legible at README size and not clipped by an axis edge;
- weather bands align with the plotted lines;
- numbers match `output/tables/year_summary_<field>.csv`.

## Local validation

```bash
cd my-farm-advisor/eda/eda-field-dashboard
python3 scripts/detect_events.py --field osm-1499317763
python3 scripts/render_dashboard.py --field osm-1499317763
```

Then run the validation block in `GUIDE.md` and open the three newest PNGs.
Finally rerun `scripts/build_inputs.py` and confirm `git status` shows no input
churn.

## Local-delta-only reminder

This nested AGENTS.md records only instructions that differ from the parent or
root files. Root-wide asset, vendor and validation policy lives in
`../../../AGENTS.md`; figure-quality policy lives in `CONTRIBUTING.md`.
