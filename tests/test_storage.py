import json

import pytest

from lucifer3.generation import insert_card
from lucifer3.storage import StaleRun, Store, atomic_bytes
from tests.conftest import add_slide, box


def test_transaction_rolls_back_and_fences_late_writes(store):
    run_id = store.start_run("generate")
    with pytest.raises(RuntimeError):
        with store.transaction("bad", run_id=run_id):
            store.db.execute("INSERT INTO meta VALUES ('bad','1')")
            raise RuntimeError("crash")
    assert store.meta("bad") is None
    store.stop_run(run_id)
    with pytest.raises(StaleRun):
        with store.transaction("late", run_id=run_id):
            store.db.execute("INSERT INTO meta VALUES ('late','1')")
    assert store.meta("late") is None
    store.stop_run(run_id, "complete")
    assert store.rows("SELECT state FROM runs")[0]["state"] == "cancelled"


def test_reopen_keeps_edits_and_recovers_only_inflight(store):
    add_slide(store, 2)
    add_slide(store, 3)
    store.update_image("p2-slide", selected=1, grouping="related", boxes=[box()])
    store.set_meta("selected_image", "p2-slide")
    run_id = store.start_run("generate")
    with store.transaction("start", run_id=run_id):
        store.db.execute("UPDATE slides SET state='running' WHERE id=2")
        store.db.execute("UPDATE slides SET state='complete' WHERE id=3")
    reopened = Store(store.root)
    reopened.recover()
    assert reopened.rows("SELECT state FROM slides ORDER BY id") == [{"state": "pending"}, {"state": "complete"}]
    image = reopened.rows("SELECT * FROM images WHERE id='p2-slide'")[0]
    assert image["selected"] == 1 and json.loads(image["boxes"]) == [box()]
    assert reopened.meta("selected_image") == "p2-slide"
    assert reopened.rows("SELECT state FROM runs")[0]["state"] == "interrupted"
    reopened.close()


def test_whole_slide_and_embedded_are_mutually_exclusive(store):
    path = add_slide(store, 2)
    store.db.execute("INSERT INTO images(id,slide_id,path,kind) VALUES ('embedded',2,?,'embedded')", (path,))
    store.update_image("embedded", selected=1)
    store.update_image("p2-slide", selected=1)
    assert store.rows("SELECT selected FROM images WHERE id='embedded'")[0]["selected"] == 0
    store.update_image("embedded", selected=1)
    assert store.rows("SELECT selected FROM images WHERE id='p2-slide'")[0]["selected"] == 0
    store.use_all()
    assert store.rows("SELECT id FROM images WHERE selected=1") == [{"id": "embedded"}]


def test_inputs_locked_and_skipping_first_is_permanent(store):
    add_slide(store, 1)
    add_slide(store, 2, unchecked=True)
    with pytest.raises(ValueError):
        store.skip_slide(1, False)
    store.skip_slide(2, True)
    assert store.rows("SELECT title_state FROM slides WHERE id=2")[0]["title_state"] == "manual"
    run_id = store.start_run("generate")
    with pytest.raises(RuntimeError):
        store.update_image("p2-slide", selected=1)
    with pytest.raises(RuntimeError):
        store.use_all()
    with pytest.raises(RuntimeError):
        store.set_meta("granularity", "compact")
    store.set_meta("selected_slide", 2)
    store.stop_run(run_id)


def test_card_edits_keep_guid_clear_approval_and_update_box(store):
    add_slide(store, 2)
    store.update_image("p2-slide", selected=1, boxes=[box()])
    with store.transaction("fixture"):
        insert_card(store, box(), 2, "occlusion", "p2-slide", 0)
        store.db.execute("UPDATE slides SET state='complete'")
    cid = store.cards()[0]["id"]
    store.edit_card(cid, approved=1)
    store.edit_card(cid, answer="Axon")
    card = store.cards()[0]
    assert card["id"] == cid and not card["approved"] and card["answer"] == "Axon"
    assert json.loads(card["boxes"])[0]["answer"] == "Axon"
    store.update_image("p2-slide", grouping="all")
    with pytest.raises(ValueError):
        store.edit_card(cid, approved=1)


def test_atomic_asset_is_complete_and_no_tmp_left(tmp_path):
    path = tmp_path / "media/asset"
    atomic_bytes(path, b"complete")
    atomic_bytes(path, b"replacement")
    assert path.read_bytes() == b"replacement"
    assert not list(path.parent.glob("*.tmp"))


def test_terminal_old_worker_cannot_reset_a_new_run(store):
    add_slide(store, 2)
    old_run = store.start_run("generate")
    store.stop_run(old_run)
    new_run = store.start_run("generate")
    with store.transaction("start", run_id=new_run):
        store.db.execute("UPDATE slides SET state='running' WHERE id=2")
    store.stop_run(old_run, "failed", "late old exception")
    assert store.rows("SELECT state FROM slides")[0]["state"] == "running"
    assert store.rows("SELECT state FROM runs WHERE id=?", (new_run,))[0]["state"] == "running"


def test_future_schema_not_overwritten(store):
    store.db.execute("PRAGMA user_version=2")
    with pytest.raises(ValueError, match="neueren"):
        Store(store.root)
    assert store.db.execute("PRAGMA user_version").fetchone()[0] == 2
