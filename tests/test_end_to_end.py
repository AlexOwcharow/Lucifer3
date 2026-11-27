import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from lucifer3.export import export_deck
from lucifer3.jobs import JobManager
from lucifer3.storage import Store
from tests.conftest import box


def mock_sap_server(block=None):
    requests = []
    arrived = threading.Event()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append((self.path, data))
            arrived.set()
            if block:
                block.wait(15)
            schema = data["tools"][0]["parameters"]["properties"]
            if "boxes" in schema:
                result = {"context": "Neuron", "excluded_facts": ["Dendrit"],
                          "boxes": [{k: v for k, v in box().items() if k != "question"}], "reason": "Schema"}
            else:
                # Distinct questions avoid intended exact-card deduplication.
                sid = len(requests)
                result = {"cards": [{"question": f"Welche Definition gehört zu Fachkonzept {sid}?",
                                     "answer": "Definition aus der Quelle", "evidence": "Quelltext",
                                     "image_id": None, "image_side": "back"}], "reason": "Kohärenter Inhalt"}
            response = json.dumps({"status": "completed", "output": [{"type": "function_call",
                                  "name": "submit_result", "arguments": json.dumps(result)}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(response)))
            self.end_headers()
            try:
                self.wfile.write(response)
            except (BrokenPipeError, ConnectionResetError):
                pass  # Expected after a cancellation closes the worker sockets.
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    config = {"provider": "sap", "api_key": "fake-only", "model": "gpt-luna-6", "max_retries": 0,
              "base_url": f"http://127.0.0.1:{server.server_port}/openai/v1", "timeout": 20}
    return server, config, requests, arrived


def test_pdf_to_sap_protocol_worker_to_reviewed_deck(tmp_path, pdf):
    store = Store.create(tmp_path, pdf)
    manager = JobManager(store)
    manager.start("import", {})
    manager.process.join(30)
    assert manager.poll()["state"] == "complete"
    embedded = store.rows("SELECT id FROM images WHERE slide_id=2 AND kind='embedded'")[0]["id"]
    store.update_image(embedded, selected=1)
    server, config, requests, _ = mock_sap_server()
    try:
        manager.start("generate", config)
        manager.process.join(40)
        assert manager.poll()["state"] == "complete"
        assert not store.rows("SELECT id FROM slides WHERE state='failed'")
        assert all(path == "/openai/v1/responses" and payload["model"] == "gpt-6-luna"
                   for path, payload in requests)
        cards = store.cards()
        assert sum(c["kind"] == "occlusion" for c in cards) == 1
        assert sum(c["kind"] == "text" for c in cards) == 6
        for card in cards:
            store.edit_card(card["id"], approved=1)
        original_text = [c for c in store.cards() if c["kind"] == "text"]
        calls_before = len(requests)
        manager.start("boxes", {**config, "image_id": embedded})
        manager.process.join(40)
        assert manager.poll()["state"] == "complete"
        assert len(requests) == calls_before + 1
        assert [c for c in store.cards() if c["kind"] == "text"] == original_text
        for card in store.cards():
            if card["kind"] == "occlusion":
                assert not card["approved"]
                store.edit_card(card["id"], approved=1)
        assert export_deck(store, tmp_path / "lecture.apkg") == 7
        assert store.db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        if manager.process:
            manager.cancel()
            manager.poll()
        server.shutdown()
        server.server_close()
        store.close()


def test_cancellation_terminates_real_inflight_http_and_reopen_resumes(tmp_path, pdf):
    store = Store.create(tmp_path, pdf)
    manager = JobManager(store)
    manager.start("import", {})
    manager.process.join(30)
    assert manager.poll()["state"] == "complete"
    release = threading.Event()
    server, config, _, arrived = mock_sap_server(release)
    try:
        manager.start("generate", config)
        assert arrived.wait(15)
        started = time.monotonic()
        manager.cancel()
        assert time.monotonic() - started < 2
        assert manager.poll()["state"] == "cancelled"
        assert not store.cards()
        root = store.root
        store.close()
        store = Store(root)
        store.recover()
        assert store.meta("import_complete")
        assert not store.active()
        release.set()
        manager = JobManager(store)
        manager.start("generate", config)
        manager.process.join(40)
        assert manager.poll()["state"] == "complete"
        assert len(store.cards()) == 6
    finally:
        release.set()
        if manager.process:
            manager.cancel()
            manager.poll()
        server.shutdown()
        server.server_close()
        store.close()
