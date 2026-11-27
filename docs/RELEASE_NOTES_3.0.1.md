# Lucifer 3.0.1 — workspace usability preview

- Image Occlusion is tab 1; Folien is tab 2. New image-list filters for whole
  slides and extracted images. New images default to hide-all/reveal-one.
- Brighter scrollbars and splitter handles, larger checkboxes, readable dropdown
  options, compact header/status areas and more central workspace space.
- Resizable question/answer/preview panes in card review, with small minimum
  heights and immediately persisted divider positions.
- Resize a box from either side of its bottom-right handle (18-pixel hit radius).
- Page 1 is excluded only by default; its checkbox is editable. ⌘E toggles the
  viewed slide's exclusion on Folien. Automatic page classification is removed.
- “Boxen neu vorschlagen” makes only an image-analysis call, atomically replaces
  that image's boxes and image cards, and preserves text cards and approvals.
  Duplicated information is possible; regenerate the slide explicitly if needed.
  Failed/cancelled proposals preserve the old image snapshot.
- Stronger standalone-card prompts and validation reject “laut Folie” and common
  source-dependent phrasing in questions/answers. Evidence still names sources.
- Settings information reduced to the desktop configuration path.

Existing projects upgrade automatically. Saved exclusions, cards, image choices
and reveal modes are preserved. Do not reopen upgraded projects in 3.0.0.

Apple Silicon, macOS 14+. Ad-hoc signed, not Apple-notarized. Drag the app from
the DMG to Applications; existing projects/configuration remain outside the app.
If blocked, use System Settings → Privacy & Security → Open Anyway.

Still a preview: live model connectivity/output quality and actual Anki-client
acceptance have not been validated. Review every card before export.
