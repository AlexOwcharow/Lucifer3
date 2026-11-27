"""Process isolation gives cancellation a hard stop, including HTTP backoff.

No helper process launches further subprocesses. If the UI crashes, a watchdog
exits the worker; restart then recovers WAL and the unfinished checkpoints.
"""
import asyncio
import multiprocessing
import os
import signal
import threading
from pathlib import Path

from lucifer3.generation import generate, regenerate_image_boxes
from lucifer3.pdf import extract
from lucifer3.provider import create_provider
from lucifer3.storage import Store


def watch_parent(parent_pid, stopped):
    while not stopped.wait(0.2):
        if os.getppid() != parent_pid:
            os._exit(72)


def worker_entry(root, run_id, kind, config, parent_pid, only_slides=None):
    stopped = threading.Event()
    threading.Thread(target=watch_parent, args=(parent_pid, stopped), daemon=True).start()
    store = Store(Path(root))

    async def run_ai():
        provider = create_provider(config)
        try:
            if kind == "boxes":
                await regenerate_image_boxes(store, run_id, provider, config["image_id"])
            else:
                await generate(store, run_id, provider, only_slides)
        finally:
            await provider.close()

    try:
        if kind == "import":
            extract(store, run_id)
        else:
            asyncio.run(run_ai())
        store.stop_run(run_id, "complete")
    except Exception as exc:
        try:
            # Redact secrets defensively, even if an SDK error embeds one.
            text = str(exc)
            if config.get("api_key"):
                text = text.replace(config["api_key"], "[REDACTED]")
            store.stop_run(run_id, "failed", text)
        except Exception:
            pass  # A cancelled run must never become failed/complete again.
    finally:
        stopped.set()
        store.close()


class JobManager:
    def __init__(self, store):
        self.store = store
        self.process = None
        self.run_id = None

    def start(self, kind, config, only_slides=None):
        if self.process is not None and self.process.is_alive():
            raise RuntimeError("Operation already running")
        self.run_id = self.store.start_run(kind)
        context = multiprocessing.get_context("spawn")
        self.process = context.Process(target=worker_entry,
                                       args=(str(self.store.root), self.run_id, kind, config,
                                             os.getpid(), only_slides), daemon=True)
        try:
            self.process.start()
        except Exception as exc:
            self.store.stop_run(self.run_id, "failed", str(exc))
            self.process = None
            raise

    def cancel(self):
        if self.run_id:
            # Fence first: no late model result can write into this project.
            self.store.stop_run(self.run_id)
        if self.process is not None and self.process.is_alive():
            # No graceful HTTP drain: terminate every coroutine/socket at once.
            self.process.terminate()
            self.process.join(0.15)
            if self.process.is_alive():
                os.kill(self.process.pid, signal.SIGKILL)
                self.process.join(0.5)

    def poll(self):
        if self.process is None:
            return None
        if self.process.is_alive():
            return {"state": "running"}
        self.process.join(0)
        rows = self.store.rows("SELECT * FROM runs WHERE id=?", (self.run_id,))
        result = rows[0]
        if result["state"] == "running":
            self.store.stop_run(self.run_id, "interrupted", "Worker unerwartet beendet; Fortsetzen ist möglich.")
            result = self.store.rows("SELECT * FROM runs WHERE id=?", (self.run_id,))[0]
        self.process.close()
        self.process = None
        return result
