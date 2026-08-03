# Native Redraw Protocol

Use this protocol after the numbered semantic segmentation preview has been confirmed. Preserve the confirmed plan; translate it rather than silently redefining its module boundaries.

Before applying this protocol, create and confirm `plan/render-strategy.json` under [render-strategy-contract.md](render-strategy-contract.md). Segmentation confirmation alone does not authorize a native approximation or a raster crop.

## Reading order

Apply these rules in order:

1. Follow explicit arrow direction.
2. Follow numbered stages or step labels.
3. Follow enclosing panels and swimlanes.
4. Default to left-to-right, then top-to-bottom.
5. Complete a common stem before branches, enumerate branches top-to-bottom, then continue after their merge.
6. Draw the forward path before a returning feedback connector.

Ask the user only when competing interpretations change the scientific story.

## Native object mapping

| Source element | Preferred native PowerPoint object |
| --- | --- |
| Rectangular stage or box | Rectangle or rounded rectangle plus editable text |
| Circular state, sample, or cell | Ellipse plus editable text |
| Directional flow | Horizontal/vertical straight connector or orthogonal elbow connector with an arrowhead |
| Large directional block | Block arrow or chevron |
| Brace or grouping mark | Brace, bracket, or line combination |
| Repeated tokens or particles | Independently duplicated native shapes |
| Simple icon or schematic | Native shapes only when they map directly to the source; otherwise a tight source crop |
| Table, grid, or matrix | Native table when practical; otherwise aligned rectangles and text |
| Simple equation | Editable text runs or equation-capable text when supported |
| Photo or microscopy | Tight raster crop |
| Dense plot without source data | Tight raster crop with native title, border, and annotations |
| Intricate scientific rendering | Tight raster crop unless a maintainable freeform is clearly adequate |

Prefer editability over ornamental pixel-level detail. Prefer a justified local raster crop over a fragile construction containing hundreds of meaningless shapes.

Do not interpret “can be assembled from freeforms” as “has a faithful native counterpart.” A perspective prism, layered scientific pyramid, shaded 3D object, or integrated scientific schematic is a fidelity-risk composite. Prototype it locally and obtain explicit approval, or use the confirmed tight source crop while keeping surrounding text, borders, and ordinary connectors native.

## Coordinate mapping

Keep every plan and layout bbox as `[x, y, width, height]` in source pixels. Map pixels to slide coordinates with one uniform scale so the image is never distorted:

```text
scale = min(content_width_units / source_width_px,
            content_height_units / source_height_px)
x_units = content_left_units + x_px * scale
y_units = content_top_units + y_px * scale
w_units = width_px * scale
h_units = height_px * scale
```

Center the content box when the slide ratio differs from the source. Record the offsets explicitly in `native-layout.json`.

Use the same source-pixel mapping for panels, labels, connector waypoints, and raster crops. Do not nudge objects by eye after mapping: derive the layout from the confirmed bboxes, shared alignment guides, and explicit route waypoints. Preserve each crop's aspect ratio and place it at its exact source bbox.

## Typography calibration

Treat text size, width, line spacing, and baseline as source geometry.

1. Create a typography inventory before final composition. Separate styles whenever family, weight, italic treatment, apparent size, line spacing, color, or mathematical formatting differs. Never assign size only from roles such as `module_title`, `body`, or `axis_label`.
2. For a representative text region in each style, record a tight `source_ink_bbox_px`, the exact source line count and line breaks, and the apparent font family. The containing text-box height is not a font-size measurement.
3. Check the font in both the build environment and the final rendering environment. When the exact family is unavailable, render the exact source string in plausible installed alternatives. First match ink height with font size, then match the source width-to-height ratio by choosing the family. Record `font_match: substituted`; do not silently fall back to a default font. Do not invent character-spacing support that the current Artifact Tool API does not document; choose a better font instead of stretching or compressing characters.
4. Use Artifact Tool's CSS-pixel convention explicitly: calculate `artifact_font_size_px = font_size_pt * 96 / 72`, store both values, and apply the conversion once. Do not send point values directly as pixels and do not convert an already pixel-calibrated value again.
5. Create a temporary calibration slide with the final canvas size and the final export path. For each style, render the exact representative string at nearby candidate sizes and documented numeric line-spacing factors, export it through the same PPTX/render pipeline, and compare tight rendered ink bounds with the source. Set paragraph spacing before and after to zero.
6. Use two acceptance levels after mapping the final render back to source coordinates. Warn when primary titles or formulas exceed 5% ink-width or ink-height error and fail above 8%; warn other body/card text above 8% and fail above 12%; warn small axis text above 10% or 1.5 px and fail above 15% or 2 px. Warn baseline error above `max(2 px, 0.10 * ink height)` and fail above `max(3 px, 0.15 * ink height)`. Warn multiline baseline-spacing error above `max(5%, 2 px)` and fail above `max(8%, 3 px)`. Require identical line count, deliberate line breaks, weight, and subscript/superscript proportions even when numeric thresholds pass.
7. Save one row per style in `qa/typography-calibration.json` containing `style_id`, `sample_text_id`, category (`primary`, `body`, or `small`), source and source-mapped rendered ink bboxes, per-line bboxes and baselines, selected family and PostScript name, font availability and substitution status in both environments, selected point and pixel sizes, line-spacing factor, derived width, height, baseline, and multiline-spacing errors, final font scale, line-count and line-break checks, and computed status. Record the exact ledger hash in `native-layout.json`.
8. Apply a calibrated style only to source regions that visibly share that exact typography. Re-render the final exported slide and repeat the measurement; PowerPoint font substitution or export can change metrics after the scratch calibration.
9. Set `autoFit: "none"` for final text. Inspect the exported PPTX XML: any `a:normAutofit`, `shrinkText`, `a:spAutoFit`, or `fontScale` below 100% is a hard failure. Do not accept an authored size that PowerPoint silently reduces.
10. Anchor single-line text to measured source baselines rather than estimating with vertical centering. For multiline text, store every line's ink bbox and baseline; reproduce the baseline intervals explicitly.
11. Build mixed mathematical text from structured runs only when the documented API exposes the required treatment. When it does not expose baseline shift, use separate editable text boxes at measured baselines for subscripts and superscripts, usually sized at 65%-72% of the main run. Do not substitute Unicode modifier characters for full mathematical layout when the source uses distinct runs.
12. Place each axis number and unit in its own centered text object attached to the corresponding tick. Never use runs of spaces to simulate axis positions.

Source typography overrides generic presentation defaults, including generic minimum font sizes. Never compensate for a wrong font size by resizing a container, changing line breaks, stretching text, enabling autofit, or rasterizing readable text.

## Orthogonal connector routing

Use a direct connector only when source-derived endpoints share an x or y coordinate. Otherwise use an elbow connector with a route recorded as source-pixel waypoints. Each consecutive pair of waypoints must be exactly horizontal or vertical; every change in direction is a 90-degree turn. Attach endpoints to documented top, right, bottom, or left connection sites, keep arrowheads only at the semantic target, and route around labels and nodes. Do not use diagonal, curved, or freeform connection paths, even as a visual overlay.

## Drawing and z-order

Create objects from back to front:

1. slide background and panel fills;
2. panel borders and module containers;
3. attached connectors routed behind their endpoint shapes;
4. node contents and simple native icons;
5. raster fallbacks;
6. editable text and labels;
7. highlights, callouts, and foreground accents.

Create endpoint node shapes, then use `slide.shapes.connect(...)`; verify the connector remains attached and behind its nodes after export. Keep endpoints outside label bounds. Do not include cross-module connectors in a module group. Inspect every route at full resolution and correct any skewed, diagonal, or non-right-angle segment.

## Raster fallback gate

Approve a raster fallback only when at least one condition holds:

- the element is inherently photographic;
- the source data needed for an editable plot is unavailable;
- a visible element has no documented PowerPoint primitive and reproducing it would require inventing a substitute;
- a specialized scientific rendering cannot be expressed by ordinary PowerPoint shapes;
- faithful native reconstruction would create excessive and fragile complexity.
- a source-versus-prototype comparison shows material differences in silhouette, faces, overlap, perspective, routing, shading, or scientific meaning.

Reject raster fallback for boxes, arrows, ordinary borders, labels, headings, legends, repeated geometric tokens, or standard flowchart symbols. Exclude surrounding editable content from every crop. Capture the source verbatim with zero padding by default and no more than two pixels when antialiasing would otherwise clip it. Do not redraw, generate, clean up, or embellish the cropped element.

Never make this decision silently. The confirmed render strategy must name the exact source IDs, class, primitives or crop bbox, editable result, risk, and prototype status.

## Fidelity decisions

Record every approximation and its reason. Accept only the small antialiasing and font-rendering differences allowed by the typography calibration thresholds. Fix missing labels, incorrect font scale, altered line breaks, incorrect arrows, altered branch structure, lost scientific symbols, colors that encode meaning, stretched crops, oversized screenshot regions, or any misaligned panel, node, or connector.
