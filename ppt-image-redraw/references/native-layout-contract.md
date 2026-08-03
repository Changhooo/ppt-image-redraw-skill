# Native Layout Contract

Create `layout/native-layout.json` after the segmentation plan is confirmed. Keep all bboxes in source-image pixels and all paths relative to the run root.

## Example

```json
{
  "schema_version": 3,
  "source_image": "source/source.png",
  "source_size_px": [1600, 900],
  "source_sha256": "0000000000000000000000000000000000000000000000000000000000000000",
  "segmentation_plan": "plan/segmentation-plan.json",
  "confirmed_plan_sha256": "0000000000000000000000000000000000000000000000000000000000000000",
  "render_strategy": "plan/render-strategy.json",
  "confirmed_render_strategy_sha256": "0000000000000000000000000000000000000000000000000000000000000000",
  "typography_calibration": "qa/typography-calibration.json",
  "typography_calibration_sha256": "0000000000000000000000000000000000000000000000000000000000000000",
  "confirmation": {
    "human_confirmed_at": "2026-07-30T12:00:00+08:00",
    "confirmation_note": "Confirmed numbered preview and reading order"
  },
  "slide_size_units": [1600, 900],
  "content_box_units": [0, 0, 1600, 900],
  "reading_order": ["M01", "M02", "M03"],
  "elements": [
    {
      "id": "M01-BG",
      "source_ids": ["M01"],
      "strategy_ids": ["RS-M01-FRAME"],
      "module_id": "M01",
      "kind": "shape",
      "shape_type": "roundRect",
      "bbox": [20, 80, 360, 500],
      "fill": {"color": "#EAF2F8", "transparency": 0},
      "line": {"color": "#3973A5", "width_pt": 1.5, "dash": "solid"},
      "rotation": 0,
      "z": 10
    },
    {
      "id": "C01",
      "source_ids": ["C01"],
      "module_id": null,
      "kind": "connector",
      "connector_type": "straight",
      "bbox": [360, 250, 180, 40],
      "from": {"element_id": "M01-BG", "side": "right"},
      "to": {"element_id": "M02-BG", "side": "left"},
      "routing": {
        "mode": "orthogonal",
        "points": [[360, 270], [540, 270]]
      },
      "line": {"color": "#263238", "width_pt": 1.5, "dash": "solid"},
      "tail": {"type": "none", "width": "med", "length": "med"},
      "head": {"type": "arrow", "width": "med", "length": "med"},
      "z": 20
    },
    {
      "id": "T01",
      "source_ids": ["T01"],
      "module_id": "M01",
      "kind": "text",
      "text": "Input dataset",
      "bbox": [70, 95, 250, 40],
      "font_family": "Arial",
      "font_postscript_name": "ArialMT",
      "font_weight": 700,
      "font_size_pt": 15,
      "artifact_font_size_px": 20,
      "bold": true,
      "italic": false,
      "line_spacing_factor": 1,
      "autofit": "none",
      "baseline_anchor": "baseline",
      "color": "#1F2937",
      "align": "center",
      "vertical_align": "middle",
      "margins_pt": [0, 0, 0, 0],
      "typography": {
        "style_id": "TY01",
        "category": "primary",
        "source_ink_bbox_px": [86, 105, 218, 18],
        "source_line_ink_bboxes_px": [[86, 105, 218, 18]],
        "source_baselines_px": [121],
        "source_line_count": 1,
        "source_font_guess": "Arial",
        "font_match": "exact",
        "calibration_sample": true
      },
      "rotation": 0,
      "z": 40
    },
    {
      "id": "R01",
      "source_ids": ["M03-P01"],
      "strategy_ids": ["RS-M03-P01-CROP"],
      "module_id": "M03",
      "kind": "image",
      "path": "raster/M03-P01.png",
      "bbox": [940, 210, 180, 160],
      "source_crop_bbox": [940, 210, 180, 160],
      "crop_padding_px": 0,
      "aspect_lock": true,
      "raster_class": "microscopy",
      "reason": "Inherently photographic evidence",
      "alt": "Microscopy patch from module M03",
      "z": 30
    }
  ]
}
```

## Required fields

- Use `schema_version: 3`. Versions 1 and 2 remain readable only for backward compatibility and must not be used for a new redraw. Version 3 adds mandatory typography provenance and unit checks.
- Make `source_size_px` and `slide_size_units` positive two-number arrays; make `content_box_units` a positive `[x, y, width, height]` array contained by the slide.
- Store the SHA-256 digest of the immutable source file in `source_sha256`, the exact confirmed plan bytes in `confirmed_plan_sha256`, and the exact confirmed render-strategy bytes in `confirmed_render_strategy_sha256`.
- Store the relative confirmed strategy path in `render_strategy`. Run `validate_render_strategy.py --require-confirmed` before validating or building the native layout.
- For schema version 3, store the relative `typography_calibration` path and the SHA-256 digest of its exact bytes in `typography_calibration_sha256`. The validator must read and verify this ledger.
- Copy the plan's confirmation timestamp and note into `confirmation`. Reject a draft plan.
- List every confirmed top-level module exactly once in `reading_order` unless the flow explicitly revisits it.
- Give every element a unique `id`, at least one valid `source_ids` entry, at least one resolving `strategy_ids` entry, a supported `kind`, a positive `[x, y, width, height]` bbox, and numeric `z`.
- Use element kinds `shape`, `connector`, `text`, or `image`.
- Use relative paths for image rows. Reject paths outside the run root.
- Give every image a non-empty `raster_class`, `reason`, and `alt`, and map it only to a confirmed `source_crop` strategy entry.

## Element-specific fields

- `shape`: require `shape_type`, `fill`, and `line`. Translate conceptual names to current Artifact Tool geometry values after reading the API docs.
- `connector`: require `connector_type`, `line`, `head`, `tail`, and `routing`. Use only `straight` or `elbow`; `straight` needs one horizontal or vertical segment, while `elbow` needs an ordered route of horizontal and vertical segments with 90-degree turns. `routing` must use `mode: "orthogonal"` and record the source-pixel `points` used to construct the path. Use resolvable `from.element_id` and `to.element_id`; use documented sides or exact connection-site indexes.
- `text`: require `text`, `font_family`, `font_postscript_name`, integer `font_weight` from 100 to 900, `font_size_pt`, `artifact_font_size_px`, `bold`, `italic`, a positive `line_spacing_factor` using Artifact Tool's documented numeric `lineSpacing` convention, `autofit: "none"`, `baseline_anchor: "baseline"`, `color`, alignment, vertical alignment, margins, and a `typography` object. Preserve structured runs when the documented API supports the source treatment; otherwise use separate editable text boxes for baseline-shifted subscripts or superscripts. Set `artifact_font_size_px = font_size_pt * 96 / 72` and pass that pixel value to Artifact Tool exactly once.
- `text.typography`: require a nonempty `style_id`, `category` equal to `primary`, `body`, or `small`, a tight source-pixel `source_ink_bbox_px`, one tight `source_line_ink_bboxes_px` row and one numeric `source_baselines_px` value per actual text line, a positive integer `source_line_count`, a nonempty `source_font_guess`, `font_match` equal to `exact` or `substituted`, and a boolean `calibration_sample`. At least one text element for every distinct style ID must be the representative calibration sample. Do not reuse a style ID across visibly different category, family, weight, size, italic, line spacing, subscript, or superscript treatments.
- `image`: require `path`, `raster_class`, `reason`, `alt`, `source_crop_bbox`, `crop_padding_px`, and `aspect_lock: true`. `source_crop_bbox` must exactly equal the image's source-pixel placement `bbox`, and crop padding must be an integer from zero to two. Use only for approved raster regions from the confirmed plan.

## Coverage rules

- Cover every module, part, connector, and text-region ID from the confirmed segmentation plan through at least one element's `source_ids`, and reconcile each element with its confirmed strategy entry.
- Require every `source_crop` entry to map to one image row with the exact confirmed bbox and source IDs. Require `native_primitive` and `native_composite` entries to map only to native shape, connector, or text rows.
- Reject an image row for a native-confirmed strategy and reject a native reconstruction for a crop-confirmed strategy. Changing implementation class invalidates strategy confirmation.
- Permit one source ID to map to multiple native elements when a single visible part requires a shape group.
- Reject an image row that covers a plan item classified as native in the render strategy. The confirmed strategy, not an ad hoc layout note, is the only authority for a crop exception.
- Reject any raster picture covering 80% or more of the content box and report both maximum single-picture and total raster area ratios.
- Reject an image whose source crop bbox differs from its displayed source-pixel bbox, whose padding exceeds two pixels, or whose aspect lock is disabled.
- Preserve repeated visible parts as independent elements even when they share styles.
- Preserve every source text region's line breaks, per-line ink bounds, baselines, and measured typographic hierarchy. Reject schema-version-3 text without typography measurement metadata, a calibrated representative style sample, an exact point-to-pixel font-size conversion, or explicit `autofit: "none"`.
- Keep connector semantics independent from their visual bbox; `from` and `to` must match the confirmed plan and resolve to native endpoint objects. Reject every diagonal segment, curve, or unrecorded connector route.
- Reject a changed plan hash. Reset the plan to `draft`, regenerate the preview, and request confirmation again.

## Typography calibration ledger

Create `qa/typography-calibration.json` after rendering the temporary calibration slide and again after rendering the final export. Store final-export measurements in this structure:

```json
{
  "schema_version": 1,
  "source_image": "source/source.png",
  "source_size_px": [1600, 900],
  "rendered_slide_image": "qa/final-render/slide-1.png",
  "styles": [
    {
      "style_id": "TY01",
      "sample_text_id": "T01",
      "category": "primary",
      "font_family": "Arial",
      "font_postscript_name": "ArialMT",
      "rendered_font_postscript_name": "ArialMT",
      "font_match": "exact",
      "font_size_pt": 15,
      "artifact_font_size_px": 20,
      "line_spacing_factor": 1,
      "source_ink_bbox_px": [86, 105, 218, 18],
      "rendered_ink_bbox_source_px": [87, 105, 216, 18],
      "source_line_ink_bboxes_px": [[86, 105, 218, 18]],
      "rendered_line_ink_bboxes_source_px": [[87, 105, 216, 18]],
      "source_baselines_px": [121],
      "rendered_baselines_source_px": [121],
      "width_error_px": 2,
      "height_error_px": 0,
      "width_error_ratio": 0.009174,
      "height_error_ratio": 0,
      "baseline_error_px": 0,
      "multiline_spacing_error_px": 0,
      "multiline_spacing_error_ratio": 0,
      "font_available_build": true,
      "font_available_render": true,
      "font_substitution_detected": false,
      "same_line_count": true,
      "same_line_breaks": true,
      "font_scale_pct": 100,
      "status": "pass"
    }
  ]
}
```

- Use exactly one row for every typography style ID and reference that style's single `calibration_sample: true` text element.
- Express every rendered bbox and baseline after mapping the final rendered slide back into source-image coordinates.
- Let the validator recompute width, height, baseline, and multiline-spacing errors from the recorded geometry. Do not manually override a derived value or `status`.
- Use `category: primary` for major module titles and prominent equations, `body` for ordinary labels and cards, and `small` for axis text or similarly small annotations.
- Treat missing fonts, final-render font substitution, changed line breaks, or a final font scale other than exactly 100% as hard failures regardless of geometric error.
