#!/usr/bin/env python3
"""Validate the native-layout JSON contract used by ppt-image-redraw."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any


ELEMENT_KINDS = {"shape", "connector", "text", "image"}
CURRENT_SCHEMA_VERSION = 3
ORTHOGONAL_SCHEMA_VERSION = 2
LEGACY_SCHEMA_VERSION = 1
PLAN_KINDS = {"module", "part", "connector", "text"}
PLAN_COLLECTIONS = {
    "module": "module",
    "modules": "module",
    "part": "part",
    "parts": "part",
    "connector": "connector",
    "connectors": "connector",
    "text_element": "text",
    "text_elements": "text",
    "text_region": "text",
    "text_regions": "text",
    "texts": "text",
}
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


@dataclass
class ValidationReport:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    element_count: int = 0
    group_count: int = 0
    module_count: int = 0
    max_raster_area_ratio: float = 0.0
    total_raster_area_ratio: float = 0.0

    @property
    def valid(self) -> bool:
        return not self.errors

    def error(self, path: str, message: str) -> None:
        self.errors.append(f"{path}: {message}")

    def warning(self, path: str, message: str) -> None:
        self.warnings.append(f"{path}: {message}")


def _is_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def _is_nonempty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _validate_size(value: Any, path: str, report: ValidationReport) -> tuple[float, float] | None:
    if not isinstance(value, list) or len(value) != 2:
        report.error(path, "must be [width, height]")
        return None
    if not all(_is_number(part) and part > 0 for part in value):
        report.error(path, "width and height must be finite positive numbers")
        return None
    return float(value[0]), float(value[1])


def _validate_bbox(
    value: Any,
    path: str,
    canvas: tuple[float, float] | None,
    report: ValidationReport,
    boundary_name: str = "source_size_px",
) -> tuple[float, float, float, float] | None:
    if not isinstance(value, list) or len(value) != 4:
        report.error(path, "must be [x, y, width, height]")
        return None
    if not all(_is_number(part) for part in value):
        report.error(path, "coordinates and dimensions must be finite numbers")
        return None

    x, y, width, height = (float(part) for part in value)
    if x < 0 or y < 0:
        report.error(path, "x and y must be non-negative")
    if width <= 0 or height <= 0:
        report.error(path, "width and height must be positive")

    if canvas is not None:
        canvas_width, canvas_height = canvas
        if x + width > canvas_width or y + height > canvas_height:
            report.error(path, f"must stay within {boundary_name}")
    return x, y, width, height


def _bbox_contains(
    outer: tuple[float, float, float, float],
    inner: tuple[float, float, float, float],
    tolerance: float = 0.0,
) -> bool:
    outer_x, outer_y, outer_width, outer_height = outer
    inner_x, inner_y, inner_width, inner_height = inner
    return (
        inner_x >= outer_x - tolerance
        and inner_y >= outer_y - tolerance
        and inner_x + inner_width <= outer_x + outer_width + tolerance
        and inner_y + inner_height <= outer_y + outer_height + tolerance
    )


def _validate_relative_path(value: Any, path: str, report: ValidationReport) -> bool:
    if not _is_nonempty_string(value):
        report.error(path, "must be a nonempty relative path")
        return False

    candidate = value.replace("\\", "/")
    windows_path = PureWindowsPath(value)
    posix_path = PurePosixPath(candidate)
    parts = [part for part in candidate.split("/") if part not in {"", "."}]
    if (
        windows_path.is_absolute()
        or bool(windows_path.drive)
        or bool(windows_path.root)
        or posix_path.is_absolute()
    ):
        report.error(path, "must not be absolute")
        valid = False
    else:
        valid = True
    if ".." in candidate.split("/"):
        report.error(path, "must not contain '..' traversal")
        valid = False
    if not parts:
        report.error(path, "must identify a relative file")
        valid = False
    if "://" in candidate:
        report.error(path, "must be a filesystem path, not a URI")
        valid = False
    return valid


def _validate_digest(value: Any, path: str, report: ValidationReport) -> bool:
    if not isinstance(value, str) or SHA256_RE.fullmatch(value) is None:
        report.error(path, "must be a 64-character lowercase hexadecimal SHA-256 digest")
        return False
    return True


def _is_inside_root(path: Path, run_root: Path) -> bool:
    try:
        path.relative_to(run_root)
        return True
    except ValueError:
        return False


def _resolved_run_path(value: str, run_root: Path) -> Path:
    return (run_root / Path(value)).resolve()


def _validate_common_element(
    element: dict[str, Any],
    index: int,
    canvas: tuple[float, float] | None,
    report: ValidationReport,
) -> tuple[str | None, str | None, tuple[float, float, float, float] | None]:
    path = f"$.elements[{index}]"
    element_id = element.get("id")
    if not _is_nonempty_string(element_id):
        report.error(f"{path}.id", "must be a nonempty string")
        element_id = None

    kind = element.get("kind")
    if kind not in ELEMENT_KINDS:
        report.error(f"{path}.kind", "must be one of shape, connector, text, image")
        valid_kind = None
    else:
        valid_kind = kind

    bbox = _validate_bbox(element.get("bbox"), f"{path}.bbox", canvas, report)

    if not _is_number(element.get("z")):
        report.error(f"{path}.z", "must be a finite number")

    source_ids = element.get("source_ids")
    if not isinstance(source_ids, list) or not source_ids:
        report.error(f"{path}.source_ids", "must be a nonempty list of strings")
    else:
        for source_index, source_id in enumerate(source_ids):
            if not _is_nonempty_string(source_id):
                report.error(
                    f"{path}.source_ids[{source_index}]", "must be a nonempty string"
                )

    if (
        "module_id" in element
        and element["module_id"] is not None
        and not _is_nonempty_string(element["module_id"])
    ):
        report.error(f"{path}.module_id", "must be null or a nonempty string when present")

    return element_id, valid_kind, bbox


def _validate_shape(element: dict[str, Any], path: str, report: ValidationReport) -> None:
    if not _is_nonempty_string(element.get("shape_type")):
        report.error(f"{path}.shape_type", "must be a nonempty string")
    for style_name in ("fill", "line"):
        if not isinstance(element.get(style_name), dict):
            report.error(f"{path}.{style_name}", "must be an object")


def _validate_endpoint(value: Any, path: str, report: ValidationReport) -> None:
    if not isinstance(value, dict):
        report.error(path, "must be an object")
        return
    if not _is_nonempty_string(value.get("element_id")):
        report.error(f"{path}.element_id", "must be a nonempty string")

    has_side = "side" in value
    has_index = "index" in value
    if has_side == has_index:
        report.error(path, "must contain exactly one connection site: side or index")
        return
    if has_side and not _is_nonempty_string(value["side"]):
        report.error(f"{path}.side", "must be a nonempty documented side name")
    if has_index and (
        type(value["index"]) is not int or value["index"] < 0
    ):
        report.error(f"{path}.index", "must be a non-negative integer")


def _validate_arrow_end(value: Any, path: str, report: ValidationReport) -> None:
    if not isinstance(value, dict):
        report.error(path, "must be an object")
        return
    if not _is_nonempty_string(value.get("type")):
        report.error(f"{path}.type", "must be a nonempty string")
    for dimension in ("width", "length"):
        if dimension in value and not _is_nonempty_string(value[dimension]):
            report.error(f"{path}.{dimension}", "must be a nonempty string when present")


def _validate_orthogonal_routing(
    value: Any,
    path: str,
    canvas: tuple[float, float] | None,
    connector_type: Any,
    report: ValidationReport,
) -> None:
    if not isinstance(value, dict):
        report.error(path, "must be an object with orthogonal source-pixel points")
        return
    if value.get("mode") != "orthogonal":
        report.error(f"{path}.mode", "must be 'orthogonal'")
    points = value.get("points")
    if not isinstance(points, list) or len(points) < 2:
        report.error(f"{path}.points", "must contain at least two [x, y] points")
        return
    if connector_type not in {"straight", "elbow"}:
        report.error(
            f"{path.rsplit('.', 1)[0]}.connector_type",
            "must be 'straight' or 'elbow' for an orthogonal route",
        )
    if connector_type == "straight" and len(points) != 2:
        report.error(f"{path}.points", "a straight connector must have exactly two points")

    previous: tuple[float, float] | None = None
    for point_index, point in enumerate(points):
        point_path = f"{path}.points[{point_index}]"
        if (
            not isinstance(point, list)
            or len(point) != 2
            or not all(_is_number(value) for value in point)
        ):
            report.error(point_path, "must be [x, y] with finite numeric coordinates")
            continue
        x, y = float(point[0]), float(point[1])
        if canvas is not None and (x < 0 or y < 0 or x > canvas[0] or y > canvas[1]):
            report.error(point_path, "must stay within source_size_px")
        if previous is not None:
            dx, dy = x - previous[0], y - previous[1]
            if abs(dx) <= 1e-6 and abs(dy) <= 1e-6:
                report.error(point_path, "must not duplicate the previous route point")
            elif abs(dx) > 1e-6 and abs(dy) > 1e-6:
                report.error(point_path, "creates a diagonal segment; routes must be orthogonal")
        previous = (x, y)


def _validate_connector(
    element: dict[str, Any],
    path: str,
    canvas: tuple[float, float] | None,
    strict_geometry: bool,
    report: ValidationReport,
) -> None:
    if not _is_nonempty_string(element.get("connector_type")):
        report.error(f"{path}.connector_type", "must be a nonempty string")
    if not isinstance(element.get("line"), dict):
        report.error(f"{path}.line", "must be an object")
    _validate_endpoint(element.get("from"), f"{path}.from", report)
    _validate_endpoint(element.get("to"), f"{path}.to", report)
    _validate_arrow_end(element.get("head"), f"{path}.head", report)
    _validate_arrow_end(element.get("tail"), f"{path}.tail", report)
    if strict_geometry:
        _validate_orthogonal_routing(
            element.get("routing"),
            f"{path}.routing",
            canvas,
            element.get("connector_type"),
            report,
        )


def _validate_text(
    element: dict[str, Any],
    path: str,
    canvas: tuple[float, float] | None,
    strict_typography: bool,
    report: ValidationReport,
) -> None:
    if not _is_nonempty_string(element.get("text")):
        report.error(f"{path}.text", "must be a nonempty string")
    if not _is_number(element.get("font_size_pt")) or element["font_size_pt"] <= 0:
        report.error(f"{path}.font_size_pt", "must be a finite positive number")
    for field_name in ("font_family", "color", "align", "vertical_align"):
        if not _is_nonempty_string(element.get(field_name)):
            report.error(f"{path}.{field_name}", "must be a nonempty string")
    margins = element.get("margins_pt")
    if (
        not isinstance(margins, list)
        or len(margins) != 4
        or not all(_is_number(value) and value >= 0 for value in margins)
    ):
        report.error(
            f"{path}.margins_pt",
            "must be four finite non-negative numbers",
        )
    if not strict_typography:
        return

    for field_name in ("bold", "italic"):
        if type(element.get(field_name)) is not bool:
            report.error(f"{path}.{field_name}", "must be a boolean")

    if not _is_nonempty_string(element.get("font_postscript_name")):
        report.error(f"{path}.font_postscript_name", "must be a nonempty string")
    font_weight = element.get("font_weight")
    if (
        type(font_weight) is not int
        or font_weight < 100
        or font_weight > 900
        or font_weight % 100 != 0
    ):
        report.error(
            f"{path}.font_weight", "must be an integer multiple of 100 from 100 to 900"
        )

    artifact_font_size_px = element.get("artifact_font_size_px")
    if not _is_number(artifact_font_size_px) or artifact_font_size_px <= 0:
        report.error(
            f"{path}.artifact_font_size_px", "must be a finite positive number"
        )
    elif _is_number(element.get("font_size_pt")) and element["font_size_pt"] > 0:
        expected_px = float(element["font_size_pt"]) * 96.0 / 72.0
        if abs(float(artifact_font_size_px) - expected_px) > 0.02:
            report.error(
                f"{path}.artifact_font_size_px",
                "must equal font_size_pt * 96 / 72; apply the conversion exactly once",
            )

    line_spacing_factor = element.get("line_spacing_factor")
    if not _is_number(line_spacing_factor) or line_spacing_factor <= 0:
        report.error(
            f"{path}.line_spacing_factor", "must be a finite positive number"
        )
    if element.get("autofit") != "none":
        report.error(f"{path}.autofit", "must be 'none'; shrinkText is forbidden")
    if element.get("baseline_anchor") != "baseline":
        report.error(f"{path}.baseline_anchor", "must be 'baseline'")

    typography = element.get("typography")
    if not isinstance(typography, dict):
        report.error(f"{path}.typography", "must be an object")
        return
    for field_name in ("style_id", "source_font_guess"):
        if not _is_nonempty_string(typography.get(field_name)):
            report.error(
                f"{path}.typography.{field_name}", "must be a nonempty string"
            )
    if typography.get("category") not in {"primary", "body", "small"}:
        report.error(
            f"{path}.typography.category", "must be primary, body, or small"
        )
    source_ink_bbox = _validate_bbox(
        typography.get("source_ink_bbox_px"),
        f"{path}.typography.source_ink_bbox_px",
        canvas,
        report,
    )
    element_bbox_value = element.get("bbox")
    element_bbox = None
    if (
        isinstance(element_bbox_value, list)
        and len(element_bbox_value) == 4
        and all(_is_number(value) for value in element_bbox_value)
    ):
        element_bbox = tuple(float(value) for value in element_bbox_value)
    if (
        element_bbox is not None
        and source_ink_bbox is not None
        and not _bbox_contains(element_bbox, source_ink_bbox, tolerance=2.0)
    ):
        report.error(
            f"{path}.typography.source_ink_bbox_px",
            "must stay within the text element bbox, allowing at most two source pixels for antialiasing",
        )
    source_line_count = typography.get("source_line_count")
    if type(source_line_count) is not int or source_line_count <= 0:
        report.error(
            f"{path}.typography.source_line_count",
            "must be a positive integer",
        )
    elif _is_nonempty_string(element.get("text")):
        actual_line_count = element["text"].replace("\r\n", "\n").replace("\r", "\n").count("\n") + 1
        if source_line_count != actual_line_count:
            report.error(
                f"{path}.typography.source_line_count",
                f"must equal the actual text line count {actual_line_count}",
            )
    line_bboxes = typography.get("source_line_ink_bboxes_px")
    validated_line_bboxes: list[tuple[float, float, float, float] | None] = []
    if not isinstance(line_bboxes, list):
        report.error(
            f"{path}.typography.source_line_ink_bboxes_px", "must be a list"
        )
    else:
        if type(source_line_count) is int and len(line_bboxes) != source_line_count:
            report.error(
                f"{path}.typography.source_line_ink_bboxes_px",
                "must contain one bbox per source line",
            )
        for line_index, line_bbox in enumerate(line_bboxes):
            validated_line_bbox = _validate_bbox(
                line_bbox,
                f"{path}.typography.source_line_ink_bboxes_px[{line_index}]",
                canvas,
                report,
            )
            validated_line_bboxes.append(validated_line_bbox)
            if (
                validated_line_bbox is not None
                and element_bbox is not None
                and not _bbox_contains(element_bbox, validated_line_bbox, tolerance=2.0)
            ):
                report.error(
                    f"{path}.typography.source_line_ink_bboxes_px[{line_index}]",
                    "must stay within the text element bbox",
                )
            if (
                validated_line_bbox is not None
                and source_ink_bbox is not None
                and not _bbox_contains(source_ink_bbox, validated_line_bbox, tolerance=1.0)
            ):
                report.error(
                    f"{path}.typography.source_line_ink_bboxes_px[{line_index}]",
                    "must stay within the overall source ink bbox",
                )
    baselines = typography.get("source_baselines_px")
    if not isinstance(baselines, list):
        report.error(f"{path}.typography.source_baselines_px", "must be a list")
    else:
        if type(source_line_count) is int and len(baselines) != source_line_count:
            report.error(
                f"{path}.typography.source_baselines_px",
                "must contain one baseline per source line",
            )
        previous_baseline: float | None = None
        for baseline_index, baseline in enumerate(baselines):
            if not _is_number(baseline) or (
                canvas is not None and (baseline < 0 or baseline > canvas[1])
            ):
                report.error(
                    f"{path}.typography.source_baselines_px[{baseline_index}]",
                    "must be a finite y coordinate within source_size_px",
                )
                continue
            baseline_value = float(baseline)
            if previous_baseline is not None and baseline_value <= previous_baseline:
                report.error(
                    f"{path}.typography.source_baselines_px[{baseline_index}]",
                    "must be strictly below the previous line baseline",
                )
            previous_baseline = baseline_value
            if element_bbox is not None and not (
                element_bbox[1] - 2.0
                <= baseline_value
                <= element_bbox[1] + element_bbox[3] + 2.0
            ):
                report.error(
                    f"{path}.typography.source_baselines_px[{baseline_index}]",
                    "must stay within the text element bbox",
                )
            if baseline_index < len(validated_line_bboxes):
                line_bbox = validated_line_bboxes[baseline_index]
                if line_bbox is not None and not (
                    line_bbox[1] - 2.0
                    <= baseline_value
                    <= line_bbox[1] + line_bbox[3] + 2.0
                ):
                    report.error(
                        f"{path}.typography.source_baselines_px[{baseline_index}]",
                        "must align with the corresponding line ink bbox",
                    )
    if typography.get("font_match") not in {"exact", "substituted"}:
        report.error(
            f"{path}.typography.font_match",
            "must be 'exact' or 'substituted'",
        )
    if type(typography.get("calibration_sample")) is not bool:
        report.error(
            f"{path}.typography.calibration_sample", "must be a boolean"
        )


def _validate_typography_style_coverage(
    elements: list[Any], report: ValidationReport
) -> None:
    signatures: dict[str, tuple[Any, ...]] = {}
    first_paths: dict[str, str] = {}
    calibrated_style_counts: dict[str, int] = {}
    for index, element in enumerate(elements):
        if not isinstance(element, dict) or element.get("kind") != "text":
            continue
        typography = element.get("typography")
        if not isinstance(typography, dict):
            continue
        style_id = typography.get("style_id")
        if not _is_nonempty_string(style_id):
            continue
        path = f"$.elements[{index}]"
        signature = (
            typography.get("category"),
            element.get("font_family"),
            element.get("font_postscript_name"),
            element.get("font_weight"),
            element.get("font_size_pt"),
            element.get("artifact_font_size_px"),
            element.get("bold"),
            element.get("italic"),
            element.get("line_spacing_factor"),
            element.get("autofit"),
            element.get("baseline_anchor"),
            element.get("color"),
        )
        if style_id in signatures and signatures[style_id] != signature:
            report.error(
                f"{path}.typography.style_id",
                f"style {style_id!r} conflicts with {first_paths[style_id]}; use a distinct style id for different typography",
            )
        else:
            signatures[style_id] = signature
            first_paths[style_id] = path
        if typography.get("calibration_sample") is True:
            calibrated_style_counts[style_id] = calibrated_style_counts.get(style_id, 0) + 1

    for style_id, first_path in sorted(first_paths.items()):
        sample_count = calibrated_style_counts.get(style_id, 0)
        if sample_count != 1:
            report.error(
                f"{first_path}.typography.calibration_sample",
                f"style {style_id!r} needs exactly one representative calibration sample; found {sample_count}",
            )


def _float_matches(actual: Any, expected: float, tolerance: float = 0.001) -> bool:
    return _is_number(actual) and abs(float(actual) - expected) <= tolerance


def _validate_metric_bbox(
    value: Any,
    path: str,
    canvas: tuple[float, float] | None,
    report: ValidationReport,
) -> tuple[float, float, float, float] | None:
    return _validate_bbox(value, path, canvas, report)


def _validate_typography_calibration(
    layout: dict[str, Any],
    elements: list[Any],
    ledger: Any,
    canvas: tuple[float, float] | None,
    report: ValidationReport,
) -> None:
    if not isinstance(ledger, dict):
        report.error("$typography", "root must be an object")
        return
    if ledger.get("schema_version") != 1:
        report.error("$typography.schema_version", "must be integer 1")
    if ledger.get("source_image") != layout.get("source_image"):
        report.error("$typography.source_image", "must match native-layout source_image")
    if ledger.get("source_size_px") != layout.get("source_size_px"):
        report.error("$typography.source_size_px", "must match native-layout source_size_px")
    _validate_relative_path(
        ledger.get("rendered_slide_image"),
        "$typography.rendered_slide_image",
        report,
    )

    text_by_id: dict[str, dict[str, Any]] = {}
    styles_to_sample_ids: dict[str, set[str]] = {}
    for element in elements:
        if not isinstance(element, dict) or element.get("kind") != "text":
            continue
        element_id = element.get("id")
        typography = element.get("typography")
        if _is_nonempty_string(element_id):
            text_by_id[element_id] = element
        if not isinstance(typography, dict):
            continue
        style_id = typography.get("style_id")
        if _is_nonempty_string(style_id) and typography.get("calibration_sample") is True:
            styles_to_sample_ids.setdefault(style_id, set()).add(element_id)

    rows = ledger.get("styles")
    if not isinstance(rows, list):
        report.error("$typography.styles", "must be a list")
        return
    row_by_style: dict[str, dict[str, Any]] = {}
    for row_index, row in enumerate(rows):
        path = f"$typography.styles[{row_index}]"
        if not isinstance(row, dict):
            report.error(path, "must be an object")
            continue
        style_id = row.get("style_id")
        if not _is_nonempty_string(style_id):
            report.error(f"{path}.style_id", "must be a nonempty string")
            continue
        if style_id in row_by_style:
            report.error(f"{path}.style_id", f"duplicate style id {style_id!r}")
            continue
        row_by_style[style_id] = row

        sample_text_id = row.get("sample_text_id")
        sample = text_by_id.get(sample_text_id) if isinstance(sample_text_id, str) else None
        if sample is None:
            report.error(
                f"{path}.sample_text_id", "must name a text element in native-layout"
            )
            continue
        sample_typography = sample.get("typography")
        if not isinstance(sample_typography, dict):
            report.error(
                f"{path}.sample_text_id", "referenced text lacks typography metadata"
            )
            sample_typography = {}
        elif sample_typography.get("style_id") != style_id:
            report.error(
                f"{path}.sample_text_id", "must reference the calibration sample for this style"
            )
        elif sample_text_id not in styles_to_sample_ids.get(style_id, set()):
            report.error(
                f"{path}.sample_text_id", "referenced text must have calibration_sample: true"
            )

        category = row.get("category")
        if category not in {"primary", "body", "small"}:
            report.error(f"{path}.category", "must be primary, body, or small")
        elif category != sample_typography.get("category"):
            report.error(
                f"{path}.category", "must match the sample typography category"
            )

        match_fields = (
            "font_family",
            "font_postscript_name",
            "font_size_pt",
            "artifact_font_size_px",
            "line_spacing_factor",
        )
        for field_name in match_fields:
            if row.get(field_name) != sample.get(field_name):
                report.error(
                    f"{path}.{field_name}",
                    f"must match the sample text element's {field_name}",
                )
        if row.get("font_match") != sample_typography.get("font_match"):
            report.error(f"{path}.font_match", "must match sample typography metadata")
        if row.get("rendered_font_postscript_name") != sample.get("font_postscript_name"):
            report.error(
                f"{path}.rendered_font_postscript_name",
                "must match the selected PostScript font name",
            )

        source_bbox = _validate_metric_bbox(
            row.get("source_ink_bbox_px"),
            f"{path}.source_ink_bbox_px",
            canvas,
            report,
        )
        rendered_bbox = _validate_metric_bbox(
            row.get("rendered_ink_bbox_source_px"),
            f"{path}.rendered_ink_bbox_source_px",
            canvas,
            report,
        )
        if row.get("source_ink_bbox_px") != sample_typography.get("source_ink_bbox_px"):
            report.error(
                f"{path}.source_ink_bbox_px", "must match sample typography metadata"
            )

        source_line_bboxes = row.get("source_line_ink_bboxes_px")
        rendered_line_bboxes = row.get("rendered_line_ink_bboxes_source_px")
        source_baselines = row.get("source_baselines_px")
        rendered_baselines = row.get("rendered_baselines_source_px")
        expected_line_count = sample_typography.get("source_line_count")
        for field_name, value in (
            ("source_line_ink_bboxes_px", source_line_bboxes),
            ("rendered_line_ink_bboxes_source_px", rendered_line_bboxes),
            ("source_baselines_px", source_baselines),
            ("rendered_baselines_source_px", rendered_baselines),
        ):
            if not isinstance(value, list) or (
                type(expected_line_count) is int and len(value) != expected_line_count
            ):
                report.error(
                    f"{path}.{field_name}", "must contain one entry per source line"
                )
        if source_line_bboxes != sample_typography.get("source_line_ink_bboxes_px"):
            report.error(
                f"{path}.source_line_ink_bboxes_px",
                "must match sample typography metadata",
            )
        if source_baselines != sample_typography.get("source_baselines_px"):
            report.error(
                f"{path}.source_baselines_px", "must match sample typography metadata"
            )
        if isinstance(rendered_line_bboxes, list):
            for line_index, bbox in enumerate(rendered_line_bboxes):
                _validate_metric_bbox(
                    bbox,
                    f"{path}.rendered_line_ink_bboxes_source_px[{line_index}]",
                    canvas,
                    report,
                )
        if isinstance(rendered_baselines, list):
            for baseline_index, baseline in enumerate(rendered_baselines):
                if not _is_number(baseline) or (
                    canvas is not None and (baseline < 0 or baseline > canvas[1])
                ):
                    report.error(
                        f"{path}.rendered_baselines_source_px[{baseline_index}]",
                        "must be a finite y coordinate within source_size_px",
                    )

        derived: dict[str, float] = {}
        if source_bbox is not None and rendered_bbox is not None:
            derived["width_error_px"] = abs(rendered_bbox[2] - source_bbox[2])
            derived["height_error_px"] = abs(rendered_bbox[3] - source_bbox[3])
            derived["width_error_ratio"] = derived["width_error_px"] / source_bbox[2]
            derived["height_error_ratio"] = derived["height_error_px"] / source_bbox[3]
        if (
            isinstance(source_baselines, list)
            and isinstance(rendered_baselines, list)
            and len(source_baselines) == len(rendered_baselines)
            and all(_is_number(value) for value in source_baselines + rendered_baselines)
        ):
            derived["baseline_error_px"] = max(
                (abs(float(rendered) - float(source)) for source, rendered in zip(source_baselines, rendered_baselines)),
                default=0.0,
            )
            if len(source_baselines) > 1:
                source_gaps = [
                    float(source_baselines[index + 1]) - float(source_baselines[index])
                    for index in range(len(source_baselines) - 1)
                ]
                rendered_gaps = [
                    float(rendered_baselines[index + 1]) - float(rendered_baselines[index])
                    for index in range(len(rendered_baselines) - 1)
                ]
                gap_errors = [
                    abs(rendered - source)
                    for source, rendered in zip(source_gaps, rendered_gaps)
                ]
                derived["multiline_spacing_error_px"] = max(gap_errors, default=0.0)
                derived["multiline_spacing_error_ratio"] = max(
                    (
                        error / abs(source)
                        for source, error in zip(source_gaps, gap_errors)
                        if abs(source) > 1e-6
                    ),
                    default=0.0,
                )
            else:
                derived["multiline_spacing_error_px"] = 0.0
                derived["multiline_spacing_error_ratio"] = 0.0

        for field_name, expected in derived.items():
            if not _float_matches(row.get(field_name), expected):
                report.error(
                    f"{path}.{field_name}",
                    f"must equal the value derived from recorded bboxes/baselines ({expected:.6f})",
                )

        hard_failures: list[str] = []
        warnings: list[str] = []
        width_ratio = derived.get("width_error_ratio", float("inf"))
        height_ratio = derived.get("height_error_ratio", float("inf"))
        width_px = derived.get("width_error_px", float("inf"))
        height_px = derived.get("height_error_px", float("inf"))
        max_ratio = max(width_ratio, height_ratio)
        max_px = max(width_px, height_px)
        if category == "primary":
            if max_ratio > 0.08:
                hard_failures.append("primary ink-size error exceeds 8%")
            elif max_ratio > 0.05:
                warnings.append("primary ink-size error exceeds 5%")
        elif category == "body":
            if max_ratio > 0.12:
                hard_failures.append("body ink-size error exceeds 12%")
            elif max_ratio > 0.08:
                warnings.append("body ink-size error exceeds 8%")
        elif category == "small":
            if max_ratio > 0.15 or max_px > 2.0:
                hard_failures.append("small-text ink-size error exceeds 15% or 2 px")
            elif max_ratio > 0.10 or max_px > 1.5:
                warnings.append("small-text ink-size error exceeds 10% or 1.5 px")

        source_height = source_bbox[3] if source_bbox is not None else 0.0
        baseline_error = derived.get("baseline_error_px", float("inf"))
        if baseline_error > max(3.0, 0.15 * source_height):
            hard_failures.append("baseline error exceeds hard limit")
        elif baseline_error > max(2.0, 0.10 * source_height):
            warnings.append("baseline error exceeds warning limit")
        if type(expected_line_count) is int and expected_line_count > 1:
            spacing_ratio = derived.get("multiline_spacing_error_ratio", float("inf"))
            spacing_px = derived.get("multiline_spacing_error_px", float("inf"))
            if spacing_ratio > 0.08 and spacing_px > 3.0:
                hard_failures.append("multiline baseline-spacing error exceeds max(8%, 3 px)")
            elif spacing_ratio > 0.05 and spacing_px > 2.0:
                warnings.append("multiline baseline-spacing error exceeds max(5%, 2 px)")

        for boolean_field in ("font_available_build", "font_available_render"):
            if row.get(boolean_field) is not True:
                hard_failures.append(f"{boolean_field} must be true")
        if row.get("font_substitution_detected") is not False:
            hard_failures.append("font substitution was detected in the final render")
        if row.get("same_line_count") is not True or row.get("same_line_breaks") is not True:
            hard_failures.append("line count and deliberate line breaks must match")
        font_scale_pct = row.get("font_scale_pct")
        if not _is_number(font_scale_pct) or abs(float(font_scale_pct) - 100.0) > 0.001:
            hard_failures.append("font scale must be exactly 100%")

        expected_status = "fail" if hard_failures else "warning" if warnings else "pass"
        if row.get("status") != expected_status:
            report.error(
                f"{path}.status", f"must be {expected_status!r} from the recorded metrics"
            )
        for message in hard_failures:
            report.error(path, message)
        for message in warnings:
            report.warning(path, message)

    expected_styles = set(styles_to_sample_ids)
    actual_styles = set(row_by_style)
    for style_id in sorted(expected_styles - actual_styles):
        report.error("$typography.styles", f"missing calibration row for style {style_id!r}")
    for style_id in sorted(actual_styles - expected_styles):
        report.error("$typography.styles", f"unknown calibration style {style_id!r}")


def _validate_image(
    element: dict[str, Any],
    path: str,
    bbox: tuple[float, float, float, float] | None,
    canvas: tuple[float, float] | None,
    run_root: Path | None,
    strict_geometry: bool,
    report: ValidationReport,
) -> None:
    image_path = element.get("path")
    path_valid = _validate_relative_path(image_path, f"{path}.path", report)
    if path_valid and run_root is not None:
        resolved = _resolved_run_path(image_path, run_root)
        if not _is_inside_root(resolved, run_root):
            report.error(f"{path}.path", "resolves outside the run root")
    for field_name in ("alt", "raster_class", "reason"):
        if not _is_nonempty_string(element.get(field_name)):
            report.error(f"{path}.{field_name}", "must be a nonempty string")
    if bbox is not None and canvas is not None:
        image_area = bbox[2] * bbox[3]
        canvas_area = canvas[0] * canvas[1]
        ratio = image_area / canvas_area
        report.max_raster_area_ratio = max(report.max_raster_area_ratio, ratio)
        report.total_raster_area_ratio += ratio
        if ratio >= 0.8:
            report.error(
                path,
                f"image covers {ratio:.2%} of the content box; must be below 80%",
            )
    if not strict_geometry:
        return
    crop_bbox = _validate_bbox(
        element.get("source_crop_bbox"),
        f"{path}.source_crop_bbox",
        canvas,
        report,
    )
    padding = element.get("crop_padding_px")
    if type(padding) is not int or padding < 0 or padding > 2:
        report.error(f"{path}.crop_padding_px", "must be an integer from 0 to 2")
    if element.get("aspect_lock") is not True:
        report.error(f"{path}.aspect_lock", "must be true")
    if bbox is not None and crop_bbox is not None:
        if any(abs(display - crop) > 1e-6 for display, crop in zip(bbox, crop_bbox)):
            report.error(
                f"{path}.source_crop_bbox",
                "must exactly match the image's source-pixel bbox",
            )


def _endpoint_module(
    endpoint: Any,
    element_by_id: dict[str, dict[str, Any]],
) -> str | None:
    if not isinstance(endpoint, dict):
        return None
    module_id = endpoint.get("module_id")
    if _is_nonempty_string(module_id):
        return module_id
    reference = endpoint.get("element_id")
    if isinstance(reference, str) and reference in element_by_id:
        referenced_module = element_by_id[reference].get("module_id")
        if _is_nonempty_string(referenced_module):
            return referenced_module
    return None


def _validate_connector_references(
    elements: list[Any],
    element_by_id: dict[str, dict[str, Any]],
    report: ValidationReport,
) -> None:
    for index, element in enumerate(elements):
        if not isinstance(element, dict) or element.get("kind") != "connector":
            continue
        for endpoint_name in ("from", "to"):
            endpoint = element.get(endpoint_name)
            if not isinstance(endpoint, dict):
                continue
            reference = endpoint.get("element_id")
            if not _is_nonempty_string(reference):
                continue
            target = element_by_id.get(reference)
            path = f"$.elements[{index}].{endpoint_name}.element_id"
            if target is None:
                report.error(path, f"unknown element id {reference!r}")
            elif target.get("kind") == "connector":
                report.error(path, "must resolve to a native endpoint object, not a connector")


def _validate_groups(
    groups: Any,
    element_by_id: dict[str, dict[str, Any]],
    report: ValidationReport,
) -> None:
    if not isinstance(groups, list):
        report.error("$.groups", "must be a list when present")
        return

    seen_group_ids: set[str] = set()
    report.group_count = len(groups)
    for index, group in enumerate(groups):
        path = f"$.groups[{index}]"
        if not isinstance(group, dict):
            report.error(path, "must be an object")
            continue

        group_id = group.get("id")
        if not _is_nonempty_string(group_id):
            report.error(f"{path}.id", "must be a nonempty string")
        elif group_id in seen_group_ids:
            report.error(f"{path}.id", f"duplicate group id {group_id!r}")
        else:
            seen_group_ids.add(group_id)

        members = group.get("members")
        if not isinstance(members, list) or not members:
            report.error(f"{path}.members", "must be a nonempty list of element ids")
            continue

        seen_members: set[str] = set()
        resolved_members: list[dict[str, Any]] = []
        for member_index, member_id in enumerate(members):
            member_path = f"{path}.members[{member_index}]"
            if not _is_nonempty_string(member_id):
                report.error(member_path, "must be a nonempty string")
                continue
            if member_id in seen_members:
                report.error(member_path, f"duplicate member {member_id!r}")
                continue
            seen_members.add(member_id)
            member = element_by_id.get(member_id)
            if member is None:
                report.error(member_path, f"unknown element id {member_id!r}")
            else:
                resolved_members.append(member)

        member_modules = {
            member["module_id"]
            for member in resolved_members
            if _is_nonempty_string(member.get("module_id"))
        }
        for member in resolved_members:
            if member.get("kind") != "connector":
                continue
            from_module = _endpoint_module(member.get("from"), element_by_id)
            to_module = _endpoint_module(member.get("to"), element_by_id)
            endpoint_crosses_modules = (
                from_module is not None
                and to_module is not None
                and from_module != to_module
            )
            if endpoint_crosses_modules or len(member_modules) > 1:
                report.error(
                    path,
                    f"cross-module connector {member.get('id')!r} must not be grouped",
                )


def _normalized_key(value: str) -> str:
    return value.strip().lower().replace("-", "_").replace(" ", "_")


def _collect_plan_ids(plan: Any, report: ValidationReport) -> set[str]:
    plan_ids: set[str] = set()
    visited: set[int] = set()

    def add_item(item: Any, path: str, expected_kind: str) -> None:
        if isinstance(item, str):
            if item.strip():
                plan_ids.add(item)
            else:
                report.error(path, f"{expected_kind} id must be nonempty")
            return
        if not isinstance(item, dict):
            report.error(path, f"{expected_kind} entry must be an object with an id")
            return
        item_id = item.get("id")
        if not _is_nonempty_string(item_id):
            report.error(f"{path}.id", f"{expected_kind} entry needs a nonempty id")
        else:
            plan_ids.add(item_id)
        walk(item, path)

    def scan_collection(value: Any, path: str, expected_kind: str) -> None:
        if isinstance(value, list):
            for index, item in enumerate(value):
                add_item(item, f"{path}[{index}]", expected_kind)
        elif isinstance(value, dict):
            if "id" in value:
                add_item(value, path, expected_kind)
            else:
                for key, item in value.items():
                    item_path = f"{path}.{key}"
                    if isinstance(item, dict):
                        if "id" not in item:
                            item = dict(item)
                            item["id"] = key
                        add_item(item, item_path, expected_kind)
                    else:
                        add_item(key, item_path, expected_kind)
        else:
            report.error(path, f"{expected_kind} collection must be a list or object")

    def walk(node: Any, path: str) -> None:
        if isinstance(node, (dict, list)):
            node_identity = id(node)
            if node_identity in visited:
                return
            visited.add(node_identity)

        if isinstance(node, list):
            for index, item in enumerate(node):
                walk(item, f"{path}[{index}]")
            return
        if not isinstance(node, dict):
            return

        declared_kind = node.get("kind", node.get("type"))
        if isinstance(declared_kind, str) and _normalized_key(declared_kind) in PLAN_KINDS:
            item_id = node.get("id")
            if not _is_nonempty_string(item_id):
                report.error(f"{path}.id", "typed plan item needs a nonempty id")
            else:
                plan_ids.add(item_id)

        for key, value in node.items():
            normalized = _normalized_key(key)
            expected_kind = PLAN_COLLECTIONS.get(normalized)
            if expected_kind is None and normalized == "text" and isinstance(value, (list, dict)):
                expected_kind = "text"
            if expected_kind is not None:
                scan_collection(value, f"{path}.{key}", expected_kind)
            else:
                walk(value, f"{path}.{key}")

    walk(plan, "$plan")
    return plan_ids


def _validate_plan_connector_semantics(
    elements: list[Any],
    element_by_id: dict[str, dict[str, Any]],
    confirmed_plan: dict[str, Any],
    report: ValidationReport,
) -> None:
    connector_rows = confirmed_plan.get("connectors")
    if not isinstance(connector_rows, list):
        return
    plan_connectors = {
        row["id"]: row
        for row in connector_rows
        if isinstance(row, dict) and _is_nonempty_string(row.get("id"))
    }
    for index, element in enumerate(elements):
        if not isinstance(element, dict) or element.get("kind") != "connector":
            continue
        source_ids = element.get("source_ids")
        if not isinstance(source_ids, list):
            continue
        from_module = _endpoint_module(element.get("from"), element_by_id)
        to_module = _endpoint_module(element.get("to"), element_by_id)
        for source_id in source_ids:
            plan_connector = plan_connectors.get(source_id)
            if plan_connector is None:
                continue
            expected_from = plan_connector.get("from")
            expected_to = plan_connector.get("to")
            if _is_nonempty_string(expected_from) and from_module != expected_from:
                report.error(
                    f"$.elements[{index}].from",
                    f"must resolve to plan module {expected_from!r} for connector {source_id!r}",
                )
            if _is_nonempty_string(expected_to) and to_module != expected_to:
                report.error(
                    f"$.elements[{index}].to",
                    f"must resolve to plan module {expected_to!r} for connector {source_id!r}",
                )


def validate_layout(
    layout: Any,
    confirmed_plan: Any | None = None,
    typography_calibration: Any | None = None,
    *,
    run_root: Path | None = None,
    actual_source_sha256: str | None = None,
    actual_plan_sha256: str | None = None,
    actual_typography_sha256: str | None = None,
) -> ValidationReport:
    report = ValidationReport()
    if not isinstance(layout, dict):
        report.error("$", "root must be an object")
        return report

    schema_version = layout.get("schema_version")
    if type(schema_version) is not int or schema_version not in {
        LEGACY_SCHEMA_VERSION,
        ORTHOGONAL_SCHEMA_VERSION,
        CURRENT_SCHEMA_VERSION,
    }:
        report.error(
            "$.schema_version",
            "must be integer 1 (legacy), 2 (orthogonal-route contract), or 3 (typography-calibrated contract)",
        )
    strict_geometry = schema_version in {
        ORTHOGONAL_SCHEMA_VERSION,
        CURRENT_SCHEMA_VERSION,
    }
    strict_typography = schema_version == CURRENT_SCHEMA_VERSION
    if schema_version == LEGACY_SCHEMA_VERSION:
        report.warnings.append(
            "schema_version 1 is legacy; use version 3 for orthogonal routes, strict crop placement, and typography calibration"
        )
    elif schema_version == ORTHOGONAL_SCHEMA_VERSION:
        report.warnings.append(
            "schema_version 2 lacks mandatory typography calibration; use version 3 for new redraws"
        )

    if strict_typography:
        typography_path = layout.get("typography_calibration")
        typography_path_valid = _validate_relative_path(
            typography_path, "$.typography_calibration", report
        )
        if typography_path_valid and run_root is not None:
            resolved_typography_path = _resolved_run_path(typography_path, run_root)
            if not _is_inside_root(resolved_typography_path, run_root):
                report.error(
                    "$.typography_calibration", "resolves outside the run root"
                )
        typography_digest_valid = _validate_digest(
            layout.get("typography_calibration_sha256"),
            "$.typography_calibration_sha256",
            report,
        )
        if (
            typography_digest_valid
            and actual_typography_sha256 is not None
            and layout["typography_calibration_sha256"] != actual_typography_sha256
        ):
            report.error(
                "$.typography_calibration_sha256",
                f"digest mismatch; actual typography-calibration digest is {actual_typography_sha256}",
            )
    source_image = layout.get("source_image")
    source_path_valid = _validate_relative_path(source_image, "$.source_image", report)
    if source_path_valid and run_root is not None:
        source_path = _resolved_run_path(source_image, run_root)
        if not _is_inside_root(source_path, run_root):
            report.error("$.source_image", "resolves outside the run root")

    source_digest_valid = _validate_digest(
        layout.get("source_sha256"), "$.source_sha256", report
    )
    if (
        source_digest_valid
        and actual_source_sha256 is not None
        and layout["source_sha256"] != actual_source_sha256
    ):
        report.error(
            "$.source_sha256",
            f"digest mismatch; actual source digest is {actual_source_sha256}",
        )

    segmentation_plan = layout.get("segmentation_plan")
    plan_path_valid = _validate_relative_path(
        segmentation_plan, "$.segmentation_plan", report
    )
    if plan_path_valid and run_root is not None:
        plan_path = _resolved_run_path(segmentation_plan, run_root)
        if not _is_inside_root(plan_path, run_root):
            report.error("$.segmentation_plan", "resolves outside the run root")

    plan_digest_valid = _validate_digest(
        layout.get("confirmed_plan_sha256"), "$.confirmed_plan_sha256", report
    )
    if (
        plan_digest_valid
        and actual_plan_sha256 is not None
        and layout["confirmed_plan_sha256"] != actual_plan_sha256
    ):
        report.error(
            "$.confirmed_plan_sha256",
            f"digest mismatch; actual confirmed-plan digest is {actual_plan_sha256}",
        )

    confirmation = layout.get("confirmation")
    if not isinstance(confirmation, dict):
        report.error("$.confirmation", "must be an object copied from the confirmed plan")
    else:
        for field_name in ("human_confirmed_at", "confirmation_note"):
            if not _is_nonempty_string(confirmation.get(field_name)):
                report.error(f"$.confirmation.{field_name}", "must be a nonempty string")

    canvas = _validate_size(layout.get("source_size_px"), "$.source_size_px", report)
    slide_size = _validate_size(
        layout.get("slide_size_units"), "$.slide_size_units", report
    )
    _validate_bbox(
        layout.get("content_box_units"),
        "$.content_box_units",
        slide_size,
        report,
        "slide_size_units",
    )
    for obsolete_field in ("slide_size_in", "content_box_in"):
        if obsolete_field in layout:
            report.error(
                f"$.{obsolete_field}",
                "is obsolete; use slide_size_units and content_box_units",
            )

    reading_order = layout.get("reading_order")
    valid_reading_ids: list[tuple[int, str]] = []
    if not isinstance(reading_order, list):
        report.error("$.reading_order", "must be a list of unique strings")
    else:
        seen_reading_ids: set[str] = set()
        for index, module_id in enumerate(reading_order):
            path = f"$.reading_order[{index}]"
            if not _is_nonempty_string(module_id):
                report.error(path, "must be a nonempty string")
            elif module_id in seen_reading_ids:
                report.error(path, f"duplicate module id {module_id!r}")
            else:
                seen_reading_ids.add(module_id)
                valid_reading_ids.append((index, module_id))

    elements = layout.get("elements")
    element_by_id: dict[str, dict[str, Any]] = {}
    module_ids: set[str] = set()
    all_source_ids: set[str] = set()
    if not isinstance(elements, list) or not elements:
        report.error("$.elements", "must be a nonempty list")
        elements = []
    else:
        report.element_count = len(elements)

    for index, element in enumerate(elements):
        path = f"$.elements[{index}]"
        if not isinstance(element, dict):
            report.error(path, "must be an object")
            continue

        element_id, kind, bbox = _validate_common_element(
            element, index, canvas, report
        )
        if element_id is not None:
            if element_id in element_by_id:
                report.error(f"{path}.id", f"duplicate element id {element_id!r}")
            else:
                element_by_id[element_id] = element

        module_id = element.get("module_id")
        if _is_nonempty_string(module_id):
            module_ids.add(module_id)
        source_ids = element.get("source_ids")
        if isinstance(source_ids, list):
            all_source_ids.update(
                source_id for source_id in source_ids if _is_nonempty_string(source_id)
            )

        if kind == "shape":
            _validate_shape(element, path, report)
        elif kind == "connector":
            _validate_connector(element, path, canvas, strict_geometry, report)
        elif kind == "text":
            _validate_text(element, path, canvas, strict_typography, report)
        elif kind == "image":
            _validate_image(
                element,
                path,
                bbox,
                canvas,
                run_root,
                strict_geometry,
                report,
            )

    report.module_count = len(module_ids)
    for index, module_id in valid_reading_ids:
        if module_id not in module_ids:
            report.error(
                f"$.reading_order[{index}]",
                f"module id {module_id!r} is not used by any element.module_id",
            )

    _validate_connector_references(elements, element_by_id, report)
    if strict_typography:
        _validate_typography_style_coverage(elements, report)
        _validate_typography_calibration(
            layout, elements, typography_calibration, canvas, report
        )

    if "groups" in layout:
        _validate_groups(layout["groups"], element_by_id, report)

    if confirmed_plan is None:
        report.error("$plan", "confirmed segmentation plan is required")
    else:
        if not isinstance(confirmed_plan, dict):
            report.error("$plan", "root must be an object")
        elif confirmed_plan.get("status") != "confirmed":
            report.error("$plan.status", "must be 'confirmed'")
        if isinstance(confirmed_plan, dict):
            expected_confirmation = {
                "human_confirmed_at": confirmed_plan.get("human_confirmed_at"),
                "confirmation_note": confirmed_plan.get("confirmation_note"),
            }
            if confirmation != expected_confirmation:
                report.error(
                    "$.confirmation",
                    "must exactly match human_confirmed_at and confirmation_note from the plan",
                )
            if confirmed_plan.get("source_image") != source_image:
                report.error("$.source_image", "must match the confirmed plan source_image")
            if confirmed_plan.get("source_size_px") != layout.get("source_size_px"):
                report.error("$.source_size_px", "must match the confirmed plan source_size_px")
            if "reading_order" in confirmed_plan and confirmed_plan.get("reading_order") != reading_order:
                report.error("$.reading_order", "must exactly match the confirmed plan reading_order")

        plan_ids = _collect_plan_ids(confirmed_plan, report)
        for plan_id in sorted(plan_ids - all_source_ids):
            report.error(
                "$plan",
                f"plan id {plan_id!r} is not covered by any element.source_ids",
            )
        if isinstance(confirmed_plan, dict):
            _validate_plan_connector_semantics(
                elements, element_by_id, confirmed_plan, report
            )

    return report


def _load_json_bytes(
    path: Path, label: str
) -> tuple[Any | None, bytes | None, str | None]:
    try:
        payload = path.read_bytes()
        return json.loads(payload), payload, None
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return None, None, f"{label}: cannot read valid JSON: {exc}"


def _sha256_file(path: Path) -> tuple[str | None, str | None]:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError as exc:
        return None, str(exc)
    return digest.hexdigest(), None


def _print_errors(errors: list[str]) -> None:
    limit = 30
    print(f"INVALID: {len(errors)} error(s)", file=sys.stderr)
    for error in errors[:limit]:
        print(f"- {error}", file=sys.stderr)
    if len(errors) > limit:
        print(f"- ... {len(errors) - limit} more error(s)", file=sys.stderr)


def _raster_summary(report: ValidationReport) -> str:
    return (
        "raster area: "
        f"max single={report.max_raster_area_ratio:.2%}, "
        f"total={report.total_raster_area_ratio:.2%}"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--layout", required=True, help="native-layout JSON file")
    parser.add_argument(
        "--confirmed-plan",
        help="optional explicit path to the plan named by layout.segmentation_plan",
    )
    parser.add_argument(
        "--typography-calibration",
        help="optional explicit path to the ledger named by layout.typography_calibration",
    )
    parser.add_argument(
        "--fail-on-warning",
        action="store_true",
        help="return exit status 1 when QA warnings are present",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    layout_path = Path(args.layout).resolve()
    layout, _, load_error = _load_json_bytes(layout_path, "layout")
    if load_error:
        _print_errors([load_error])
        return 2

    pre_errors: list[str] = []
    run_root = layout_path.parent.parent.resolve()
    if layout_path.parent.name.lower() != "layout":
        pre_errors.append(
            "$layout: native-layout JSON must be inside the run root's layout directory"
        )

    source_digest = None
    source_value = layout.get("source_image") if isinstance(layout, dict) else None
    if isinstance(source_value, str) and source_value.strip():
        source_path = _resolved_run_path(source_value, run_root)
        if _is_inside_root(source_path, run_root):
            if not source_path.is_file():
                pre_errors.append(f"$.source_image: file not found: {source_path}")
            else:
                source_digest, hash_error = _sha256_file(source_path)
                if hash_error:
                    pre_errors.append(f"$.source_image: cannot hash source file: {hash_error}")

    plan = None
    plan_digest = None
    plan_value = layout.get("segmentation_plan") if isinstance(layout, dict) else None
    plan_path = None
    if isinstance(plan_value, str) and plan_value.strip():
        candidate = _resolved_run_path(plan_value, run_root)
        if _is_inside_root(candidate, run_root):
            plan_path = candidate

    if args.confirmed_plan:
        cli_plan_path = Path(args.confirmed_plan).resolve()
        if plan_path is None or cli_plan_path != plan_path:
            pre_errors.append(
                "--confirmed-plan: must resolve to the file named by $.segmentation_plan"
            )

    if plan_path is not None:
        plan, plan_bytes, load_error = _load_json_bytes(plan_path, "confirmed plan")
        if load_error:
            pre_errors.append(load_error)
        elif plan_bytes is not None:
            plan_digest = hashlib.sha256(plan_bytes).hexdigest()

    typography_calibration = None
    typography_digest = None
    typography_value = layout.get("typography_calibration") if isinstance(layout, dict) else None
    typography_path = None
    if isinstance(typography_value, str) and typography_value.strip():
        candidate = _resolved_run_path(typography_value, run_root)
        if _is_inside_root(candidate, run_root):
            typography_path = candidate

    if args.typography_calibration:
        cli_typography_path = Path(args.typography_calibration).resolve()
        if typography_path is None or cli_typography_path != typography_path:
            pre_errors.append(
                "--typography-calibration: must resolve to the file named by $.typography_calibration"
            )

    if isinstance(layout, dict) and layout.get("schema_version") == CURRENT_SCHEMA_VERSION:
        if typography_path is None:
            pre_errors.append(
                "$.typography_calibration: schema version 3 requires a ledger path"
            )
        else:
            typography_calibration, typography_bytes, load_error = _load_json_bytes(
                typography_path, "typography calibration"
            )
            if load_error:
                pre_errors.append(load_error)
            elif typography_bytes is not None:
                typography_digest = hashlib.sha256(typography_bytes).hexdigest()
            if isinstance(typography_calibration, dict):
                rendered_value = typography_calibration.get("rendered_slide_image")
                if isinstance(rendered_value, str) and rendered_value.strip():
                    rendered_path = _resolved_run_path(rendered_value, run_root)
                    if not _is_inside_root(rendered_path, run_root):
                        pre_errors.append(
                            "$typography.rendered_slide_image: resolves outside the run root"
                        )
                    elif not rendered_path.is_file():
                        pre_errors.append(
                            f"$typography.rendered_slide_image: file not found: {rendered_path}"
                        )

    report = validate_layout(
        layout,
        plan,
        typography_calibration,
        run_root=run_root,
        actual_source_sha256=source_digest,
        actual_plan_sha256=plan_digest,
        actual_typography_sha256=typography_digest,
    )
    report.errors[0:0] = pre_errors
    if report.errors:
        _print_errors(report.errors)
        print(_raster_summary(report), file=sys.stderr)
        return 2
    for warning in report.warnings:
        print(f"WARNING: {warning}", file=sys.stderr)
    print(
        "VALID: "
        f"{report.element_count} element(s), "
        f"{report.module_count} module(s), "
        f"{report.group_count} group(s); "
        f"{_raster_summary(report)}"
    )
    return 1 if args.fail_on_warning and report.warnings else 0


if __name__ == "__main__":
    raise SystemExit(main())
