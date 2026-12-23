"""Read-only SSURGO soil package resolver and structural fact loader.

Two package locations are supported:

* staged packages under ``<data-root>/data-pipeline/final-project/staging/<grower>/soil/<field>/``
  accompanied by ``staging_manifest.json`` and ``_validation/<field>.json``;
* existing live packages under
  ``<data-root>/data-pipeline/growers/<grower>/farms/<farm>/fields/<field>/soil/``.

Staged packages are verified against the manifest's recorded SHA-256 digests and
must have a passing validation report before their structural facts are used.
Live packages are read as existing, read-only inputs and structural facts are
derived from their geometry/tabular files.

``ssurgo_summary.csv`` is legacy, unvalidated content in both locations.  This
module hashes those bytes for provenance only: it never parses, decodes or
returns values from that file.  Returned records contain structural facts only.
"""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
from typing import Any

PACKAGE_FILENAMES = (
    "metadata.json",
    "ssurgo_full.csv",
    "ssurgo_restrictions.csv",
    "ssurgo_soil_types.geojson",
    "ssurgo_summary.csv",
)
LEGACY_SUMMARY_FILENAME = "ssurgo_summary.csv"

# Keys that appear in legacy ssurgo_summary.csv files.  They are listed so
# callers/tests can assert that none of them leak into dashboard outputs.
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

_CRS_ALBERS = "EPSG:5070"


def sha256_file(path: Path | str) -> str:
    """Return the SHA-256 hex digest of a file, reading raw bytes only."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_metadata(path: Path) -> dict[str, Any]:
    """Read the small package metadata JSON (not the legacy summary)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _file_record(path: Path, filename: str, role: str, expected_sha256: str | None = None) -> dict[str, Any]:
    exists = path.is_file()
    actual_sha = sha256_file(path) if exists else None
    size = path.stat().st_size if exists else None
    verified = bool(exists and (expected_sha256 is None or actual_sha == expected_sha256))
    return {
        "filename": filename,
        "path": str(path),
        "exists": exists,
        "bytes": size,
        "sha256": actual_sha,
        "role": role,
        "hash_verified": verified if expected_sha256 is not None else None,
    }


def verify_staging_manifest(staging_root: Path) -> dict[str, Any]:
    """Verify every file listed in the staged soil manifest.

    Only provenance JSON and package bytes are read.  ``ssurgo_summary.csv``
    entries are verified as opaque bytes, never parsed as tabular data.
    """
    staging_root = staging_root.resolve()
    manifest_path = staging_root / "staging_manifest.json"
    result: dict[str, Any] = {
        "manifest_path": str(manifest_path),
        "manifest_exists": manifest_path.is_file(),
        "manifest_sha256": None,
        "generated_utc": None,
        "scope": None,
        "promotion_status": None,
        "files_checked": 0,
        "all_match": False,
        "mismatches": [],
        "validation_report_path": str(staging_root / "validation_report.md"),
    }
    if not manifest_path.is_file():
        result["mismatches"].append({"path": "staging_manifest.json", "reason": "missing"})
        return result

    result["manifest_sha256"] = sha256_file(manifest_path)
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        result["mismatches"].append({"path": "staging_manifest.json", "reason": f"invalid json: {exc}"})
        return result
    if not isinstance(manifest, dict):
        result["mismatches"].append({"path": "staging_manifest.json", "reason": "not an object"})
        return result

    result["generated_utc"] = manifest.get("generated_utc")
    result["scope"] = manifest.get("scope")
    result["promotion_status"] = manifest.get("promotion_status")

    files = manifest.get("files") or []
    mismatches: list[dict[str, Any]] = []
    checked = 0
    for entry in files:
        if not isinstance(entry, dict):
            mismatches.append({"path": "<invalid entry>", "reason": "not an object"})
            continue
        rel = entry.get("path")
        if not isinstance(rel, str) or not rel:
            mismatches.append({"path": "<missing path>", "reason": "empty path"})
            continue
        candidate = (staging_root / rel).resolve()
        try:
            candidate.relative_to(staging_root)
        except ValueError:
            mismatches.append({"path": rel, "reason": "path escapes staging root"})
            continue
        if not candidate.is_file():
            mismatches.append({"path": rel, "reason": "missing"})
            continue
        checked += 1
        actual_size = candidate.stat().st_size
        expected_size = entry.get("bytes")
        if expected_size is not None and actual_size != expected_size:
            mismatches.append({
                "path": rel,
                "reason": f"size mismatch: expected {expected_size}, got {actual_size}",
            })
            continue
        expected_sha = entry.get("sha256")
        actual_sha = sha256_file(candidate)
        if not expected_sha or actual_sha != expected_sha:
            mismatches.append({
                "path": rel,
                "reason": "sha256 mismatch" if expected_sha else "missing expected sha256",
            })

    result["files_checked"] = checked
    result["files_declared"] = len(files)
    result["mismatches"] = mismatches
    result["all_match"] = bool(files) and checked == len(files) and not mismatches
    return result


def _manifest_hash_index(staging_root: Path) -> tuple[dict[str, str], dict[str, dict[str, Any]]]:
    """Return manifest file records keyed by relative path (if manifest exists)."""
    manifest_path = staging_root / "staging_manifest.json"
    entries: dict[str, dict[str, Any]] = {}
    if not manifest_path.is_file():
        return {}, entries
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}, entries
    for entry in manifest.get("files") or []:
        if isinstance(entry, dict) and isinstance(entry.get("path"), str):
            entries[entry["path"]] = entry
    return {path: str(entry.get("sha256") or "") for path, entry in entries.items()}, entries


def _load_staged_package(
    field_id: str,
    staging_root: Path,
    verification: dict[str, Any],
) -> dict[str, Any]:
    package_dir = staging_root / field_id
    validation_path = staging_root / "_validation" / f"{field_id}.json"
    manifest_hashes, _ = _manifest_hash_index(staging_root)

    errors: list[str] = []
    if not package_dir.is_dir():
        errors.append(f"staged package directory missing: {package_dir}")
    if not validation_path.is_file():
        errors.append(f"staged validation report missing: {validation_path}")

    package_manifest_ok = True
    input_files: list[dict[str, Any]] = []
    actual_hashes: dict[str, str | None] = {}
    for filename in PACKAGE_FILENAMES:
        rel = f"{field_id}/{filename}"
        path = package_dir / filename
        expected = manifest_hashes.get(rel)
        role = "legacy_unvalidated_summary_hash_only" if filename == LEGACY_SUMMARY_FILENAME else "read_only_input"
        record = _file_record(path, filename, role, expected_sha256=expected)
        actual_hashes[filename] = record["sha256"]
        input_files.append(record)
        if not record["exists"]:
            errors.append(f"staged package file missing: {path}")
            package_manifest_ok = False
        elif not expected:
            errors.append(f"staged package file not covered by manifest: {rel}")
            package_manifest_ok = False
        elif expected and record["sha256"] != expected:
            errors.append(f"staged package hash mismatch: {rel}")
            package_manifest_ok = False

    validation: dict[str, Any] = {}
    if validation_path.is_file():
        try:
            validation = json.loads(validation_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            errors.append(f"invalid validation json: {exc}")
    validation_status = validation.get("status") if isinstance(validation, dict) else None
    if validation_status != "pass":
        errors.append(f"staged validation status is not pass: {validation_status!r}")

    manifest_all_match = bool(verification.get("all_match"))
    if not manifest_all_match and not verification.get("mismatches"):
        errors.append("staging manifest verification did not match")

    available = bool(package_manifest_ok and validation_status == "pass" and manifest_all_match and not errors)
    metadata = _read_metadata(package_dir / "metadata.json") if (package_dir / "metadata.json").is_file() else {}

    tabular = validation.get("tabular", {}) if isinstance(validation, dict) else {}
    polygons = validation.get("polygons", {}) if isinstance(validation, dict) else {}
    restrictions = validation.get("restrictions", {}) if isinstance(validation, dict) else {}
    boundary = validation.get("boundary", {}) if isinstance(validation, dict) else {}
    enrichment = tabular.get("enrichment", {}) if isinstance(tabular, dict) else {}
    non_null = enrichment.get("non_null_counts", {}) if isinstance(enrichment, dict) else {}
    base_diag = enrichment.get("base_sat_pct_diagnostic", {}) if isinstance(enrichment, dict) else {}

    rows = int(tabular.get("rows") or 0)
    ph_non_null = int(non_null.get("ph_cacl2") or 0)
    base_non_null = int(non_null.get("base_sat_pct") or 0)
    warnings = list(validation.get("warnings") or []) + list(validation.get("errors") or [])
    if not available:
        warnings = warnings + errors

    record: dict[str, Any] = {
        "available": available,
        "source_kind": "staged_not_promoted",
        "source_label": "Staged SSURGO package (not promoted; read-only)",
        "package_status": "staged_validated_not_promoted" if available else "staged_unavailable_or_unverified",
        "staged": True,
        "promotion_status": verification.get("promotion_status"),
        "package_path": str(package_dir),
        "metadata_path": str(package_dir / "metadata.json"),
        "metadata": {
            "dataset_name": metadata.get("dataset_name"),
            "source": metadata.get("source"),
            "crs": metadata.get("crs"),
            "spatial_scope": metadata.get("spatial_scope"),
        },
        "validation_status": validation_status,
        "validation_path": str(validation_path),
        "staging_manifest_path": verification.get("manifest_path"),
        "staging_manifest_all_match": manifest_all_match,
        "package_manifest_hashes_match": package_manifest_ok,
        "input_files": input_files,
        "legacy_summary": {
            "filename": LEGACY_SUMMARY_FILENAME,
            "path": str(package_dir / LEGACY_SUMMARY_FILENAME),
            "sha256": actual_hashes.get(LEGACY_SUMMARY_FILENAME),
            "parsed": False,
            "displayed": False,
            "status": "unvalidated_legacy_summary_withheld",
        },
        # Structural / validation facts only.
        "n_mukeys": validation.get("n_mukeys_intersecting") if isinstance(validation, dict) else None,
        "n_components": (
            int(tabular.get("component_names"))
            if isinstance((tabular.get("component_names") if isinstance(tabular, dict) else None), (int, float))
            else (len(tabular.get("component_names") or []) if isinstance(tabular, dict) else None)
        ),
        "n_horizon_rows": int(tabular.get("horizon_rows") or 0),
        "tabular_rows": rows,
        "n_polygon_features": int(polygons.get("clipped_features") or 0),
        "n_raw_polygon_rows": int(polygons.get("raw_rows") or 0),
        "raw_invalid_geometries": int(polygons.get("raw_invalid_geometries") or 0),
        "restrictions_rows": int(restrictions.get("rows") or 0),
        "coverage_pct": polygons.get("coverage_pct"),
        "gap_pct": polygons.get("gap_pct"),
        "field_area_ha": boundary.get("area_ha_epsg5070"),
        "ph_cacl2_non_null_rows": ph_non_null,
        "ph_cacl2_missing_rows": max(rows - ph_non_null, 0),
        "base_sat_pct_non_null_rows": base_non_null,
        "base_sat_pct_status": base_diag.get("status") if isinstance(base_diag, dict) else None,
        "warnings": warnings,
        "errors": errors if not available else list(validation.get("errors") or []),
    }
    return record


def _load_live_package(field_id: str, farm_fields_dir: Path) -> dict[str, Any]:
    field_dir = farm_fields_dir / field_id
    package_dir = field_dir / "soil"
    boundary_path = field_dir / "boundary" / "field_boundary.geojson"
    errors: list[str] = []
    if not package_dir.is_dir():
        errors.append(f"live soil package directory missing: {package_dir}")
    if not boundary_path.is_file():
        errors.append(f"field boundary missing: {boundary_path}")

    input_files: list[dict[str, Any]] = []
    actual_hashes: dict[str, str | None] = {}
    for filename in PACKAGE_FILENAMES:
        path = package_dir / filename
        role = "legacy_unvalidated_summary_hash_only" if filename == LEGACY_SUMMARY_FILENAME else "read_only_input"
        record = _file_record(path, filename, role)
        actual_hashes[filename] = record["sha256"]
        input_files.append(record)
        if not record["exists"]:
            errors.append(f"live package file missing: {path}")

    structural_files = [fn for fn in PACKAGE_FILENAMES if fn != LEGACY_SUMMARY_FILENAME]
    can_read_structure = all((package_dir / fn).is_file() for fn in structural_files) and boundary_path.is_file()
    metadata = _read_metadata(package_dir / "metadata.json") if (package_dir / "metadata.json").is_file() else {}

    facts: dict[str, Any] = {
        "n_mukeys": None,
        "n_components": None,
        "n_horizon_rows": None,
        "tabular_rows": None,
        "n_polygon_features": None,
        "n_raw_polygon_rows": None,
        "raw_invalid_geometries": None,
        "restrictions_rows": None,
        "coverage_pct": None,
        "gap_pct": None,
        "field_area_ha": None,
        "ph_cacl2_non_null_rows": None,
        "ph_cacl2_missing_rows": None,
        "base_sat_pct_non_null_rows": None,
        "base_sat_pct_status": None,
    }
    warnings: list[str] = ["Existing live soil package (not staged or validation-gated; read-only)."]

    if can_read_structure:
        try:
            with open(package_dir / "ssurgo_full.csv", newline="", encoding="utf-8") as handle:
                tabular_rows = list(csv.DictReader(handle))
        except OSError as exc:
            errors.append(f"could not read live tabular file: {exc}")
            tabular_rows = []

        try:
            with open(package_dir / "ssurgo_restrictions.csv", newline="", encoding="utf-8") as handle:
                restrictions_rows = list(csv.DictReader(handle))
        except OSError as exc:
            errors.append(f"could not read live restrictions file: {exc}")
            restrictions_rows = []

        if tabular_rows:
            rows = len(tabular_rows)
            mukeys = {str(r.get("mukey", "")).strip() for r in tabular_rows if str(r.get("mukey", "")).strip()}
            comps = {str(r.get("compname", "")).strip() for r in tabular_rows if str(r.get("compname", "")).strip()}
            horizon_rows = sum(
                1
                for r in tabular_rows
                if str(r.get("hzdept_r", "")).strip() != "" and str(r.get("hzdepb_r", "")).strip() != ""
            )
            ph_non_null = sum(1 for r in tabular_rows if str(r.get("ph_cacl2", "")).strip() != "")
            base_non_null = sum(1 for r in tabular_rows if str(r.get("base_sat_pct", "")).strip() != "")
            facts.update({
                "n_mukeys": len(mukeys),
                "n_components": len(comps),
                "n_horizon_rows": horizon_rows,
                "tabular_rows": rows,
                "restrictions_rows": len(restrictions_rows),
                "ph_cacl2_non_null_rows": ph_non_null,
                "ph_cacl2_missing_rows": rows - ph_non_null,
                "base_sat_pct_non_null_rows": base_non_null,
                "base_sat_pct_status": "blank_all_rows" if base_non_null == 0 else "populated",
            })
            if ph_non_null < rows:
                warnings.append(f"ph_cacl2 blank for {rows - ph_non_null} of {rows} tabular rows.")
            if base_non_null == 0:
                warnings.append("base_sat_pct blank in all rows.")

        try:
            # Lazy imports keep the module importable for stdlib-only consumers.
            import geopandas as gpd

            soil_gdf = gpd.read_file(package_dir / "ssurgo_soil_types.geojson")
            boundary_gdf = gpd.read_file(boundary_path)
            soil_proj = soil_gdf.to_crs(_CRS_ALBERS)
            boundary_proj = boundary_gdf.to_crs(_CRS_ALBERS)
            field_geom = boundary_proj.geometry.union_all()
            field_area = float(field_geom.area)
            soil_union = soil_proj.geometry.union_all()
            intersection_area = float(soil_union.intersection(field_geom).area)
            coverage_pct = round(100.0 * intersection_area / field_area, 4) if field_area > 0 else None
            invalid_count = int((~soil_gdf.geometry.is_valid).sum())
            facts.update({
                "n_polygon_features": int(len(soil_gdf)),
                "n_raw_polygon_rows": int(len(soil_gdf)),
                "raw_invalid_geometries": invalid_count,
                "coverage_pct": coverage_pct,
                "gap_pct": round(100.0 - coverage_pct, 4) if coverage_pct is not None else None,
                "field_area_ha": round(field_area / 10000.0, 4),
            })
            if invalid_count:
                warnings.append(f"{invalid_count} live soil-geometry features invalid.")
        except Exception as exc:  # pragma: no cover - defensive path for missing runtime deps
            errors.append(f"could not compute live soil structure/coverage: {exc}")

    available = bool(can_read_structure and not errors and facts["coverage_pct"] is not None)
    if not available and errors:
        warnings = warnings + errors

    return {
        "available": available,
        "source_kind": "live_existing_read_only",
        "source_label": "Existing live SSURGO package (raw input; read-only)",
        "package_status": "live_existing_read_only" if available else "live_unavailable",
        "staged": False,
        "promotion_status": "live_existing_not_staged",
        "package_path": str(package_dir),
        "metadata_path": str(package_dir / "metadata.json"),
        "metadata": {
            "dataset_name": metadata.get("dataset_name"),
            "source": metadata.get("source"),
            "crs": metadata.get("crs"),
            "spatial_scope": metadata.get("spatial_scope"),
        },
        "validation_status": "not_validation_gated",
        "validation_path": None,
        "input_files": input_files,
        "legacy_summary": {
            "filename": LEGACY_SUMMARY_FILENAME,
            "path": str(package_dir / LEGACY_SUMMARY_FILENAME),
            "sha256": actual_hashes.get(LEGACY_SUMMARY_FILENAME),
            "parsed": False,
            "displayed": False,
            "status": "unvalidated_legacy_summary_withheld",
        },
        **facts,
        "warnings": warnings,
        "errors": errors,
    }


def load_soil_packages(
    field_ids: list[str],
    farm_fields_dir: Path | str,
    staging_root: Path | str | None,
) -> dict[str, Any]:
    """Resolve soil packages per field and return structural records.

    Staged packages are preferred whenever a staged field directory exists.
    Fields without a staged package fall back to their existing live package.
    """
    farm_fields_dir = Path(farm_fields_dir)
    staging_path = Path(staging_root) if staging_root else None
    verification: dict[str, Any] | None = None
    if staging_path is not None and staging_path.is_dir():
        verification = verify_staging_manifest(staging_path)

    records: dict[str, Any] = {}
    staged_fields: list[str] = []
    live_fields: list[str] = []
    for field_id in field_ids:
        staged_package = staging_path / field_id if staging_path is not None else None
        if staged_package is not None and staged_package.is_dir():
            record = _load_staged_package(field_id, staging_path, verification or {})
            staged_fields.append(field_id)
            if not verification or not verification.get("all_match"):
                record["available"] = False
                if "staging manifest verification failed" not in record["errors"]:
                    record["errors"].append("staging manifest verification failed")
                record["warnings"] = list(record["warnings"]) + ["staging manifest verification failed"]
        else:
            record = _load_live_package(field_id, farm_fields_dir)
            live_fields.append(field_id)
        records[field_id] = record

    return {
        "fields": records,
        "staging_verification": verification,
        "staged_fields": staged_fields,
        "live_fields": live_fields,
        "staging_root": str(staging_path) if staging_path else None,
        "legacy_summary_policy": (
            "ssurgo_summary.csv files are unvalidated legacy content; hashed for provenance only, "
            "never parsed or displayed."
        ),
    }
