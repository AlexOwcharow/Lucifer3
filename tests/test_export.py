import json
import sqlite3
import zipfile

import pytest
from PIL import Image

from lucifer3.export import export_deck, occluded
from lucifer3.generation import insert_card, save_boxes
from lucifer3.storage import Store
from tests.conftest import add_slide, box


def ready_cards(store):
    add_slide(store, 2)
    boxes = [box(), {**box("Axon"), "x": 0.6}]
    store.update_image("p2-slide", selected=1, boxes=boxes, context="Neuron")
    with store.transaction("fixture"):
        insert_card(store, boxes[0], 2, "occlusion", "p2-slide", 0)
        insert_card(store, boxes[1], 2, "occlusion", "p2-slide", 1)
        insert_card(store, {"question": "Was bedeutet A < B?", "answer": "A & B", "evidence": "Zitat"}, 2, "text")
        store.db.execute("UPDATE slides SET state='complete'")
    return boxes


def read_package(path, tmp_path):
    with zipfile.ZipFile(path) as z:
        media = json.loads(z.read("media"))
        assert all(index in z.namelist() for index in media)
        dbpath = tmp_path / "anki.sqlite"
        dbpath.write_bytes(z.read("collection.anki2"))
    db = sqlite3.connect(dbpath)
    notes = db.execute("SELECT guid,flds FROM notes ORDER BY guid").fetchall()
    cards = db.execute("SELECT COUNT(*) FROM cards").fetchone()[0]
    models = json.loads(db.execute("SELECT models FROM col").fetchone()[0])
    db.close()
    return notes, cards, media, models


def test_export_without_review_produces_basic_notes_and_stable_guids(store, tmp_path):
    ready_cards(store)
    dest = tmp_path / "lecture.apkg"
    assert export_deck(store, dest) == 3
    notes, count, media, models = read_package(dest, tmp_path)
    assert count == 3 and len(media) == 4
    assert all(model["type"] == 0 for model in models.values())
    assert any("A &lt; B" in fields and "A &amp; B" in fields for _, fields in notes)
    assert all("{{c1::" not in fields for _, fields in notes)
    cid = next(c["id"] for c in store.cards() if c["kind"] == "text")
    store.edit_card(cid, answer="Neue Antwort")
    store.edit_card(cid, approved=1)
    export_deck(store, dest)
    updated, _, _, _ = read_package(dest, tmp_path)
    assert [guid for guid, _ in notes] == [guid for guid, _ in updated]
    assert not list(tmp_path.glob("*.tmp"))


def test_pending_snapshot_exportable_after_image_edits(store, tmp_path):
    ready_cards(store)
    for card in store.cards():
        store.edit_card(card["id"], approved=1)
    store.update_image("p2-slide", reveal="one")
    assert store.cards()[0]["slide_state"] == "pending"
    assert not any(c["approved"] for c in store.cards())
    assert export_deck(store, tmp_path / "pending.apkg") == 3


@pytest.mark.parametrize("state", ["pending", "failed", "running", "complete"])
def test_export_during_generation_uses_saved_cards_regardless_of_flags(store, tmp_path, state):
    ready_cards(store)
    run_id = store.start_run("generate")
    store.db.execute("UPDATE slides SET state=?", (state,))
    assert export_deck(store, tmp_path / "during.apkg") == 3
    assert store.active()
    assert store.rows("SELECT state FROM slides")[0]["state"] == state
    store.stop_run(run_id)


@pytest.mark.parametrize("fields", [{"grouping": "related"}, {"instruction": "Phasen gruppieren"}, {"boxes": []}])
def test_image_edits_retain_renderable_cards_until_replacement(store, tmp_path, fields):
    ready_cards(store)
    before = store.cards()
    store.update_image("p2-slide", **fields)
    assert store.rows("SELECT boxes FROM images")[0]["boxes"] == "[]"
    assert export_deck(store, tmp_path / "retained.apkg") == 3
    assert [c["boxes"] for c in store.cards()] == [c["boxes"] for c in before]
    reopened = Store(store.root)
    assert export_deck(reopened, tmp_path / "reopened.apkg") == 3
    reopened.close()


def test_worker_box_checkpoint_does_not_change_old_card_rendering(store, tmp_path):
    ready_cards(store)
    before = store.cards()
    store.update_image("p2-slide", grouping="related")
    run_id = store.start_run("generate")
    with store.transaction("checkpoint", run_id=run_id):
        save_boxes(store, "p2-slide", {"boxes": [box("Andere Antwort")],
                                     "context": "Neuer Kontext", "excluded_facts": []})
    assert [c["boxes"] for c in store.cards()] == [c["boxes"] for c in before]
    destination = tmp_path / "checkpoint.apkg"
    assert export_deck(store, destination) == 3
    notes, _, _, _ = read_package(destination, tmp_path)
    assert all("Neuer Kontext" not in fields for _, fields in notes)
    with store.transaction("replacement", run_id=run_id):
        store.db.execute("DELETE FROM cards WHERE slide_id=2")
        insert_card(store, box("Andere Antwort"), 2, "occlusion", "p2-slide", 0)
    assert store.cards()[0]["context"] == "Neuer Kontext"
    assert len(store.rows("SELECT * FROM card_image_snapshots")) == 1
    store.stop_run(run_id)


def test_both_reveal_modes_pixel_correct(tmp_path):
    path = tmp_path / "diagram.png"
    Image.new("RGB", (400, 300), "white").save(path)
    boxes = [box(), {**box("Axon"), "x": 0.6}]
    first, second = (60, 45), (260, 45)
    one_front = occluded(path, boxes, 0, "one")
    assert one_front.getpixel(first) != (255, 255, 255)
    assert one_front.getpixel(second) == (255, 255, 255)
    one_back = occluded(path, boxes, 0, "one", answer=True)
    assert one_back.getpixel(first) == one_back.getpixel(second) == (255, 255, 255)
    all_front = occluded(path, boxes, 0, "all")
    assert all_front.getpixel(first) != all_front.getpixel(second)
    all_back = occluded(path, boxes, 0, "all", answer=True)
    assert all_back.getpixel(first) == (255, 255, 255)
    assert all_back.getpixel(second) != (255, 255, 255)


def test_excluded_cards_not_exported_and_unchanged_file_on_failure(store, tmp_path):
    ready_cards(store)
    for card in store.cards():
        store.edit_card(card["id"], approved=1)
    text = next(c for c in store.cards() if c["kind"] == "text")
    store.edit_card(text["id"], included=0)
    dest = tmp_path / "lecture.apkg"
    assert export_deck(store, dest) == 2
    before = dest.read_bytes()
    store.edit_card(text["id"], included=1, answer="")
    with pytest.raises(ValueError):
        export_deck(store, dest)
    assert dest.read_bytes() == before


def test_no_cards_or_excluded_slide_still_cannot_export(store, tmp_path):
    with pytest.raises(ValueError, match="Keine Karten"):
        export_deck(store, tmp_path / "empty.apkg")
    ready_cards(store)
    store.skip_slide(2, True)
    with pytest.raises(ValueError, match="Keine Karten"):
        export_deck(store, tmp_path / "excluded.apkg")


def test_text_with_picture_embeds_only_on_selected_side(store, tmp_path):
    path = add_slide(store, 2)
    store.db.execute("INSERT INTO images(id,slide_id,path,kind) VALUES ('diagram',2,?,'embedded')", (path,))
    with store.transaction("fixture"):
        insert_card(store, {"question": "Welche Funktion hat ATP?", "answer": "Energieträger", "evidence": "ATP"},
                    2, "text", "diagram", image_side="back")
        store.db.execute("UPDATE slides SET state='complete'")
    store.edit_card(store.cards()[0]["id"], approved=1)
    dest = tmp_path / "pictured.apkg"
    export_deck(store, dest)
    notes, count, media, _ = read_package(dest, tmp_path)
    fields = notes[0][1].split("\x1f")
    assert count == 1 and len(media) == 1
    assert fields[2] == "" and '<img src="' in fields[3]


def test_occlusion_export_uses_only_description_even_for_legacy_cards(store, tmp_path):
    ready_cards(store)
    store.db.execute("UPDATE cards SET question='Legacy Zusatzfrage?' WHERE kind='occlusion'")
    for card in store.cards():
        store.edit_card(card["id"], approved=1)
    dest = tmp_path / "description.apkg"
    export_deck(store, dest)
    notes, _, _, _ = read_package(dest, tmp_path)
    occlusion = [fields.split("\x1f") for _, fields in notes if "Dendrit" in fields or "Axon" in fields]
    assert len(occlusion) == 2
    assert all(fields[0] == "Neuron" for fields in occlusion)
    assert all("Legacy" not in fields for _, fields in notes)
