# Verification

## 3.0.2

- `python -m pytest -q`: **65 passed**; `ruff check .` and `git diff --check`: passed.
- Added regression coverage for full-text search/filter combinations, approval
  advancement including an empty unapproved list, exact image/box navigation
  through conflicting image filters, generation start/resume/count confirmations,
  matched checkbox indicator geometry, icon header, narrower dividers and legacy
  occlusion questions omitted from review and the exported Anki note fields.
- Production mocked-SAP worker now exercises the question-free occlusion schema;
  generation, approval, cancellation, box-only replacement and export remain covered.
- Synthetic UI screenshots reviewed at 1380×900 and 1050×700; checked/unchecked
  appearance and compact review navigation verified. No real lecture data used.
- Native startup, frozen startup/PDF-worker checks, ad-hoc signature verification
  and DMG checksum verification passed. Stale targets from deleted boxes navigate
  safely without selecting an out-of-range box.

## 3.0.1

- `python -m pytest -q`: **59 passed**.
- `ruff check .` and `git diff --check`: passed.
- Synthetic UI screenshots reviewed at 1380×900 and 1050×700, including both
  settings popups, contrast/checkbox changes and the resizable review panes.
- Added tests for image-only regeneration through the production worker and
  mocked SAP HTTP, unchanged text cards/approvals, atomic failed/cancelled box
  proposals, editable page-1 exclusion, ⌘E, new image filters, outside-corner
  resizing, persisted divider heights, dropdown widths and source-reference rejection.
- Schema-v1 migration tested for preserved exclusions/cards/approvals/reveal
  choices, valid foreign keys, reordered saved tabs and new-image defaults.
- Frozen app startup and spawned PDF-worker smoke tests, ad-hoc signature
  verification and DMG checksum verification: passed.

## 3.0.0

Environment: Apple Silicon arm64, macOS 27.2.1, Python 3.11.7,
PyInstaller 6.22.3, PySide6 Essentials 6.12.0. Dependency minimum: macOS 14.

- `python -m pytest -q`: **43 passed**.
- `ruff check .`: passed.
- Source native Qt startup/close smoke test: passed.
- Frozen app offscreen startup/close smoke test: passed.
- Frozen spawned PDF worker (five generated pages, no key): passed.
- `codesign --verify --deep --strict`: passed (ad-hoc, not notarized).
- `hdiutil verify`: DMG checksum valid.
- Artifact inspection rejects `.env`, project databases, PDFs and Anki packages.
- Native UI screenshots reviewed locally using synthetic fixtures, not lectures.

Covered by tests: real PDF text/image extraction and rendered media, resumable
interrupted import, five-slide batches, zero-card slides, failed-generation
snapshot retention, late write fences, old-run isolation, schema-version safety,
immediate edit/reopen recovery, killable blocked workers and in-flight HTTP,
SAP Responses and OpenRouter schema contracts, provider key isolation, canonical
GPT-6 Luna IDs, required review, both occlusion modes/pixels, text-with-image
placement, packaged media, no cloze, stable GUIDs and atomic export replacement.

The end-to-end suite uses a local mock SAP HTTP server with production worker,
provider and export code. **No live model API calls were made.** Live SAP access,
OpenRouter account/model availability, model grounding/box quality with actual
lectures, actual Anki-client import and macOS 14 execution remain acceptance tasks.
