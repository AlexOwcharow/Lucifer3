# Lucifer 3.0.2 — review navigation preview

- Removed header slogan; the app icon replaces the header's numeral.
- “Einpassen” is now “Reset Zoom”; box removal displays its Backspace shortcut.
- Generation confirmation distinguishes starting/resuming and shows completed,
  total included and remaining slides, plus images belonging to the open slides.
- Image occlusion generates no extra questions. The shared image description is
  shown in review, preview and Anki export, including for existing cards. Existing
  legacy question data and approvals are preserved but questions are not displayed.
  Edit the description in the image-occlusion menu.
- Thinner, quieter review dividers and matching full-size checked/unchecked boxes.
- Approval advances to the next card; the unapproved filter removes approved cards
  without skipping the next result. The last card does not wrap on checkbox approval.
- Full-text card search covers questions, answers, descriptions, evidence and page
  numbers; case-insensitive, all search words must match, combines with filters. ⌘F
  focuses search. Search is cleared when switching projects.
- “Zum Occlusion-Bild” navigates to the card's exact image and selected target box,
  even when the current image-list filter hides that image.

Apple Silicon, macOS 14+. Ad-hoc signed, not Apple-notarized. Replace the app in
Applications after quitting; external projects/configuration are preserved.

Still a preview: live provider quality and actual Anki-client acceptance remain
unverified. Review every card before export.
