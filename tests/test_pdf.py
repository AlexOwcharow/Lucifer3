import pytest

from lucifer3.pdf import extract
from lucifer3.storage import Store
from tests.conftest import make_pdf


def test_pdf_text_images_render_and_idempotent_resume(tmp_path, pdf):
    store = Store.create(tmp_path, pdf)
    rid = store.start_run("import")
    extract(store, rid)
    assert store.meta("import_complete")
    assert store.meta("page_count") == 7
    slides = store.rows("SELECT * FROM slides ORDER BY id")
    assert slides[0]["skipped"] == 1
    assert all(not s["skipped"] for s in slides[1:])
    assert all(i["reveal"] == "all" for i in store.rows("SELECT * FROM images"))
    assert "Fachkonzept 2" in slides[1]["text"]
    assert len(store.rows("SELECT * FROM images")) == 14
    assert all((store.root / slide["render"]).exists() for slide in slides)
    store.stop_run(rid, "complete")
    rid = store.start_run("import")
    extract(store, rid)
    assert len(store.rows("SELECT * FROM slides")) == 7
    assert len(store.rows("SELECT * FROM images")) == 14
    store.close()


def test_interrupted_import_resumes_checkpointed_pages(tmp_path, monkeypatch):
    pdf = make_pdf(tmp_path / "lecture.pdf", 4, embedded=False)
    store = Store.create(tmp_path, pdf)
    rid = store.start_run("import")
    import lucifer3.pdf as module
    original = module.save_png
    def crash(store, image, prefix):
        if prefix == "slide-3":
            raise RuntimeError("power loss")
        return original(store, image, prefix)
    monkeypatch.setattr(module, "save_png", crash)
    with pytest.raises(RuntimeError):
        extract(store, rid)
    assert len(store.rows("SELECT id FROM slides")) == 2
    assert not store.meta("import_complete")
    store.recover()
    monkeypatch.setattr(module, "save_png", original)
    rid = store.start_run("import")
    extract(store, rid)
    assert len(store.rows("SELECT id FROM slides")) == 4
    assert store.meta("import_complete")
    store.close()


def test_invalid_pdf_has_no_partial_records(tmp_path):
    path = tmp_path / "invalid.pdf"
    path.write_bytes(b"not a PDF")
    store = Store.create(tmp_path, path)
    rid = store.start_run("import")
    with pytest.raises(Exception):
        extract(store, rid)
    assert not store.rows("SELECT * FROM slides")
    store.close()
