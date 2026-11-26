import html
import json
import os
import uuid
from pathlib import Path

import genanki
from PIL import Image, ImageDraw

from lucifer3.pdf import save_png
from lucifer3.provider import validate_boxes, validate_card

CSS = """.card{font-family:-apple-system,BlinkMacSystemFont,Arial,sans-serif;font-size:22px;
text-align:left;color:#202332;background:#fff;line-height:1.45;padding:24px;max-width:850px;margin:auto}
img{max-width:100%;max-height:70vh;object-fit:contain}.source{font-size:12px;color:#818596;margin-top:24px}
.question{font-weight:650;margin-bottom:16px}.nightMode.card{color:#eee;background:#181a22}
hr{border:0;border-top:1px solid #ddd;margin:22px 0}"""
MODEL = genanki.Model(
    1928643071, "Lucifer 3 · Frage / Antwort",
    fields=[{"name": name} for name in ("Question", "Answer", "FrontImage", "BackImage", "Source")],
    templates=[{"name": "Lernkarte", "qfmt": '<div class="question">{{Question}}</div>{{FrontImage}}',
                "afmt": '<div class="question">{{Question}}</div>{{BackImage}}<hr id="answer">{{Answer}}'
                        '<div class="source">{{Source}}</div>'}], css=CSS,
)


def escaped(text):
    return html.escape(text).replace("\n", "<br>")


def occluded(image_path: Path, boxes, target, reveal, answer=False):
    validate_boxes(boxes)
    with Image.open(image_path) as original:
        im = original.convert("RGB")
    draw = ImageDraw.Draw(im)
    width, height = im.size
    for index, box in enumerate(boxes):
        rect = (round(box["x"] * width), round(box["y"] * height),
                round((box["x"] + box["w"]) * width), round((box["y"] + box["h"]) * height))
        hidden = (index != target if answer and reveal == "all" else False if answer
                  else index == target or reveal == "all")
        if hidden:
            draw.rectangle(rect, fill="#ed5a6b" if index == target else "#b5bac9",
                           outline="#a22539" if index == target else "#777e90", width=3)
        elif index == target:
            draw.rectangle(rect, outline="#28a879", width=4)
    return im


def card_images(store, card):
    if not card["image_id"]:
        return None, None
    path = store.root / card["image_path"]
    if card["kind"] != "occlusion":
        return (path, path) if card["image_side"] == "front" else (None, path)
    boxes = json.loads(card["boxes"])
    if card["target"] is None or not 0 <= card["target"] < len(boxes):
        raise ValueError("Occlusion-Ziel fehlt; Folie erneut generieren.")
    front = occluded(path, boxes, card["target"], card["reveal"])
    back = occluded(path, boxes, card["target"], card["reveal"], answer=True)
    return (store.root / save_png(store, front, "io-front"), store.root / save_png(store, back, "io-back"))


def export_deck(store, destination: Path):
    if store.active():
        raise ValueError("Generation zuerst stoppen.")
    cards = [c for c in store.cards() if c["included"] and not c["skipped"]]
    if not cards:
        raise ValueError("Keine Karten zum Exportieren.")
    if any(c["slide_state"] != "complete" for c in cards):
        raise ValueError("Geänderte/unterbrochene Folien zuerst fortsetzen; alte Karten sind nicht exportierbar.")
    if any(not c["approved"] for c in cards):
        raise ValueError("Alle eingeschlossenen Karten zuerst prüfen und freigeben.")
    deck_id = int(store.meta("uuid", store.root.name)[:8], 16) % (1 << 30) + (1 << 30)
    deck = genanki.Deck(deck_id, store.meta("name", "Lucifer 3"))
    media = set()
    for card in cards:
        validate_card(card)
        front, back = card_images(store, card)
        for path in (front, back):
            if path:
                media.add(str(path))
        def image(path):
            return f'<img src="{html.escape(path.name)}">' if path else ""
        question = card["question"]
        if card["kind"] == "occlusion" and card["context"]:
            question = card["context"] + "\n" + question
        source = f"{store.meta('name')} · Seite {card['slide_id']}\nBeleg: {card['evidence']}"
        deck.add_note(genanki.Note(model=MODEL, guid=genanki.guid_for(card["id"]),
                                  fields=[escaped(question), escaped(card["answer"]), image(front), image(back),
                                          escaped(source)], tags=["Lucifer3", f"Seite_{card['slide_id']}"]))
    package = genanki.Package(deck)
    package.media_files = sorted(media)
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp = destination.with_name(f".{destination.name}.{uuid.uuid4().hex}.tmp")
    try:
        package.write_to_file(str(tmp))
        with tmp.open("rb") as f:
            os.fsync(f.fileno())
        os.replace(tmp, destination)
    finally:
        tmp.unlink(missing_ok=True)
    store.set_meta("last_export", str(destination))
    return len(cards)
