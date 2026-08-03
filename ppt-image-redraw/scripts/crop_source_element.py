#!/usr/bin/env python3
"""Crop a tightly bounded raster fallback from a framework reference image."""

from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image


def parse_box(value: str) -> tuple[float, float, float, float]:
    try:
        parts = tuple(float(part.strip()) for part in value.split(","))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("box must contain four numbers") from exc
    if len(parts) != 4:
        raise argparse.ArgumentTypeError("box must be x1,y1,x2,y2")
    return parts


def clamp_box(
    box: tuple[float, float, float, float],
    width: int,
    height: int,
    normalized: bool,
    padding: int,
) -> tuple[int, int, int, int]:
    x1, y1, x2, y2 = box
    if normalized:
        if any(value < 0 or value > 1 for value in box):
            raise ValueError("normalized coordinates must be between 0 and 1")
        x1, x2 = x1 * width, x2 * width
        y1, y2 = y1 * height, y2 * height
    if x2 <= x1 or y2 <= y1:
        raise ValueError("box must have positive width and height")
    left = max(0, int(round(x1)) - padding)
    top = max(0, int(round(y1)) - padding)
    right = min(width, int(round(x2)) + padding)
    bottom = min(height, int(round(y2)) + padding)
    if right <= left or bottom <= top:
        raise ValueError("box falls outside the input image")
    return left, top, right, bottom


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Crop one unsupported element from a source framework image."
    )
    parser.add_argument("input", type=Path, help="Source PNG/JPG image")
    parser.add_argument("output", type=Path, help="Output crop path")
    parser.add_argument(
        "--box",
        required=True,
        type=parse_box,
        help="Bounding box x1,y1,x2,y2 in pixels or normalized units",
    )
    parser.add_argument(
        "--normalized",
        action="store_true",
        help="Interpret --box coordinates as values from 0 to 1",
    )
    parser.add_argument(
        "--padding",
        type=int,
        default=0,
        help="Padding in source pixels (0 to 2)",
    )
    args = parser.parse_args()

    if args.padding < 0 or args.padding > 2:
        parser.error("--padding must be an integer from 0 to 2 source pixels")
    if not args.input.is_file():
        parser.error(f"input image does not exist: {args.input}")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(args.input) as source:
        source.load()
        crop_box = clamp_box(
            args.box,
            source.width,
            source.height,
            args.normalized,
            args.padding,
        )
        cropped = source.crop(crop_box)
        if args.output.suffix.lower() in {".jpg", ".jpeg"} and cropped.mode not in {"L", "RGB"}:
            cropped = cropped.convert("RGB")
        cropped.save(args.output)

    print(
        f"saved {args.output} ({cropped.width}x{cropped.height}) "
        f"from box {crop_box}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
