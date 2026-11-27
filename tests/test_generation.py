import asyncio
import json
import re

import pytest

from lucifer3.generation import generate, regenerate_image_boxes
from lucifer3.prompts import IO_SCHEMA, TEXT_SCHEMA
from lucifer3.storage import StaleRun
from tests.conftest import add_slide, box


class FakeProvider:
    def __init__(self):
        self.calls = []
        self.active = 0
        self.peak = 0
        self.completed = []
        self.starts = []
        self.fail = set()

    async def ask(self, prompt, schema, images=(), max_tokens=10000):
        self.calls.append((prompt, schema, images))
        if schema == IO_SCHEMA:
            return {"context": "Anatomie eines Neurons", "excluded_facts": ["Dendrit"],
                    "boxes": [{k: v for k, v in box().items() if k != "question"}], "reason": "Beschriftetes Schema"}
        sid = int(re.search(r"Quelltext (\d+)", prompt)[1])
        self.starts.append((sid, len(self.completed)))
        self.active += 1
        self.peak = max(self.peak, self.active)
        try:
            await asyncio.sleep(0.015)
            if sid in self.fail:
                raise ValueError("Transient test failure")
            self.completed.append(sid)
            return {"cards": [{"question": f"Was definiert Fachkonzept {sid}?", "answer": f"Definition {sid}",
                               "evidence": f"Quelltext {sid}", "image_id": None, "image_side": "back"}],
                    "reason": "Kohärentes Konzept"}
        finally:
            self.active -= 1


async def test_first_slide_is_optional_and_generation_has_no_preflight_calls(store):
    add_slide(store, 1)
    add_slide(store, 2)
    store.skip_slide(1, False)
    provider = FakeProvider()
    rid = store.start_run("generate")
    await generate(store, rid, provider)
    assert len(provider.calls) == 2
    assert all(schema == TEXT_SCHEMA for _, schema, _ in provider.calls)
    assert len(store.cards()) == 2


async def test_literal_batches_of_five_and_resume_completed_untouched(store):
    for sid in range(2, 14):
        add_slide(store, sid)
    provider = FakeProvider()
    rid = store.start_run("generate")
    await generate(store, rid, provider)
    store.stop_run(rid, "complete")
    assert provider.peak == 5
    assert provider.starts[5][1] == 5 and provider.starts[10][1] == 10
    assert len(store.cards()) == 12
    ids = [c["id"] for c in store.cards()]
    rid = store.start_run("generate")
    await generate(store, rid, provider)
    assert len(provider.calls) == 12
    assert ids == [c["id"] for c in store.cards()]


async def test_failure_preserves_old_snapshot_until_success_and_other_slides_finish(store):
    for sid in range(2, 5):
        add_slide(store, sid)
    provider = FakeProvider()
    rid = store.start_run("generate")
    await generate(store, rid, provider)
    store.stop_run(rid, "complete")
    old = store.cards()[0]["id"]
    with store.transaction("retry"):
        store.invalidate_slide(2)
    provider.fail.add(2)
    rid = store.start_run("generate")
    await generate(store, rid, provider)
    store.stop_run(rid, "complete")
    assert store.rows("SELECT state FROM slides WHERE id=2")[0]["state"] == "failed"
    assert old in [c["id"] for c in store.cards()]
    provider.fail.clear()
    rid = store.start_run("generate")
    await generate(store, rid, provider)
    assert len(store.cards()) == 3


async def test_whole_slide_occlusion_never_generates_text(store):
    add_slide(store, 2)
    store.update_image("p2-slide", selected=1)
    provider = FakeProvider()
    rid = store.start_run("generate")
    await generate(store, rid, provider)
    assert len(provider.calls) == 1 and provider.calls[0][1] == IO_SCHEMA
    assert [c["kind"] for c in store.cards()] == ["occlusion"]
    image = store.rows("SELECT * FROM images")[0]
    assert json.loads(image["exclusions"]) == ["Dendrit"]


async def test_selected_image_semantics_excluded_and_not_attachable(store):
    path = add_slide(store, 2)
    store.db.execute("INSERT INTO images(id,slide_id,path,kind) VALUES ('neurone',2,?,'embedded')", (path,))
    store.update_image("neurone", selected=1)
    provider = FakeProvider()
    rid = store.start_run("generate")
    await generate(store, rid, provider)
    text_call = [c for c in provider.calls if c[1] == TEXT_SCHEMA][0]
    assert "Dendrit" in text_call[0]
    assert "Verwendbare image_ids: []" in text_call[0]
    assert any("Ausgeschlossenes Occlusion-Bild" in label for label, _ in text_call[2])
    assert len(store.cards()) == 2


async def test_cancel_fence_rejects_delayed_results_and_resume_is_clean(store):
    add_slide(store, 2)
    entered, release = asyncio.Event(), asyncio.Event()
    class Waiting(FakeProvider):
        async def ask(self, *args, **kwargs):
            entered.set()
            await release.wait()
            return await super().ask(*args, **kwargs)
    rid = store.start_run("generate")
    task = asyncio.create_task(generate(store, rid, Waiting()))
    await entered.wait()
    store.stop_run(rid)
    release.set()
    with pytest.raises(StaleRun):
        await task
    assert not store.cards()
    assert store.rows("SELECT state FROM slides")[0]["state"] == "pending"
    rid = store.start_run("generate")
    await generate(store, rid, FakeProvider())
    assert len(store.cards()) == 1


async def test_malformed_and_cloze_results_fail_without_partial_cards(store):
    add_slide(store, 2)
    class Cloze(FakeProvider):
        async def ask(self, *args, **kwargs):
            result = await super().ask(*args, **kwargs)
            result["cards"][0]["answer"] = "{{c1::Definition}}"
            return result
    rid = store.start_run("generate")
    await generate(store, rid, Cloze())
    assert not store.cards()
    assert store.rows("SELECT state FROM slides")[0]["state"] == "failed"


async def test_duplicate_exact_cards_deduplicated_across_slides(store):
    add_slide(store, 2)
    add_slide(store, 3)
    class Duplicate(FakeProvider):
        async def ask(self, *args, **kwargs):
            result = await super().ask(*args, **kwargs)
            result["cards"][0].update(question="Was ist ATP?", answer="Energieträger")
            return result
    rid = store.start_run("generate")
    await generate(store, rid, Duplicate())
    assert len(store.cards()) == 1


async def test_irrelevant_slide_can_complete_with_zero_cards(store):
    add_slide(store, 2)
    class Irrelevant(FakeProvider):
        async def ask(self, *args, **kwargs):
            await super().ask(*args, **kwargs)
            return {"cards": [], "reason": "Nur organisatorische Hinweise"}
    rid = store.start_run("generate")
    await generate(store, rid, Irrelevant())
    assert store.rows("SELECT state,reason FROM slides")[0] == {
        "state": "complete", "reason": "Nur organisatorische Hinweise"}
    assert not store.cards()


async def prepared_image_snapshot(store):
    path = add_slide(store, 2)
    store.db.execute("INSERT INTO images(id,slide_id,path,kind) VALUES ('diagram',2,?,'embedded')", (path,))
    store.update_image("diagram", selected=1, boxes=[box("Alter Inhalt")])
    rid = store.start_run("generate")
    await generate(store, rid, FakeProvider())
    store.stop_run(rid, "complete")
    for card in store.cards():
        store.edit_card(card["id"], approved=1)
    return store.cards()


async def test_box_regeneration_calls_only_vision_and_preserves_text_approvals(store):
    before = await prepared_image_snapshot(store)
    provider = FakeProvider()
    rid = store.start_run("boxes")
    await regenerate_image_boxes(store, rid, provider, "diagram")
    store.stop_run(rid, "complete")
    assert len(provider.calls) == 1 and provider.calls[0][1] == IO_SCHEMA
    assert [c for c in store.cards() if c["kind"] == "text"] == [c for c in before if c["kind"] == "text"]
    updated = [c for c in store.cards() if c["kind"] == "occlusion"][0]
    assert updated["answer"] == "Dendrit" and not updated["approved"]
    assert updated["question"] == ""
    assert "question" not in IO_SCHEMA["properties"]["boxes"]["items"]["properties"]
    assert store.rows("SELECT state FROM slides")[0]["state"] == "complete"


@pytest.mark.parametrize("cancel", [False, True])
async def test_box_regeneration_failure_or_cancellation_keeps_complete_snapshot(store, cancel):
    before = await prepared_image_snapshot(store)
    image_before = store.rows("SELECT * FROM images WHERE id='diagram'")[0]
    rid = store.start_run("boxes")
    class Interrupted(FakeProvider):
        async def ask(self, *args, **kwargs):
            if cancel:
                store.stop_run(rid)
                return await super().ask(*args, **kwargs)
            raise ValueError("Network unavailable")
    with pytest.raises(StaleRun if cancel else ValueError):
        await regenerate_image_boxes(store, rid, Interrupted(), "diagram")
    store.stop_run(rid, "failed")
    assert store.cards() == before
    assert store.rows("SELECT * FROM images WHERE id='diagram'")[0] == image_before
