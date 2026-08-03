# Contracts

## Segmentation Plan

`plan/segmentation-plan.json` uses source-image pixel coordinates.

```json
{
  "schema_version": 1,
  "source_image": "source/source.png",
  "source_size_px": [1600, 900],
  "status": "draft",
  "human_confirmed_at": null,
  "confirmation_note": null,
  "modules": [
    {
      "id": "M01",
      "label": "Input dataset",
      "bbox": [20, 80, 360, 500],
      "kind": "vector",
      "parent_id": null,
      "children": ["M01-P01"],
      "expected_part_count": 2,
      "z": 10,
      "notes": "Top-level semantic module"
    }
  ],
  "parts": [
    {
      "id": "M01-P01",
      "module_id": "M01",
      "label": "Side profile",
      "bbox": [35, 150, 120, 100],
      "role": "diagram",
      "output_format": "both",
      "extraction": "reconstruct_vector",
      "z": 15
    },
    {
      "id": "M03-P01",
      "module_id": "M03",
      "label": "Patch 1",
      "bbox": [420, 240, 40, 40],
      "role": "image_patch",
      "output_format": "png",
      "extraction": "source_crop",
      "cleanup": {
        "transparent_rgb_ranges": [[40, 0, 80, 180, 130, 230]]
      },
      "z": 15
    }
  ],
  "connectors": [
    {
      "id": "C01",
      "bbox": [360, 250, 180, 40],
      "from": "M01",
      "to": "M02",
      "z": 20,
      "notes": "Right-facing data-flow arrow"
    }
  ],
  "text_regions": [
    {
      "id": "T01",
      "module_id": "M01",
      "text": "Input dataset",
      "bbox": [70, 95, 250, 40],
      "role": "module_title"
    }
  ],
  "questions": []
}
```

Rules:

- `bbox` is `[x, y, width, height]` in source pixels.
- Module `kind` is `vector`, `hybrid`, `raster`, or `container`.
- Part `output_format` is `png`, `svg`, or `both`.
- Part `extraction` is `source_crop`, `embedded_raster`, or `reconstruct_vector`.
- Optional `cleanup.transparent_rgb_ranges` contains inclusive RGB ranges as `[r_min,g_min,b_min,r_max,g_max,b_max]`. Use it only to make a known cross-part decoration color transparent; never use it to invent or alter the retained object.
- `expected_part_count` must equal the number of `parts` rows for that module.
- IDs are unique across their own collections.
- Child and connector references must resolve.
- `status: confirmed` requires `human_confirmed_at` and `confirmation_note`.

## Composition Layout

`layout/layout.json` is resolved relative to the run root, which is the parent of `layout/`.

```json
{
  "schema_version": 1,
  "source_image": "source/source.png",
  "ref_width": 1600,
  "ref_height": 900,
  "slide_width_in": 13.333333,
  "slide_height_in": 7.5,
  "group_modules": true,
  "svgs": [
    {
      "id": "M01-graphics",
      "module_id": "M01",
      "path": "modules/M01/graphics.svg",
      "bbox": [20, 80, 360, 500],
      "role": "vector",
      "z": 10,
      "group": true
    },
    {
      "id": "C01",
      "module_id": null,
      "path": "connectors/C01.svg",
      "bbox": [360, 250, 180, 40],
      "role": "connector",
      "z": 20,
      "group": false
    }
  ],
  "images": [
    {
      "id": "M03-P01",
      "module_id": "M03",
      "path": "modules/M03/parts/M03-P01.png",
      "bbox": [420, 240, 40, 40],
      "role": "image_patch",
      "z": 15,
      "group": true
    }
  ],
  "texts": [
    {
      "id": "T01",
      "module_id": "M01",
      "text": "Input dataset",
      "bbox": [70, 95, 250, 40],
      "font_family": "Arial",
      "font_size_pt": 15,
      "bold": true,
      "italic": false,
      "color": "#1f2937",
      "align": "center",
      "vertical_align": "middle",
      "margins_pt": [0, 0, 0, 0],
      "rotation": 0,
      "z": 30,
      "group": true
    }
  ]
}
```

Rules:

- `ref_width` and `ref_height` equal the source image dimensions.
- Every bbox uses the same source-pixel coordinate system.
- SVG roles are `vector`, `hybrid`, `raster`, `connector`, `container`, or `decoration`.
- PNG/JPG image rows are placed as independent PowerPoint picture objects and may be grouped with their parent module.
- Only `hybrid` and `raster` SVGs may contain embedded raster `<image>` elements.
- `graphics.svg` must contain no `<text>` unless the layout row explicitly sets `allow_text_in_svg: true` for a justified exception.
- PPT grouping uses matching `module_id` values and rows with `group: true`.
- Z order is ascending; larger values appear above smaller values.
- If `plan/segmentation-plan.json` exists, layout validation requires full plan coverage: one `graphics.svg` row per module, matching rows for every requested PNG/SVG part, every connector ID, and every text-region ID.

## Module SVG

For module bbox `[x, y, w, h]`, use:

```xml
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 w h">
  <!-- local module graphics -->
</svg>
```

Do not use absolute filesystem references. Embedded raster data must use a `data:image/png;base64,...` URI.
