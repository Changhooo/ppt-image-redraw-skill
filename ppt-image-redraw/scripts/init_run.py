"""Create an isolated run directory for one image-to-SVG-PPTX task."""

from __future__ import annotations

import argparse
import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug[:48] or "figure"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    args = parser.parse_args()

    source = args.input.resolve()
    if not source.is_file():
        raise SystemExit(f"Input image not found: {source}")

    with Image.open(source) as image:
        width, height = image.size
        image.verify()
    if width <= 0 or height <= 0:
        raise SystemExit("Input image has invalid dimensions")

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    run_root = args.output_root.resolve() / f"{timestamp}_{slugify(source.stem)}"
    sequence = 1
    while run_root.exists():
        run_root = args.output_root.resolve() / f"{timestamp}_{slugify(source.stem)}_{sequence:02d}"
        sequence += 1

    for relative in [
        "source",
        "state",
        "plan",
        "modules",
        "connectors",
        "layout",
        "output",
        "preview",
        "qa",
    ]:
        (run_root / relative).mkdir(parents=True, exist_ok=True)

    copied_source = run_root / "source" / f"source{source.suffix.lower()}"
    shutil.copy2(source, copied_source)
    source_relative = copied_source.relative_to(run_root).as_posix()
    now = datetime.now(timezone.utc).isoformat()

    write_json(
        run_root / "state" / "run.json",
        {
            "schema_version": 1,
            "created_at": now,
            "source_original": str(source),
            "source_image": source_relative,
            "source_size_px": [width, height],
            "status": "segmentation_draft",
        },
    )
    write_json(
        run_root / "plan" / "segmentation-plan.json",
        {
            "schema_version": 1,
            "source_image": source_relative,
            "source_size_px": [width, height],
            "status": "draft",
            "human_confirmed_at": None,
            "confirmation_note": None,
            "modules": [],
            "parts": [],
            "connectors": [],
            "text_regions": [],
            "questions": [],
        },
    )

    slide_width = 13.333333
    slide_height = slide_width * height / width
    write_json(
        run_root / "layout" / "layout.json",
        {
            "schema_version": 1,
            "source_image": source_relative,
            "ref_width": width,
            "ref_height": height,
            "slide_width_in": slide_width,
            "slide_height_in": slide_height,
            "group_modules": True,
            "svgs": [],
            "images": [],
            "texts": [],
        },
    )

    print(f"RUN_ROOT={run_root}")
    print(f"SOURCE_SIZE={width}x{height}")
    print(f"PLAN={run_root / 'plan' / 'segmentation-plan.json'}")


if __name__ == "__main__":
    main()
