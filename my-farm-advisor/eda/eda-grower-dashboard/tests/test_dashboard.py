"""Integration tests for the grower historical dashboard skill.

Run after building and rendering the runtime output:

    export DATA_PIPELINE_DATA_ROOT=/path/to/workspace/local-runtime
    "$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" scripts/build_dashboard.py \
      --data-root "$DATA_PIPELINE_DATA_ROOT" \
      --out-dir /path/to/workspace/final-project-output/ia-grower
    python3 scripts/render_dashboard.py \
      --out-dir /path/to/workspace/final-project-output/ia-grower
    "$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" -m unittest discover -s tests -v

The output directory defaults to ``<repo>/final-project-output/ia-grower``
(resolved relative to this skill's repository location) and can be overridden
with ``DASHBOARD_OUT_DIR``.
"""

from __future__ import annotations

import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = SKILL_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

REPO_ROOT = SKILL_ROOT.parents[2]
OUT_DIR = Path(
    os.environ.get(
        "DASHBOARD_OUT_DIR",
        str(REPO_ROOT / "final-project-output" / "ia-grower"),
    )
)
HTML_PATH = OUT_DIR / "dashboard.html"
JSON_PATH = OUT_DIR / "data" / "dashboard.json"
AERIAL_PATH = OUT_DIR / "data" / "aerial_context.json"
CHECKS_PATH = OUT_DIR / "manifests" / "checks.json"
TEST_DIR = SKILL_ROOT / "tests"

AERIAL_USAGE_NOTE = (
    "Dated landscape context only — not evidence of yield, not a cause of "
    "greenness differences and not a spray restriction."
)
AERIAL_ATTRIBUTION = "Imagery: USDA Farm Service Agency, National Agriculture Imagery Program (NAIP)."
EXPECTED_NAIP_DATES = {
    "ia-r1": ["2025-08-13"],
    "ia-r2": ["2025-08-13", "2025-09-08"],
    "ia-r3": ["2025-08-13"],
    "ia-r4": ["2025-08-13", "2025-09-08"],
    "ia-r5": ["2025-08-13"],
    "ia-r6": ["2025-08-13"],
    "ia-r7": ["2025-08-13"],
    "osm-1360316041": ["2025-09-08"],
    "osm-1360330526": ["2025-09-08"],
    "osm-1360336640": ["2025-09-08"],
}
BASE64_DATA_URI_RE = re.compile(r"data:image/[A-Za-z0-9.+-]+;base64,[A-Za-z0-9+/=]+")

FORBIDDEN_TOKENS = ("PGD", "Persistent Greenness Deviation", "final-project/trial")
FORBIDDEN_LEGACY_KEYS = (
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
ELIGIBLE = ["ia-r1", "ia-r2", "ia-r3", "ia-r5", "ia-r7", "osm-1360316041"]
SUPPRESSED = ["ia-r4", "ia-r6", "osm-1360330526", "osm-1360336640"]
EXPECTED_MEDIANS = {
    "ia-r1": -0.1461,
    "ia-r2": -0.0404,
    "ia-r3": -0.0897,
    "ia-r5": -0.1585,
    "ia-r7": -0.1124,
    "osm-1360316041": -0.0875,
}
EXPECTED_PAIRS = {
    "ia-r1": 5,
    "ia-r2": 4,
    "ia-r3": 4,
    "ia-r5": 5,
    "ia-r7": 5,
    "osm-1360316041": 4,
}
EXPECTED_HIGHER_LOWER = {
    "ia-r1": (0, 5),
    "ia-r2": (1, 3),
    "ia-r3": (0, 4),
    "ia-r5": (1, 4),
    "ia-r7": (0, 5),
    "osm-1360316041": (0, 4),
}
CROP_YEARS = [2021, 2022, 2023, 2024, 2025]
EXPECTED_SURFACE_INDICATORS = {
    "ia-r1": (7.04, 6.85),
    "ia-r2": (4.63, 6.71),
    "ia-r3": (6.68, 6.86),
    "ia-r4": (4.79, 6.69),
    "ia-r5": (5.97, 6.75),
    "ia-r6": (6.17, 6.58),
    "ia-r7": (6.94, 6.82),
    "osm-1360316041": (4.54, 6.45),
    "osm-1360330526": (17.54, 7.16),
    "osm-1360336640": (6.50, 6.56),
}
EXPECTED_DIAGNOSTIC_IDS = [
    "surface_organic_matter_pct",
    "surface_ph_water",
    "weather_precip_mm",
    "weather_gdd_base10",
]
SOIL_CONTEXT_IDS = [
    "soil_cec7",
    "soil_awc",
    "soil_clay_pct",
    "soil_sand_pct",
    "soil_silt_pct",
    "soil_bulk_density_g_cm3",
    "soil_ksat_cm_hr",
]
SOIL_TEXTURE_IDS = ["soil_clay_pct", "soil_sand_pct", "soil_silt_pct"]
EXPECTED_CONTEXT_SOURCE_COLUMNS = {
    "soil_cec7": "cec7_r",
    "soil_awc": "awc_r",
    "soil_clay_pct": "claytotal_r",
    "soil_sand_pct": "sandtotal_r",
    "soil_silt_pct": "silttotal_r",
    "soil_bulk_density_g_cm3": "dbthirdbar_r",
    "soil_ksat_cm_hr": "ksat_cm_hr",
}
EXPECTED_CROP_SEQUENCES = {
    "ia-r1": ["Soybeans", "Corn", "Soybeans", "Corn", "Soybeans"],
    "ia-r2": ["Soybeans", "Corn", "Soybeans", "Corn", "Soybeans"],
    "ia-r3": ["Soybeans", "Corn", "Soybeans", "Corn", "Soybeans"],
    "ia-r4": ["Soybeans", "Corn", "Soybeans", "Corn", "Soybeans"],
    "ia-r5": ["Corn", "Soybeans", "Corn", "Soybeans", "Corn"],
    "ia-r6": ["Soybeans", "Corn", "Soybeans", "Corn", "Soybeans"],
    "ia-r7": ["Soybeans", "Corn", "Soybeans", "Corn", "Soybeans"],
    "osm-1360316041": ["Soybeans", "Corn", "Soybeans", "Corn", "Soybeans"],
    "osm-1360330526": ["Corn", "Corn", "Corn", "Corn", "Corn"],
    "osm-1360336640": ["Soybeans", "Corn", "Soybeans", "Corn", "Soybeans"],
}
LIVE_SOIL_FIELDS = ["osm-1360316041", "osm-1360330526", "osm-1360336640"]
EXPECTED_LARGEST_SOIL_MAP_UNIT = {
    "ia-r1": ("408382", "Canisteo", 22.14),
    "ia-r2": ("408382", "Canisteo", 18.59),
    "ia-r3": ("408382", "Canisteo", 27.79),
    "ia-r4": ("408386", "Nicollet", 20.18),
    "ia-r5": ("408386", "Nicollet", 17.86),
    "ia-r6": ("408334", "Webster", 24.57),
    "ia-r7": ("408382", "Canisteo", 26.51),
    "osm-1360316041": ("408344", "Clarion", 32.08),
    "osm-1360330526": ("408382", "Canisteo", 27.13),
    "osm-1360336640": ("408386", "Nicollet", 39.33),
}
EXPECTED_SOIL_LEGEND_DIFFERS = [
    "ia-r2", "ia-r4", "ia-r5", "ia-r6", "osm-1360316041", "osm-1360330526",
]
DRAINAGE_VIEW_LABEL = "SSURGO-reported drainage class for the dominant mapped component"
DRAINAGE_ORDER = [
    "Very poorly drained",
    "Poorly drained",
    "Somewhat poorly drained",
    "Moderately well drained",
    "Well drained",
    "Somewhat excessively drained",
    "Excessively drained",
]
DRAINAGE_PALETTE = {
    "Very poorly drained": "#1F4E79",
    "Poorly drained": "#2F7FBF",
    "Somewhat poorly drained": "#79B8DD",
    "Moderately well drained": "#8FC49A",
    "Well drained": "#D9C96B",
    "Somewhat excessively drained": "#D99A4E",
    "Excessively drained": "#B45F3C",
}
EXPECTED_DRAINAGE_CLASSES = {
    "ia-r1": ["Very poorly drained", "Poorly drained", "Somewhat poorly drained", "Moderately well drained", "Well drained"],
    "ia-r2": ["Very poorly drained", "Poorly drained", "Somewhat poorly drained", "Moderately well drained", "Well drained"],
    "ia-r3": ["Very poorly drained", "Poorly drained", "Somewhat poorly drained", "Moderately well drained", "Well drained"],
    "ia-r4": ["Very poorly drained", "Poorly drained", "Somewhat poorly drained", "Moderately well drained", "Well drained", "Somewhat excessively drained"],
    "ia-r5": ["Very poorly drained", "Poorly drained", "Somewhat poorly drained", "Moderately well drained", "Well drained", "Excessively drained"],
    "ia-r6": ["Very poorly drained", "Poorly drained", "Somewhat poorly drained", "Moderately well drained", "Well drained"],
    "ia-r7": ["Very poorly drained", "Poorly drained", "Somewhat poorly drained", "Moderately well drained", "Well drained"],
    "osm-1360316041": ["Very poorly drained", "Poorly drained", "Somewhat poorly drained", "Moderately well drained", "Well drained"],
    "osm-1360330526": ["Very poorly drained", "Poorly drained", "Somewhat poorly drained", "Moderately well drained"],
    "osm-1360336640": ["Very poorly drained", "Poorly drained", "Somewhat poorly drained", "Moderately well drained", "Well drained"],
}
EXPECTED_2025_GREENNESS_OBSERVATIONS = {
    "ia-r1": (16, 8, 8, 33454, 29015, (14, 16, 16), 0),
    "ia-r2": (13, 5, 8, 19344, 19631, (10, 12, 13), 1),
    "ia-r3": (16, 8, 8, 15900, 17862, (15, 16, 16), 1),
    "ia-r4": (13, 5, 8, 15846, 11135, (12, 12, 13), 1),
    "ia-r5": (16, 8, 8, 13592, 12245, (15, 16, 16), 0),
    "ia-r6": (16, 8, 8, 12410, 11532, (10, 15, 16), 5),
    "ia-r7": (16, 8, 8, 12398, 8687, (15, 16, 16), 0),
    "osm-1360316041": (16, 8, 8, 5968, 2755, (14, 14, 15), 2),
    "osm-1360330526": (13, 5, 8, 3000, 2349, (10, 11, 12), 3),
    "osm-1360336640": (13, 5, 8, 4107, 2252, (10, 10, 11), 3),
}


class _Collector(HTMLParser):
    """Small stdlib HTML scanner for structural assertions."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: list[tuple[str, dict[str, str]]] = []
        self.external_refs: list[tuple[str, str]] = []
        self.classes: dict[str, set[str]] = {}
        self.ids: set[str] = set()
        self.script_srcs: list[str] = []
        self.link_tags: list[str] = []
        self.img_tags: list[str] = []

    def handle_starttag(self, tag, attrs):
        attrs_d = {k: (v if v is not None else "") for k, v in attrs}
        self.tags.append((tag, attrs_d))
        cls = attrs_d.get("class", "")
        if cls:
            for name in cls.split():
                self.classes.setdefault(name, set()).add(attrs_d.get("data-field-id") or attrs_d.get("data-series") or attrs_d.get("data-filter") or attrs_d.get("id") or "?")
        if attrs_d.get("id"):
            self.ids.add(attrs_d["id"])
        for attr in ("src", "href"):
            val = attrs_d.get(attr, "")
            if attr == "src" and val:
                self.script_srcs.append(val) if tag == "script" else None
            if val.startswith("http://") or val.startswith("https://") or val.startswith("//"):
                self.external_refs.append((tag, val))
        if tag == "link":
            self.link_tags.append(str(attrs_d))
        if tag == "img":
            self.img_tags.append(str(attrs_d))


def _strip_base64_data_uris(html_text: str) -> str:
    """Remove base64 image payloads before content guardrail token scans."""
    return BASE64_DATA_URI_RE.sub("data:image/...;base64,[stripped]", html_text)


def _text_svg_geometry_issues(html_text: str) -> list[str]:
    """Approximate text-box overlap / overflow check for every inline SVG."""
    issues: list[str] = []

    def tag(el):
        return el.tag.split("}")[-1]

    for match in re.finditer(r"<svg\b.*?</svg>", html_text, re.S):
        root = ET.fromstring(match.group(0))
        sid = root.attrib.get("id", "?")
        width = float(root.attrib.get("width", "0"))
        height = float(root.attrib.get("height", "0"))
        boxes = []
        for el in root.iter():
            if tag(el) != "text":
                continue
            txt = "".join(el.itertext()).strip()
            if not txt:
                continue
            x = float(el.attrib.get("x", 0))
            y = float(el.attrib.get("y", 0))
            fs = float(el.attrib.get("font-size", 11))
            anchor = el.attrib.get("text-anchor", "start")
            est_w = len(txt) * fs * 0.56
            x0 = x - est_w / 2 if anchor == "middle" else (x - est_w if anchor == "end" else x)
            box = (x0, y - fs * 0.85, x0 + est_w, y + fs * 0.2, txt)
            boxes.append(box)
            if box[0] < -1 or box[2] > width + 1 or box[1] < -1 or box[3] > height + 1:
                issues.append(f"{sid}: text out of bounds {txt[:40]!r}")
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                a, b = boxes[i], boxes[j]
                ox = min(a[2], b[2]) - max(a[0], b[0])
                oy = min(a[3], b[3]) - max(a[1], b[1])
                if ox > 1.5 and oy > 1.5:
                    issues.append(f"{sid}: text overlap {a[4][:30]!r} / {b[4][:30]!r}")
    return issues


class DashboardOutputTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for path in (HTML_PATH, JSON_PATH, AERIAL_PATH, CHECKS_PATH):
            if not path.is_file():
                raise RuntimeError(
                    f"Missing dashboard output {path}. Run scripts/build_dashboard.py, "
                    "scripts/fetch_aerial_context.py and scripts/render_dashboard.py first, "
                    "or set DASHBOARD_OUT_DIR."
                )
        cls.data = json.loads(JSON_PATH.read_text(encoding="utf-8"))
        cls.checks = json.loads(CHECKS_PATH.read_text(encoding="utf-8"))
        cls.aerial = json.loads(AERIAL_PATH.read_text(encoding="utf-8"))
        cls.html = HTML_PATH.read_text(encoding="utf-8")
        cls.fields = {f["field_id"]: f for f in cls.data["fields"]}

    def test_outputs_exist(self):
        self.assertGreater(HTML_PATH.stat().st_size, 50000)
        self.assertEqual(self.data["schema_version"], "1.0")
        self.assertEqual(self.data["comparison_years"], {"current": 2025, "comparison": 2021})

    def test_summary_and_eligibility(self):
        summary = self.data["summary"]
        self.assertEqual(summary["total_fields"], 10)
        self.assertEqual(len(self.fields), 10)
        self.assertEqual(summary["eligible_fields"], ELIGIBLE)
        self.assertEqual(summary["suppressed_fields"], SUPPRESSED)
        self.assertEqual(summary["eligible_field_count"], 6)
        self.assertEqual(summary["suppressed_field_count"], 4)
        self.assertEqual(summary["total_matched_pairs"], 27)
        self.assertEqual(summary["higher_count"], 2)
        self.assertEqual(summary["lower_count"], 25)
        self.assertEqual(summary["equal_count"], 0)
        self.assertTrue(summary["all_eligible_medians_negative"])
        self.assertEqual(summary["eligible_median_range"], [-0.1585, -0.0404])

    def test_eligible_metrics_and_pairing_rules(self):
        for fid in ELIGIBLE:
            ndvi = self.fields[fid]["ndvi"]
            self.assertEqual(ndvi["status"], "eligible", fid)
            metric = ndvi["metric"]
            self.assertIsNotNone(metric, fid)
            self.assertEqual(metric["median_difference"], EXPECTED_MEDIANS[fid], fid)
            self.assertEqual(metric["pair_count"], EXPECTED_PAIRS[fid], fid)
            self.assertEqual(
                (metric["higher_count"], metric["lower_count"]),
                EXPECTED_HIGHER_LOWER[fid],
                fid,
            )
            self.assertGreaterEqual(metric["month_count"], 3, fid)
            self.assertGreaterEqual(metric["pair_count"], 4, fid)
            self.assertTrue(ndvi["pairs"], fid)
            pairs = ndvi["pairs"]
            cur_ids = [p["scene_id_2025"] for p in pairs]
            cmp_ids = [p["scene_id_2021"] for p in pairs]
            self.assertEqual(len(cur_ids), len(set(cur_ids)), f"duplicate 2025 scene {fid}")
            self.assertEqual(len(cmp_ids), len(set(cmp_ids)), f"duplicate 2021 scene {fid}")
            for pair in pairs:
                self.assertIn(pair["sensor"], ("sentinel", "landsat"))
                self.assertLessEqual(pair["day_diff"], 10)
                self.assertAlmostEqual(pair["difference"], pair["ndvi_2025"] - pair["ndvi_2021"], places=3)
            self.assertTrue(ndvi["diagnostics"]["same_mapped_crop"], fid)
            self.assertGreaterEqual(ndvi["diagnostics"]["qualified_scene_counts"]["2025"], 6, fid)
            self.assertGreaterEqual(ndvi["diagnostics"]["qualified_scene_counts"]["2021"], 6, fid)

    def test_summary_kpi_section(self):
        start = self.html.find('<section id="summary"')
        self.assertNotEqual(start, -1, "summary section missing")
        end = self.html.find("</section>", start)
        section = self.html[start:end]
        self.assertIn("Key indicators at a glance", section)
        self.assertIn('<div class="kpi-label">Fields</div><div class="kpi-value">10</div>', section)
        self.assertIn("3,509.6 ac", section)
        self.assertIn("1,420.3 ha", section)
        self.assertIn('<div class="kpi-label">Average NDVI</div><div class="kpi-value">0.38</div>', section)
        self.assertIn("2021: 0.50", section)
        self.assertIn('<div class="kpi-label">Growing-season rainfall</div><div class="kpi-value">684 mm</div>', section)
        self.assertIn("2021: 460 mm", section)
        self.assertIn('<div class="kpi-label">Surface organic matter</div><div class="kpi-value">6.3%</div>', section)
        self.assertIn('<div class="kpi-label">Surface pH</div><div class="kpi-value">6.76</div>', section)
        self.assertIn('<div class="kpi-label">Crop diversity (CDL)</div><div class="kpi-value">1.9</div>', section)
        self.assertIn("9 of 10 fields with ≥2 crops", section)
        self.assertIn("no single soil-health score or sustainability index is calculated", section)
        self.assertIn("not a soil test", section)
        # Summary sits directly below the hero and before the field map.
        self.assertGreater(start, self.html.find('<header class="hero">'))
        self.assertLess(start, self.html.find('id="map"'))

    def test_insights_section(self):
        start = self.html.find('<section id="insights"')
        self.assertNotEqual(start, -1, "insights section missing")
        end = self.html.find("</section>", start)
        section = self.html[start:end]
        self.assertIn("What stands out", section)
        self.assertIn("Patterns and trends", section)
        self.assertIn("Fields to watch — and relative standouts", section)
        self.assertIn("How conditions vary across fields", section)
        self.assertIn("What could be done next", section)
        self.assertIn("Which variables stand out", section)
        self.assertIn("every eligible field's median matched-pair NDVI difference was negative", section)
        self.assertIn("25 of 27 pairs were lower", section)
        self.assertIn("ia-r5 (-0.16)", section)
        self.assertIn("steepest mapped fields are ia-r2 (3.14% median, 11.8% p95)", section)
        self.assertIn("lowest organic-matter estimate is osm-1360316041 (4.54%)", section)
        self.assertIn("9 of 10 fields carry at least two CDL-mapped crops", section)
        self.assertIn("lack enough matched scenes", section)
        self.assertIn("Rain total did not track greenness", section)
        self.assertIn("SSURGO surface-horizon estimates, not lab tests", section)
        self.assertIn("2025 field-mean NDVI was higher on steeper fields (r = +0.78)", section)
        self.assertIn("not a verified single farm", section)
        self.assertLess(start, self.html.find('id="map"'))
        # Nav anchor present
        self.assertIn('href="#insights"', self.html)

    def test_suppressed_fields_have_explicit_reasons(self):
        for fid in SUPPRESSED:
            ndvi = self.fields[fid]["ndvi"]
            self.assertEqual(ndvi["status"], "suppressed", fid)
            self.assertIsNone(ndvi["metric"], fid)
            self.assertEqual(ndvi["pairs"], [], fid)
            self.assertTrue(ndvi["suppression_reasons"], fid)
            self.assertTrue(ndvi["suppression_reason"].startswith("Comparison suppressed"), fid)
            self.assertIn("insufficient comparable observations", ndvi["suppression_reason"])
            self.assertIsNone(ndvi["small_sample_label"], fid)
        self.assertEqual(self.fields["ia-r4"]["ndvi"]["diagnostics"]["qualified_scene_counts"], {"2025": 6, "2021": 5})
        self.assertEqual(self.fields["ia-r6"]["ndvi"]["diagnostics"]["qualified_scene_counts"], {"2025": 4, "2021": 4})
        self.assertEqual(self.fields["osm-1360330526"]["ndvi"]["diagnostics"]["qualified_scene_counts"], {"2025": 3, "2021": 2})
        self.assertEqual(self.fields["osm-1360336640"]["ndvi"]["diagnostics"]["qualified_scene_counts"], {"2025": 4, "2021": 6})

    def test_scene_observations_are_full_footprint_retained(self):
        for fid, field in self.fields.items():
            obs = field["ndvi"]["scene_observations"]
            self.assertTrue(obs, fid)
            for scene in obs:
                self.assertIn(scene["sensor"], ("sentinel", "landsat"), fid)
                self.assertIn(scene["year"], (2021, 2025), fid)
                self.assertGreaterEqual(scene["field_cells_full"], scene["valid_cells"], fid)
                if scene.get("qualified"):
                    self.assertGreaterEqual(scene["coverage_pct"], 80.0, fid)
                    self.assertGreaterEqual(scene["valid_cells"], 500, fid)
                self.assertNotIn("_ndvi_mean_full", scene, fid)
                self.assertNotIn("difference_full", (field["ndvi"].get("pairs") or [{}])[0], fid)

    def test_soil_sources_and_legacy_withholding(self):
        staged = self.data["staging_soil_verification"]
        self.assertTrue(staged["all_match"])
        self.assertEqual((staged["files_checked"], staged["files_declared"]), (53, 53))
        self.assertEqual(staged["promotion_status"], "not_promoted")
        self.assertEqual(staged["mismatches"], [])
        source_kinds = {fid: self.fields[fid]["soil"]["source_kind"] for fid in self.fields}
        for fid in ("ia-r1", "ia-r2", "ia-r3", "ia-r4", "ia-r5", "ia-r6", "ia-r7"):
            soil = self.fields[fid]["soil"]
            self.assertEqual(soil["source_kind"], "staged_not_promoted", fid)
            self.assertTrue(soil["available"], fid)
            self.assertIn("final-project/staging/ia-grower/soil", soil["package_path"], fid)
            self.assertEqual(soil["coverage_pct"], 100.0, fid)
            self.assertEqual(soil["restrictions_rows"], 0, fid)
        for fid in ("osm-1360316041", "osm-1360330526", "osm-1360336640"):
            soil = self.fields[fid]["soil"]
            self.assertEqual(soil["source_kind"], "live_existing_read_only", fid)
            self.assertTrue(soil["available"], fid)
            self.assertIn("growers/ia-grower/farms/iowa-farm/fields", soil["package_path"], fid)
            self.assertGreater(soil["coverage_pct"], 99.99, fid)
            self.assertEqual(soil["ph_cacl2_non_null_rows"], 0, fid)
            self.assertEqual(soil["base_sat_pct_non_null_rows"], 0, fid)
        self.assertEqual(self.fields["ia-r1"]["soil"]["raw_invalid_geometries"], 1)
        self.assertEqual(self.fields["ia-r3"]["soil"]["raw_invalid_geometries"], 3)
        self.assertEqual(self.fields["ia-r7"]["soil"]["raw_invalid_geometries"], 1)
        self.assertEqual(self.fields["ia-r1"]["soil"]["ph_cacl2_missing_rows"], 11)
        self.assertEqual(self.fields["ia-r7"]["soil"]["ph_cacl2_missing_rows"], 0)
        for fid, field in self.fields.items():
            soil = field["soil"]
            legacy = soil["legacy_summary"]
            self.assertEqual(legacy["filename"], "ssurgo_summary.csv")
            self.assertTrue(legacy["path"].endswith("ssurgo_summary.csv"), fid)
            self.assertIs(legacy["parsed"], False, fid)
            self.assertIs(legacy["displayed"], False, fid)
            self.assertEqual(legacy["status"], "unvalidated_legacy_summary_withheld", fid)
            self.assertTrue(legacy["sha256"], fid)
            self.assertEqual(len(soil["input_files"]), 5, fid)
            self.assertTrue(all(item["exists"] for item in soil["input_files"]), fid)
            self.assertTrue(all(item["sha256"] for item in soil["input_files"]), fid)
        self.assertEqual(len(set(source_kinds.values())), 2)
        for fid, (expected_om, expected_ph) in EXPECTED_SURFACE_INDICATORS.items():
            indicators = self.fields[fid]["layers"]["soil"]["surface_indicators"]
            self.assertTrue(indicators["available"], fid)
            self.assertAlmostEqual(indicators["surface_organic_matter_pct"], expected_om, places=2, msg=fid)
            self.assertAlmostEqual(indicators["surface_ph_water"], expected_ph, places=2, msg=fid)
            self.assertEqual(indicators["organic_matter_source_column"], "om_r", fid)
            self.assertEqual(indicators["ph_source_column"], "ph1to1h2o_r", fid)
            self.assertEqual(indicators["data_coverage_pct_of_mapped_area"], 100.0, fid)
            self.assertGreater(indicators["map_units_with_surface_data"], 0, fid)
            self.assertLessEqual(
                indicators["map_units_with_surface_data"],
                indicators["map_units_in_layer"],
                fid,
            )
            self.assertIn("not a field soil test", indicators["caveat"], fid)
            self.assertIn("never parsed or displayed", indicators["caveat"], fid)
            context_indicators = indicators.get("context_indicators") or {}
            self.assertEqual(sorted(context_indicators), sorted(SOIL_CONTEXT_IDS), fid)
            self.assertEqual(indicators.get("texture_ids"), SOIL_TEXTURE_IDS, fid)
            for cid in SOIL_CONTEXT_IDS:
                cind = context_indicators[cid]
                self.assertEqual(cind["source_column"], EXPECTED_CONTEXT_SOURCE_COLUMNS[cid], f"{fid}/{cid}")
                bd_ctx = next(
                    i for i in self.fields[fid]["field_diagnostics"]["soil_context"]["indicators"]
                    if i["id"] == cid
                )
                if bd_ctx["value"] is None:
                    self.assertIsNone(cind["value"], f"{fid}/{cid}")
                else:
                    self.assertAlmostEqual(cind["value"], bd_ctx["value"], delta=0.2, msg=f"{fid}/{cid}")
            self.assertIn("SSURGO", indicators.get("context_note", ""), fid)
            for key in FORBIDDEN_LEGACY_KEYS:
                self.assertNotIn(key, indicators, f"{fid}: legacy key {key} leaked")
        for column in ("Surface organic matter %", "Surface pH (1:1 water)"):
            self.assertIn(column, self.html)
        self.assertIn("Surface organic matter and pH columns", self.html)
        self.assertIn("not field soil tests", self.html)

    def test_clipped_greenness_layers_and_observation_metadata(self):
        for fid, field in self.fields.items():
            greenness = field["layers"]["greenness"]
            self.assertTrue(greenness["available"], fid)
            self.assertTrue(greenness["clipping_note"], fid)
            for year in ("2021", "2025"):
                layer = greenness["years"][year]
                self.assertTrue(layer["available"], (fid, year))
                self.assertTrue(layer["clipped_to_field_boundary"], (fid, year))
                self.assertTrue(layer["outline_path"].startswith("M "), (fid, year))
                self.assertTrue(layer["image"].startswith("data:image/png,"), (fid, year))
                self.assertLessEqual(max(layer["width"], layer["height"]), 200, (fid, year))
                obs = layer.get("observations")
                self.assertTrue(obs, (fid, year))
                self.assertEqual(obs["year"], int(year), (fid, year))
                self.assertGreater(obs["scene_count"], 0, (fid, year))
                self.assertGreater(obs["inside_field_cells"], 0, (fid, year))
                self.assertGreater(obs["halo_cells_excluded"], 0, (fid, year))
                self.assertTrue(obs["cloud_mask_note"], (fid, year))
                self.assertTrue(obs["processing_note"], (fid, year))
                self.assertIn("all_touched=False", obs["clipping_mask"], (fid, year))
                range_vals = obs["usable_observations_per_pixel"]
                self.assertLessEqual(range_vals["min"], range_vals["median"], (fid, year))
                self.assertLessEqual(range_vals["median"], range_vals["max"], (fid, year))
        for fid, (scenes, sentinel, landsat, inside, halo, usable, below80) in EXPECTED_2025_GREENNESS_OBSERVATIONS.items():
            obs = self.fields[fid]["layers"]["greenness"]["years"]["2025"]["observations"]
            self.assertEqual(obs["scene_count"], scenes, fid)
            self.assertEqual(obs["scene_counts_by_sensor"], {"sentinel": sentinel, "landsat": landsat}, fid)
            self.assertEqual(obs["inside_field_cells"], inside, fid)
            self.assertEqual(obs["halo_cells_excluded"], halo, fid)
            self.assertEqual(
                (obs["usable_observations_per_pixel"]["min"],
                 obs["usable_observations_per_pixel"]["median"],
                 obs["usable_observations_per_pixel"]["max"]),
                usable,
                fid,
            )
            self.assertEqual(len(obs["scenes_below_80pct_usable_field_coverage"]), below80, fid)
            self.assertTrue(obs["dates_by_sensor"]["sentinel"], fid)
            self.assertTrue(obs["dates_by_sensor"]["landsat"], fid)

    def test_largest_single_mapped_soil_map_unit_and_coverage(self):
        summary = self.data["summary"]
        self.assertEqual(
            summary["soil_legend_differs_from_single_map_unit_fields"],
            EXPECTED_SOIL_LEGEND_DIFFERS,
        )
        for fid, (mukey, component, share) in EXPECTED_LARGEST_SOIL_MAP_UNIT.items():
            soil_layer = self.fields[fid]["layers"]["soil"]
            largest = soil_layer["largest_single_map_unit"]
            self.assertEqual(largest["mukey"], mukey, fid)
            self.assertEqual(largest["dominant_component"], component, fid)
            self.assertAlmostEqual(largest["share_of_field_pct"], share, places=2, msg=fid)
            self.assertIsNotNone(largest["comppct_r"], fid)
            self.assertGreater(largest["polygon_count"], 0, fid)
            self.assertGreater(largest["clipped_area_ha"], 0, fid)
            self.assertAlmostEqual(
                largest["share_of_field_pct"],
                100.0 * largest["clipped_area_ha"] / largest["field_boundary_area_ha"],
                places=1,
                msg=fid,
            )
            coverage = soil_layer["coverage_check"]
            self.assertGreater(coverage["coverage_pct_of_field"], 99.99, fid)
            self.assertLess(coverage["gap_pct_of_field"], 0.01, fid)
            self.assertEqual(coverage["missing_mukey_joins"], [], fid)
            self.assertEqual(coverage["extra_table_mukeys"], [], fid)
            self.assertEqual(coverage["blank_mukeys"], 0, fid)
            self.assertGreaterEqual(coverage["coverage_pct_of_field"], 100.0 - coverage["gap_pct_of_field"] - 1e-6, fid)
            legend_cmp = soil_layer["legend_comparison"]
            self.assertEqual(
                legend_cmp["differs_from_aggregated_legend"],
                fid in EXPECTED_SOIL_LEGEND_DIFFERS,
                fid,
            )

    def test_soil_drainage_class_data_and_selector(self):
        json_text = JSON_PATH.read_text(encoding="utf-8")
        for cid in SOIL_CONTEXT_IDS:
            self.assertIn(cid, json_text)
        self.assertIn("ksat_cm_hr", json_text)
        for legacy_key in ("ksat_r", "avg_ksat"):
            self.assertNotIn(legacy_key, json_text.lower())
        focus_articles = {
            match.group(1): match.group(0)
            for match in re.finditer(
                r'<article class="field-focus[^"]*"[^>]*data-field-id="([^"]+)"[^>]*>.*?</article>',
                self.html,
                re.S,
            )
        }
        self.assertEqual(sorted(focus_articles), sorted(self.fields))
        for fid, field in self.fields.items():
            soil = field["layers"]["soil"]
            drainage = soil.get("drainage") or {}
            self.assertTrue(drainage.get("available"), fid)
            self.assertEqual(drainage.get("label"), DRAINAGE_VIEW_LABEL, fid)
            self.assertEqual(drainage.get("source_column"), "drainagecl", fid)
            self.assertEqual(drainage.get("source_table"), "ssurgo_full.csv", fid)
            self.assertEqual(
                [item["name"] for item in drainage.get("palette") or []],
                DRAINAGE_ORDER,
                fid,
            )
            self.assertEqual(
                [item["color"] for item in drainage.get("palette") or []],
                [DRAINAGE_PALETTE[name] for name in DRAINAGE_ORDER],
                fid,
            )
            self.assertIn("ssurgo_full.csv", drainage.get("rule", ""), fid)
            self.assertIn("drainagecl", drainage.get("rule", ""), fid)
            self.assertIn("highest comppct_r", drainage.get("rule", ""), fid)
            note = drainage.get("note", "")
            self.assertIn("not measured leaching risk", note, fid)
            self.assertIn("permeability", note, fid)
            self.assertIn("field performance", note, fid)
            self.assertIn("field ranking", note, fid)
            self.assertTrue(drainage.get("image", "").startswith("data:image/png,"), fid)
            self.assertNotIn(";base64,", drainage.get("image", ""), fid)
            self.assertTrue(drainage.get("image", "").startswith("data:image/png,%89%50%4E%47"), fid)
            self.assertGreater(drainage.get("width", 0), 0, fid)
            self.assertGreater(drainage.get("height", 0), 0, fid)
            legend = drainage.get("legend") or []
            self.assertEqual([item["name"] for item in legend], EXPECTED_DRAINAGE_CLASSES[fid], fid)
            self.assertEqual(drainage.get("n_classes"), len(EXPECTED_DRAINAGE_CLASSES[fid]), fid)
            self.assertAlmostEqual(sum(item["share_pct"] for item in legend), 100.0, delta=0.5, msg=fid)
            for item in legend:
                self.assertEqual(item["color"], DRAINAGE_PALETTE[item["name"]], fid)
                self.assertGreaterEqual(item["share_pct"], 0.0, fid)
                self.assertLessEqual(item["share_pct"], 100.0, fid)
            # Existing component layer remains the default and keeps its own legend.
            self.assertTrue(soil.get("available"), fid)
            self.assertTrue(soil.get("legend"), fid)
            self.assertTrue(soil.get("image", "").startswith("data:image/png,"), fid)

            article = focus_articles[fid]
            self.assertIn('class="soil-view" data-soil-view="component"', article, fid)
            self.assertIn(
                '<button type="button" class="soil-view-btn is-active" data-soil-view-target="component" aria-pressed="true">Dominant mapped components</button>',
                article,
                fid,
            )
            self.assertIn(
                '<button type="button" class="soil-view-btn" data-soil-view-target="drainage" aria-pressed="false">Drainage class</button>',
                article,
                fid,
            )
            self.assertIn(
                f'<p class="layer-label soil-view-label" data-soil-view-label="drainage" hidden>{DRAINAGE_VIEW_LABEL}</p>',
                article,
                fid,
            )
            self.assertIn('data-soil-view-panel="component"', article, fid)
            self.assertIn('data-soil-view-panel="drainage" hidden', article, fid)
            self.assertIn('class="soil-legend soil-drainage-legend"', article, fid)
            for item in legend:
                self.assertIn(
                    f'<span class="swatch" style="background:{item["color"]}"></span>{item["name"]} '
                    f'<span class="muted">{item["share_pct"]:.1f}%</span>',
                    article,
                    fid,
                )
            self.assertIn(
                'data-drainage-src="data:image/png,%89%50%4E%47',
                article,
                fid,
            )
            self.assertIn(f'data-drainage-label="{fid} {DRAINAGE_VIEW_LABEL} map"', article, fid)
            self.assertIn("Legacy soil summary withheld (not parsed or displayed).", article, fid)
            self.assertIn("soil-legend-details", article, fid)
        self.assertTrue(all(self.fields[fid]["layers"]["soil"]["drainage"]["available"] for fid in self.fields))
        self.assertIn('data-drainage-src="data:image/png,%89%50%4E%47', self.html)
        self.assertNotIn("data-drainage-src=\"data:image/png;base64,", self.html)

    def test_terrain_sources_and_fallback_warning(self):
        self.assertEqual(self.data["summary"]["terrain_fallback_fields"], ["ia-r1"])
        self.assertEqual(len(self.data["summary"]["terrain_one_meter_fields"]), 9)
        for fid, field in self.fields.items():
            terrain = field["terrain"]
            self.assertTrue(terrain["available"], fid)
            self.assertEqual(terrain["conditioning_status"], "skipped_backend_unavailable", fid)
            self.assertEqual(
                terrain["advisory_label"],
                "hydrology_products_are_advisory_proxies_not_engineered_drainage_design",
                fid,
            )
            if fid == "ia-r1":
                self.assertTrue(terrain["fallback"], fid)
                self.assertEqual(terrain["source_adapter"], "Copernicus GLO-30 DSM", fid)
                self.assertEqual(terrain["nominal_resolution_m"], 30.0, fid)
                self.assertAlmostEqual(terrain["analysis_resolution_m"], 25.77, places=2)
                self.assertIn("Do not compare", terrain["comparability_note"], fid)
            else:
                self.assertFalse(terrain["fallback"], fid)
                self.assertEqual(terrain["source_adapter"], "USGS TNM 3DEP", fid)
                self.assertEqual(terrain["nominal_resolution_m"], 1.0, fid)
                self.assertIn("1 m USGS 3DEP DEM", terrain["comparability_note"], fid)

    def test_field_diagnostics_data_and_targets(self):
        diagnostics = self.data["field_diagnostics"]
        self.assertEqual(diagnostics["scope"], ["soil", "weather"])
        self.assertEqual(diagnostics["indicator_count_per_field"], 4)
        targets_file = diagnostics["targets_file"]
        self.assertTrue(targets_file["available"])
        self.assertTrue(targets_file["path"].endswith("diagnostics_targets.json"))
        target_path = Path(targets_file["path"])
        self.assertEqual(
            targets_file["sha256"],
            __import__("hashlib").sha256(target_path.read_bytes()).hexdigest(),
        )
        self.assertEqual(targets_file["scope"]["grower"], "ia-grower")
        self.assertEqual(targets_file["scope"]["farm"], "iowa-farm")
        self.assertEqual(targets_file["scope"]["county"], "Kossuth")
        target_defs = json.loads(target_path.read_text(encoding="utf-8"))["targets"]
        self.assertEqual(sorted(target_defs), sorted(EXPECTED_DIAGNOSTIC_IDS))
        self.assertNotIn("terrain_slope_p50_pct", target_defs)
        self.assertNotIn("terrain_slope_p95_pct", target_defs)
        self.assertEqual(target_defs["surface_organic_matter_pct"]["target_value"], 4.6)
        self.assertEqual(target_defs["surface_organic_matter_pct"]["operator"], ">=")
        self.assertEqual(target_defs["surface_ph_water"]["target_value"], 6.0)
        self.assertEqual(target_defs["surface_ph_water"]["operator"], ">=")
        self.assertEqual(target_defs["weather_precip_mm"]["by_weather_series"]["A"]["target_value"], 606.3)
        self.assertEqual(target_defs["weather_precip_mm"]["by_weather_series"]["B"]["target_value"], 616.1)
        self.assertEqual(target_defs["weather_gdd_base10"]["by_weather_series"]["A"]["target_value"], 1491.3)
        self.assertEqual(target_defs["weather_gdd_base10"]["by_weather_series"]["B"]["target_value"], 1546.8)
        self.assertIn("not a yield-optimum target", target_defs["surface_organic_matter_pct"]["caveat"])
        self.assertIn("high-pH", target_defs["surface_ph_water"]["source"]["detail"])
        self.assertEqual(
            diagnostics["benchmark_status_counts"],
            {
                "above_average": 10, "above_median": 10,
                "below_average": 10, "below_median": 10,
            },
        )
        self.assertEqual(
            diagnostics["target_status_counts"],
            {"above_normal": 20, "below_target": 1, "meets_target": 19},
        )
        self.assertIn("5-year average", diagnostics["benchmark_methods"]["weather"])
        self.assertIn("Farm median", diagnostics["benchmark_methods"]["soil"])
        self.assertNotIn("terrain", diagnostics["benchmark_methods"])
        context_summary = diagnostics["soil_context"]
        self.assertEqual(context_summary["indicator_ids"], SOIL_CONTEXT_IDS)
        self.assertEqual(context_summary["texture_ids"], SOIL_TEXTURE_IDS)
        self.assertEqual(
            context_summary["benchmark_status_counts"],
            {"above_median": 28, "at_median": 13, "below_median": 26, "not_compared": 3},
        )
        self.assertEqual(context_summary["target_status_counts"], {"no_target_set": 70})
        self.assertIn("farm-median", context_summary["benchmark_method"].lower())
        self.assertIn("no_target_set", context_summary["target_policy"])
        checked_summary = self.checks["diagnostics_summary"]
        self.assertEqual(checked_summary["scope"], ["soil", "weather"])
        self.assertEqual(checked_summary["indicator_count_per_field"], 4)
        self.assertEqual(
            checked_summary["soil_context"]["target_status_counts"],
            {"no_target_set": 70},
        )
        for fid, field in self.fields.items():
            fd = field["field_diagnostics"]
            self.assertEqual(fid, field["field_id"])
            self.assertEqual(fd["scope"], ["soil", "weather"], fid)
            inds = fd["indicators"]
            self.assertEqual([ind["id"] for ind in inds], EXPECTED_DIAGNOSTIC_IDS, fid)
            by_id = {ind["id"]: ind for ind in inds}
            om = by_id["surface_organic_matter_pct"]
            self.assertEqual(om["group"], "soil", fid)
            self.assertEqual(om["benchmark"]["label"], "Farm median", fid)
            self.assertAlmostEqual(om["benchmark"]["value"], 6.33, places=2, msg=fid)
            self.assertIn(om["benchmark"]["status"], ("above_median", "below_median", "at_median"), fid)
            self.assertEqual(om["target"]["value"], 4.6, fid)
            self.assertIn("SSURGO", om["source_caveat"], fid)
            if fid == "osm-1360316041":
                self.assertEqual(om["value"], 4.54, fid)
                self.assertEqual(om["benchmark"]["status"], "below_median", fid)
                self.assertEqual(om["target_status"], "below_target", fid)
                self.assertEqual(om["target_status_label"], "Below target", fid)
            else:
                self.assertEqual(om["target_status"], "meets_target", fid)
            ph = by_id["surface_ph_water"]
            self.assertEqual(ph["group"], "soil", fid)
            self.assertEqual(ph["target"]["value"], 6.0, fid)
            self.assertEqual(ph["target_status"], "meets_target", fid)
            self.assertEqual(ph["target_status_label"], "Meets target", fid)
            self.assertAlmostEqual(ph["benchmark"]["value"], 6.73, places=2, msg=fid)
            for wid in ("weather_precip_mm", "weather_gdd_base10"):
                w = by_id[wid]
                self.assertEqual(w["group"], "weather", f"{fid}/{wid}")
                self.assertIn(w["benchmark"]["status"], ("above_average", "below_average", "at_average"), f"{fid}/{wid}")
                self.assertIn(w["benchmark"]["label"], ("Series A 5-year average (2021–2025)", "Series B 5-year average (2021–2025)"), f"{fid}/{wid}")
                self.assertIn("Five-year average", w["benchmark"]["note"], f"{fid}/{wid}")
                self.assertIn("30-year", w["target"]["label"].lower(), f"{fid}/{wid}")
                self.assertEqual(w["target_status"], "above_normal", f"{fid}/{wid}")
                self.assertEqual(w["target_status_label"], "Above 30-yr normal", f"{fid}/{wid}")
                self.assertNotIn("meets", w["target_status"], f"{fid}/{wid}")
            self.assertEqual(by_id["weather_precip_mm"]["benchmark"]["value"], 566.5 if fid != "osm-1360316041" else 552.0, fid)
            self.assertEqual(by_id["weather_gdd_base10"]["benchmark"]["value"], 1698.0 if fid != "osm-1360316041" else 1768.4, fid)
            self.assertEqual(by_id["weather_precip_mm"]["target"]["value"], 606.3 if fid != "osm-1360316041" else 616.1, fid)
            self.assertEqual(by_id["weather_gdd_base10"]["target"]["value"], 1491.3 if fid != "osm-1360316041" else 1546.8, fid)

            context = fd["soil_context"]
            self.assertTrue(context["available"], fid)
            self.assertEqual(context["indicator_ids"], SOIL_CONTEXT_IDS, fid)
            self.assertEqual(context["texture_ids"], SOIL_TEXTURE_IDS, fid)
            self.assertEqual([i["id"] for i in context["indicators"]], SOIL_CONTEXT_IDS, fid)
            context_by_id = {i["id"]: i for i in context["indicators"]}
            for cid in SOIL_CONTEXT_IDS:
                cind = context_by_id[cid]
                self.assertEqual(cind["group"], "soil_context", f"{fid}/{cid}")
                self.assertEqual(cind["source_column"], EXPECTED_CONTEXT_SOURCE_COLUMNS[cid], f"{fid}/{cid}")
                self.assertIsNone(cind["target"], f"{fid}/{cid}")
                self.assertEqual(cind["target_status"], "no_target_set", f"{fid}/{cid}")
                self.assertEqual(cind["target_status_label"], "No target set", f"{fid}/{cid}")
                self.assertTrue(cind["target_note"], f"{fid}/{cid}")
                self.assertIn("not a field soil test", cind["source_caveat"], f"{fid}/{cid}")
                self.assertIn("no target is set", cind["source_caveat"].lower(), f"{fid}/{cid}")
                self.assertEqual(cind["benchmark"]["label"], "Farm median", f"{fid}/{cid}")
                self.assertGreaterEqual(cind["benchmark"]["count"], 1, f"{fid}/{cid}")
                self.assertIn("area-weighted", cind["benchmark"]["note"].lower(), f"{fid}/{cid}")
                self.assertGreaterEqual(cind["data_coverage_pct_of_mapped_area"], 0.0, f"{fid}/{cid}")
                self.assertLessEqual(cind["data_coverage_pct_of_mapped_area"], 100.0, f"{fid}/{cid}")
                if cind["value"] is None:
                    self.assertEqual(cind["benchmark"]["status"], "not_compared", f"{fid}/{cid}")
                    self.assertEqual(cind["benchmark"]["status_label"], "Not compared", f"{fid}/{cid}")
                else:
                    self.assertIn(
                        cind["benchmark"]["status"],
                        ("above_median", "below_median", "at_median"),
                        f"{fid}/{cid}",
                    )
            if fid in LIVE_SOIL_FIELDS:
                self.assertIsNone(context_by_id["soil_ksat_cm_hr"]["value"], fid)
                self.assertEqual(context_by_id["soil_ksat_cm_hr"]["benchmark"]["status"], "not_compared", fid)
            else:
                self.assertIsNotNone(context_by_id["soil_ksat_cm_hr"]["value"], fid)
            # Slope remains in terrain data, not in diagnostics.
            self.assertIn("slope_p50_pct", field["terrain"], fid)
            self.assertIn("slope_p95_pct", field["terrain"], fid)
            for iid in ("terrain_slope_p50_pct", "terrain_slope_p95_pct"):
                self.assertNotIn(iid, by_id, fid)

    def test_field_diagnostics_html(self):
        focus_articles = dict(
            re.findall(
                r'<article class="field-focus[^"]*"[^>]*data-field-id="([^"]+)"[^>]*>(.*?)</article>',
                self.html,
                re.S,
            )
        )
        detail_articles = dict(
            re.findall(
                r'<article class="field-detail[^"]*" data-field-id="([^"]+)"[^>]*>(.*?)</article>',
                self.html,
                re.S,
            )
        )
        self.assertEqual(len(focus_articles), len(self.fields))
        self.assertEqual(len(detail_articles), len(self.fields))
        self.assertIn(".field-diagnostics{", self.html)
        self.assertIn(".diag-grid{display:grid;", self.html)
        self.assertIn(".diag-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin-top:10px}", self.html)
        self.assertNotIn(".field-diagnostics{overflow-x:auto", self.html)
        self.assertIn("@media (max-width:560px){", self.html)
        self.assertIn(".diag-grid{grid-template-columns:minmax(0,1fr)}", self.html)
        self.assertIn(".diag-compare-grid{grid-template-columns:minmax(0,1fr)}", self.html)
        self.assertIn(".diag-weather-bar-row{grid-template-columns:minmax(0,1fr) minmax(0,1.6fr) minmax(52px,auto)}", self.html)
        for css_needle in (
            ".diag-gauge-track{", ".diag-gauge-marker{", ".diag-weather-bars{",
            ".soil-context-grid{", ".texture-stack{", ".farm-diagnostics-overview{",
            ".farm-matrix{", ".farm-chip{",
        ):
            self.assertIn(css_needle, self.html)
        for fid, field in self.fields.items():
            article = focus_articles[fid]
            default_fid = sorted(self.data["fields"], key=lambda f: f["order"])[0]["field_id"]
            focus_class = "field-focus is-active" if fid == default_fid else "field-focus"
            focus_status = "eligible" if field["ndvi"]["status"] == "eligible" else "suppressed"
            self.assertIn(
                f'<article class="{focus_class}" id="field-focus-{fid}" tabindex="-1" '
                f'data-field-id="{fid}" data-status="{focus_status}">',
                self.html,
                fid,
            )
            self.assertIn(
                f'<section class="field-diagnostics" aria-label="{fid} field diagnostics: soil and weather">',
                article,
                fid,
            )
            self.assertNotIn('aria-label="' + fid + ' field diagnostics: soil, terrain and weather"', article, fid)
            section_match = re.search(
                r'<section class="field-diagnostics"[^>]*>.*?</section>',
                article,
                re.S,
            )
            self.assertIsNotNone(section_match, fid)
            section = section_match.group(0)
            self.assertIn("Two comparisons are shown separately", section, fid)
            cards = re.findall(r'<div class="diag-card diag-card-(soil|weather)" data-diagnostic-id="([^"]+)"', section)
            self.assertEqual(cards, [
                ("soil", "surface_organic_matter_pct"),
                ("soil", "surface_ph_water"),
                ("weather", "weather_precip_mm"),
                ("weather", "weather_gdd_base10"),
            ], fid)
            self.assertEqual(section.count('class="diag-compare-label">Farm benchmark</p>'), 4, fid)
            self.assertEqual(section.count('class="diag-compare-label">Target / climate normal</p>'), 4, fid)
            self.assertEqual(section.count('class="diag-status-row"'), 4, fid)
            self.assertEqual(section.count('class="diag-gauge-track"'), 2, fid)
            self.assertEqual(section.count('class="diag-weather-bars"'), 2, fid)
            self.assertEqual(section.count('class="soil-context-item"'), 4, fid)
            self.assertEqual(section.count('class="texture-segment"'), 3, fid)
            for iid, ind in zip(EXPECTED_DIAGNOSTIC_IDS, field["field_diagnostics"]["indicators"]):
                self.assertIn(f'data-diagnostic-id="{iid}"', section, fid)
                self.assertIn(f'data-benchmark-status="{ind["benchmark"]["status"]}"', section, fid)
                self.assertIn(f'data-target-status="{ind["target_status"]}"', section, fid)
                self.assertIn(f'<p class="diag-value">{ind["value_display"]}</p>', section, fid)
                for prefix in ("Farm benchmark", "Target" if ind["group"] == "soil" else "Normal"):
                    self.assertIn(f'<span class="diag-status-prefix">{prefix}</span>', section, f"{fid}/{iid}")
                self.assertIn("diag-context-sentence", section, fid)
            for cid in SOIL_CONTEXT_IDS:
                self.assertIn(f'data-context-id="{cid}"', section, fid)
            self.assertEqual(section.count('data-target-status="no_target_set"'), 4, fid)
            self.assertIn("No target set", section, fid)
            self.assertIn("Farm median", section, fid)
            self.assertIn("30-yr normal", section, fid)
            self.assertIn("Caveat:", section, fid)
            self.assertIn("Soil context — additional SSURGO surface-horizon estimates", section, fid)
            self.assertIn("Farm-median comparison only", section, fid)
            self.assertNotIn("N/P/K", article, fid)
            if fid == "ia-r1":
                self.assertNotIn("Not directly comparable — coarse DSM fallback", section, fid)
                self.assertEqual(section.count('data-benchmark-status="not_compared"'), 0, fid)
            if fid == "osm-1360316041":
                self.assertEqual(section.count('data-target-status="below_target"'), 1, fid)
                self.assertEqual(section.count('data-context-id="soil_ksat_cm_hr"'), 1, fid)
                ksat_slice = section.split('data-context-id="soil_ksat_cm_hr"', 1)[1][:900]
                self.assertIn("Not compared", ksat_slice, fid)
            weather_slice = section.split('data-diagnostic-id="weather_precip_mm"', 1)[1].split('data-diagnostic-id="weather_gdd_base10"', 1)[0]
            self.assertNotIn("Meets target", weather_slice, fid)
            self.assertNotIn("Below target", weather_slice, fid)
            for label in ("2025 (this field)", "5-yr average (2021–2025)", "1991–2020 normal"):
                self.assertIn(label, section, fid)

            detail_article = detail_articles[fid]
            self.assertIn('class="nutrient-data-unavailable"', detail_article, fid)
            self.assertIn("N/P/K field data unavailable", detail_article, fid)
            self.assertIn("Soil context (SSURGO surface-horizon survey estimates; farm-median benchmark only, no target set):", detail_article, fid)
            self.assertIn("Slope p50 / p95 (%):", detail_article, fid)

        # N/P/K unavailable note appears only inside technical details, never on the main page.
        details_match = re.search(r'<details\b[^>]*\bid="details"[^>]*>', self.html)
        self.assertIsNotNone(details_match)
        main_page = self.html[:details_match.start()]
        details_body = self.html[details_match.start():]
        self.assertNotIn("N/P/K", main_page)
        self.assertIn("N/P/K field data unavailable", details_body)
        self.assertEqual(self.html.count('class="nutrient-data-unavailable"'), len(self.fields))
        terrain_table_match = re.search(r'<table>\s*<caption>Terrain source, resolution, slope and conditioning status by field</caption>.*?</table>', self.html, re.S)
        self.assertIsNotNone(terrain_table_match)
        self.assertIn("Slope p50 / p95 %", terrain_table_match.group(0))
        self.assertEqual(terrain_table_match.group(0).count("<tr>"), len(self.fields) + 1)
        self.assertIn("Typical slope (median)", self.html)

    def test_farm_wide_diagnostics_overview_html(self):
        selected_idx = self.html.find('id="selected-field"')
        farm_idx = self.html.find('id="farm-diagnostics-overview"')
        cards_idx = self.html.find('class="field-focus-list"', selected_idx)
        self.assertNotEqual(selected_idx, -1)
        self.assertNotEqual(farm_idx, -1)
        self.assertNotEqual(cards_idx, -1)
        self.assertLess(selected_idx, cards_idx)
        self.assertLess(cards_idx, farm_idx)
        farm_match = re.search(r'<section class="farm-diagnostics-overview".*?</section>', self.html, re.S)
        self.assertIsNotNone(farm_match)
        overview = farm_match.group(0)
        self.assertIn('id="farm-diagnostics-overview"', overview)
        self.assertIn("Farm-wide diagnostics overview", overview)
        self.assertIn("Approved field diagnostics scope: soil, weather", overview)
        self.assertIn("Farm benchmark statuses and target/climate-normal statuses are kept separate", overview)
        self.assertIn('id="farm-approved-matrix"', overview)
        self.assertIn('id="farm-soil-context-matrix"', overview)
        self.assertEqual(len(re.findall(r'<tr class="farm-diag-row[^"]*"', overview)), len(self.fields) * 2)
        self.assertEqual(overview.count('class="farm-diag-select"'), len(self.fields) * 2)
        self.assertEqual(overview.count('class="farm-chip farm-chip-'), len(self.fields) * 15)
        for fid in self.fields:
            self.assertEqual(overview.count(f'class="farm-diag-select" data-field-id="{fid}"'), 2, fid)
        approved_match = re.search(r'<table class="farm-matrix farm-approved-matrix" id="farm-approved-matrix">.*?</table>', overview, re.S)
        context_match = re.search(r'<table class="farm-matrix farm-context-matrix" id="farm-soil-context-matrix">.*?</table>', overview, re.S)
        self.assertIsNotNone(approved_match)
        self.assertIsNotNone(context_match)
        approved = approved_match.group(0)
        context = context_match.group(0)
        for header in (
            "Surface organic matter %", "Surface pH (1:1 water)",
            "Apr–Sep precipitation, mm", "GDD base 10 °C",
        ):
            self.assertIn(header, approved)
        for header in (
            "CEC (cmol(+)/kg)", "AWC (cm/cm)", "Texture (clay / sand / silt)",
            "Bulk density (g/cm³)", "Ksat (cm/hr)",
        ):
            self.assertIn(header, context)
        self.assertEqual(approved.count("Farm: "), len(self.fields) * 4)
        self.assertEqual(approved.count("Target: "), len(self.fields) * 2)
        self.assertEqual(approved.count("Normal: "), len(self.fields) * 2)
        self.assertEqual(approved.count("No target set"), 0)
        self.assertEqual(context.count("Farm: "), len(self.fields) * 7)
        self.assertNotIn("Target: ", context)
        self.assertNotIn("Normal: ", context)
        for cid_label in ("CEC", "AWC", "Texture", "Bulk density", "Ksat"):
            self.assertIn(cid_label, context)
        self.assertEqual(context.count("<strong>Clay</strong>"), len(self.fields))
        self.assertEqual(context.count("<strong>Sand</strong>"), len(self.fields))
        self.assertEqual(context.count("<strong>Silt</strong>"), len(self.fields))
        self.assertNotIn("N/P/K", overview)

    def test_crop_history_uses_five_year_cdl_tables(self):
        self.assertEqual(self.data["provenance"]["crop_history_years"], CROP_YEARS)
        self.assertEqual(
            sorted(self.data["provenance"]["cdl_tables"]),
            [str(year) for year in CROP_YEARS],
        )
        self.assertIn("not confirmed grower records", self.data["provenance"]["crop_history_note"])
        for fid, field in self.fields.items():
            cdl = field["cdl"]
            expected = EXPECTED_CROP_SEQUENCES[fid]
            history = cdl["crop_history"]
            self.assertEqual(cdl["history_years"], CROP_YEARS, fid)
            self.assertEqual([row["year"] for row in history], CROP_YEARS, fid)
            self.assertEqual([row["crop_name"] for row in history], expected, fid)
            self.assertEqual(cdl["crop_sequence"], expected, fid)
            self.assertEqual(cdl["sequence_label"], " → ".join(expected), fid)
            self.assertEqual(sorted(cdl["table_paths"]), [str(year) for year in CROP_YEARS], fid)
            self.assertEqual(cdl["crop_match"], expected[0] == expected[-1], fid)
            self.assertIn("not confirmed grower records", cdl["label"], fid)
            for row in history:
                self.assertEqual(row["crop_source"], "cdl", fid)
                self.assertIsNotNone(row["crop_name"], fid)
                self.assertGreater(row["pct"], 80.0, fid)

    def test_weather_groups_and_values(self):
        weather = self.data["weather"]
        groups = {g["id"]: g for g in weather["groups"]}
        self.assertEqual(set(groups), {"A", "B"})
        self.assertEqual(
            groups["A"]["fields"],
            ["ia-r1", "ia-r2", "ia-r3", "ia-r4", "ia-r5", "ia-r6", "ia-r7", "osm-1360330526", "osm-1360336640"],
        )
        self.assertEqual(groups["B"]["fields"], ["osm-1360316041"])
        self.assertEqual(weather["field_to_group"]["ia-r5"], "A")
        self.assertEqual(weather["field_to_group"]["osm-1360316041"], "B")
        a25 = groups["A"]["seasonal_summary"]["2025"]
        a21 = groups["A"]["seasonal_summary"]["2021"]
        self.assertEqual((a25["gdd_base10"], a25["hot_days_ge_30c"], a25["precip_mm"], a25["days"]), (1606.4, 18, 682.9, 183))
        self.assertEqual((a21["gdd_base10"], a21["hot_days_ge_30c"], a21["precip_mm"], a21["days"]), (1788.6, 61, 459.0, 183))
        b25 = groups["B"]["seasonal_summary"]["2025"]
        b21 = groups["B"]["seasonal_summary"]["2021"]
        self.assertEqual((b25["gdd_base10"], b25["hot_days_ge_30c"], b25["precip_mm"], b25["days"]), (1661.2, 22, 712.8, 183))
        self.assertEqual((b21["gdd_base10"], b21["hot_days_ge_30c"], b21["precip_mm"], b21["days"]), (1832.8, 62, 473.4, 183))
        for group in weather["groups"]:
            for year in ("2021", "2025"):
                months = [m["month"] for m in group["monthly"][year]]
                self.assertEqual(months, [4, 5, 6, 7, 8, 9])
            self.assertEqual(len(group["seasonal_summary"]), 5)
        self.assertEqual(len(weather["season_checks"]), 50)
        self.assertTrue(all(c["complete"] for c in weather["season_checks"]))
        self.assertEqual(weather["errors"], [])

    def test_content_exclusions_json_and_html(self):
        json_text = JSON_PATH.read_text(encoding="utf-8")
        guard_html = _strip_base64_data_uris(self.html)
        for text, label in ((json_text, "JSON"), (guard_html, "HTML")):
            lower = text.lower()
            for token in FORBIDDEN_TOKENS:
                self.assertNotIn(token.lower(), lower, f"{label} contains forbidden token {token!r}")
            for key in FORBIDDEN_LEGACY_KEYS:
                self.assertNotIn(key.lower(), lower, f"{label} contains forbidden legacy key {key!r}")
        self.assertIn("no yield, growth-stage or causal claims", guard_html.lower())
        self.assertIn("No pooled multi-year rank", guard_html)
        self.assertIn(AERIAL_USAGE_NOTE, guard_html)

    def test_dated_aerial_context_manifest_and_files(self):
        aerial = self.aerial
        self.assertEqual(aerial["source"]["imagery_year"], 2025)
        self.assertEqual(aerial["source"]["state"], "IA")
        self.assertEqual(aerial["license"]["status"], "public_domain_unrestricted_use")
        self.assertEqual(aerial["usage_note"], AERIAL_USAGE_NOTE)
        self.assertEqual(aerial["attribution"], AERIAL_ATTRIBUTION)
        overview = aerial["overview"]
        self.assertEqual(overview["id"], "field-map-aerial")
        self.assertEqual(overview["acquisition_dates"], ["2025-08-13", "2025-09-08"])
        self.assertTrue(overview["mosaic_seam"])
        self.assertEqual(
            (overview["webp"]["width"], overview["webp"]["height"]), (1520, 1320)
        )
        self.assertEqual(
            (overview["display_size"]["width"], overview["display_size"]["height"]), (760, 660)
        )
        closeups = aerial["closeups"]
        self.assertEqual(sorted(closeups), sorted(self.fields))
        for fid, record in closeups.items():
            self.assertEqual(record["id"], f"aerial-{fid}", fid)
            self.assertEqual(record["acquisition_dates"], EXPECTED_NAIP_DATES[fid], fid)
            self.assertEqual(record["mosaic_seam"], len(EXPECTED_NAIP_DATES[fid]) > 1, fid)
            self.assertEqual((record["webp"]["width"], record["webp"]["height"]), (900, 900), fid)
            self.assertGreater(record["side_m"], 1000.0, fid)
            self.assertEqual(record["buffer_m"], 500.0, fid)
            self.assertTrue(record["boundary_path_d"].startswith("M "), fid)
            self.assertTrue(record["catalog_items"], fid)
            for item in record["catalog_items"]:
                self.assertEqual(item["year"], 2025, fid)
                self.assertEqual(item["state"], "IA", fid)
                self.assertIn("_060_", item["name"], fid)
                self.assertIn("2025", item["name"], fid)
                self.assertIn(item["acquisition_date"], EXPECTED_NAIP_DATES[fid], fid)
        for record in [overview] + list(closeups.values()):
            webp_path = OUT_DIR / record["file"]
            jpeg_path = OUT_DIR / record["jpeg_file"]
            self.assertTrue(webp_path.is_file(), record["file"])
            self.assertTrue(jpeg_path.is_file(), record["jpeg_file"])
            raw = webp_path.read_bytes()
            self.assertEqual(raw[:4], b"RIFF")
            self.assertEqual(raw[8:12], b"WEBP")
            self.assertEqual(len(raw), record["webp"]["bytes"])
            self.assertEqual(
                __import__("hashlib").sha256(raw).hexdigest(), record["webp"]["sha256"]
            )
        summary = self.checks.get("aerial_context") or {}
        self.assertEqual(summary.get("files_verified"), 11)
        self.assertEqual(summary.get("embedded_data_uri_count"), 11)
        self.assertEqual(summary.get("imagery_year"), 2025)
        self.assertEqual(summary.get("license_status"), "public_domain_unrestricted_use")
        self.assertGreater(summary.get("total_webp_bytes", 0), 0)
        self.assertEqual(sorted((summary.get("closeups") or {}).keys()), sorted(self.fields))

    def test_checks_manifest(self):
        self.assertTrue(self.checks["all_passed"])
        names = {c["name"]: c for c in self.checks["checks"]}
        required = {
            "fields_loaded",
            "cdl_crop_history_complete",
            "soil_sources_resolved",
            "staged_soil_manifest_verified",
            "legacy_soil_summary_withheld",
            "soil_surface_indicators_computed",
            "field_diagnostics_computed",
            "ndvi_full_footprint_stats_computed",
            "ndvi_audit_cross_check",
            "ndvi_eligibility_statuses",
            "ndvi_pairing_rules",
            "weather_seasons_complete",
            "terrain_sources_loaded",
            "soil_largest_map_unit_metric_computed",
            "soil_drainage_map_built",
            "greenness_maps_clipped_and_observations_summarized",
            "content_exclusions_json",
            "protected_inputs_unchanged",
        }
        self.assertTrue(required.issubset(names), required - set(names))
        self.assertIn("render_aerial_context_imagery", names)
        for name in required:
            self.assertTrue(names[name]["passed"], name)
        render_checks = [c for c in self.checks["checks"] if c["name"].startswith("render_")]
        self.assertGreaterEqual(len(render_checks), 11)
        self.assertTrue(all(c["passed"] for c in render_checks))
        render_names = {c["name"] for c in render_checks}
        for name in (
            "render_map_all_fields_labelled",
            "render_weather_view",
            "render_overviews_and_field_weather",
            "render_crop_history_option1",
            "render_soil_surface_indicators",
            "render_field_diagnostics",
            "render_soil_drainage_selector",
            "render_interactions_wired",
        ):
            self.assertIn(name, names, name)
        self.assertTrue(self.checks["render"]["all_passed"])
        protected = self.checks["protected_inputs"]
        self.assertEqual(protected["before_sha256"], protected["after_sha256"])
        self.assertTrue(protected["all_unchanged"])
        self.assertEqual(protected["changed"], [])
        self.assertGreaterEqual(protected["files_checked"], 150)
        audit = self.checks["ndvi_summary"]["audit_cross_check"]
        self.assertTrue(audit["available"])
        self.assertEqual(audit["mismatches"], [])
        self.assertEqual(audit["missing_in_audit"], 0)
        self.assertGreater(audit["compared"], 0)
        self.assertEqual(self.checks["dashboard_json_sha256"], __import__("hashlib").sha256(JSON_PATH.read_bytes()).hexdigest())
        self.assertEqual(self.checks["dashboard_html_sha256"], __import__("hashlib").sha256(HTML_PATH.read_bytes()).hexdigest())

    def test_soil_weather_terrain_framing(self):
        self.assertIn(
            "<title>Iowa demo fields (ia-grower / iowa-farm) — soil, weather and terrain dashboard, 2025</title>",
            self.html,
        )
        self.assertIn(
            '<meta name="description" content="Self-contained offline soil, terrain and weather context for Iowa demo fields: '
            'farm-median comparisons, supplied targets and 1991–2020 climate normals, and descriptive observations only.">',
            self.html,
        )
        self.assertIn(
            "<h1>Iowa demo fields in 2025: soil, weather and terrain context</h1>",
            self.html,
        )
        lede = self.html[self.html.find('<p class="lede">'):self.html.find("</p>", self.html.find('<p class="lede">'))]
        self.assertIn("Pick a field on the map to see its mapped soil", lede)
        self.assertIn("shared grid-cell weather", lede)
        self.assertIn("greenness", lede)
        self.assertLess(lede.find("mapped soil"), lede.find("greenness"))
        self.assertIn("<h2>Pick a field for its soil, weather and terrain context</h2>", self.html)
        self.assertIn("<h2>Soil, weather and terrain for the field you picked</h2>", self.html)
        map_note = self.html[
            self.html.find('<h2>Pick a field for its soil, weather and terrain context</h2>'):
            self.html.find('id="map"', self.html.find('<h2>Pick a field for its soil, weather and terrain context</h2>'))
        ]
        self.assertLess(map_note.find("soil, weather and terrain context"), map_note.find("greenness"))
        # Greenness maps and matched comparison stay available as descriptive context.
        self.assertIn("annual greenness map", self.html)
        self.assertIn("matched-year greenness comparison map", self.html)

    def test_html_structure_and_self_contained(self):
        parser = _Collector()
        parser.feed(self.html)
        for sid in ("metric", "map", "greenness-comparison", "visuals", "weather", "soil", "terrain", "interpretation", "provenance"):
            self.assertIn(sid, parser.ids, sid)
        self.assertEqual(
            parser.ids
            & {
                "field-map-svg",
                "comparison-map-svg",
                "observation-strip-svg",
                "matched-pair-diff-svg",
                "weather-figure",
                "weather-svg",
                "monthly-table",
                "month-readout",
                "month-picker",
                "year-primary",
                "year-compare",
                "weather-data",
            },
            {
                "field-map-svg",
                "comparison-map-svg",
                "observation-strip-svg",
                "matched-pair-diff-svg",
                "weather-figure",
                "weather-svg",
                "monthly-table",
                "month-readout",
                "month-picker",
                "year-primary",
                "year-compare",
                "weather-data",
            },
        )
        self.assertEqual(parser.external_refs, [])
        self.assertEqual(parser.script_srcs, [])
        self.assertEqual(parser.link_tags, [])
        self.assertEqual(parser.img_tags, [])
        self.assertNotIn("http://", self.html)
        self.assertNotIn("https://", self.html)
        self.assertEqual(len(re.findall(r"<style>", self.html)), 1)
        self.assertGreaterEqual(len(re.findall(r"<script>", self.html)), 2)
        self.assertIn("addEventListener('click'", self.html)

        svgs = re.findall(r"<svg\b.*?</svg>", self.html, re.S)
        self.assertEqual(len(svgs), 5 + len(self.fields) * 6)
        for svg in svgs:
            ET.fromstring(svg)  # well-formed inline SVG
        self.assertEqual(self.html.count("data:image/webp;base64,"), 1 + len(self.fields))
        map_ids = re.findall(r'<g class="map-field[^\n]*?data-field-id="([^"]+)"', self.html)
        self.assertEqual(sorted(map_ids), sorted(self.fields))
        main_map_slice = self.html[
            self.html.find('id="map"'):self.html.find('id="selected-field"')
        ]
        self.assertIn('id="field-map-aerial"', main_map_slice)
        self.assertLess(
            main_map_slice.find('id="field-map-aerial"'),
            main_map_slice.find('<g class="map-field'),
            "overview imagery must sit beneath selectable field boundaries",
        )
        for date_text in self.aerial["overview"]["acquisition_dates"]:
            self.assertIn(date_text, main_map_slice)
        self.assertIn("date seam", main_map_slice)
        self.assertIn(AERIAL_USAGE_NOTE, main_map_slice)
        self.assertIn(AERIAL_ATTRIBUTION, main_map_slice)
        comparison_ids = re.findall(r'<g class="comparison-field[^\n]*?data-field-id="([^"]+)"', self.html)
        self.assertEqual(sorted(comparison_ids), sorted(self.fields))
        self.assertEqual(len(re.findall(r'<g class="strip-panel" data-field-id="', self.html)), 10)
        diff_ids = re.findall(r'<g class="diff-row" data-field-id="([^"]+)"', self.html)
        self.assertEqual(diff_ids, ELIGIBLE)
        detail_ids = re.findall(r'<article class="field-detail[^"]*" data-field-id="([^"]+)"', self.html)
        self.assertEqual(sorted(detail_ids), sorted(self.fields))
        focus_articles = dict(
            re.findall(
                r'<article class="field-focus[^"]*"[^>]*data-field-id="([^"]+)"[^>]*>(.*?)</article>',
                self.html,
                re.S,
            )
        )
        self.assertEqual(sorted(focus_articles), sorted(self.fields))
        detail_articles = dict(
            re.findall(
                r'<article class="field-detail[^"]*" data-field-id="([^"]+)"[^>]*>(.*?)</article>',
                self.html,
                re.S,
            )
        )
        self.assertEqual(sorted(detail_articles), sorted(self.fields))
        for fid, field in self.fields.items():
            article = focus_articles[fid]
            detail_article = detail_articles[fid]
            for layer_name in ("greenness", "soil", "terrain"):
                self.assertIn(f'layer-{layer_name}-{fid}', article, fid)
            self.assertIn("greenness-boundary", article, fid)
            self.assertIn("clipped to the field boundary", article, fid)
            self.assertIn("Edge pixels and uneven observations can still affect the map", article, fid)
            self.assertIn("not to identify problem areas or causes", article, fid)
            self.assertIn("Usable observations per field pixel", article, fid)
            self.assertNotIn("Largest single mapped soil map unit:", article, fid)
            self.assertNotIn("soil-metric-main", article, fid)
            self.assertIn("Largest single mapped soil map unit:", detail_article, fid)
            self.assertRegex(detail_article, r"Largest single mapped soil map unit: <strong>[0-9.]+% of field</strong>", fid)
            self.assertIn("Calculation, coverage, joins and limitations", detail_article, fid)
            indicators = field["layers"]["soil"]["surface_indicators"]
            expected_om = f"{indicators['surface_organic_matter_pct']:.2f}"
            expected_ph = f"{indicators['surface_ph_water']:.2f}"
            self.assertIn('class="soil-surface-indicators"', article, fid)
            self.assertIn("Organic matter, surface horizon", article, fid)
            self.assertIn("pH, 1:1 water, surface horizon", article, fid)
            self.assertIn(f'class="soil-surface-value">{expected_om}<span>%</span>', article, fid)
            self.assertIn(f'class="soil-surface-value">{expected_ph}</p>', article, fid)
            self.assertIn("How the surface organic matter and pH estimates are calculated", article, fid)
            self.assertIn("SSURGO soil-survey estimate, not a field soil test", article, fid)
            self.assertIn("Surface-horizon indicators (SSURGO survey estimate, not field soil tests):", detail_article, fid)
            self.assertIn(f'id="layer-greenness-pair-{fid}"', detail_article, fid)
            self.assertIn("Clipped annual greenness composite maps", detail_article, fid)
            self.assertEqual(detail_article.count("<image "), 2, fid)
            self.assertIn(f'id="aerial-{fid}"', article, fid)
            self.assertEqual(article.count("<image "), 4, fid)
            self.assertIn("USDA NAIP 2025 dated landscape context", article, fid)
            self.assertIn(AERIAL_USAGE_NOTE, article, fid)
            self.assertIn(AERIAL_ATTRIBUTION, article, fid)
            for date_text in self.aerial["closeups"][fid]["acquisition_dates"]:
                self.assertIn(date_text, article, fid)
            if self.aerial["closeups"][fid]["mosaic_seam"]:
                self.assertIn("date seam", article, fid)
            else:
                self.assertNotIn("date seam", article, fid)
            expected_soil_label = (
                "Validated read-only soil map"
                if field["soil"]["source_kind"] == "staged_not_promoted"
                else "Existing soil map — not validation-gated"
            )
            self.assertIn(expected_soil_label, article, fid)
            self.assertIn("SSURGO-reported drainage class for the dominant mapped component", article, fid)
            self.assertIn('data-soil-view="component"', article, fid)
            self.assertIn(
                'class="soil-view-btn is-active" data-soil-view-target="component" aria-pressed="true"',
                article,
                fid,
            )
            self.assertIn('data-soil-view-panel="drainage" hidden', article, fid)
            self.assertIn('data-drainage-src="data:image/png,', article, fid)
            self.assertIn("CDL-mapped crops, 2021–2025 (not confirmed grower records):", article, fid)
            self.assertIn('class="crop-mini-grid"', article, fid)
            self.assertIn(
                f'class="field-crop-history" data-field-id="{fid}" data-crop-view="field"',
                article,
                fid,
            )
            self.assertIn(
                '<span class="field-crop-toggle-btn is-active" aria-current="true">This field</span>',
                article,
                fid,
            )
            self.assertIn(
                'class="field-crop-toggle-btn field-crop-overview-link" '
                'data-crop-overview-target="crop-overview" '
                'aria-controls="overview-panel-crop">Whole farm</button>',
                article,
                fid,
            )
            self.assertIn(
                f'class="field-crop-panel field-crop-this" id="field-crop-this-{fid}" '
                'data-crop-view-panel="field"',
                article,
                fid,
            )
            self.assertNotIn('data-crop-view-target="whole-farm"', article, fid)
            self.assertNotIn('field-crop-whole-table', article, fid)
            self.assertNotIn(f'id="field-crop-whole-{fid}"', article, fid)
            self.assertNotIn("Same mapped crop", article, fid)
            for row in field["cdl"]["crop_history"]:
                self.assertIn(f'<span class="crop-mini-year">{row["year"]}</span>', article, fid)
                self.assertIn(f'>{row["crop_name"]}</span>', article, fid)
            self.assertIn("Dominant mapped soil components", article, fid)
            self.assertIn("A map unit can contain several components", article, fid)
            self.assertIn(
                "Missing-value counts are SSURGO survey-table rows, not field samples and not percentages of the field",
                article,
                fid,
            )
            soil = field["soil"]
            rows = soil["tabular_rows"]
            if soil["ph_cacl2_missing_rows"] == 0:
                self.assertIn(f"no missing survey-table rows (0 of {rows} rows)", article, fid)
            else:
                self.assertIn(
                    f"is missing for {soil['ph_cacl2_missing_rows']} of {rows} survey-table rows",
                    article,
                    fid,
                )
            self.assertIn(f"all {rows} survey-table rows (0 populated", article, fid)
            if fid in LIVE_SOIL_FIELDS:
                self.assertIn("has not passed the staging validation", article, fid)
            else:
                self.assertNotIn("has not passed the staging validation", article, fid)
            self.assertIn(
                "Annual maps use different inputs from the matched-image comparison",
                article,
                fid,
            )
            self.assertIn("individual same-sensor scene rasters", article, fid)
        self.assertEqual(self.html.count("has not passed the staging validation"), 3)
        lower_html = self.html.lower()
        self.assertNotIn("soil types", lower_html)
        self.assertNotIn("soil-type", lower_html)
        self.assertIn("A map unit can contain several components", self.html)
        overview_match = re.search(
            r'<section class="crop-overview" id="crop-overview".*?</section>',
            self.html,
            re.S,
        )
        self.assertIsNotNone(overview_match)
        overview = overview_match.group(0)
        self.assertIn("Compact overview: CDL-mapped crops, 2021–2025", overview)
        self.assertIn("not confirmed grower records", overview)
        self.assertIn('class="crop-table crop-table-tinted"', overview)
        self.assertEqual(self.html.count('class="crop-table crop-table-tinted"'), 1)
        self.assertEqual(overview.count('class="crop-chip"'), len(self.fields) * len(CROP_YEARS))
        self.assertNotIn("Sequence", overview)
        self.assertNotIn("Same mapped crop", self.html)
        self.assertIn(
            "CDL-mapped crops can differ between the comparison years; "
            "NDVI comparisons are descriptive and are not adjusted for crop type.",
            self.html,
        )
        self.assertIn("not confirmed grower records", overview)
        for fid in self.fields:
            self.assertIn(f'<th scope="row">{fid}</th>', overview)
        for fid, field in self.fields.items():
            for crop in field["cdl"]["crop_sequence"]:
                self.assertIn(f'>{crop}</span>', overview)
        self.assertNotIn("→", self.html)
        self.assertIn("background:#FBF1D6;border-color:#D19B2C;color:#3D2A00", self.html)
        self.assertIn("background:#E1F0E5;border-color:#3F8F62;color:#123B25", self.html)
        self.assertIn("Iowa demo fields", self.html)
        self.assertIn("not fields belonging to a verified single farm", self.html)
        self.assertNotIn("Your fields in", self.html)
        self.assertIn("April–September 2025 had more total rainfall than 2021", self.html)
        self.assertIn(
            "For the six eligible fields, the median difference across the matched NDVI image pairs was lower in 2025",
            self.html,
        )
        self.assertIn("does not prove that rainfall caused the difference in greenness", self.html)
        self.assertIn("does not rule out shorter dry periods", self.html)
        self.assertIn(
            "Coarse fallback terrain model — not directly comparable to the 1 m fields",
            focus_articles["ia-r1"],
        )
        self.assertIn("overlap is a reason to investigate, not proof of a cause", self.html.lower())
        details_tag = re.search(r'<details\b[^>]*\bid="details"[^>]*>', self.html)
        self.assertIsNotNone(details_tag)
        self.assertNotRegex(details_tag.group(0), r"\bopen\b")
        main_markers = [
            'id="map"',
            'id="selected-field"',
            'id="interpretation"',
            'id="overviews"',
            'id="details"',
        ]
        indices = [self.html.find(marker) for marker in main_markers]
        self.assertTrue(all(index != -1 for index in indices))
        self.assertEqual(indices, sorted(indices))
        map_index = self.html.find('id="map"')
        selected_index = self.html.find('id="selected-field"')
        overview_index = self.html.find('id="overviews"')
        details_index = self.html.find('id="details"')
        self.assertGreater(self.html.find('id="crop-overview"'), overview_index)
        self.assertLess(self.html.find('id="crop-overview"'), details_index)
        self.assertNotIn('id="crop-overview"', self.html[map_index:selected_index])
        self.assertGreater(self.html.find('id="weather"'), overview_index)
        self.assertLess(self.html.find('id="weather"'), details_index)
        self.assertNotIn('id="weather"', self.html[selected_index:overview_index])
        overview_toggle_html = self.html[overview_index:details_index]
        self.assertEqual(overview_toggle_html.count('class="overview-toggle-btn"'), 2)
        self.assertIn('data-overview-target="crop-overview" aria-expanded="false"', overview_toggle_html)
        self.assertIn('data-overview-target="weather" aria-expanded="false"', overview_toggle_html)
        self.assertIn('id="overview-panel-crop" data-overview-panel="crop-overview" hidden', overview_toggle_html)
        self.assertIn('id="overview-panel-weather" data-overview-panel="weather" hidden', overview_toggle_html)
        for tech_id in ("greenness-comparison", "metric", "field-technical", "visuals", "soil", "terrain", "provenance"):
            self.assertGreater(self.html.find(f'id="{tech_id}"'), details_index, tech_id)
        self.assertEqual(len(re.findall(r'class="field-select-btn', self.html)), 10)
        self.assertEqual(len(re.findall(r'class="filter-btn', self.html)), 0)
        self.assertEqual(len(re.findall(r'class="comparison-select-btn', self.html)), 6)
        self.assertEqual(len(re.findall(r'<article class="comparison-detail', self.html)), 10)
        self.assertEqual(len(re.findall(r'class="comparison-reason-item"', self.html)), 4)
        self.assertEqual(len(re.findall(r'class="weather-tab', self.html)), 0)
        self.assertEqual(len(re.findall(r'<article class="weather-panel', self.html)), 0)
        self.assertEqual(len(re.findall(r'class="soil-view-btn', self.html)), 2 * len(self.fields))
        for fid in SUPPRESSED:
            self.assertIn(f"data-field-id=\"{fid}\" data-status=\"insufficient\"", self.html)
            for reason in self.fields[fid]["ndvi"]["suppression_reasons"]:
                self.assertIn(reason, self.html)
        for fid in ELIGIBLE:
            self.assertIn(f"{EXPECTED_MEDIANS[fid]:+.4f}", self.html)
        self.assertIn("53/53", self.html)
        self.assertIn("not_promoted", self.html)
        self.assertIn("ssurgo_summary.csv", self.html)
        self.assertIn("not parsed or displayed", self.html)
        self.assertIn("Copernicus GLO-30 DSM", self.html)
        self.assertIn("1 m USGS 3DEP DEM", self.html)
        for field in self.data["fields"]:
            self.assertIn(field["soil"]["package_path"], self.html)
            for item in field["soil"]["input_files"]:
                self.assertIn(item["path"], self.html)

    def test_main_field_selection_and_separate_comparison_map_accessibility(self):
        # Main field view: all ten fields selectable with amber selected / indigo unselected styling.
        main_map = self.html[
            self.html.find('id="map"'):self.html.find('id="selected-field"')
        ]
        main_groups = re.findall(r'<g class="map-field[^>]*>', main_map)
        self.assertEqual(len(main_groups), 10)
        for block in main_groups:
            self.assertIn('class="map-field', block)
            self.assertIn('tabindex="0"', block)
            self.assertIn('role="button"', block)
            self.assertNotIn("eligible", block)
            self.assertNotIn("insufficient", block)
            self.assertNotIn("data-status", block)
        self.assertEqual(main_map.count('class="field-casing"'), 10)
        self.assertEqual(main_map.count('class="field-shape"'), 10)
        main_group_bodies = re.findall(r'<g class="map-field[^>]*>.*?</g>', main_map, re.S)
        self.assertEqual(len(main_group_bodies), 10)
        for block in main_group_bodies:
            self.assertEqual(block.count('class="field-casing"'), 1)
            self.assertEqual(block.count('class="field-shape"'), 1)
            self.assertLess(block.find('class="field-casing"'), block.find('class="field-shape"'))
        self.assertIn(".field-casing{fill:none;stroke:#0f172a;stroke-opacity:.8;stroke-width:5", self.html)
        self.assertIn(".field-shape{fill:transparent;fill-opacity:0;stroke:#4F46E5;stroke-width:3", self.html)
        self.assertIn(".map-field:hover .field-shape{stroke:#6366F1;stroke-width:3.4}", self.html)
        self.assertIn(".map-field.is-selected .field-casing{stroke:#0f172a;stroke-opacity:1;stroke-width:8}", self.html)
        self.assertIn(
            ".map-field.is-selected .field-shape{fill:#FFB300;fill-opacity:.22;stroke:#FFB300;stroke-width:4.5}",
            self.html,
        )
        self.assertIn(".map-field:focus-visible .field-casing{stroke:#1d4ed8;stroke-width:5", self.html)
        self.assertIn(".map-field:focus-visible .field-shape{stroke:#ffffff;stroke-width:3}", self.html)
        self.assertIn("Selected field — amber outline and wash", main_map)
        self.assertIn("Unselected — indigo outline, no fill", main_map)
        self.assertIn("All 10 fields selectable · status on separate comparison map", main_map)
        self.assertIn('class="map-key"', main_map)
        main_map_svg_match = re.search(r'<svg id="field-map-svg".*?</svg>', main_map, re.S)
        self.assertIsNotNone(main_map_svg_match)
        self.assertNotIn('class="map-legend"', main_map_svg_match.group(0))
        self.assertNotIn('class="filter-btn', main_map)
        self.assertNotIn("amber fields", main_map)
        self.assertNotIn("Teal fields", main_map)
        self.assertEqual(len(re.findall(r'class="field-select-btn', main_map)), 10)
        for fid in self.fields:
            self.assertIn(f'data-field-id="{fid}"', main_map)

        # Separate comparison map: eligible selectable, ineligible faded grey with keyboard-accessible reasons.
        comparison_map = self.html[
            self.html.find('id="greenness-comparison"'):self.html.find('id="metric"')
        ]
        self.assertIn('id="comparison-map-svg"', comparison_map)
        self.assertNotIn("aerial", comparison_map.lower())
        self.assertNotIn("<image", comparison_map)
        self.assertNotIn("data:image/", comparison_map)
        comp_groups = {
            m.group(1): m.group(0)
            for m in re.finditer(
                r'<g class="comparison-field[^"]*"[^>]*data-field-id="([^"]+)"[^>]*>',
                comparison_map,
            )
        }
        self.assertEqual(sorted(comp_groups), sorted(self.fields))
        self.assertEqual(comparison_map.count('class="comparison-shape eligible"'), 6)
        self.assertEqual(comparison_map.count('class="comparison-shape ineligible"'), 4)
        for fid in ELIGIBLE:
            block = comp_groups[fid]
            self.assertIn("comparison-field eligible", block)
            self.assertIn('tabindex="0"', block)
            self.assertIn('role="button"', block)
            self.assertIn('aria-pressed="', block)
        for fid in SUPPRESSED:
            block = comp_groups[fid]
            self.assertIn("comparison-field ineligible", block)
            self.assertIn('tabindex="0"', block)
            self.assertIn('role="button"', block)
            self.assertIn('aria-disabled="true"', block)
            self.assertIn(f'aria-describedby="comparison-reason-{fid}"', block)
            decoded = html.unescape(block)
            for reason in self.fields[fid]["ndvi"]["suppression_reasons"]:
                self.assertIn(reason, decoded, fid)
            reason_match = re.search(
                rf'<li class="comparison-reason-item" id="comparison-reason-{re.escape(fid)}".*?</li>',
                comparison_map,
                re.S,
            )
            self.assertIsNotNone(reason_match, fid)
            reason_text = html.unescape(reason_match.group(0))
            for reason in self.fields[fid]["ndvi"]["suppression_reasons"]:
                self.assertIn(reason, reason_text, fid)
        self.assertIn(".comparison-shape.ineligible{fill:#e2e8f0", self.html)
        self.assertIn(".comparison-field:focus-visible .comparison-shape", self.html)
        self.assertIn('id="comparison-status" aria-live="polite"', comparison_map)
        self.assertIn("addEventListener('focus'", self.html)
        self.assertIn("selectComparisonField(fid)", self.html)
        self.assertIn("cannot be compared", comparison_map)
        self.assertIn("Faded grey fields cannot be compared", comparison_map)
        self.assertIn("Fields that cannot be compared", comparison_map)

        # All ten selected-field cards keep full layer content without leading with eligibility badges.
        focus_articles = re.findall(
            r'<article class="field-focus[^"]*"[^>]*>.*?</article>',
            self.html,
            re.S,
        )
        self.assertEqual(len(focus_articles), 10)
        for block in focus_articles:
            self.assertNotIn("badge-eligible", block)
            self.assertNotIn("badge-insufficient", block)

    def test_overviews_toggle_and_per_field_weather(self):
        overview_index = self.html.find('id="overviews"')
        details_index = self.html.find('id="details"')
        self.assertGreater(overview_index, -1)
        self.assertGreater(details_index, overview_index)
        overview_html = self.html[overview_index:details_index]
        self.assertIn('id="overviews-heading">Crop &amp; weather overview</h2>', overview_html)
        self.assertIn('Two optional overviews sit at the bottom of the page', overview_html)
        self.assertEqual(overview_html.count('class="overview-toggle-btn"'), 2)
        self.assertIn(
            'class="overview-toggle-btn" data-overview-target="crop-overview" '
            'aria-expanded="false" aria-controls="overview-panel-crop">Crop overview</button>',
            overview_html,
        )
        self.assertIn(
            'class="overview-toggle-btn" data-overview-target="weather" '
            'aria-expanded="false" aria-controls="overview-panel-weather">Weather overview</button>',
            overview_html,
        )
        self.assertEqual(overview_html.count('aria-expanded="true"'), 0)
        self.assertIn('id="overview-panel-crop" data-overview-panel="crop-overview" hidden', overview_html)
        self.assertIn('id="overview-panel-weather" data-overview-panel="weather" hidden', overview_html)
        self.assertIn('id="crop-overview"', overview_html)
        self.assertIn('id="weather"', overview_html)
        self.assertIn("Crop &amp; weather overview", overview_html)

        focus_articles = {
            match.group(1): match.group(0)
            for match in re.finditer(
                r'<article class="field-focus[^"]*"[^>]*data-field-id="([^"]+)"[^>]*>.*?</article>',
                self.html,
                re.S,
            )
        }
        weather_groups = {g["id"]: g for g in self.data["weather"]["groups"]}
        self.assertEqual(len(focus_articles), len(self.fields))
        for fid, field in self.fields.items():
            body = focus_articles[fid]
            group = weather_groups[field["weather_group"]]
            gid = group["id"]
            count = int(group["field_count"])
            block_match = re.search(
                r'<section class="field-weather".*?</section>',
                body,
                re.S,
            )
            self.assertIsNotNone(block_match, fid)
            block = block_match.group(0)
            self.assertIn(f'id="field-weather-heading-{fid}"', block)
            self.assertIn("Weather over the years, 2021–2025", block)
            share_note = (
                f"Shared grid-cell weather series {gid} — identical for {count} of {len(self.fields)} fields."
                if count > 1
                else f"Grid-cell weather series {gid} — only this field uses this series."
            )
            self.assertIn(share_note, block)
            self.assertIn("not an on-farm station record", block)
            chart_match = re.search(
                rf'<svg class="field-weather-svg" id="field-weather-svg-{re.escape(fid)}".*?</svg>',
                block,
                re.S,
            )
            self.assertIsNotNone(chart_match, fid)
            chart = chart_match.group(0)
            ET.fromstring(chart)
            self.assertIn(f'Series {gid} seasonal weather for {fid}, 2021–2025', chart)
            self.assertEqual(chart.count('class="fw-rain-bar"'), 5, fid)
            self.assertEqual(chart.count('class="fw-gdd-bar"'), 5, fid)
            self.assertEqual(chart.count('class="fw-point max"'), 5, fid)
            self.assertEqual(chart.count('class="fw-point min"'), 5, fid)
            self.assertEqual(chart.count('class="fw-line max"'), 1, fid)
            self.assertEqual(chart.count('class="fw-line min"'), 1, fid)
            self.assertIn('<circle class="fw-point max"', chart)
            self.assertIn('<polygon class="fw-point min"', chart)
            for year in range(2021, 2026):
                record = group["seasonal_summary"][str(year)]
                self.assertIn(f'<th scope="row">{year}</th>', block, fid)
                self.assertIn(f'<td class="num">{record["precip_mm"]:.1f}</td>', block, fid)
                self.assertIn(f'<td class="num">{record["gdd_base10"]:.1f}</td>', block, fid)
                self.assertIn(f'<td class="num">{record["mean_tmax_c"]:.2f}</td>', block, fid)
                self.assertIn(f'<td class="num">{record["mean_tmin_c"]:.2f}</td>', block, fid)
            self.assertIn(
                f"Series {gid} seasonal weather, April–September, 2021–2025 (5 seasons, 183 days each)",
                block,
            )
            self.assertIn(
                f'class="field-weather-link" data-weather-series="{gid}" '
                'aria-controls="overview-panel-weather"',
                block,
            )
            self.assertIn(f"View monthly weather for series {gid}", block)
            self.assertIn("Seasonal totals do not capture shorter dry periods", block)
        self.assertIn(
            ".field-weather-body{display:grid;grid-template-columns:minmax(0,1.45fr) minmax(0,1fr)",
            self.html,
        )
        self.assertIn(".field-weather-chart{margin:0;min-width:0;overflow:visible}", self.html)
        self.assertIn(
            ".field-weather-svg{display:block;width:100%;height:auto;min-width:0;max-width:100%}",
            self.html,
        )
        self.assertIn(
            ".field-weather-table-wrap{margin:0;min-width:0;max-width:100%;overflow:visible;",
            self.html,
        )
        self.assertIn(".field-weather-table{font-size:.78rem;width:100%;min-width:0}", self.html)
        self.assertIn(
            ".field-weather-table thead th{font-size:.68rem;position:static;white-space:normal;line-height:1.15}",
            self.html,
        )
        self.assertIn(
            "@media (max-width:980px){.field-weather-body{grid-template-columns:minmax(0,1fr)}}",
            self.html,
        )
        self.assertNotIn("min-width:520px", self.html)
        self.assertNotIn("min-width:370px", self.html)

    def test_interactive_weather_figure_markup_and_payload(self):
        weather_match = re.search(r'<section id="weather".*?</section>', self.html, re.S)
        self.assertIsNotNone(weather_match)
        weather_html = weather_match.group(0)
        self.assertEqual(weather_html.count('class="weather-tab'), 0)
        self.assertEqual(weather_html.count('<article class="weather-panel'), 0)
        self.assertEqual(weather_html.count('id="weather-figure"'), 1)
        self.assertEqual(weather_html.count('class="weather-figure"'), 1)
        self.assertEqual(weather_html.count('id="weather-svg"'), 1)
        self.assertEqual(weather_html.count('id="monthly-table"'), 1)
        self.assertEqual(weather_html.count('id="month-readout"'), 1)
        self.assertEqual(weather_html.count('id="month-picker"'), 1)
        self.assertEqual(weather_html.count('class="series-btn"'), 2)
        self.assertEqual(weather_html.count('class="series-btn'), 2)
        self.assertEqual(weather_html.count('class="month-btn"'), 6)
        weather_svg_match = re.search(r'<svg id="weather-svg".*?</svg>', weather_html, re.S)
        self.assertIsNotNone(weather_svg_match)
        weather_svg = weather_svg_match.group(0)
        self.assertEqual(len(re.findall(r'<rect class="month-hit"', weather_svg)), 6)
        self.assertIn('<option value="none">No comparison</option>', weather_html)
        for year in ("2021", "2022", "2023", "2024", "2025"):
            self.assertIn(f'<option value="{year}"', weather_html)
        self.assertIn('<option value="2025" selected>2025</option>', weather_html)
        self.assertIn('<option value="2021" selected>2021</option>', weather_html)
        self.assertIn('data-series="A" aria-pressed="true"', weather_html)
        self.assertIn('data-series="B" aria-pressed="false"', weather_html)
        self.assertIn('Series A — 9 fields share one daily grid-cell record', weather_html)
        self.assertIn('Series A weather for 2025 compared with 2021, April to September', weather_html)
        self.assertIn("Monthly weather values for series A (9 fields), 2025 compared with 2021", weather_html)
        self.assertIn('<button type="button" class="month-btn" data-month="4" aria-pressed="true">April</button>', weather_html)
        self.assertEqual(weather_html.count('aria-pressed="true"'), 3)  # series A, April, April month hit
        for month_label in ("April", "May", "June", "July", "August", "September"):
            self.assertIn(f'>{month_label}</button>', weather_html)
            self.assertIn(f'<th scope="row">{month_label}</th>', weather_html)
        # Approved figure geometry/controls: bars, Tmax circle/Tmin diamond lines, aligned GDD panel, keyboard/touch month targets.
        self.assertIn('class="bar bar-primary rain"', weather_html)
        self.assertIn('class="bar bar-compare rain"', weather_html)
        self.assertIn('class="bar bar-primary gdd"', weather_html)
        self.assertIn('class="bar bar-compare gdd"', weather_html)
        self.assertIn("temp-line primary tmax", weather_html)
        self.assertIn("temp-line primary tmin", weather_html)
        self.assertIn("temp-line compare tmax", weather_html)
        self.assertIn("temp-line compare tmin", weather_html)
        self.assertIn("temp-point primary tmax", weather_html)
        self.assertIn("temp-point primary tmin", weather_html)
        self.assertIn('<circle class="temp-point', weather_html)
        self.assertIn('<polygon class="temp-point', weather_html)
        self.assertIn('class="month-hit"', weather_html)
        self.assertIn('tabindex="0" role="button"', weather_html)
        self.assertIn('aria-label="April 2025, series A.', weather_html)
        self.assertIn('April 2025</strong>', weather_html)
        self.assertIn('vs 2021</span>', weather_html)
        self.assertIn('<table id="monthly-table">', weather_html)
        self.assertNotRegex(weather_html, r'<table id="monthly-table"[^>]*hidden')
        self.assertIn('class="weather-seasonal-summaries"', weather_html)
        self.assertIn('Series A seasonal weather summary, April 1 – September 30', weather_html)
        self.assertIn('Series B seasonal weather summary, April 1 – September 30', weather_html)
        self.assertIn('weather-source-context', weather_html)
        self.assertIn('NASA POWER', weather_html)
        self.assertIn('WeatherFigure.init', weather_html)
        self.assertIn('addEventListener', weather_html)
        self.assertIn('ArrowRight', weather_html)
        payload_match = re.search(
            r'<script type="application/json" id="weather-data">(.*?)</script>',
            weather_html,
            re.S,
        )
        self.assertIsNotNone(payload_match)
        payload = json.loads(payload_match.group(1))
        self.assertEqual(payload["availableYears"], [2021, 2022, 2023, 2024, 2025])
        self.assertEqual(payload["defaultPrimary"], 2025)
        self.assertEqual(payload["defaultCompare"], 2021)
        self.assertEqual([g["id"] for g in payload["groups"]], ["A", "B"])
        self.assertEqual(payload["groups"][0]["fieldCount"], 9)
        self.assertEqual(payload["groups"][1]["fieldCount"], 1)
        self.assertEqual(payload["groups"][0]["fields"], self.data["weather"]["groups"][0]["fields"])
        self.assertEqual(payload["groups"][1]["fields"], self.data["weather"]["groups"][1]["fields"])
        for group in payload["groups"]:
            self.assertEqual(
                sorted(int(y) for y in group["monthly"].keys()),
                [2021, 2022, 2023, 2024, 2025],
            )
            for year in ("2021", "2025"):
                self.assertEqual([row["month"] for row in group["monthly"][year]], [4, 5, 6, 7, 8, 9])
            for row in group["monthly"]["2025"]:
                for key in ("precip_mm", "mean_tmax_c", "mean_tmin_c", "gdd_base10"):
                    self.assertIsInstance(row[key], (int, float))
        for group in self.data["weather"]["groups"]:
            self.assertIn(f'Series {group["id"]} seasonal weather summary, April 1 – September 30', weather_html)
            self.assertIn(f"Weather series {group['id']}", weather_html)
        self.assertEqual(self.html.count("data:image/webp;base64,"), 1 + len(self.fields))

    def test_map_labels_and_svg_text_layout(self):
        from render_charts import _rects_overlap, place_map_labels

        placements = place_map_labels(self.data["map"])
        self.assertEqual(set(placements), set(self.fields))
        rects: dict[str, list[float]] = {}
        for fid, p in placements.items():
            width = len(fid) * 6.8 + 10.0
            x, y, anchor = float(p["x"]), float(p["y"]), p["anchor"]
            if anchor == "start":
                rect = [x, y - 12.5, x + width, y + 4.5]
            elif anchor == "end":
                rect = [x - width, y - 12.5, x, y + 4.5]
            else:
                rect = [x - width / 2.0, y - 12.5, x + width / 2.0, y + 4.5]
            self.assertGreaterEqual(rect[0], 0, fid)
            self.assertLessEqual(rect[2], self.data["map"]["width"], fid)
            self.assertGreaterEqual(rect[1], 0, fid)
            self.assertLessEqual(rect[3], self.data["map"]["height"], fid)
            rects[fid] = rect
        fids = list(rects)
        for i in range(len(fids)):
            for j in range(i + 1, len(fids)):
                self.assertFalse(_rects_overlap(rects[fids[i]], rects[fids[j]]), f"{fids[i]} overlaps {fids[j]}")
        self.assertEqual(_text_svg_geometry_issues(self.html), [])

    def test_scripts_compile(self):
        for script in sorted(SCRIPTS_DIR.glob("*.py")):
            proc = subprocess.run(
                [sys.executable, "-m", "py_compile", str(script)],
                capture_output=True, text=True,
            )
            self.assertEqual(proc.returncode, 0, f"{script.name}: {proc.stderr}")
        # Inline interactive script must pass Node's syntax check when Node is available.
        node = shutil.which("node")
        if node:
            with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as handle:
                handle.write(self.html.split("<script>")[-1].split("</script>")[0])
                script_path = handle.name
            try:
                proc = subprocess.run([node, "--check", script_path], capture_output=True, text=True)
                self.assertEqual(proc.returncode, 0, proc.stderr)
            finally:
                os.unlink(script_path)

    def test_js_interactions(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        smoke = TEST_DIR / "interaction_smoke.mjs"
        self.assertTrue(smoke.is_file())
        proc = subprocess.run([node, str(smoke), str(HTML_PATH)], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        payload = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertTrue(payload["ok"], payload)
        self.assertGreaterEqual(len(payload["checks"]), 6)


class DiagnosticsTargetUnitTests(unittest.TestCase):
    def test_absent_targets_keep_null_and_no_target_set(self):
        import copy

        import build_dashboard as bd

        missing, meta = bd.load_diagnostics_targets(
            Path(tempfile.gettempdir()) / "definitely-missing-diagnostics-targets.json",
            explicit=False,
        )
        self.assertEqual(missing, {})
        self.assertFalse(meta["available"])
        self.assertIsNone(meta["sha256"])
        with self.assertRaises(SystemExit):
            bd.load_diagnostics_targets(
                Path(tempfile.gettempdir()) / "definitely-missing-diagnostics-targets.json",
                explicit=True,
            )

        data = json.loads(JSON_PATH.read_text(encoding="utf-8"))
        fields = copy.deepcopy(data["fields"])
        diagnostics = bd.build_field_diagnostics(fields, data["weather"], {}, meta, 2025)
        self.assertFalse(diagnostics["targets_file"]["available"])
        self.assertEqual(diagnostics["target_status_counts"], {"no_target_set": 40})
        self.assertEqual(diagnostics["indicator_count_per_field"], 4)
        context_summary = diagnostics["soil_context"]
        self.assertEqual(context_summary["target_status_counts"], {"no_target_set": 70})
        for field in fields:
            for ind in field["field_diagnostics"]["indicators"]:
                self.assertIsNone(ind["target"], f"{field['field_id']}/{ind['id']}")
                self.assertEqual(ind["target_status"], "no_target_set", f"{field['field_id']}/{ind['id']}")
                self.assertEqual(ind["target_status_label"], "No target set", f"{field['field_id']}/{ind['id']}")
                self.assertIn(ind["benchmark"]["status"], (
                    "above_median", "below_median", "at_median",
                    "above_average", "below_average", "at_average", "not_compared",
                ))
        # A weather normal missing for a series must stay no_target_set, not borrow the other series.
        defs, real_meta = bd.load_diagnostics_targets(Path(data["field_diagnostics"]["targets_file"]["path"]))
        partial = {k: copy.deepcopy(v) for k, v in defs.items()}
        partial["weather_precip_mm"]["by_weather_series"].pop("B")
        fields2 = copy.deepcopy(data["fields"])
        diagnostics2 = bd.build_field_diagnostics(fields2, data["weather"], partial, real_meta, 2025)
        os_b_field = next(f for f in fields2 if f["field_id"] == "osm-1360316041")
        precip = next(i for i in os_b_field["field_diagnostics"]["indicators"] if i["id"] == "weather_precip_mm")
        self.assertIsNone(precip["target"])
        self.assertEqual(precip["target_status"], "no_target_set")
        self.assertAlmostEqual(precip["benchmark"]["value"], 552.0, places=1)
        self.assertEqual(precip["benchmark"]["status"], "above_average")
        self.assertTrue(diagnostics2["targets_file"]["available"])

    def test_target_status_helpers_keep_benchmark_and_target_separate(self):
        import build_dashboard as bd

        normal = {"value": 606.3, "target_type": "climate_normal", "operator": "reference"}
        self.assertEqual(bd._diagnostic_target_status(682.9, normal, "weather_precip_mm"), ("above_normal", "Above 30-yr normal"))
        self.assertEqual(bd._diagnostic_target_status(500.0, normal, "weather_precip_mm"), ("below_normal", "Below 30-yr normal"))
        self.assertEqual(bd._diagnostic_target_status(606.3, normal, "weather_precip_mm"), ("at_normal", "At 30-yr normal"))
        threshold = {"value": 4.6, "target_type": "interpretation_threshold", "operator": ">="}
        self.assertEqual(bd._diagnostic_target_status(4.54, threshold, "surface_organic_matter_pct"), ("below_target", "Below target"))
        self.assertEqual(bd._diagnostic_target_status(4.63, threshold, "surface_organic_matter_pct"), ("meets_target", "Meets target"))
        self.assertEqual(bd._diagnostic_target_status(None, None, "soil_cec7"), ("no_target_set", "No target set"))
        self.assertEqual(bd._diagnostic_target_status(2.1, None, "soil_cec7"), ("no_target_set", "No target set"))
        self.assertEqual(bd._median_comparison_status(4.54, 6.33), ("below_median", "Below median"))
        self.assertEqual(bd._average_comparison_status(1661.2, 1768.4), ("below_average", "Below 5-yr average"))


if __name__ == "__main__":
    unittest.main()
