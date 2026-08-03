# Render Strategy Contract

Create `plan/render-strategy.json` after segmentation confirmation and before final construction. It is the explicit contract for which source objects remain verbatim image crops and which become native PowerPoint objects.

## Schema

```json
{
  "schema_version": 1,
  "segmentation_plan": "plan/segmentation-plan.json",
  "confirmed_plan_sha256": "64 lowercase hex characters",
  "status": "draft",
  "human_confirmed_at": null,
  "confirmation_note": null,
  "entries": [
    {
      "id": "RS-M01-FRAME",
      "source_ids": ["M01"],
      "label": "Stage container",
      "implementation": "native_primitive",
      "ppt_primitives": ["roundRect"],
      "editable_result": "Native rounded rectangle",
      "fidelity_risk": "low",
      "prototype_required": false,
      "prototype_preview": null,
      "crop_bbox": null,
      "crop_padding_px": null,
      "rationale": "Direct one-to-one PowerPoint primitive"
    },
    {
      "id": "RS-COMPLEX-CORE",
      "source_ids": ["M04-A-P01", "M04-A-P02", "C12", "C13"],
      "label": "Perspective visual-core rendering",
      "implementation": "source_crop",
      "ppt_primitives": [],
      "editable_result": "Movable verbatim source picture; outer card, title, and labels remain native",
      "fidelity_risk": "high",
      "prototype_required": false,
      "prototype_preview": null,
      "crop_bbox": [879, 185, 285, 122],
      "crop_padding_px": 0,
      "rationale": "Native reconstruction would invent perspective faces and alter skip-path geometry"
    }
  ]
}
```

## Root rules

- Use `schema_version: 1`.
- Store `segmentation_plan` as a relative path inside the run root.
- Store the SHA-256 digest of the exact confirmed segmentation-plan bytes in `confirmed_plan_sha256`.
- Use `status: draft` until the user confirms the displayed implementation table and all required prototype previews.
- `status: confirmed` requires a nonempty ISO-8601 `human_confirmed_at` and a concrete `confirmation_note` describing the table the user approved.
- Any changed entry, grouping, class, prototype result, or crop bbox resets the strategy to `draft`.

## Entry rules

- Give every entry a unique `id`, a nonempty `label`, `rationale`, and `editable_result`, and one or more unique `source_ids`.
- Cover every module, part, connector, and text-region ID from the confirmed segmentation plan exactly once. Group several source IDs only when one confirmed crop or inseparable visual unit intentionally covers them.
- Use one `implementation` value:
  - `native_primitive`: one documented primitive or an independently repeated primitive with a direct source counterpart.
  - `native_composite`: several documented primitives trace explicit source boundaries without invented detail.
  - `source_crop`: unchanged pixels from the immutable source.
- Use `fidelity_risk: low`, `medium`, or `high`.

### `native_primitive`

- Require a nonempty `ppt_primitives` list.
- Set `crop_bbox`, `crop_padding_px`, and `prototype_preview` to `null`.
- Use only documented PowerPoint or Artifact Tool primitives.

### `native_composite`

- Require at least two `ppt_primitives` entries or a concrete explanation of repeated primitives.
- Set `crop_bbox` and `crop_padding_px` to `null`.
- Set `prototype_required: true` for medium/high risk.
- When `prototype_required` is true, provide a relative `prototype_preview` path inside the run root and set `prototype_status` to `approved` only after the user sees the source-versus-prototype preview. A rejected or missing prototype cannot be confirmed.
- Reclassify as `source_crop` when the prototype changes visible silhouette, face count, overlap, perspective, shadow, internal routing, line hierarchy, or scientific meaning.

### `source_crop`

- Set `ppt_primitives` to an empty list and `prototype_required: false`.
- Require an exact positive `[x, y, width, height]` `crop_bbox` within the immutable source image and `crop_padding_px` from zero to two.
- Use zero padding by default and preserve the crop without cleanup, redrawing, generation, or independent stretching.
- Exclude editable outer cards, titles, captions, math labels, ordinary borders, and incoming/outgoing connectors whenever they can remain native.

## Decision rules

Choose `native_primitive` only for a direct visual counterpart such as a rectangle, roundRect, ellipse, line, connector, arrow, brace, bracket, ordinary trapezoid, axis, marker, or editable text.

Choose `native_composite` only when all visible geometry can be traced from the source. The ability to approximate an element with freeforms does not establish fidelity.

Choose `source_crop` by default for:

- photographic, microscopy, or texture-rich data;
- dense plots without source data;
- specialized scientific renderings;
- perspective objects with several shaded faces or occlusion relationships;
- intricate 3D encoder/decoder prisms with integrated skip paths;
- stacked pyramids/frusta whose exact overlap, perspective, and internal colored construction lines are not reproducible one-to-one;
- any composite whose prototype visibly differs and has not been explicitly approved.

## Mandatory user-facing confirmation table

Before setting `status: confirmed`, show a table containing:

| Source IDs | Element | Implementation | Exact primitives or crop bbox | Editable result | Risk | Prototype |
| --- | --- | --- | --- | --- | --- | --- |

Use the terms “PowerPoint native”, “PowerPoint native composite”, and “verbatim source crop”. State clearly that a source crop is movable/resizable but its internal pixels are not editable. Segmentation confirmation never implies acceptance of this table.
