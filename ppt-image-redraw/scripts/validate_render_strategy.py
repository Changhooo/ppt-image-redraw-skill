#!/usr/bin/env python3
"""Validate the mandatory crop-versus-native implementation strategy."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any


SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
IMPLEMENTATIONS = {"native_primitive", "native_composite", "source_crop"}
RISKS = {"low", "medium", "high"}


def nonempty(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def load_json(path: Path, label: str):
    try:
        raw = path.read_bytes()
        return json.loads(raw.decode("utf-8")), raw
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{label}: cannot read valid UTF-8 JSON: {exc}") from exc


def plan_ids(plan: dict[str, Any]) -> set[str]:
    ids: set[str] = set()
    for collection in ("modules", "parts", "connectors", "text_regions"):
        rows = plan.get(collection)
        if not isinstance(rows, list):
            raise ValueError(f"confirmed plan {collection!r} must be a list")
        for index, row in enumerate(rows):
            if not isinstance(row, dict) or not nonempty(row.get("id")):
                raise ValueError(f"confirmed plan {collection}[{index}] needs a nonempty id")
            ids.add(row["id"])
    return ids


def valid_bbox(value: Any, source_size: tuple[float, float]) -> bool:
    if not isinstance(value, list) or len(value) != 4:
        return False
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value):
        return False
    x, y, width, height = (float(v) for v in value)
    return x >= 0 and y >= 0 and width > 0 and height > 0 and x + width <= source_size[0] and y + height <= source_size[1]


def validate(strategy: Any, plan: Any, run_root: Path, require_confirmed: bool) -> list[str]:
    errors: list[str] = []
    if not isinstance(strategy, dict):
        return ["$: strategy root must be an object"]
    if not isinstance(plan, dict):
        return ["$plan: confirmed plan root must be an object"]
    if strategy.get("schema_version") != 1:
        errors.append("$.schema_version: must be integer 1")
    if plan.get("status") != "confirmed":
        errors.append("$plan.status: must be 'confirmed'")
    if require_confirmed and strategy.get("status") != "confirmed":
        errors.append("$.status: must be 'confirmed'")
    if strategy.get("status") not in {"draft", "confirmed"}:
        errors.append("$.status: must be 'draft' or 'confirmed'")
    if strategy.get("status") == "confirmed":
        if not nonempty(strategy.get("human_confirmed_at")):
            errors.append("$.human_confirmed_at: required for confirmed strategy")
        if not nonempty(strategy.get("confirmation_note")):
            errors.append("$.confirmation_note: required for confirmed strategy")

    plan_ref = strategy.get("segmentation_plan")
    if not nonempty(plan_ref) or Path(plan_ref).is_absolute():
        errors.append("$.segmentation_plan: must be a nonempty relative path")
    digest = strategy.get("confirmed_plan_sha256")
    if not isinstance(digest, str) or SHA256_RE.fullmatch(digest) is None:
        errors.append("$.confirmed_plan_sha256: must be a lowercase SHA-256 digest")

    try:
        expected_ids = plan_ids(plan)
    except ValueError as exc:
        errors.append(str(exc))
        expected_ids = set()
    size = plan.get("source_size_px")
    if not isinstance(size, list) or len(size) != 2 or not all(isinstance(v, (int, float)) and v > 0 for v in size):
        errors.append("$plan.source_size_px: must be positive [width, height]")
        source_size = (0.0, 0.0)
    else:
        source_size = (float(size[0]), float(size[1]))

    entries = strategy.get("entries")
    if not isinstance(entries, list) or not entries:
        errors.append("$.entries: must be a nonempty list")
        entries = []
    entry_ids: set[str] = set()
    covered: list[str] = []
    for index, entry in enumerate(entries):
        base = f"$.entries[{index}]"
        if not isinstance(entry, dict):
            errors.append(f"{base}: must be an object")
            continue
        entry_id = entry.get("id")
        if not nonempty(entry_id):
            errors.append(f"{base}.id: must be nonempty")
        elif entry_id in entry_ids:
            errors.append(f"{base}.id: duplicate {entry_id!r}")
        else:
            entry_ids.add(entry_id)
        source_ids = entry.get("source_ids")
        if not isinstance(source_ids, list) or not source_ids or not all(nonempty(v) for v in source_ids):
            errors.append(f"{base}.source_ids: must be a nonempty string list")
            source_ids = []
        elif len(set(source_ids)) != len(source_ids):
            errors.append(f"{base}.source_ids: must not contain duplicates")
        covered.extend(source_ids)
        for field in ("label", "editable_result", "rationale"):
            if not nonempty(entry.get(field)):
                errors.append(f"{base}.{field}: must be nonempty")

        implementation = entry.get("implementation")
        if implementation not in IMPLEMENTATIONS:
            errors.append(f"{base}.implementation: must be one of {sorted(IMPLEMENTATIONS)}")
        risk = entry.get("fidelity_risk")
        if risk not in RISKS:
            errors.append(f"{base}.fidelity_risk: must be low, medium, or high")
        primitives = entry.get("ppt_primitives")
        if not isinstance(primitives, list) or not all(nonempty(v) for v in primitives):
            errors.append(f"{base}.ppt_primitives: must be a string list")
            primitives = []
        prototype_required = entry.get("prototype_required")
        if type(prototype_required) is not bool:
            errors.append(f"{base}.prototype_required: must be boolean")

        if implementation == "native_primitive":
            if not primitives:
                errors.append(f"{base}.ppt_primitives: native_primitive requires at least one primitive")
            for field in ("crop_bbox", "crop_padding_px", "prototype_preview"):
                if entry.get(field) is not None:
                    errors.append(f"{base}.{field}: must be null for native_primitive")
            if prototype_required is not False:
                errors.append(f"{base}.prototype_required: must be false for native_primitive")

        elif implementation == "native_composite":
            if len(primitives) < 2:
                errors.append(f"{base}.ppt_primitives: native_composite requires at least two primitive entries")
            if entry.get("crop_bbox") is not None or entry.get("crop_padding_px") is not None:
                errors.append(f"{base}: native_composite cannot define crop_bbox or crop_padding_px")
            must_prototype = risk in {"medium", "high"}
            if must_prototype and prototype_required is not True:
                errors.append(f"{base}.prototype_required: medium/high-risk composite must require a prototype")
            if prototype_required is True:
                preview = entry.get("prototype_preview")
                if not nonempty(preview) or Path(preview).is_absolute():
                    errors.append(f"{base}.prototype_preview: must be a relative preview path")
                else:
                    resolved = (run_root / preview).resolve()
                    if not inside(resolved, run_root):
                        errors.append(f"{base}.prototype_preview: resolves outside run root")
                    elif strategy.get("status") == "confirmed" and not resolved.is_file():
                        errors.append(f"{base}.prototype_preview: confirmed prototype file not found")
                if strategy.get("status") == "confirmed" and entry.get("prototype_status") != "approved":
                    errors.append(f"{base}.prototype_status: must be 'approved' before confirmation")
            elif entry.get("prototype_preview") is not None:
                errors.append(f"{base}.prototype_preview: must be null when no prototype is required")

        elif implementation == "source_crop":
            if primitives:
                errors.append(f"{base}.ppt_primitives: source_crop must use an empty list")
            if prototype_required is not False:
                errors.append(f"{base}.prototype_required: must be false for source_crop")
            if entry.get("prototype_preview") is not None:
                errors.append(f"{base}.prototype_preview: must be null for source_crop")
            if not valid_bbox(entry.get("crop_bbox"), source_size):
                errors.append(f"{base}.crop_bbox: must be a positive bbox inside source_size_px")
            padding = entry.get("crop_padding_px")
            if type(padding) is not int or not 0 <= padding <= 2:
                errors.append(f"{base}.crop_padding_px: must be integer 0..2")

    counts = Counter(covered)
    for source_id, count in sorted(counts.items()):
        if source_id not in expected_ids:
            errors.append(f"$.entries: unknown source id {source_id!r}")
        elif count != 1:
            errors.append(f"$.entries: source id {source_id!r} must be covered exactly once; found {count}")
    for source_id in sorted(expected_ids - set(covered)):
        errors.append(f"$.entries: missing confirmed-plan id {source_id!r}")
    return errors


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strategy", required=True)
    parser.add_argument("--confirmed-plan", required=True)
    parser.add_argument("--require-confirmed", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    strategy_path = Path(args.strategy).resolve()
    plan_path = Path(args.confirmed_plan).resolve()
    try:
        strategy, _ = load_json(strategy_path, "render strategy")
        plan, plan_bytes = load_json(plan_path, "confirmed plan")
    except ValueError as exc:
        print(f"INVALID: {exc}", file=sys.stderr)
        return 1
    run_root = strategy_path.parent.parent
    errors: list[str] = []
    strategy_ref = strategy.get("segmentation_plan") if isinstance(strategy, dict) else None
    if nonempty(strategy_ref):
        resolved_ref = (run_root / strategy_ref).resolve()
        if not inside(resolved_ref, run_root):
            errors.append("$.segmentation_plan: resolves outside run root")
        elif resolved_ref != plan_path:
            errors.append("$.segmentation_plan: must resolve to --confirmed-plan")
    actual_digest = hashlib.sha256(plan_bytes).hexdigest()
    if isinstance(strategy, dict) and strategy.get("confirmed_plan_sha256") != actual_digest:
        errors.append(f"$.confirmed_plan_sha256: digest mismatch; actual is {actual_digest}")
    errors.extend(validate(strategy, plan, run_root, args.require_confirmed))
    if errors:
        print(f"INVALID: {len(errors)} error(s)", file=sys.stderr)
        for error in errors[:40]:
            print(f"- {error}", file=sys.stderr)
        if len(errors) > 40:
            print(f"- ... {len(errors) - 40} more", file=sys.stderr)
        return 1
    entries = strategy["entries"]
    classes = Counter(entry["implementation"] for entry in entries)
    print(
        "VALID: "
        f"{len(entries)} strategy entries; "
        f"native primitives={classes['native_primitive']}, "
        f"native composites={classes['native_composite']}, "
        f"source crops={classes['source_crop']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
