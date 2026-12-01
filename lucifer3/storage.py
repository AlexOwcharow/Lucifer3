"""A project is a self-contained directory. SQLite is the only state authority.

Workers may publish results only inside a transaction checking their run fence.
Cancellation invalidates the fence before terminating the process. Never hold a
transaction open across a network request, image operation, or UI interaction.
"""
import json
import os
import shutil
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS slides (
 id INTEGER PRIMARY KEY, text TEXT NOT NULL, render TEXT NOT NULL,
 skipped INTEGER NOT NULL DEFAULT 0,
 reason TEXT NOT NULL DEFAULT '', state TEXT NOT NULL DEFAULT 'pending',
 error TEXT NOT NULL DEFAULT '', revision INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS images (
 id TEXT PRIMARY KEY, slide_id INTEGER NOT NULL REFERENCES slides(id),
 path TEXT NOT NULL, kind TEXT NOT NULL, selected INTEGER NOT NULL DEFAULT 0,
 grouping TEXT NOT NULL DEFAULT 'individual', reveal TEXT NOT NULL DEFAULT 'all',
 instruction TEXT NOT NULL DEFAULT '',
 boxes TEXT NOT NULL DEFAULT '[]', context TEXT NOT NULL DEFAULT '',
 exclusions TEXT NOT NULL DEFAULT '[]');
CREATE TABLE IF NOT EXISTS cards (
 id TEXT PRIMARY KEY, slide_id INTEGER NOT NULL REFERENCES slides(id),
 kind TEXT NOT NULL, question TEXT NOT NULL, answer TEXT NOT NULL,
 evidence TEXT NOT NULL, image_id TEXT REFERENCES images(id), image_side TEXT NOT NULL DEFAULT 'back',
 target INTEGER,
 approved INTEGER NOT NULL DEFAULT 0, included INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS card_image_snapshots (
 card_id TEXT PRIMARY KEY REFERENCES cards(id) ON DELETE CASCADE,
 boxes TEXT NOT NULL, reveal TEXT NOT NULL, context TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS runs (
 id TEXT PRIMARY KEY, kind TEXT NOT NULL, state TEXT NOT NULL,
 started REAL NOT NULL, ended REAL, error TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS events (
 id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, action TEXT NOT NULL,
 detail TEXT NOT NULL);
"""


class StaleRun(RuntimeError):
    pass


def atomic_bytes(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with tmp.open("wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        tmp.unlink(missing_ok=True)


class Store:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.root / "project.sqlite", timeout=5, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        if version > 2:
            self.db.close()
            raise ValueError("Dieses Projekt wurde mit einer neueren Lucifer-Version erstellt; bitte die App aktualisieren.")
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(SCHEMA)
        if version == 1:
            # Remove the obsolete column without altering saved exclusions/cards.
            self.db.execute("PRAGMA foreign_keys=OFF")
            try:
                with self.transaction("schema-upgrade"):
                    self.db.execute("ALTER TABLE slides DROP COLUMN title_state")
                    # SQLite cannot alter a column default. Rebuild just this table;
                    # keep existing reveal choices and all card/media references.
                    image_schema = SCHEMA.split("CREATE TABLE IF NOT EXISTS images (")[1].split(";")[0]
                    self.db.execute("CREATE TABLE images_new (" + image_schema)
                    self.db.execute("INSERT INTO images_new SELECT * FROM images")
                    self.db.execute("DROP TABLE images")
                    self.db.execute("ALTER TABLE images_new RENAME TO images")
                    old_tab = self.meta("tab")
                    if old_tab in (0, 1):
                        self.db.execute("UPDATE meta SET value=? WHERE key='tab'", (json.dumps(1 - old_tab),))
                    self.db.execute("PRAGMA user_version=2")
            finally:
                self.db.execute("PRAGMA foreign_keys=ON")
        else:
            self.db.execute("PRAGMA user_version=2")

    def close(self):
        self.db.close()

    @classmethod
    def create(cls, base: Path, pdf: Path):
        root = base / "projects" / uuid.uuid4().hex
        root.mkdir(parents=True)
        # The source must exist durably BEFORE the project becomes selectable.
        tmp = root / "source.pdf.tmp"
        with Path(pdf).open("rb") as src, tmp.open("wb") as out:
            shutil.copyfileobj(src, out)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, root / "source.pdf")
        store = cls(root)
        store.set_meta("name", Path(pdf).stem)
        store.set_meta("uuid", root.name)
        store.set_meta("import_complete", False)
        store.set_meta("granularity", "balanced")
        store.set_meta("language", "Deutsch")
        return store

    def rows(self, sql, params=()):
        return [dict(row) for row in self.db.execute(sql, params).fetchall()]

    def meta(self, key, default=None):
        row = self.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def set_meta(self, key, value):
        with self.transaction("setting", key):
            if key in {"granularity", "provider", "language"} or key.startswith("model_"):
                self._editable()
            self.db.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (key, json.dumps(value)))

    @contextmanager
    def transaction(self, action, detail="", run_id=None):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            if run_id:
                row = self.db.execute("SELECT state FROM runs WHERE id=?", (run_id,)).fetchone()
                if not row or row[0] != "running":
                    raise StaleRun("Operation cancelled or superseded")
            yield
            self.db.execute("INSERT INTO events(at,action,detail) VALUES (?,?,?)",
                            (time.time(), action, str(detail)))
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise

    def start_run(self, kind):
        run_id = uuid.uuid4().hex
        with self.transaction("start", kind):
            if self.db.execute("SELECT 1 FROM runs WHERE state='running'").fetchone():
                raise RuntimeError("A project operation is already running")
            self.db.execute("INSERT INTO runs(id,kind,state,started) VALUES (?,?,'running',?)",
                            (run_id, kind, time.time()))
        return run_id

    def stop_run(self, run_id, state="cancelled", error=""):
        with self.transaction(state, run_id):
            changed = self.db.execute("UPDATE runs SET state=?,ended=?,error=? WHERE id=? AND state='running'",
                                      (state, time.time(), error, run_id)).rowcount
            if changed:
                self.db.execute("UPDATE slides SET state='pending' WHERE state='running'")

    def recover(self):
        # Called only by the sole UI owner, after the previous process has stopped.
        with self.transaction("recover"):
            self.db.execute("UPDATE runs SET state='interrupted',ended=? WHERE state='running'", (time.time(),))
            self.db.execute("UPDATE slides SET state='pending' WHERE state='running'")

    def active(self):
        return bool(self.rows("SELECT id FROM runs WHERE state='running'"))

    def _editable(self):
        if self.active():
            raise RuntimeError("Stop the current operation before changing generation inputs")

    def invalidate_slide(self, slide_id):
        # Keep old cards as a consistent snapshot until replacement succeeds.
        self.db.execute("UPDATE slides SET state='pending',revision=revision+1,error='' WHERE id=?", (slide_id,))
        self.db.execute("UPDATE cards SET approved=0 WHERE slide_id=?", (slide_id,))

    def _snapshot_image_cards(self, image, replace=False):
        boxes = json.loads(image["boxes"])
        conflict = "REPLACE" if replace else "IGNORE"
        self.db.execute(f"""INSERT OR {conflict} INTO card_image_snapshots(card_id,boxes,reveal,context)
                           SELECT id,?,?,? FROM cards
                           WHERE image_id=? AND kind='occlusion' AND target>=0 AND target<?""",
                        (image["boxes"], image["reveal"], image["context"], image["id"], len(boxes)))

    def update_image(self, image_id, **fields):
        allowed = {"selected", "grouping", "reveal", "instruction", "boxes", "context", "exclusions"}
        if not fields or not fields.keys() <= allowed:
            raise ValueError("Invalid image fields")
        with self.transaction("image-edit", image_id):
            self._editable()
            image = self.rows("SELECT * FROM images WHERE id=?", (image_id,))[0]
            for key in ("boxes", "exclusions"):
                if key in fields and not isinstance(fields[key], str):
                    fields[key] = json.dumps(fields[key], ensure_ascii=False)
            if all(fields[key] == image[key] for key in fields):
                return
            # Retain renderable old cards when new generation settings clear boxes
            # or a manual edit removes their target. This additive table also works
            # for existing v2 projects without rewriting their cards.
            self._snapshot_image_cards(image)
            # Modes/selection change generation semantics; manual edits update
            # render settings. Mark pending so generation can re-apply exclusions.
            if (("grouping" in fields and fields["grouping"] != image["grouping"])
                    or ("instruction" in fields and fields["instruction"] != image["instruction"])):
                fields.setdefault("boxes", "[]")
                fields.setdefault("context", "")
                fields.setdefault("exclusions", "[]")
            if fields.get("selected"):
                # Whole-slide fallback and embedded crops would cover the same information.
                if image["kind"] == "slide":
                    self.db.execute("UPDATE images SET selected=0 WHERE slide_id=?", (image["slide_id"],))
                else:
                    self.db.execute("UPDATE images SET selected=0 WHERE slide_id=? AND kind='slide'",
                                    (image["slide_id"],))
            assignments = ",".join(f"{key}=?" for key in fields)
            self.db.execute(f"UPDATE images SET {assignments} WHERE id=?", (*fields.values(), image_id))
            # Manual edits immediately update existing cards when their targets
            # still exist. Cleared/deleted targets keep the previous snapshot.
            updated = self.rows("SELECT * FROM images WHERE id=?", (image_id,))[0]
            self._snapshot_image_cards(updated, replace=True)
            self.invalidate_slide(image["slide_id"])

    def use_all(self):
        with self.transaction("use-all"):
            self._editable()
            for slide in self.rows("SELECT id FROM slides WHERE skipped=0"):
                images = self.rows("SELECT id,kind,selected FROM images WHERE slide_id=?", (slide["id"],))
                has_embedded = any(i["kind"] == "embedded" for i in images)
                changed = False
                for image in images:
                    selected = image["kind"] == "embedded" if has_embedded else True
                    if image["selected"] != int(selected):
                        self.db.execute("UPDATE images SET selected=? WHERE id=?", (int(selected), image["id"]))
                        changed = True
                if changed:
                    self.invalidate_slide(slide["id"])

    def skip_slide(self, slide_id, skipped):
        with self.transaction("skip-slide", slide_id):
            self._editable()
            self.db.execute("UPDATE slides SET skipped=? WHERE id=?", (int(skipped), slide_id))

    def set_slide_complete(self, slide_id, complete):
        """Accept existing results, or schedule regeneration, without replacing cards."""
        with self.transaction("slide-status", slide_id):
            self._editable()
            if not self.rows("SELECT id FROM slides WHERE id=?", (slide_id,)):
                raise ValueError("Unbekannte Folie.")
            if complete:
                self.db.execute("UPDATE slides SET state='complete',error='' WHERE id=?", (slide_id,))
            else:
                self.invalidate_slide(slide_id)

    def edit_card(self, card_id, **fields):
        if not fields or not fields.keys() <= {"question", "answer", "approved", "included"}:
            raise ValueError("Invalid card fields")
        with self.transaction("card-edit", card_id):
            self._editable()
            card = self.rows("SELECT * FROM cards WHERE id=?", (card_id,))[0]
            if fields.get("approved"):
                from lucifer3.provider import validate_card
                validate_card(card, require_question=card["kind"] != "occlusion")
            if "question" in fields or "answer" in fields:
                fields["approved"] = 0
                if card["kind"] == "occlusion":
                    image = self.rows("SELECT boxes FROM images WHERE id=?", (card["image_id"],))[0]
                    boxes = json.loads(image["boxes"])
                    if card["target"] is not None and card["target"] < len(boxes):
                        for key in ("question", "answer"):
                            if key in fields:
                                boxes[card["target"]][key] = fields[key]
                        self.db.execute("UPDATE images SET boxes=? WHERE id=?",
                                        (json.dumps(boxes, ensure_ascii=False), card["image_id"]))
                    snapshot = self.rows("SELECT boxes FROM card_image_snapshots WHERE card_id=?", (card_id,))
                    if snapshot:
                        boxes = json.loads(snapshot[0]["boxes"])
                        if card["target"] is not None and 0 <= card["target"] < len(boxes):
                            for key in ("question", "answer"):
                                if key in fields:
                                    boxes[card["target"]][key] = fields[key]
                            self.db.execute("UPDATE card_image_snapshots SET boxes=? WHERE card_id=?",
                                            (json.dumps(boxes, ensure_ascii=False), card_id))
            sql = ",".join(f"{key}=?" for key in fields)
            self.db.execute(f"UPDATE cards SET {sql} WHERE id=?", (*fields.values(), card_id))

    def cards(self):
        cards = self.rows("""SELECT c.*,s.state AS slide_state,s.skipped,i.path AS image_path,
                            i.boxes,i.reveal,i.context,b.boxes AS saved_boxes,
                            b.reveal AS saved_reveal,b.context AS saved_context
                            FROM cards c JOIN slides s ON s.id=c.slide_id
                            LEFT JOIN images i ON i.id=c.image_id
                            LEFT JOIN card_image_snapshots b ON b.card_id=c.id
                            ORDER BY c.slide_id,c.kind,c.rowid""")
        for card in cards:
            if card["kind"] == "occlusion" and card["saved_boxes"] is not None:
                for field in ("boxes", "reveal", "context"):
                    card[field] = card[f"saved_{field}"]
            for field in ("boxes", "reveal", "context"):
                del card[f"saved_{field}"]
        return cards
