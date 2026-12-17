"""Deterministic GeoJSON geometry & building-attribute QA engine (zero external dependencies)."""

from __future__ import annotations

import json
import math
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

HEIGHT_KEYS: tuple[str, ...] = (
    "height_m",
    "building_height",
    "height",
    "HEIGHT",
    "Height",
    "h",
)
DECLARED_FLOOR_KEYS: tuple[str, ...] = (
    "floors",
    "FLOORS",
    "levels",
    "building:levels",
    "floor",
)
ESTIMATED_FLOOR_KEYS: tuple[str, ...] = ("floors_est",)
SEVERITY_RANK: dict[str, int] = {"error": 0, "warning": 1, "info": 2}


@dataclass
class Issue:
    feature_index: int
    feature_id: str
    severity: str  # "error" | "warning" | "info"
    code: str
    message: str


@dataclass
class FeatureSummary:
    index: int
    feature_id: str
    geom_type: str
    area_m2: float
    perimeter_m: float
    compactness: float
    height_m: float | None
    floors: float | None
    properties: dict[str, Any]
    height_source: str | None = None
    floors_source: str | None = None


@dataclass
class AuditReport:
    source: str
    crs_detected: str
    feature_count: int
    polygon_count: int
    total_area_m2: float
    avg_height_m: float | None
    issues: list[Issue] = field(default_factory=list)
    features: list[FeatureSummary] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "crs_detected": self.crs_detected,
            "feature_count": self.feature_count,
            "polygon_count": self.polygon_count,
            "total_area_m2": round(self.total_area_m2, 2),
            "avg_height_m": round(self.avg_height_m, 2) if self.avg_height_m is not None else None,
            "issue_counts": {
                "error": sum(1 for i in self.issues if i.severity == "error"),
                "warning": sum(1 for i in self.issues if i.severity == "warning"),
                "info": sum(1 for i in self.issues if i.severity == "info"),
            },
            "issues": [asdict(i) for i in self.issues],
            "features": [asdict(f) for f in self.features],
        }

    def prepare_question(self, text: str, *, anonymize: bool = False) -> tuple[str, list[str]]:
        """Match standalone IDs once, using the same row aliases as the digest."""
        hits: dict[tuple[int, int], list[FeatureSummary]] = {}
        for feat in self.features:
            fid = feat.feature_id.strip()
            if not fid:
                continue
            pattern = rf"(?<![A-Za-z0-9_-]){re.escape(fid)}(?![A-Za-z0-9_-])"
            for match in re.finditer(pattern, text, flags=re.IGNORECASE):
                hits.setdefault(match.span(), []).append(feat)

        cursor = 0
        parts: list[str] = []
        mentioned: dict[str, None] = {}
        for start, end in sorted(hits, key=lambda span: (span[0], -span[1])):
            if start < cursor:
                if anonymize and end > cursor:
                    raise ValueError("Overlapping IDs in question. Use --feature-id and rephrase.")
                continue
            matches = hits[start, end]
            if anonymize and len(matches) != 1:
                raise ValueError("Ambiguous ID in question. Use unique identifiers.")
            feat = matches[0]
            mentioned[feat.feature_id] = None
            parts.append(text[cursor:start])
            parts.append(f"ANON_{feat.index + 1:04d}" if anonymize else text[start:end])
            cursor = end
        parts.append(text[cursor:])
        return "".join(parts), list(mentioned)

    def detect_mentioned_feature_ids(self, text: str) -> list[str]:
        return self.prepare_question(text)[1]

    def to_llm_digest(
        self,
        max_features: int = 40,
        *,
        feature_id: str | None = None,
        focus_feature_ids: list[str] | None = None,
        max_issues: int = 80,
        anonymize: bool = False,
    ) -> dict[str, Any]:
        """Keep dataset totals, but send only selected metrics and bounded diagnostics."""
        if max_features < 1 or max_issues < 1:
            raise ValueError("Digest limits must be positive")

        full = self.to_dict()
        del full["source"]
        features = full.pop("features")
        issues = full.pop("issues")

        anon_by_index: dict[int, str] = {}
        anon_by_fid: dict[str, str] = {}
        if anonymize:
            reserved = {item["feature_id"].casefold() for item in features}
            for item in features:
                alias = f"ANON_{item['index'] + 1:04d}"
                if alias.casefold() in reserved:
                    raise ValueError("An input ID conflicts with a generated alias. Rename the input ID.")
                anon_by_index[item["index"]] = alias
                anon_by_fid.setdefault(item["feature_id"], alias)

        if feature_id is not None:
            features = [f for f in features if f["feature_id"] == feature_id]
            if len(features) != 1:
                raise ValueError(f"Expected one feature with ID {feature_id!r}, found {len(features)}")
            target_idx = features[0]["index"]
            issues = [i for i in issues if i["feature_id"] == feature_id]
            shown_id = anon_by_index.get(target_idx, feature_id) if anonymize else feature_id
            full["scope"] = f"Details for {shown_id} only. Totals cover the whole dataset."
            selected_features = features[:max_features]
            issues.sort(key=lambda i: SEVERITY_RANK.get(i["severity"], 2))
            selected_issues = issues[:max_issues]
            omitted_features = max(0, len(features) - len(selected_features))
            omitted_issues = max(0, len(issues) - len(selected_issues))
        else:
            focus_set = {s.strip().lower() for s in (focus_feature_ids or []) if s and s.strip()}
            focus_indices = {f["index"] for f in features if f["feature_id"].lower() in focus_set}

            worst_sev_by_idx: dict[int, int] = {}
            for iss in issues:
                rank = SEVERITY_RANK.get(iss["severity"], 2)
                idx = iss["feature_index"]
                if rank < worst_sev_by_idx.get(idx, 99):
                    worst_sev_by_idx[idx] = rank

            if focus_indices:
                ordered_features = sorted(
                    features,
                    key=lambda f: (
                        0 if f["index"] in focus_indices else (1 if f["index"] in worst_sev_by_idx else 2),
                        worst_sev_by_idx.get(f["index"], 99),
                        f["index"],
                    ),
                )
            else:
                ordered_features = features

            if len(focus_indices) > max_features:
                raise ValueError("Too many requested features. Ask about fewer IDs or raise --max-features.")
            selected_features = ordered_features[:max_features]

            issues.sort(
                key=lambda i: (
                    0 if i["feature_index"] in focus_indices else 1,
                    SEVERITY_RANK.get(i["severity"], 2),
                    i["feature_index"],
                )
            )
            selected_issues = issues[:max_issues]
            omitted_features = max(0, len(features) - len(selected_features))
            omitted_issues = max(0, len(issues) - len(selected_issues))

        cleaned_features: list[dict[str, Any]] = []
        for item in selected_features:
            copy_item = dict(item)
            copy_item.pop("properties", None)
            if anonymize:
                copy_item["feature_id"] = anon_by_index.get(copy_item["index"], "ANON_UNKNOWN")
            cleaned_features.append(copy_item)

        cleaned_issues: list[dict[str, Any]] = []
        for iss in selected_issues:
            copy_iss = dict(iss)
            if anonymize:
                orig_fid = copy_iss["feature_id"]
                alias = anon_by_index.get(copy_iss["feature_index"]) or anon_by_fid.get(orig_fid, "ANON_UNKNOWN")
                copy_iss["feature_id"] = alias
                if orig_fid:
                    copy_iss["message"] = re.sub(
                        rf"(?<![A-Za-z0-9_.-]){re.escape(orig_fid)}(?![A-Za-z0-9_.-])",
                        alias, copy_iss["message"], flags=re.IGNORECASE,
                    )
            cleaned_issues.append(copy_iss)

        full["issues"] = cleaned_issues
        full["features"] = cleaned_features
        full["omitted_features_in_scope"] = omitted_features
        full["omitted_issues_in_scope"] = omitted_issues
        if anonymize:
            full["privacy_mode"] = "anonymized"
        return full


def _extract_features(data: dict[str, Any]) -> list[dict[str, Any]]:
    gtype = data.get("type")
    if gtype == "FeatureCollection":
        return list(data.get("features") or [])
    if gtype == "Feature":
        return [data]
    if gtype in {"Polygon", "MultiPolygon", "LineString", "MultiLineString", "Point", "MultiPoint"}:
        return [{"type": "Feature", "properties": {}, "geometry": data}]
    raise ValueError(f"Unsupported GeoJSON top-level type: {gtype!r}")


def _collect_xy(geom: dict[str, Any] | None, out: list[tuple[float, float]]) -> None:
    if not geom:
        return
    t = geom.get("type")
    coords = geom.get("coordinates")
    if not coords:
        return
    if t == "Point":
        out.append((float(coords[0]), float(coords[1])))
    elif t in {"LineString", "MultiPoint"}:
        for c in coords:
            out.append((float(c[0]), float(c[1])))
    elif t in {"Polygon", "MultiLineString"}:
        for ring in coords:
            for c in ring:
                out.append((float(c[0]), float(c[1])))
    elif t == "MultiPolygon":
        for poly in coords:
            for ring in poly:
                for c in ring:
                    out.append((float(c[0]), float(c[1])))


def _ring_metrics_m(ring: list[list[float]], is_wgs84: bool, ref_lat: float) -> tuple[float, float, bool]:
    """Return (area_m2, perimeter_m, is_closed) for a linear ring."""
    if len(ring) < 3:
        return 0.0, 0.0, False

    first, last = ring[0], ring[-1]
    is_closed = math.isclose(first[0], last[0], abs_tol=1e-9) and math.isclose(first[1], last[1], abs_tol=1e-9)

    m_per_deg_lat = 111320.0
    m_per_deg_lon = 111320.0 * math.cos(math.radians(ref_lat))

    pts: list[tuple[float, float]] = []
    for c in ring:
        x, y = float(c[0]), float(c[1])
        if is_wgs84:
            pts.append((x * m_per_deg_lon, y * m_per_deg_lat))
        else:
            pts.append((x, y))

    if not is_closed:
        pts.append(pts[0])

    area2 = 0.0
    perim = 0.0
    for i in range(len(pts) - 1):
        x1, y1 = pts[i]
        x2, y2 = pts[i + 1]
        area2 += x1 * y2 - x2 * y1
        perim += math.hypot(x2 - x1, y2 - y1)

    return abs(area2) * 0.5, perim, is_closed


def _extract_numeric_with_key(props: dict[str, Any], keys: tuple[str, ...]) -> tuple[float | None, str | None]:
    for k in keys:
        if k in props and props[k] is not None:
            try:
                val = float(props[k])
                if not isinstance(props[k], bool) and math.isfinite(val) and val > 0:
                    return val, k
            except (TypeError, ValueError):
                continue
    return None, None


def audit_geojson_data(
    data: dict[str, Any],
    source_name: str = "<memory>",
    min_area_m2: float = 25.0,
    max_height_m: float = 300.0,
) -> AuditReport:
    """Run deterministic spatial & semantic QA checks on a GeoJSON object."""
    raw_features = _extract_features(data)

    all_xy: list[tuple[float, float]] = []
    for feat in raw_features:
        _collect_xy(feat.get("geometry"), all_xy)

    if all_xy:
        xs = [p[0] for p in all_xy]
        ys = [p[1] for p in all_xy]
        avg_x = sum(xs) / len(xs)
        avg_y = sum(ys) / len(ys)
        max_feat_span = 0.0
        for feat in raw_features:
            fxy: list[tuple[float, float]] = []
            _collect_xy(feat.get("geometry"), fxy)
            if len(fxy) >= 2:
                fx = [p[0] for p in fxy]
                fy = [p[1] for p in fxy]
                max_feat_span = max(max_feat_span, max(fx) - min(fx), max(fy) - min(fy))
        is_wgs84 = (
            abs(avg_x) <= 180.0
            and abs(avg_y) <= 90.0
            and max_feat_span < 0.5
            and (max(xs) - min(xs)) < 5.0
            and (max(ys) - min(ys)) < 5.0
        )
        ref_lat = avg_y if is_wgs84 else 0.0
        crs_label = "WGS84 (EPSG:4326)" if is_wgs84 else "Projected Planar (meters)"
    else:
        is_wgs84 = False
        ref_lat = 0.0
        crs_label = "Unknown"

    issues: list[Issue] = []
    summaries: list[FeatureSummary] = []
    heights: list[float] = []
    total_area = 0.0
    polygon_count = 0

    for idx, feat in enumerate(raw_features):
        props = feat.get("properties") or {}
        candidates = (feat.get("id"), props.get("id"), props.get("feature_id"), props.get("name"))
        fid = next((str(v).strip() for v in candidates if v is not None and str(v).strip()), f"feature_{idx + 1}")
        geom = feat.get("geometry")
        if not geom:
            issues.append(Issue(idx, fid, "error", "NULL_GEOMETRY", "Feature has null or missing geometry."))
            continue

        gtype = geom.get("type", "Unknown")
        coords = geom.get("coordinates") or []
        area_m2 = 0.0
        perimeter_m = 0.0

        if gtype in {"Polygon", "MultiPolygon"}:
            polygon_count += 1
            polygons = [coords] if gtype == "Polygon" else coords
            for poly in polygons:
                if not poly:
                    issues.append(Issue(idx, fid, "error", "EMPTY_POLYGON", "Polygon contains no coordinate rings."))
                    continue
                outer_area, outer_perim, closed = _ring_metrics_m(poly[0], is_wgs84, ref_lat)
                if not closed:
                    issues.append(
                        Issue(idx, fid, "error", "UNCLOSED_RING", "Outer polygon ring first and last coordinates do not match.")
                    )
                if len(poly[0]) < 4:
                    issues.append(
                        Issue(idx, fid, "error", "DEGENERATE_POLYGON", f"Outer ring has only {len(poly[0])} vertices.")
                    )
                hole_area = 0.0
                for hole in poly[1:]:
                    h_a, h_p, h_closed = _ring_metrics_m(hole, is_wgs84, ref_lat)
                    hole_area += h_a
                    outer_perim += h_p
                    if not h_closed:
                        issues.append(Issue(idx, fid, "error", "UNCLOSED_HOLE", "Interior hole ring is not closed."))
                area_m2 += max(0.0, outer_area - hole_area)
                perimeter_m += outer_perim

            total_area += area_m2
            if area_m2 < 1e-3:
                issues.append(Issue(idx, fid, "error", "ZERO_AREA", "Polygon footprint has near-zero area."))
            elif area_m2 < min_area_m2:
                issues.append(
                    Issue(
                        idx,
                        fid,
                        "warning",
                        "TINY_FOOTPRINT",
                        f"Footprint area {area_m2:.1f} m^2 is below {min_area_m2:.1f} m^2 (likely vegetation canopy or DSM noise).",
                    )
                )

        compactness = (4.0 * math.pi * area_m2 / (perimeter_m**2)) if perimeter_m > 0 else 0.0

        height_m, height_source = _extract_numeric_with_key(props, HEIGHT_KEYS)
        floors, _ = _extract_numeric_with_key(props, DECLARED_FLOOR_KEYS)
        floors_source = "declared" if floors is not None else None
        if floors is None:
            floors, _ = _extract_numeric_with_key(props, ESTIMATED_FLOOR_KEYS)
            if floors is not None:
                floors_source = "estimated"

        if gtype in {"Polygon", "MultiPolygon"}:
            if height_m is None and floors is None:
                issues.append(
                    Issue(idx, fid, "warning", "MISSING_HEIGHT", "Building footprint has neither height nor floors attribute.")
                )
            if height_m is not None:
                heights.append(height_m)
                if height_m < 2.0 or height_m > max_height_m:
                    issues.append(
                        Issue(
                            idx,
                            fid,
                            "warning",
                            "EXTREME_HEIGHT",
                            f"Reported height {height_m:.1f}m falls outside typical range [2m, {max_height_m:.0f}m].",
                        )
                    )
                if floors_source == "declared" and floors is not None:
                    implied_floor_h = height_m / floors
                    if implied_floor_h < 2.2 or implied_floor_h > 6.5:
                        issues.append(
                            Issue(
                                idx,
                                fid,
                                "warning",
                                "HEIGHT_FLOOR_MISMATCH",
                                f"height={height_m:.1f}m vs floors={floors:g} implies {implied_floor_h:.2f}m/floor (expected 2.2-6.5m).",
                            )
                        )

        summaries.append(
            FeatureSummary(
                index=idx,
                feature_id=fid,
                geom_type=gtype,
                area_m2=round(area_m2, 2),
                perimeter_m=round(perimeter_m, 2),
                compactness=round(compactness, 3),
                height_m=height_m,
                floors=floors,
                properties=props,
                height_source=height_source,
                floors_source=floors_source,
            )
        )

    avg_h = (sum(heights) / len(heights)) if heights else None
    return AuditReport(
        source=source_name,
        crs_detected=crs_label,
        feature_count=len(raw_features),
        polygon_count=polygon_count,
        total_area_m2=total_area,
        avg_height_m=avg_h,
        issues=issues,
        features=summaries,
    )


def audit_geojson_file(
    path: str | Path,
    min_area_m2: float = 25.0,
    max_height_m: float = 300.0,
) -> AuditReport:
    file_path = Path(path).resolve()
    data = json.loads(file_path.read_text(encoding="utf-8"))
    return audit_geojson_data(
        data,
        source_name=file_path.name,
        min_area_m2=min_area_m2,
        max_height_m=max_height_m,
    )
