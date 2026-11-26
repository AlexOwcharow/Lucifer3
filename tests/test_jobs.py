import multiprocessing
import os
import time

from lucifer3.jobs import JobManager
from lucifer3.storage import Store


def blocked_worker(root, ready):
    store = Store(root)
    ready.set()
    # Simulates a hung request/retry, without any API key or network.
    time.sleep(60)
    store.close()


def test_cancel_kills_process_promptly_and_persists_fence(store):
    manager = JobManager(store)
    manager.run_id = store.start_run("generate")
    context = multiprocessing.get_context("spawn")
    ready = context.Event()
    manager.process = context.Process(target=blocked_worker, args=(store.root, ready))
    manager.process.start()
    assert ready.wait(10)
    pid = manager.process.pid
    started = time.monotonic()
    manager.cancel()
    assert time.monotonic() - started < 2
    assert not manager.process.is_alive()
    result = manager.poll()
    assert result["state"] == "cancelled"
    assert manager.process is None
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        pass
    else:
        raise AssertionError("Cancelled worker still exists")


def test_real_spawn_worker_imports_and_can_resume(tmp_path, pdf):
    store = Store.create(tmp_path, pdf)
    manager = JobManager(store)
    manager.start("import", {})
    manager.process.join(30)
    assert not manager.process.is_alive()
    result = manager.poll()
    assert result["state"] == "complete", result
    assert store.meta("import_complete") and len(store.rows("SELECT id FROM slides")) == 7
    manager.start("import", {})
    manager.process.join(30)
    assert manager.poll()["state"] == "complete"
    assert len(store.rows("SELECT id FROM slides")) == 7
    store.close()


def test_worker_failure_reports_without_corrupting_project(store):
    manager = JobManager(store)
    manager.start("generate", {"api_key": "", "model": "unused"})
    manager.process.join(20)
    result = manager.poll()
    assert result["state"] == "failed"
    assert "ANTHROPIC_API_KEY" in result["error"]
    assert store.db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
