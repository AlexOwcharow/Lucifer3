import json

import httpx
import pytest
from PIL import Image

from lucifer3.config import credentials
from lucifer3.prompts import TITLE_SCHEMA
from lucifer3.provider import OpenAICompatibleProvider, canonical_model, sap_root


def config(kind):
    return {"provider": kind, "model": "gpt-luna-6", "api_key": f"fake-{kind}",
            "base_url": "https://sap.example/openai/v1/responses", "max_retries": 0}


def test_canonical_model_ids_and_secure_proxy_url():
    assert canonical_model("gpt-luna-6", "sap") == "gpt-6-luna"
    assert canonical_model("gpt-luna-6", "openrouter") == "openai/gpt-6-luna"
    assert sap_root("https://sap.example/openai/v1/responses") == "https://sap.example/openai/v1"
    assert sap_root("https://sap.example/openai/v1/chat/completions") == "https://sap.example/openai/v1"
    for url in ("https://token@sap.example/openai/v1", "https://sap.example/openai/v1?key=secret",
                "http://sap.example/openai/v1", "https://sap.example/not-compatible", "file:///openai/v1"):
        with pytest.raises(ValueError):
            sap_root(url)


async def test_sap_responses_follows_example_contract_and_images(tmp_path):
    requests = []
    def respond(request):
        requests.append(request)
        return httpx.Response(200, json={"status": "completed", "output": [
            {"type": "function_call", "name": "submit_result", "arguments": json.dumps({"is_title": False, "reason": "Fachinhalt"})}]})
    provider = OpenAICompatibleProvider(config("sap"), httpx.MockTransport(respond))
    path = tmp_path / "diagram.png"
    Image.new("RGB", (100, 100), "white").save(path)
    assert await provider.ask("Quelle", TITLE_SCHEMA, [("Diagramm", path)]) == {"is_title": False, "reason": "Fachinhalt"}
    payload = json.loads(requests[0].content)
    assert str(requests[0].url) == "https://sap.example/openai/v1/responses"
    assert requests[0].headers["Authorization"] == "Bearer fake-sap"
    assert payload["model"] == "gpt-6-luna"
    assert payload["store"] is False and payload["parallel_tool_calls"] is False
    assert payload["tools"][0]["strict"] is True
    assert payload["input"][0]["content"][-1]["type"] == "input_image"
    await provider.close()


async def test_openrouter_never_uses_sap_endpoint_or_key_and_requires_schema():
    requests = []
    def respond(request):
        requests.append(request)
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {
            "content": json.dumps({"is_title": True, "reason": "Deckblatt"})}}]})
    provider = OpenAICompatibleProvider(config("openrouter"), httpx.MockTransport(respond))
    await provider.ask("Quelle", TITLE_SCHEMA)
    payload = json.loads(requests[0].content)
    assert str(requests[0].url) == "https://openrouter.ai/api/v1/chat/completions"
    assert requests[0].headers["Authorization"] == "Bearer fake-openrouter"
    assert payload["model"] == "openai/gpt-6-luna"
    assert payload["response_format"]["json_schema"]["schema"] == TITLE_SCHEMA
    assert payload["provider"]["require_parameters"] is True
    await provider.close()


@pytest.mark.parametrize("kind,body", [
    ("sap", {"status": "incomplete", "output": []}),
    ("sap", {"status": "completed", "output": []}),
    ("openrouter", {"choices": [{"finish_reason": "length", "message": {"content": "{}"}}]}),
    ("openrouter", {"choices": [{"finish_reason": "stop", "message": {"content": "{}"}}]}),
])
async def test_incomplete_or_invalid_outputs_rejected(kind, body):
    provider = OpenAICompatibleProvider(config(kind), httpx.MockTransport(lambda request: httpx.Response(200, json=body)))
    with pytest.raises(Exception):
        await provider.ask("Quelle", TITLE_SCHEMA)
    await provider.close()


async def test_auth_error_redacted_and_not_retried():
    calls = []
    def respond(request):
        calls.append(request)
        return httpx.Response(401, json={"error": "fake-sap PRIVATE BODY"})
    conf = config("sap")
    conf["max_retries"] = 2
    provider = OpenAICompatibleProvider(conf, httpx.MockTransport(respond))
    with pytest.raises(ValueError) as exc:
        await provider.ask("Quelle", TITLE_SCHEMA)
    assert "401" in str(exc.value) and "fake-sap" not in str(exc.value) and "PRIVATE" not in str(exc.value)
    assert len(calls) == 1
    await provider.close()


def test_env_routing_isolated_and_loaded_fresh(monkeypatch, tmp_path):
    monkeypatch.setenv("LUCIFER3_HOME", str(tmp_path))
    for key in ("LUCIFER_API_KEY", "OPENROUTER_API_KEY", "LUCIFER_MODEL", "OPENROUTER_MODEL",
                "LUCIFER_BASE_URL", "LUCIFER_PROVIDER"):
        monkeypatch.delenv(key, raising=False)
    (tmp_path / ".env").write_text("LUCIFER_API_KEY=sap-test\nOPENROUTER_API_KEY=router-test\n")
    assert credentials("sap")["api_key"] == "sap-test"
    assert credentials("openrouter")["api_key"] == "router-test"
    (tmp_path / ".env").write_text("LUCIFER_API_KEY=updated\n")
    assert credentials("sap")["api_key"] == "updated"
    assert credentials("openrouter")["api_key"] == ""
