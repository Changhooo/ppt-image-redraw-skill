"""Validate a semantic segmentation plan."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


VALID_KINDS = {"vector", "hybrid", "raster", "container"}
VALID_PART_FORMATS = {"png", "svg", "both"}
VALID_EXTRACTIONS = {"source_crop", "embedded_raster", "reconstruct_vector"}


def validate_bbox(value, width: int, height: int, label: str, errors: list[str]) -> None:
    if not isinstance(value, list) or len(value) != 4:
        errors.append(f"{label}: bbox must be [x,y,w,h]")
        return
    if not all(isinstance(number, (int, float)) for number in value):
        errors.append(f"{label}: bbox values must be numbers")
        return
    x, y, box_width, box_height = value
    if box_width <= 0 or box_height <= 0:
        errors.append(f"{label}: bbox width and height must be positive")
    if x < 0 or y < 0 or x + box_width > width + 1e-6 or y + box_height > height + 1e-6:
        errors.append(f"{label}: bbox lies outside the source image")


def unique_ids(rows: list[dict], collection: str, errors: list[str]) -> set[str]:
    ids: set[str] = set()
    for index, row in enumerate(rows):
        row_id = row.get("id")
        if not isinstance(row_id, str) or not row_id.strip():
            errors.append(f"{collection}[{index}]: missing id")
        elif row_id in ids:
            errors.append(f"{collection}: duplicate id {row_id}")
        else:
            ids.add(row_id)
    return ids


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--require-confirmed", action="store_true")
    args = parser.parse_args()

    data = json.loads(args.plan.read_text(encoding="utf-8"))
    errors: list[str] = []
    if data.get("schema_version") != 1:
        errors.append("schema_version must be 1")
    size = data.get("source_size_px")
    if not isinstance(size, list) or len(size) != 2 or not all(isinstance(v, int) and v > 0 for v in size):
        errors.append("source_size_px must contain two positive integers")
        width, height = 1, 1
    else:
        width, height = size

    modules = data.get("modules", [])
    parts = data.get("parts", [])
    connectors = data.get("connectors", [])
    texts = data.get("text_regions", [])
    if not all(isinstance(rows, list) for rows in [modules, parts, connectors, texts]):
        raise SystemExit("modules, parts, connectors, and text_regions must be lists")

    module_ids = unique_ids(modules, "modules", errors)
    part_ids = unique_ids(parts, "parts", errors)
    unique_ids(connectors, "connectors", errors)
    unique_ids(texts, "text_regions", errors)

    for row in modules:
        row_id = row.get("id", "?")
        validate_bbox(row.get("bbox"), width, height, f"module {row_id}", errors)
        if row.get("kind") not in VALID_KINDS:
            errors.append(f"module {row_id}: invalid kind {row.get('kind')!r}")
        expected_count = row.get("expected_part_count")
        if not isinstance(expected_count, int) or expected_count < 0:
            errors.append(f"module {row_id}: expected_part_count must be a nonnegative integer")
        parent = row.get("parent_id")
        if parent is not None and parent not in module_ids:
            errors.append(f"module {row_id}: unknown parent_id {parent}")
        for child in row.get("children", []):
            if child not in module_ids and child not in part_ids:
                errors.append(f"module {row_id}: unknown child {child}")

    counts = {module_id: 0 for module_id in module_ids}
    for row in parts:
        row_id = row.get("id", "?")
        validate_bbox(row.get("bbox"), width, height, f"part {row_id}", errors)
        module_id = row.get("module_id")
        if module_id not in module_ids:
            errors.append(f"part {row_id}: unknown module_id {module_id}")
        else:
            counts[module_id] += 1
        if row.get("output_format") not in VALID_PART_FORMATS:
            errors.append(f"part {row_id}: invalid output_format {row.get('output_format')!r}")
        if row.get("extraction") not in VALID_EXTRACTIONS:
            errors.append(f"part {row_id}: invalid extraction {row.get('extraction')!r}")
        cleanup = row.get("cleanup")
        if cleanup is not None:
            if not isinstance(cleanup, dict):
                errors.append(f"part {row_id}: cleanup must be an object")
            else:
                for index, bounds in enumerate(cleanup.get("transparent_rgb_ranges", [])):
                    valid = (
                        isinstance(bounds, list)
                        and len(bounds) == 6
                        and all(isinstance(value, int) and 0 <= value <= 255 for value in bounds)
                        and all(bounds[channel] <= bounds[channel + 3] for channel in range(3))
                    )
                    if not valid:
                        errors.append(
                            f"part {row_id}: transparent_rgb_ranges[{index}] must be "
                            "[r_min,g_min,b_min,r_max,g_max,b_max]"
                        )

    for row in modules:
        expected_count = row.get("expected_part_count")
        if isinstance(expected_count, int) and counts.get(row["id"], 0) != expected_count:
            errors.append(
                f"module {row['id']}: expected {expected_count} parts, found {counts.get(row['id'], 0)}"
            )

    for row in connectors:
        row_id = row.get("id", "?")
        validate_bbox(row.get("bbox"), width, height, f"connector {row_id}", errors)
        if row.get("from") not in module_ids or row.get("to") not in module_ids:
            errors.append(f"connector {row_id}: from/to must reference module ids")

    for row in texts:
        row_id = row.get("id", "?")
        validate_bbox(row.get("bbox"), width, height, f"text {row_id}", errors)
        if row.get("module_id") is not None and row.get("module_id") not in module_ids:
            errors.append(f"text {row_id}: unknown module_id {row.get('module_id')}")
        if not isinstance(row.get("text"), str):
            errors.append(f"text {row_id}: text must be a string")

    status = data.get("status")
    if status not in {"draft", "confirmed"}:
        errors.append("status must be draft or confirmed")
    if status == "confirmed" and (not data.get("human_confirmed_at") or not data.get("confirmation_note")):
        errors.append("confirmed plans require human_confirmed_at and confirmation_note")
    if args.require_confirmed and status != "confirmed":
        errors.append("human confirmation is required before continuing")

    if errors:
        print("PLAN VALIDATION: FAIL")
        for error in errors:
            print(f"- {error}")
        raise SystemExit(1)
    print(
        f"PLAN VALIDATION: PASS ({len(modules)} modules, {len(parts)} parts, "
        f"{len(connectors)} connectors, {len(texts)} text regions)"
    )


if __name__ == "__main__":
    main()
