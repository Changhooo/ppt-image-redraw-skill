#!/usr/bin/env python3
"""Audit whether a PPTX contains editable PowerPoint objects."""

from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET


NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
}
SLIDE_RE = re.compile(r"^ppt/slides/slide(\d+)\.xml$")
COUNT_KEYS = (
    "editable_native_shapes",
    "text_bearing_shapes",
    "connectors_lines",
    "attached_connectors",
    "groups",
    "tables",
    "charts",
    "smartart",
    "pictures",
    "background_images",
    "text_shapes_with_autofit",
    "text_shapes_scaled_below_100pct",
)


class InvalidPptx(Exception):
    """Raised when the input is not a readable PPTX package."""


def _xml_from_zip(package: zipfile.ZipFile, member: str) -> ET.Element:
    try:
        return ET.fromstring(package.read(member))
    except KeyError as exc:
        raise InvalidPptx(f"missing required package member: {member}") from exc
    except ET.ParseError as exc:
        raise InvalidPptx(f"invalid XML in {member}: {exc}") from exc


def _slide_size(package: zipfile.ZipFile) -> tuple[int, int] | None:
    presentation = _xml_from_zip(package, "ppt/presentation.xml")
    size = presentation.find("p:sldSz", NS)
    if size is None:
        return None
    try:
        width = int(size.attrib["cx"])
        height = int(size.attrib["cy"])
    except (KeyError, ValueError):
        return None
    return (width, height) if width > 0 and height > 0 else None


def _picture_rect(
    picture: ET.Element, slide_size: tuple[int, int]
) -> tuple[int, int, int, int] | None:
    xfrm = picture.find("p:spPr/a:xfrm", NS)
    if xfrm is None:
        return None
    offset = xfrm.find("a:off", NS)
    extent = xfrm.find("a:ext", NS)
    if offset is None or extent is None:
        return None
    try:
        x = int(offset.attrib.get("x", "0"))
        y = int(offset.attrib.get("y", "0"))
        width = int(extent.attrib["cx"])
        height = int(extent.attrib["cy"])
    except (KeyError, ValueError):
        return None

    slide_width, slide_height = slide_size
    left = max(0, x)
    top = max(0, y)
    right = min(slide_width, x + max(0, width))
    bottom = min(slide_height, y + max(0, height))
    if right <= left or bottom <= top:
        return None
    return left, top, right, bottom


def _rect_union_area(rectangles: list[tuple[int, int, int, int]]) -> int:
    """Return the exact union area of axis-aligned rectangles."""
    x_edges = sorted({x for left, _, right, _ in rectangles for x in (left, right)})
    area = 0
    for x1, x2 in zip(x_edges, x_edges[1:]):
        intervals = sorted(
            (top, bottom)
            for left, top, right, bottom in rectangles
            if left < x2 and right > x1
        )
        covered_y = 0
        if intervals:
            start, end = intervals[0]
            for next_start, next_end in intervals[1:]:
                if next_start > end:
                    covered_y += end - start
                    start, end = next_start, next_end
                else:
                    end = max(end, next_end)
            covered_y += end - start
        area += (x2 - x1) * covered_y
    return area


def _has_text(shape: ET.Element) -> bool:
    return any((node.text or "").strip() for node in shape.findall(".//a:t", NS))


def _shape_name(shape: ET.Element) -> str:
    properties = shape.find("p:nvSpPr/p:cNvPr", NS)
    if properties is None:
        return "unnamed text shape"
    return properties.attrib.get("name") or properties.attrib.get("id") or "unnamed text shape"


def _text_autofit_details(shapes: list[ET.Element]) -> list[dict[str, Any]]:
    details: list[dict[str, Any]] = []
    for shape in shapes:
        if not _has_text(shape):
            continue
        body_properties = shape.find("p:txBody/a:bodyPr", NS)
        if body_properties is None:
            continue
        norm_autofit = body_properties.find("a:normAutofit", NS)
        shape_autofit = body_properties.find("a:spAutoFit", NS)
        if norm_autofit is None and shape_autofit is None:
            continue
        mode = "shrinkText" if norm_autofit is not None else "resizeShapeToFitText"
        font_scale_pct = 100.0
        if norm_autofit is not None and "fontScale" in norm_autofit.attrib:
            try:
                font_scale_pct = int(norm_autofit.attrib["fontScale"]) / 1000.0
            except ValueError:
                font_scale_pct = 0.0
        details.append(
            {
                "shape": _shape_name(shape),
                "mode": mode,
                "font_scale_pct": round(font_scale_pct, 3),
            }
        )
    return details


def _audit_slide(
    root: ET.Element,
    name: str,
    number: int,
    slide_size: tuple[int, int] | None,
) -> dict[str, Any]:
    shapes = root.findall(".//p:sp", NS)
    connectors = root.findall(".//p:cxnSp", NS)
    groups = root.findall(".//p:grpSp", NS)
    pictures = root.findall(".//p:pic", NS)
    graphic_frames = root.findall(".//p:graphicFrame", NS)
    background = root.find("./p:cSld/p:bg", NS)
    background_images = (
        len(background.findall(".//a:blip", NS)) if background is not None else 0
    )
    autofit_details = _text_autofit_details(shapes)
    scaled_autofit = [
        item for item in autofit_details if item["font_scale_pct"] < 100.0
    ]
    attached_connectors = sum(
        connector.find("p:nvCxnSpPr/p:cNvCxnSpPr/a:stCxn", NS) is not None
        or connector.find("p:nvCxnSpPr/p:cNvCxnSpPr/a:endCxn", NS) is not None
        for connector in connectors
    )

    tables = 0
    charts = 0
    smartart = 0
    for frame in graphic_frames:
        data = frame.find("a:graphic/a:graphicData", NS)
        uri = data.attrib.get("uri", "").lower() if data is not None else ""
        if uri.endswith("/table") or (data is not None and data.find("a:tbl", NS) is not None):
            tables += 1
        elif uri.endswith("/chart") or "chart" in uri:
            charts += 1
        elif uri.endswith("/diagram") or "diagram" in uri:
            smartart += 1

    counts = {
        # AutoShapes/text boxes and connectors are directly editable native shapes.
        "editable_native_shapes": len(shapes) + len(connectors),
        "text_bearing_shapes": sum(_has_text(shape) for shape in shapes),
        "connectors_lines": len(connectors)
        + sum(
            1
            for shape in shapes
            if (geometry := shape.find("p:spPr/a:prstGeom", NS)) is not None
            and geometry.attrib.get("prst", "").lower() == "line"
        ),
        "attached_connectors": attached_connectors,
        "groups": len(groups),
        "tables": tables,
        "charts": charts,
        "smartart": smartart,
        "pictures": len(pictures),
        "background_images": background_images,
        "text_shapes_with_autofit": len(autofit_details),
        "text_shapes_scaled_below_100pct": len(scaled_autofit),
    }

    warnings: list[dict[str, Any]] = []
    editable_objects = counts["editable_native_shapes"] + tables + charts + smartart
    if editable_objects == 0:
        warnings.append(
            {
                "code": "missing_editable_content",
                "message": "No editable shapes, connectors, tables, charts, or SmartArt were found.",
            }
        )

    if counts["text_bearing_shapes"] == 0:
        warnings.append(
            {
                "code": "missing_editable_text",
                "message": "No editable text-bearing PowerPoint shapes were found.",
            }
        )

    if connectors and attached_connectors == 0:
        warnings.append(
            {
                "code": "unattached_connectors",
                "message": "Connectors exist, but none has a start or end connection to a shape.",
            }
        )

    if autofit_details:
        warnings.append(
            {
                "code": "text_autofit_enabled",
                "message": "Final text uses shrinkText or shape autofit; set autoFit to 'none'.",
                "shapes": autofit_details,
            }
        )
    if scaled_autofit:
        warnings.append(
            {
                "code": "text_font_scale_below_100pct",
                "message": "At least one text shape was exported below its authored font size.",
                "shapes": scaled_autofit,
            }
        )

    coverage: dict[str, float | int] | None = None
    if slide_size is not None:
        root_pictures = root.findall("./p:cSld/p:spTree/p:pic", NS)
        rectangles = [
            rectangle
            for picture in root_pictures
            if (rectangle := _picture_rect(picture, slide_size)) is not None
        ]
        slide_area = slide_size[0] * slide_size[1]
        picture_coverages = [
            ((right - left) * (bottom - top)) / slide_area
            for left, top, right, bottom in rectangles
        ]
        max_coverage = max(picture_coverages, default=0.0)
        cumulative_coverage = _rect_union_area(rectangles) / slide_area
        coverage = {
            "top_level_pictures": len(root_pictures),
            "measurable_pictures": len(rectangles),
            "max_single": round(max_coverage, 4),
            "cumulative": round(cumulative_coverage, 4),
        }
        if cumulative_coverage >= 0.50:
            warnings.append(
                {
                    "code": "high_cumulative_picture_coverage",
                    "message": "Top-level pictures cumulatively cover at least 50% of the slide.",
                    "picture_coverage": round(cumulative_coverage, 4),
                }
            )
        if max_coverage >= 0.80:
            warnings.append(
                {
                    "code": "likely_flattened_or_tracing_image",
                    "message": "A picture covers at least 80% of the slide; remove full-slide tracing or flattened artwork.",
                    "picture_coverage": round(max_coverage, 4),
                }
            )

    return {
        "slide_number": number,
        "member": name,
        **counts,
        "has_background_image": background_images > 0,
        "picture_coverage": coverage,
        "text_autofit": {
            "shapes": autofit_details,
            "minimum_font_scale_pct": min(
                (item["font_scale_pct"] for item in autofit_details), default=100.0
            ),
        },
        "warnings": warnings,
    }


def audit_pptx(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise InvalidPptx(f"file not found: {path}")
    if not zipfile.is_zipfile(path):
        raise InvalidPptx("input is not a valid ZIP-based PPTX package")

    try:
        with zipfile.ZipFile(path) as package:
            bad_member = package.testzip()
            if bad_member:
                raise InvalidPptx(f"CRC check failed for package member: {bad_member}")
            slide_size = _slide_size(package)
            slide_members = sorted(
                (
                    (int(match.group(1)), name)
                    for name in package.namelist()
                    if (match := SLIDE_RE.match(name))
                ),
                key=lambda item: item[0],
            )
            slides = [
                _audit_slide(_xml_from_zip(package, name), name, number, slide_size)
                for number, name in slide_members
            ]
    except (OSError, zipfile.BadZipFile, RuntimeError) as exc:
        raise InvalidPptx(f"cannot read PPTX package: {exc}") from exc

    totals = {key: sum(slide[key] for slide in slides) for key in COUNT_KEYS}
    warnings = [
        {"slide_number": slide["slide_number"], **warning}
        for slide in slides
        for warning in slide["warnings"]
    ]
    if not slides:
        warnings.append({"code": "no_slides", "message": "The package contains no slides."})

    return {
        "path": str(path.resolve()),
        "slide_count": len(slides),
        "slide_size_emu": (
            {"width": slide_size[0], "height": slide_size[1]} if slide_size else None
        ),
        "totals": totals,
        "slides": slides,
        "warnings": warnings,
    }


def _print_human(report: dict[str, Any]) -> None:
    print(f"PPTX: {report['path']}")
    print(f"Slides: {report['slide_count']}")
    print("Totals: " + ", ".join(f"{key}={report['totals'][key]}" for key in COUNT_KEYS))
    if report["warnings"]:
        print("Warnings:")
        for warning in report["warnings"]:
            prefix = f"slide {warning['slide_number']}: " if "slide_number" in warning else ""
            print(f"  - {prefix}{warning['code']}: {warning['message']}")
    else:
        print("Warnings: none")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pptx", type=Path, help="PPTX file to audit")
    parser.add_argument("--json", action="store_true", help="emit JSON instead of text")
    parser.add_argument(
        "--fail-on-warning",
        action="store_true",
        help="return exit status 1 when QA warnings are present",
    )
    args = parser.parse_args(argv)

    try:
        report = audit_pptx(args.pptx)
    except InvalidPptx as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        _print_human(report)
    return 1 if args.fail_on_warning and report["warnings"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
