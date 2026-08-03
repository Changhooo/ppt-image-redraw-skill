# Native PPTX QA Checklist

Complete this checklist after each render and again after the final export.

## Plan coverage

- Confirm every module, independently visible part, repeated item, connector, and text region from the confirmed segmentation plan appears in `native-layout.json`.
- Confirm reading order, branch order, merge points, and feedback loops match the source.
- Confirm no ambiguity recorded in `questions` remains unresolved.

## Implementation strategy

- Confirm `plan/render-strategy.json` is separately user-confirmed and its SHA-256 matches the layout.
- Confirm every plan ID is covered exactly once by a strategy entry.
- Confirm every final picture corresponds to a `source_crop` entry and uses its exact confirmed bbox and padding.
- Confirm every `native_primitive` and `native_composite` entry is implemented only with native PowerPoint objects.
- Confirm every medium/high-risk native composite has an approved source-versus-prototype preview.
- Fail any silent class change, grouped-ID change, crop-bbox change, unexpected picture, or native look-alike substituted for a confirmed crop.

## Native editability

- Confirm boxes, circles, lines, arrows, connectors, labels, legends, and simple icons are native PowerPoint objects.
- Confirm all legible text is editable and not baked into images.
- Confirm repeated items remain independently editable even when styles are shared.
- Confirm each raster picture is a justified, tightly cropped unsupported element.
- Confirm surrounding outer cards, titles, readable labels, ordinary borders, and connectors remain native when the confirmed strategy separates them from an internal crop.
- Confirm there is no full-slide picture, SVG facade, or source screenshot in the final file.

## Visual fidelity

- Compare the whole composition at fit-to-window scale and every panel at full resolution.
- Inspect side-by-side, blend, and difference images; use metrics as diagnostics rather than as a substitute for visual judgment.
- Check fills, outlines, line weights, arrowheads, dash patterns, corner treatment, opacity, typography, alignment, margins, and z-order.
- Check every connector at full resolution: it must be a direct horizontal/vertical line or a sequence of horizontal/vertical segments joined at 90 degrees. Fix any diagonal, curved, skewed, or freeform path.
- Check that no text clips, wraps unexpectedly, or crosses a boundary.
- Check that no connector crosses a node or label unless the source explicitly does so.
- Check raster crops for distortion, excess surrounding content, seams, and insufficient resolution. Verify that each crop's displayed bbox equals its source crop bbox under the uniform scale, retains its aspect ratio, uses no more than two pixels of padding, and does not enlarge merely to fill a layout gap.

## Typography fidelity

- Confirm every distinct source typography style has a representative entry in `qa/typography-calibration.json` and at least one `calibration_sample: true` text element in `native-layout.json`.
- Confirm font family selection was checked against installed fonts. Record every substitution and compare glyph width and shape; do not accept an unexplained default-font fallback.
- Confirm each text row stores both `font_size_pt` and `artifact_font_size_px`, with exactly one 96/72 conversion between them, and uses `autofit: "none"`.
- Compare tight source and final-render ink bounds, per-line bboxes, and baselines, not only text-box bounds. Require the same line count, deliberate line breaks, numeric weight, italic treatment, baseline, documented line-spacing factor, and subscript/superscript proportions.
- Apply the typography protocol's warning and hard-failure thresholds separately to primary titles/formulas, body/card text, and small axis text. Do not let a whole-slide MAE/RMSE hide a failed text region.
- Confirm mixed mathematics uses structured runs when the documented API supports the source treatment; otherwise confirm subscripts and superscripts are separate editable text boxes at measured baselines. Confirm axis tick labels are independently positioned rather than separated with spaces.
- Inspect exported slide XML and fail on `a:normAutofit`, `a:spAutoFit`, any effective `shrinkText`, or any `fontScale` below 100%.
- Inspect the final exported render again after calibration. Treat a scratch-slide match followed by a final-export mismatch as a failure.

## Programmatic integrity

- Run the native-layout validator against the confirmed plan with zero errors and matching source/plan hashes.
- Run the PPTX audit and confirm native shapes, editable text, and connectors are present.
- Confirm connectors have attached endpoints and remain behind their endpoint shapes in the exported layout and render.
- Run the native-layout schema-version-3 validator with the confirmed plan and typography-calibration ledger; confirm it verifies orthogonal routes, exact raster crops, ledger hash, regional text metrics, and final font scale.
- Use Artifact Tool `inspect` and exported slide layout data to reconcile stable object names with every native-layout element.
- Run slide overflow and overlap checks; inspect and fix every reported issue rather than dismissing warnings blindly.
- Render every final slide and inspect each at full size.
- Reopen or reparse the exported `.pptx` and confirm the package is readable without repair.

## Failure conditions

Treat these results as failures unless the confirmed plan explicitly approves an exception:

- a slide contains no native shape or no editable text;
- a single picture covers at least 80% of the slide;
- raster pictures dominate a framework made mostly from ordinary primitives;
- confirmed elements or cross-module connectors are missing;
- raster crops contain ordinary labels, arrows, or container borders that should be native;
- an unsupported element is replaced by generated or speculative artwork instead of a verbatim source crop;
- a connector contains a diagonal, curve, freeform segment, or a turn other than 90 degrees;
- a text style is chosen from a generic semantic preset without source measurement and render calibration;
- a text style lacks a passing typography-calibration row, uses an unrecorded font substitution, exceeds its width, height, baseline, or multiline-spacing tolerance, changes line count or line breaks, or applies the point-to-pixel conversion incorrectly;
- final text uses autofit, is exported below 100% font scale, relies on spaces to position axis labels, or replaces source subscript/superscript runs with Unicode look-alikes;
- a crop is stretched, padded beyond two source pixels, or placed at a bbox different from its source crop bbox;
- malformed XML, missing relationships, overflow, clipping, or unintended overlap remains;
- the final render materially changes after export.
