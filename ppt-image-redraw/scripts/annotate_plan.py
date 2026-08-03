"""Render numbered module, connector, and text boxes over the source image."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


PALETTE = ["#dc2626", "#2563eb", "#16a34a", "#9333ea", "#ea580c", "#0891b2", "#be123c", "#4f46e5"]


def load_font(size: int) -> ImageFont.ImageFont:
    for path in [Path("C:/Windows/Fonts/arialbd.ttf"), Path("C:/Windows/Fonts/arial.ttf")]:
        if path.is_file():
            return ImageFont.truetype(str(path), size=size)
    return ImageFont.load_default()


def draw_label(draw: ImageDraw.ImageDraw, xy: tuple[int, int], text: str, color: str, font) -> None:
    x, y = xy
    bounds = draw.textbbox((x, y), text, font=font, stroke_width=1)
    draw.rectangle((bounds[0] - 4, bounds[1] - 2, bounds[2] + 4, bounds[3] + 2), fill=color)
    draw.text((x, y), text, fill="white", font=font, stroke_width=1, stroke_fill=color)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--show-text", action="store_true")
    args = parser.parse_args()

    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    run_root = args.plan.resolve().parent.parent
    source_path = run_root / plan["source_image"]
    output = args.output or args.plan.parent / "segmentation-preview.png"
    image = Image.open(source_path).convert("RGB")
    draw = ImageDraw.Draw(image)
    scale = max(1, round(max(image.size) / 1200))
    line_width = max(2, 3 * scale)
    font = load_font(max(14, 16 * scale))
    part_font = load_font(max(10, 11 * scale))

    for index, module in enumerate(plan.get("modules", [])):
        x, y, width, height = [round(value) for value in module["bbox"]]
        color = PALETTE[index % len(PALETTE)]
        draw.rectangle((x, y, x + width, y + height), outline=color, width=line_width)
        draw_label(draw, (x + 3, y + 2), module["id"], color, font)

    for part in plan.get("parts", []):
        x, y, width, height = [round(value) for value in part["bbox"]]
        color = "#ca8a04"
        draw.rectangle((x, y, x + width, y + height), outline=color, width=max(1, line_width - 1))
        short_id = part["id"].split("-")[-1]
        draw_label(draw, (x + 1, y + 1), short_id, color, part_font)

    for connector in plan.get("connectors", []):
        x, y, width, height = [round(value) for value in connector["bbox"]]
        color = "#7c3aed"
        draw.rectangle((x, y, x + width, y + height), outline=color, width=max(1, line_width - 1))
        draw_label(draw, (x + 2, y + 2), connector["id"], color, font)

    if args.show_text:
        for text in plan.get("text_regions", []):
            x, y, width, height = [round(value) for value in text["bbox"]]
            color = "#0e7490"
            draw.rectangle((x, y, x + width, y + height), outline=color, width=max(1, line_width - 1))
            draw_label(draw, (x + 2, y + 2), text["id"], color, part_font)

    output.parent.mkdir(parents=True, exist_ok=True)
    image.save(output, format="PNG", optimize=True)
    print(f"SEGMENTATION_PREVIEW={output}")


if __name__ == "__main__":
    main()
