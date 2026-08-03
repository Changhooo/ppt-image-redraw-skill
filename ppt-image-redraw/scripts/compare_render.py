#!/usr/bin/env python3
"""Create deterministic visual-QA comparisons for a source image and slide render."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError


OUTPUT_NAMES = (
    "side-by-side.png",
    "blend.png",
    "diff-heatmap.png",
    "metrics.json",
)
LANCZOS = getattr(Image, "Resampling", Image).LANCZOS


class ComparisonError(Exception):
    """Raised when the comparison cannot be completed."""


def _size_dict(size: tuple[int, int]) -> dict[str, int]:
    return {"width": size[0], "height": size[1]}


def _load_rgb(path: Path, label: str) -> Image.Image:
    if not path.exists():
        raise ComparisonError(f"{label} image does not exist: {path}")
    if not path.is_file():
        raise ComparisonError(f"{label} image is not a file: {path}")

    try:
        with Image.open(path) as opened:
            opened.load()
            image = ImageOps.exif_transpose(opened)
            if image.width <= 0 or image.height <= 0:
                raise ComparisonError(f"{label} image has invalid dimensions: {path}")

            # Flatten transparency on white so invisible RGB values do not affect QA.
            if image.mode in {"RGBA", "LA"} or "transparency" in image.info:
                rgba = image.convert("RGBA")
                background = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
                return Image.alpha_composite(background, rgba).convert("RGB")
            return image.convert("RGB")
    except ComparisonError:
        raise
    except (OSError, UnidentifiedImageError) as exc:
        raise ComparisonError(f"cannot read {label} image '{path}': {exc}") from exc


def _fit_to_canvas(
    image: Image.Image,
    canvas_size: tuple[int, int],
) -> tuple[Image.Image, tuple[int, int], tuple[int, int]]:
    canvas_width, canvas_height = canvas_size
    scale = min(canvas_width / image.width, canvas_height / image.height)
    fitted_size = (
        max(1, min(canvas_width, int(round(image.width * scale)))),
        max(1, min(canvas_height, int(round(image.height * scale)))),
    )
    fitted = image.resize(fitted_size, LANCZOS)
    offset = (
        (canvas_width - fitted_size[0]) // 2,
        (canvas_height - fitted_size[1]) // 2,
    )
    canvas = Image.new("RGB", canvas_size, "white")
    canvas.paste(fitted, offset)
    return canvas, fitted_size, offset


def _heatmap(difference: np.ndarray) -> Image.Image:
    # Pixel RMS emphasizes local color changes while retaining a black zero point.
    magnitude = np.sqrt(np.mean(np.square(difference, dtype=np.float32), axis=2))
    normalized = np.clip(magnitude / 255.0, 0.0, 1.0)

    # A dependency-free black -> red -> yellow -> white heat map.
    red = np.clip(normalized * 3.0, 0.0, 1.0)
    green = np.clip(normalized * 3.0 - 1.0, 0.0, 1.0)
    blue = np.clip(normalized * 3.0 - 2.0, 0.0, 1.0)
    rgb = np.stack((red, green, blue), axis=2)
    return Image.fromarray(np.rint(rgb * 255.0).astype(np.uint8), mode="RGB")


def compare_images(
    source_path: Path,
    rendered_path: Path,
    output_dir: Path,
) -> dict[str, Any]:
    source = _load_rgb(source_path, "source")
    rendered = _load_rgb(rendered_path, "rendered slide")

    canvas_size = (
        max(source.width, rendered.width),
        max(source.height, rendered.height),
    )
    source_canvas, source_fitted_size, source_offset = _fit_to_canvas(
        source, canvas_size
    )
    rendered_canvas, rendered_fitted_size, rendered_offset = _fit_to_canvas(
        rendered, canvas_size
    )

    try:
        if output_dir.exists() and not output_dir.is_dir():
            raise ComparisonError(f"output path is not a directory: {output_dir}")
        output_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ComparisonError(
            f"cannot create output directory '{output_dir}': {exc}"
        ) from exc

    source_resolved = source_path.resolve()
    rendered_resolved = rendered_path.resolve()
    output_paths = {name: output_dir / name for name in OUTPUT_NAMES}
    for output_path in output_paths.values():
        if output_path.resolve() in {source_resolved, rendered_resolved}:
            raise ComparisonError(
                f"refusing to overwrite an input image: {output_path}"
            )

    source_array = np.asarray(source_canvas, dtype=np.float32)
    rendered_array = np.asarray(rendered_canvas, dtype=np.float32)
    difference = source_array - rendered_array
    absolute_difference = np.abs(difference)
    mae = float(np.mean(absolute_difference))
    rmse = float(np.sqrt(np.mean(np.square(difference, dtype=np.float32))))

    side_by_side = Image.new("RGB", (canvas_size[0] * 2, canvas_size[1]), "white")
    side_by_side.paste(source_canvas, (0, 0))
    side_by_side.paste(rendered_canvas, (canvas_size[0], 0))
    blend = Image.blend(source_canvas, rendered_canvas, alpha=0.5)
    heatmap = _heatmap(difference)

    metrics: dict[str, Any] = {
        "source_image": str(source_resolved),
        "rendered_slide_image": str(rendered_resolved),
        "source_size": _size_dict(source.size),
        "rendered_size": _size_dict(rendered.size),
        "canvas_size": _size_dict(canvas_size),
        "source_fitted_size": _size_dict(source_fitted_size),
        "rendered_fitted_size": _size_dict(rendered_fitted_size),
        "source_offset": {"x": source_offset[0], "y": source_offset[1]},
        "rendered_offset": {"x": rendered_offset[0], "y": rendered_offset[1]},
        "mae": round(mae, 6),
        "rmse": round(rmse, 6),
        "mae_normalized": round(mae / 255.0, 8),
        "rmse_normalized": round(rmse / 255.0, 8),
        "per_channel_mae": {
            channel: round(float(value), 6)
            for channel, value in zip(
                ("red", "green", "blue"),
                np.mean(absolute_difference, axis=(0, 1)),
            )
        },
    }

    try:
        side_by_side.save(output_paths["side-by-side.png"], format="PNG")
        blend.save(output_paths["blend.png"], format="PNG")
        heatmap.save(output_paths["diff-heatmap.png"], format="PNG")
        output_paths["metrics.json"].write_text(
            json.dumps(metrics, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        raise ComparisonError(f"cannot write comparison outputs: {exc}") from exc

    return metrics


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="source/reference image")
    parser.add_argument("rendered", type=Path, help="rendered slide image")
    parser.add_argument(
        "--output-dir",
        required=True,
        type=Path,
        help="directory for comparison PNGs and metrics.json",
    )
    args = parser.parse_args(argv)

    try:
        metrics = compare_images(args.source, args.rendered, args.output_dir)
    except ComparisonError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(
        f"saved comparison outputs to {args.output_dir.resolve()} "
        f"(MAE={metrics['mae']:.6f}, RMSE={metrics['rmse']:.6f})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
