# v5 architecture

The design follows the useful parts of Archify's workflow architecture: a small user path, a typed intermediate representation, deterministic compilation, structured diagnostics with supported fixes, immutable build evidence, and a separate atomic delivery step.

```text
source.pdf
   │ prepare
   ▼
document.json (sealed Source IR + semantic paragraphs + assets)
   │ merge translations
   ▼
validated document snapshot
   │ Typesetter.compile
   ▼
layout.json (measured placements and shared style scales)
   │ build + artifact checks
   ▼
candidate PDFs + receipt.json
   │ render + human visual decision
   ▼
evidence.json + review.json
   │ deliver only when all hashes match
   ▼
atomic output directory
```

## Modules

- `contracts.py`: JSON Schema validation, structure sealing, asset/source/font hashes, token order, coverage and flow checks, atomic JSON writes, typed diagnostics.
- `extract.py`: per-line math grouping and two-dimensional glyph analysis including small raised and lowered labels, paragraph and column flow inference, mixed formula/prose decomposition, containment-based formula-fragment absorption, same-flow semantic-fragment merging, conservative preservation, math-token creation, style inference.
- `fonts.py`: actual glyph ink bounds, including cached Type 1/CFF outlines and source trace glyph IDs for subset fonts. This prevents nominal PDF font boxes from treating empty descender space as formula overlap.
- `layout.py`: measured token layout, formula occurrence checks before rendering, short citation grouping and punctuation-aware CJK flow breaks, baseline-aware vector math placement, two-em paragraph indentation, shared style scaling, source-container flow, punctuation constraints, fixed-display semantic boundaries, unchanged-flow retention, and relative-overlap collision checks with a per-page vertical sweep.
- `balance.py`: inherited source-column regions (including short headings/captions) bounded by fixed objects; semantic paragraph packing and bounded redistribution of spare height, prioritizing heading-before spacing by level while keeping consecutive headings together. `column_regions` records distributed height, measured baseline/paragraph/heading spacing, constrained regions and remaining tail. `source` layout mode bypasses this stage.
- `inspection.py`: compact grouped diagnostics, page maps, likely untranslated Chinese-target prose warnings and visual detail plans covering every detected high-risk page.
- `selection.py`: physical removal of off-clip text, before/after stroke checks, hidden glyph budgets and bilingual side isolation. Formula asset generation and legacy-job rebuilds both use this path.
- `pipeline.py`: atomic batch merge, bounded corrections, fail-fast geometry checks, reconstruction, page display list reuse for high-resolution region checks, source retention with original links, bilingual composition and atomic delivery.
- `evidence.py` renders focused or exhaustive images, verifies cached evidence, compares page placements, translation strings and rendered pixels against a previously passed build, and binds each new decision to its images and artifacts.

## Data boundaries

`document.json` is the source of truth. Translation strings are mutable through `merge`; source text, geometry, tokens, styles, and asset bindings are covered by `structure_sha256`. Supported structural corrections deliberately re-seal the document and are logged.

Each build snapshots the document, records the engine hash and artifact hashes, and writes `latest.json` only for that candidate. Any later engine, document, layout, or PDF change invalidates review and delivery. Failed candidates remain available for diagnosis but are never accepted merely because a PDF file exists.

The current engine is `native-vector-v1`. Its document contract is backend-neutral enough for a future BabelDOC adapter, but this version does not claim or load BabelDOC. A future adapter must emit the same validated paragraph, asset, style, preservation, and evidence semantics before it can become a selectable backend.
