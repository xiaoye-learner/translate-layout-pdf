---
name: translate-layout-pdf
description: Translate text-based academic and technical PDFs with Codex while preserving page size, columns, vector formulas, images, tables and links. Use for readable layout-preserving or bilingual PDF translation. Scanned PDFs require OCR first.
license: AGPL-3.0-only
---

# Translate Layout PDF

Translate semantic paragraphs with the active model. Use the scripts under this skill directory for extraction, typesetting, checks and atomic delivery. Use absolute paths for input, a new workspace job and a new output directory. Keep the original PDF intact.

## Default workflow

1. Run `python scripts/layout_pdf.py prepare INPUT.pdf JOB --target-language zh-CN` with the requested target language. If unspecified, use the language of the request. Preparation includes source validation, font selection, a page map and grouped diagnostics. Resolve a runtime issue with `doctor` or install `requirements.txt` in a workspace Python 3.10+ environment. Use `inspect JOB --pages 3,4` to investigate specific warnings or suspect reading order.

2. Read [the translation contract](references/translation-contract.md). Translate `JOB/batches.json` in coherent groups, keeping each flow together across columns and pages. Write a UTF-8 JSON object mapping paragraph IDs to translated strings. Run `python scripts/layout_pdf.py merge JOB BATCH.json` for each batch. Resolve any unexpected IDs in `check_source_prose` before rendering. Keep accepted translations and merge only the corrected IDs. Proceed when `remaining` is zero.

3. Run `python scripts/layout_pdf.py build JOB --review` once. Build validates the full document, stops on invalid layout before rendering, checks both PDFs, then prepares review images. On failure, follow [quality and repair](references/quality-and-repair.md). The default balanced mode preserves pages, columns and fixed objects. Use `--layout-mode source` only for an explicit request to prioritize original vertical positions.

4. Inspect the files in `review.inspect_files` under the returned build directory. The first pass includes all-page overview sheets and selected bilingual details. Check title hierarchy, legibility, inline math including subscripts, column flow, whitespace and any retained source prose. Inspect extra pages if warranted. After a repair, the list focuses on changed or newly required views relative to a passed review. Verify continuity at affected boundaries. If empty, confirm the matched prior evidence and unchanged content. Each build needs its own decision.

5. After a satisfactory visual inspection, run `python scripts/layout_pdf.py review JOB --status passed --notes "SPECIFIC OBSERVATIONS" --evidence-hash HASH --output OUTPUT_DIR` using the current evidence hash. Confirm that both delivered PDFs open with the expected pages. Report retained content or unresolved limitations. Keep failed jobs for recovery.

## When to investigate

- Use `build JOB --preflight` to diagnose uncertain source reconstruction. Ordinary columns or formulas alone need no extra build. After preflight, build the translation for delivery.
- `review JOB` recovers the current image list and hash. Use `review JOB --full` for exhaustive review on request or evidence of a systemic defect. A changed evidence set requires a fresh decision. For an output-path error after a passed review, retry `deliver JOB OUTPUT_DIR`.
- Keep source math as vector assets. Preserve every protected token in order exactly once. Use one semantic paragraph per string. Leave detected tables intact. Provide a separate translation of prose retained due to unsafe isolation.
- New CJK body paragraphs use a two-em indent. Continuations, captions, headings and lists do not. Keep heading levels consistent and preserve the semantic boundary around display equations.
- Use `correct` for demonstrated structural errors. Keep sealed geometry, hashes and validation thresholds intact. Stop after two unsuccessful repairs of the same cause and report the affected IDs and pages. See [architecture](references/architecture.md) for engine changes.
