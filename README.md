# Lucifer 3

**University lecture PDFs → reviewed Anki decks.** A new native macOS app, built
independently of Lucifer 2. German, compact, standalone question/answer cards;
optional useful pictures; editable image occlusion. **No cloze text cards.**

## Install

Download the Apple Silicon DMG from [Releases](https://github.com/AlexOwcharow/Lucifer3/releases).
Drag **Lucifer3.app** to Applications. Requires **macOS 14+**, Apple Silicon.
This build is not Apple-notarized. If macOS blocks the downloaded app, use
**System Settings → Privacy & Security → Open Anyway**, then confirm. Do not
disable Gatekeeper globally. A managed Mac may require administrator approval.

## Configure model access

Open **Einstellungen → .env öffnen / anlegen**, enter your credentials, and save
the file in your text editor. Changes are read on the next operation, no restart.
Never commit `.env`. **Einstellungen** switches providers and remembers a separate
model per provider and project.

```dotenv
# SAP proxy: your existing OpenAI-compatible Responses API interface
LUCIFER_PROVIDER=sap
LUCIFER_BASE_URL=https://YOUR-SAP-PROXY/openai/v1
LUCIFER_API_KEY=your-key
LUCIFER_MODEL=gpt-6-luna

# Or select OpenRouter in Settings:
OPENROUTER_API_KEY=your-key
OPENROUTER_MODEL=openai/gpt-6-luna
```

`gpt-luna-6` is accepted as an alias for these canonical model IDs. The SAP URL can
also be a pasted `/openai/v1/responses` or `/chat/completions` URL: it is normalized
to the API root, and this adapter uses `/responses`.
Optional direct Anthropic: `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL=claude-opus-4-6`.
Full configuration: [`.env.example`](.env.example).

Desktop config and projects live in `~/Library/Application Support/Lucifer3/`.
Development also reads `.env` in this repository; the desktop `.env` takes
precedence and environment variables override both. `LUCIFER3_HOME` relocates
persistent storage when set in the process environment, not in `.env`.
Credentials never go into the project database, cards, deck or release.

## Workflow

1. **PDF importieren.** Extraction runs locally. Import progress is checkpointed
   per page and can resume. Page 1 is excluded by default, not locked.
2. **Image Occlusion (first tab).** Browse all embedded pictures and whole-slide
   alternatives (including vector diagrams). Select which get image occlusion.
   Set individual elements, one shared box, related groups, or a custom instruction.
   **Alle verwenden** selects embedded pictures, or whole slides where none exist;
    inspect the selection because this can include decorative images.
   Filter by all pictures, selected pictures, whole slides, or extracted images.
3. **Folien (second tab).** Inspect the source and exclude/include any page with
   the shared checkbox or **⌘E**. No automatic exclusion checks run.
4. **Generieren / Fortsetzen.** The confirmation identifies start/resume, completed
   slides and the remaining slides being generated. Confirm image selection and API costs.
   Exactly five slides at most are processed in each
   parallel batch. Completed slides are not billed/generated again on resume.
5. **Edit boxes.** Drag to move, drag the bottom-right corner to resize, Shift-drag
   to add. Edit each answer, evidence and image context. Image occlusion uses only
   the image description, without generated questions. New manual boxes need
   answer and evidence before generation. **Reset Zoom** fits the image again.
   **Boxen neu vorschlagen** replaces
   only this selected picture's boxes and image cards, preserving text cards and
   their approvals. Duplication is possible; explicitly regenerate the slide if
   you want updated text exclusions. Failure/cancellation keeps the old boxes.
    Other selection/manual box/mode changes mark the slide open for optional regeneration.
    Existing cards remain exportable; saved image settings are retained if their boxes are cleared.
6. **Kartenprüfung.** Preview the front/back, inspect source evidence and original
   slide, edit, exclude unwanted cards, and individually approve the rest.
    Approval moves to the next card; **Noch zu prüfen** hides approved and excluded cards.
    Excluded cards are labelled **erledigt · ausgeschlossen**, without falsely recording approval.
   Search all card text (case-insensitive; all entered words must match), combined
   with the type/review filter. **Zum Occlusion-Bild** opens the exact image and box,
   clearing image filters as needed. Edit the shared image description there.
   Drag the horizontal dividers to resize question, answer and preview; sizes persist.
7. **Anki exportieren.** Export all currently saved, included cards to `.apkg` at any
    time, including during generation and before approval. Excluded cards/slides are
    omitted. If included cards are still unapproved, a confirmation shows their count;
    choose Yes to export anyway or No to return to review.
    Then import via Anki's File → Import. No image-occlusion add-on is needed.
    Media is bundled. Empty decks or invalid card content/missing media still report errors.

### Slide completion versus card review

- **Folie fertig** means generation succeeded, or you explicitly accepted the existing
  results. It does not mean every card has been reviewed. Resume skips finished slides.
- Image selection/grouping/instruction/box/context/reveal changes mark the slide
  **offen** and clear card approvals. Re-applying unchanged settings does not.
  Failed generation shows **Fehler**; stopping/recovering running slides makes them **offen**.
- In **Folien**, uncheck **Folie fertig** to queue it for the next generation; check it
  again to keep existing cards without any API call or regeneration. Checking it does
  not automatically approve cards. Excluding/re-including a slide preserves completion
  and approvals.
- Question/answer edits clear only that card's approval, not slide completion.
  Cards can be approved even while their slide is open. Neither flag blocks export.

**Occlusion reveal:** “Ein Ziel verdecken” hides the tested box; other labels stay
visible. “Alle verdecken, eines zeigen” (default for new images) hides all boxes; the tested one is red,
others gray; the answer reveals the target with a green outline. Grouped elements
share one box/card. Both modes use the same editor and exact exported preview.

### Keyboard

| Shortcut | Action |
| --- | --- |
| ⌘O | Import PDF |
| ← / → | Previous / next picture (picture list or canvas focused) |
| Space | Toggle picture selection (list/canvas focused) |
| 1 / 2 / 3 / 4 | Individual / all / related / custom grouping |
| ⌘⇧A | Use all pictures, on image tab |
| ⌘E | Toggle exclusion of viewed slide, on Folien tab |
| Shift-drag | Draw box |
| Delete / Backspace | Remove selected box, canvas focused |
| ⌘/Ctrl + scroll | Image zoom |
| ⌘Return | Approve current card and advance, on review tab |
| ⌘F | Focus full-text card search, on review tab |
| ⌘. | Cancel active operation |

Single-key commands do not intercept typing inside text fields.

## Persistence and cancellation

Each acknowledged content edit, selection, mode and navigation choice commits
directly to the project SQLite database (`WAL`, `synchronous=FULL`). Images are
written atomically before referencing them. Each slide's new cards replace its old
snapshot in one fenced transaction. Failed regeneration keeps old drafts, which
remain reviewable and exportable. Cancelling invalidates the worker's
write permission **before** terminating all generation calls in its process.
Closing the app cancels work. Crash recovery retains committed results and makes
unfinished work resumable; nothing restarts automatically. API work already
accepted remotely may still be billed — local cancellation cannot undo that.

Projects are independent containers: `source.pdf`, `project.sqlite` (with its
live WAL files), `media/`. They are **outside the read-only .app**, so reinstalling
or replacing the app does not reset progress. Quit the app before copying a
project directory for backup; do not copy only the SQLite file while it is open.
One application instance owns a workspace at a time.

## Quality and limits

- Prompts require self-contained questions, compact cohesive answers, no outside
  knowledge, no mandatory minimum or fixed 1–2 cards per slide. The model may skip
  irrelevant material. Detail level is adjustable.
- All information in chosen IO images is excluded from same-slide text prompts;
  chosen pictures cannot be attached to text cards. Whole-slide IO produces no
  text cards from that slide. Exact duplicate question/answer pairs are deduplicated
  within a project. Semantic paraphrases across slides are **not** automatically
  proven equivalent.
- AI truthfulness, relevance, exclusion compliance and box coordinates cannot be
   guaranteed by a prompt. Human approval and source review are strongly recommended;
   export does not enforce approval.
- Textless/scanned PDFs are visually read during card generation; inspect sources manually.
- Extracted images can miss labels drawn as vector/text layers; choose the
  whole-slide alternative when necessary. That excludes all same-slide text.
- Initial PDF copying and deck packaging run locally; very large exports may
  temporarily occupy the UI. Generation/import are isolated and cancellable.
- Remote API failures, unavailable models and malformed responses are reported
  without silently switching provider or accepting partial results.
- No telemetry or background uploads. Confirmed model actions send source text
  and relevant images to the selected provider; its data-retention rules apply.

## Develop / test / build

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-macos.lock
.venv/bin/python -m pip install --no-deps -e .
.venv/bin/python -m lucifer3.app
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q
.venv/bin/ruff check .
.venv/bin/python scripts/build_macos.py
```

Tests use generated PDFs and fake/mock model responses; no lecture data or API
credentials are bundled. See [architecture](docs/ARCHITECTURE.md) and
[release checks](docs/RELEASE.md). A live model-quality run with your credentials
and representative lectures is still required before trusting unattended output.

## License

MIT for original code. Bundled components retain their licenses. Qt for Python is
dynamically loaded under LGPLv3; see [third-party notices](THIRD_PARTY.md).
