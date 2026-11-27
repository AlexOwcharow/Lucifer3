# Architecture & invariants

```
Native Qt UI ── transactions ── project.sqlite (WAL/FULL)
     │                                ▲
     └─ JobManager → spawn worker ─── fenced commits
                         ├─ PDFium render + pypdf text/images (sequential)
                         └─ asyncio: batches of five slides
                              └─ sequential IO → text calls per slide
```

No imports from the prior applications. UI reads snapshots from SQLite every
250 ms while a job runs; there is no queue of uncommitted results in the UI.

## State transitions

- Run: `running → complete | failed | cancelled | interrupted`. Terminal states
  cannot transition back. One active operation per project.
- Slide: `pending → running → complete | failed`. Cancellation/recovery resets
  only `running → pending`; completed checkpoints survive. Input changes mark
  the slide pending and unapprove its old snapshot.
- Page 1 starts excluded; every page's exclusion is editable by the user.
- Card: unapproved draft → approved after review. Question/answer edits clear
  approval without changing its ID. Inclusion is independent of approval.

## Transaction boundary

Every worker transaction begins `BEGIN IMMEDIATE` and checks its `run_id` is still
running. Model calls and image rendering occur outside transactions. Cancellation
atomically terminalizes the run/reset in-flight slides, then SIGTERMs the worker;
SIGKILL follows if needed. A late result cannot publish after cancellation even
before process termination. A watchdog terminates orphan workers when the UI
parent dies. SQLite recovers incomplete WAL transactions on reopen.

New media: encode → unique temporary path → file fsync → atomic rename → directory
fsync → database reference. Interrupted work may leave harmless unreferenced media
or hidden temporary files; never references partial assets. Media is deliberately
not garbage-collected, avoiding accidental deletion of user-visible checkpoints.

Box results checkpoint per image; cards publish per slide. A failure later in a
slide reuses completed box proposals on explicit resume but does not publish a
partial card set. AI cannot use an unknown or selected IO image in text cards.

The separate `boxes` job replaces only the selected image's boxes/context/exclusions
and its occlusion cards in one fenced transaction. It never calls text generation,
changes slide state, or edits text cards/approvals. Duplicated facts are possible.
Failure/cancellation preserves the complete previous image snapshot.

Schema v2 upgrades v1 projects atomically, retains exclusions/media/cards and reveal
choices, switches saved tab indices, and defaults new images to hide-all/reveal-one.

## Provider boundary

All providers implement `ask(prompt, schema, images)` and `close()`. Production
uses fresh async clients inside the worker. SAP has an explicit `/openai/v1`
Responses endpoint with a forced strict function call and `store=false`.
OpenRouter uses explicit JSON-schema Chat Completions and requires parameter
support. Both reject incomplete/refused/malformed output. Anthropic uses a forced
tool call. No automatic endpoint/provider fallback. Only transport/transient
status errors retry; cancellation kills backoff along with the process.

Credentials are selected by provider from `.env`/environment and passed only to
the worker, never written to SQLite. Proxy error bodies are not persisted.

## Export

One basic Anki note/card per text question or logical IO box. IO notes show only
the shared image context, never a generated question. New IO schemas omit the
question field; legacy stored questions are preserved but ignored in review,
search and export. IO fronts/backs are PNGs
generated from normalized source coordinates. This works without an Anki add-on,
including mobile clients. Stable GUIDs come from persisted card IDs. Manual edits
update the same note on reimport; regeneration can create different note IDs,
and Anki import does not delete removed old notes automatically.

The exporter rejects active jobs, stale included drafts and unapproved included
cards. It packages into a unique temporary file and replaces the destination only
after success. A partial project's completed cards may be exported after an
explicit UI warning, provided no included stale cards remain.
