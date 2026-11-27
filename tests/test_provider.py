import json

import httpx
import pytest
from anthropic import AsyncAnthropic
from PIL import Image

from lucifer3.prompts import TEXT_SCHEMA
from lucifer3.provider import AnthropicProvider, image_block, validate_boxes, validate_card
from tests.conftest import box


async def test_sdk_forced_tool_request_and_validation_without_real_api():
    requests = []
    def respond(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json={"id": "msg_test", "type": "message", "role": "assistant",
                              "model": "test-model", "stop_reason": "tool_use", "stop_sequence": None,
                              "usage": {"input_tokens": 10, "output_tokens": 10},
                              "content": [{"type": "tool_use", "id": "tool_test", "name": "submit_result",
                                            "input": {"cards": [], "reason": "Kein Lerninhalt"}}]})
    provider = AnthropicProvider("fake-key-not-a-secret", "test-model")
    await provider.client.close()
    provider.client = AsyncAnthropic(api_key="fake", http_client=httpx.AsyncClient(transport=httpx.MockTransport(respond)))
    result = await provider.ask("Quelle", TEXT_SCHEMA)
    assert result["cards"] == []
    assert requests[0]["tool_choice"] == {"type": "tool", "name": "submit_result"}
    assert requests[0]["tools"][0]["input_schema"] == TEXT_SCHEMA
    await provider.close()


def test_image_encoding_and_invalid_coordinates(tmp_path):
    path = tmp_path / "image.png"
    Image.new("RGB", (2000, 1600), "white").save(path)
    encoded = image_block(path)
    assert encoded["source"]["media_type"] == "image/jpeg"
    assert encoded["source"]["data"]
    with pytest.raises(ValueError):
        validate_boxes([{**box(), "x": 0.99}])
    with pytest.raises(ValueError):
        validate_boxes([{**box(), "w": 0}])
    with pytest.raises(ValueError):
        validate_boxes([{**box(), "answer": ""}])


@pytest.mark.parametrize("reference", ["laut Folie", "gemäß der Folie", "auf dieser Folie", "in der Vorlesung", "laut PDF"])
@pytest.mark.parametrize("field", ["question", "answer"])
def test_source_dependent_card_wording_is_rejected(reference, field):
    card = box()
    card[field] = f"Welche Struktur wird {reference} gezeigt?"
    with pytest.raises(ValueError, match="eigenständig"):
        validate_card(card)
    validate_card({**box(), "evidence": f"Beschriftung {reference}: Dendrit"})
