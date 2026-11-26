# Lucifer 3.0.0 — first desktop preview

Fresh native macOS application for German university lecture PDFs → reviewed
Anki decks, with no Lucifer 2 code imported.

- Basic text cards, optional relevant images, and image-occlusion cards without
  an Anki add-on. No cloze text cards.
- SAP proxy / OpenRouter provider switch; GPT-6 Luna defaults. Separate provider
  credentials and model settings. Optional direct Anthropic access.
- Persistent project containers, immediate edits/checkpoints, cancellation that
  fences late writes and terminates generation workers, explicit resume.
- Five slides per parallel batch. Semantic title checks on pages 2–4 using text
  only; always ignore page 1. Shared exclusions for text and occlusion.
- Keyboard-controlled image selection, use-all, individual/shared/related/custom
  grouping, editable box proposals, both hide-one and hide-all/reveal-one modes.
- Source evidence, card editing, required individual approval, atomic `.apkg`
  export with stable note GUIDs and bundled media.

## Download and first launch

`Lucifer3-3.0.0-arm64.dmg`: **Apple Silicon, macOS 14+**. Drag the app to Applications.
Not Apple-notarized; use **System Settings → Privacy & Security → Open Anyway** if
blocked. SHA256 checksum is attached. No credentials or lecture PDFs are bundled.

Open **Einstellungen → .env öffnen / anlegen** to configure SAP or OpenRouter.
Model IDs: `gpt-6-luna` for SAP, `openai/gpt-6-luna` for OpenRouter;
`gpt-luna-6` is accepted as an alias. See repository README for configuration,
keyboard shortcuts, persistence/backup details and limitations.

## Verification and remaining acceptance

Offline tests cover extraction, batching, cancellation, stale-write rejection,
restart recovery, UI keyboard/box edits, provider HTTP contracts, review gates,
both mask modes, media packaging and stable GUIDs. The frozen application has
passed startup and subprocess/PDF extraction smoke tests; the DMG and ad-hoc app
signature are verified.

**This is a preview release:** live SAP connectivity and live model output quality
have not been tested because credentials were not supplied. Representative
lecture review and actual Anki-client acceptance are still needed. AI grounding,
semantic deduplication and box placement are not guaranteed; review every card.
macOS 14 is the dependency minimum, not a separately certified test environment.
