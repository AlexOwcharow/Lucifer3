# Lucifer 3 implementation plan

## Agreed scope

Fresh native desktop application; no Lucifer 2 code inspected or imported. The
subsequently authorized standalone `image_occlusion/model_client.py` and its test
script in the separate `lucifer_3` directory were inspected only to establish the
SAP proxy protocol. No image-analysis, legacy bridge, or export code was reused.

Inputs: university lecture PDFs. Outputs: basic question/answer Anki packages,
optional relevant pictures, image occlusion without an add-on. German,
quality-first, compact, context-independent cards with source evidence; no cloze.

## Design

1. PySide6 native desktop UI; self-contained project directories with source PDF,
   content-addressed PNG media, SQLite/WAL database. No server/browser lifecycle.
2. Isolated spawn worker for PDF extraction and model calls; every page/result
   checkpoint committed immediately. Process cancellation fences all subsequent
   writes before terminating the worker. Explicit resume only.
3. Always exclude page 1. Semantically classify each of pages 2–4 independently
   using extracted text only. Keep textless early pages for manual inspection.
   The shared skip flag controls BOTH text generation and image selection.
4. Explicit image-selection step, freely browsable, keyboard navigation, use-all,
   individual/all/related/custom grouping. AI proposals plus editable rectangles,
   context and answers. Both reveal modes use the same box editor and preview.
5. Literal batches of five slides, sequential requests within each slide. Model
   decides card granularity, including zero-card slides. Selected-image semantics
   are excluded from same-slide text prompts; whole-slide IO forbids text cards.
6. Required card approval before atomic `.apkg` export, stable note IDs,
   HTML-escaped content, embedded media and source evidence.
7. SAP Responses API matching the authorized proxy example, OpenRouter Chat API,
   optional Anthropic adapter. Independent credentials and model IDs; GPT-6 Luna
   defaults for SAP/OpenRouter. No automatic provider fallback.
8. Automated offline fault-injection, protocol, PDF, UI and export tests; frozen
   app startup/worker smoke tests. Unsigned (ad-hoc signed), arm64 DMG and GitHub
   release. Actual model quality needs a configured key and representative PDFs.
