import hashlib
import io
import json

import pypdfium2 as pdfium
from PIL import Image
from pypdf import PdfReader

from lucifer3.storage import Store, atomic_bytes


def save_png(store: Store, image: Image.Image, prefix: str) -> str:
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, "PNG")
    data = buffer.getvalue()
    name = f"media/{prefix}-{hashlib.sha256(data).hexdigest()[:20]}.png"
    if not (store.root / name).exists():
        atomic_bytes(store.root / name, data)
    return name


def extract(store: Store, run_id: str):
    """Sequential PDFium calls inside an isolated, killable worker process.

    Every page (assets + text + candidates) is its own atomic checkpoint.
    Vector-only diagrams remain available through the whole-slide candidate.
    """
    source = store.root / "source.pdf"
    reader = PdfReader(source)
    if reader.is_encrypted and not reader.decrypt(""):
        raise ValueError("Passwortgeschützte PDF: bitte zuerst eine entsperrte Kopie speichern.")
    with pdfium.PdfDocument(source) as doc:
        for index in range(len(doc)):
            page_id = index + 1
            if store.rows("SELECT id FROM slides WHERE id=?", (page_id,)):
                continue
            page = doc[index]
            try:
                width, height = page.get_size()
                scale = min(2.5, 2200 / max(width, height))
                bitmap = page.render(scale=scale)
                try:
                    render = save_png(store, bitmap.to_pil(), f"slide-{page_id}")
                finally:
                    bitmap.close()
                try:
                    text = reader.pages[index].extract_text() or ""
                except Exception:
                    tp = page.get_textpage()
                    try:
                        text = tp.get_text_range()
                    finally:
                        tp.close()
                candidates = []
                seen = set()
                warnings = []
                try:
                    for number, embedded in enumerate(reader.pages[index].images):
                        im = embedded.image
                        if im is None or min(im.size) < 48:
                            continue
                        path = save_png(store, im, f"image-{page_id}")
                        if path in seen:
                            continue
                        seen.add(path)
                        candidates.append((f"p{page_id}-i{number}", path, "embedded"))
                except Exception:
                    warnings.append("Einzelbilder nicht vollständig extrahierbar; ganze Folie ist verfügbar.")
                candidates.append((f"p{page_id}-slide", render, "slide"))
                title_state = "ignored" if page_id == 1 else "unchecked" if page_id <= 4 else "content"
                with store.transaction("page-extracted", page_id, run_id):
                    store.db.execute("""INSERT INTO slides(id,text,render,title_state,skipped,reason)
                                        VALUES (?,?,?,?,?,?)""",
                                     (page_id, text, render, title_state, int(page_id == 1),
                                      "Erste Seite wird immer ignoriert." if page_id == 1 else " ".join(warnings)))
                    store.db.executemany("INSERT INTO images(id,slide_id,path,kind) VALUES (?,?,?,?)",
                                         [(iid, page_id, path, kind) for iid, path, kind in candidates])
            finally:
                page.close()
        with store.transaction("import-complete", run_id=run_id):
            store.db.execute("INSERT OR REPLACE INTO meta VALUES ('import_complete',?)", (json.dumps(True),))
            store.db.execute("INSERT OR REPLACE INTO meta VALUES ('page_count',?)", (json.dumps(len(doc)),))
