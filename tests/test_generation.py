import asyncio
import json
import re

import pytest

from lucifer3.generation import classify_titles, generate
from lucifer3.prompts import IO_SCHEMA, TEXT_SCHEMA, TITLE_SCHEMA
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
        if schema == TITLE_SCHEMA:
            return {"is_title": "Deckblatt" in prompt.split("QUELLTEXT:\n")[-1], "reason": "Inhaltlich geprüft"}
        if schema == IO_SCHEMA:
            return {"context": "Anatomie eines Neurons", "excluded_facts": ["Dendrit"],
                    "boxes": [box()], "reason": "Beschriftetes Schema"}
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


async def test_title_checks_are_individual_text_only_and_keep_short_content(store):
    add_slide(store, 1)
    add_slide(store, 2, "Deckblatt Dozent Institut Vorlesung Semester", unchecked=True)
    add_slide(store, 3, "ATP liefert Energie.", unchecked=True)
    add_slide(store, 4, "", unchecked=True)
    add_slide(store, 5, "Deckblatt darf nach Seite 4 nicht pauschal geprüft werden")
    provider = FakeProvider()
    rid = store.start_run("titles")
    await classify_titles(store, rid, provider)
    assert len(provider.calls) == 2
    assert all(not images for _, _, images in provider.calls)
    slides = store.rows("SELECT id,skipped,title_state FROM slides ORDER BY id")
    assert [s["skipped"] for s in slides] == [1, 1, 0, 0, 0]
    assert slides[3]["title_state"] == "content"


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
