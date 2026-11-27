import asyncio
import base64
import io
import json
import re
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import httpx
import jsonschema
from anthropic import APIError, AsyncAnthropic
from PIL import Image

from lucifer3.prompts import SYSTEM


def canonical_model(model, provider):
    if model in ("gpt-luna-6", "gpt-6-luna", "openai/gpt-luna-6", "openai/gpt-6-luna"):
        return "openai/gpt-6-luna" if provider == "openrouter" else "gpt-6-luna"
    return model


def sap_root(url):
    parts = urlsplit(url.rstrip("/"))
    path = parts.path
    for suffix in ("/chat/completions", "/chat/responses", "/responses"):
        if path.endswith(suffix):
            path = path[:-len(suffix)]
            break
    if parts.scheme != "https" and not (parts.scheme == "http" and parts.hostname in ("localhost", "127.0.0.1")):
        raise ValueError("LUCIFER_BASE_URL muss HTTPS verwenden (HTTP nur für lokale Tests).")
    if not parts.netloc or parts.username or parts.password or parts.query or parts.fragment:
        raise ValueError("Keine Zugangsdaten, Query oder Fragmente in LUCIFER_BASE_URL verwenden.")
    if not path.endswith("/openai/v1"):
        raise ValueError("SAP-Proxy erwartet eine OpenAI-kompatible /openai/v1 API-Basis.")
    return urlunsplit((parts.scheme, parts.netloc, path, "", ""))


class OpenAICompatibleProvider:
    """Fresh async implementation of SAP Responses and OpenRouter Chat APIs.

    Explicit endpoints, no automatic provider fallback, no SDK error bodies in
    persisted state, no credentials outside HTTP Authorization. Killable together
    with the worker; asyncio backoff cannot delay process cancellation.
    """
    def __init__(self, config, transport=None):
        self.kind = config["provider"]
        self.model = canonical_model(config["model"], self.kind)
        if not config.get("api_key"):
            name = "LUCIFER_API_KEY" if self.kind == "sap" else "OPENROUTER_API_KEY"
            raise ValueError(f"{name} fehlt. Bitte in Einstellungen → .env eintragen.")
        root = sap_root(config.get("base_url", "")) if self.kind == "sap" else "https://openrouter.ai/api/v1"
        self.endpoint = root + ("/responses" if self.kind == "sap" else "/chat/completions")
        self.retries = config.get("max_retries", 2)
        if not isinstance(self.retries, int) or not 0 <= self.retries <= 10:
            raise ValueError("LUCIFER_MAX_RETRIES muss zwischen 0 und 10 liegen.")
        self.client = httpx.AsyncClient(headers={"Authorization": f"Bearer {config['api_key']}"},
                                        timeout=config.get("timeout", 180), transport=transport,
                                        follow_redirects=False)

    async def ask(self, prompt, schema, images=(), max_tokens=10000):
        if self.kind == "sap":
            content = [{"type": "input_text", "text": prompt}]
        else:
            content = [{"type": "text", "text": prompt}]
        for label, path in images:
            image = image_block(Path(path))["source"]
            url = f"data:{image['media_type']};base64,{image['data']}"
            if self.kind == "sap":
                content.extend([{"type": "input_text", "text": label},
                                {"type": "input_image", "image_url": url, "detail": "high"}])
            else:
                content.extend([{"type": "text", "text": label},
                                {"type": "image_url", "image_url": {"url": url, "detail": "high"}}])
        if self.kind == "sap":
            payload = {"model": self.model, "instructions": SYSTEM,
                       "input": [{"role": "user", "content": content}], "store": False,
                       "max_output_tokens": max(4000, max_tokens * 2),
                       "tools": [{"type": "function", "name": "submit_result",
                                  "description": "Submit the grounded result", "parameters": schema, "strict": True}],
                       "tool_choice": {"type": "function", "name": "submit_result"},
                       "parallel_tool_calls": False}
        else:
            payload = {"model": self.model, "max_tokens": max(4000, max_tokens * 2),
                       "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": content}],
                       "response_format": {"type": "json_schema", "json_schema": {
                           "name": "submit_result", "strict": True, "schema": schema}},
                       "provider": {"require_parameters": True}}
        response = None
        for attempt in range(self.retries + 1):
            try:
                response = await self.client.post(self.endpoint, json=payload)
            except httpx.TransportError:
                if attempt == self.retries:
                    raise ValueError("Modell-Verbindung fehlgeschlagen oder Zeitlimit erreicht; explizit erneut versuchen.") from None
            else:
                if response.is_success:
                    break
                if response.status_code not in (408, 429, 500, 502, 503, 504) or attempt == self.retries:
                    raise ValueError(f"{self.kind}: HTTP {response.status_code}. Modell-ID, Zugang, Kontingent und Endpunkt prüfen.")
            await asyncio.sleep(min(8, 0.5 * 2 ** attempt))
        data = response.json()
        if self.kind == "sap":
            if data.get("status") != "completed":
                raise ValueError("SAP-Modellantwort unvollständig/abgelehnt; keine Ergebnisse übernommen.")
            calls = [item for item in data.get("output", []) if item.get("type") == "function_call"]
            if len(calls) != 1 or calls[0].get("name") != "submit_result":
                raise ValueError("SAP-Modell lieferte nicht exakt einen erwarteten Tool-Aufruf.")
            result = json.loads(calls[0]["arguments"])
        else:
            choices = data.get("choices", [])
            if len(choices) != 1 or choices[0].get("finish_reason") != "stop":
                raise ValueError("OpenRouter-Modellantwort unvollständig/abgelehnt; keine Ergebnisse übernommen.")
            result = json.loads(choices[0]["message"]["content"])
        jsonschema.validate(result, schema)
        return result

    async def close(self):
        await self.client.aclose()


def create_provider(config):
    provider = config.get("provider", "anthropic")
    if provider == "anthropic":
        return AnthropicProvider(config["api_key"], config["model"])
    if provider in ("sap", "openrouter"):
        return OpenAICompatibleProvider(config)
    raise ValueError("Unbekannter Modellanbieter")


def image_block(path: Path):
    with Image.open(path) as original:
        im = original.convert("RGB")
        im.thumbnail((1568, 1568))
        buffer = io.BytesIO()
        im.save(buffer, format="JPEG", quality=90)
    return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                        "data": base64.b64encode(buffer.getvalue()).decode()}}


class AnthropicProvider:
    def __init__(self, api_key, model):
        if not api_key:
            raise ValueError("ANTHROPIC_API_KEY fehlt. Bitte in Einstellungen → .env eintragen.")
        self.model = model
        self.client = AsyncAnthropic(api_key=api_key, timeout=120.0, max_retries=2)

    async def ask(self, prompt, schema, images=(), max_tokens=10000):
        content = [{"type": "text", "text": prompt}]
        for label, path in images:
            content.append({"type": "text", "text": label})
            content.append(image_block(Path(path)))
        if len(images) > 90:
            raise ValueError("Zu viele Bilder auf einer Folie; bitte die PDF aufteilen.")
        try:
            response = await self.client.messages.create(
                model=self.model, max_tokens=max_tokens, temperature=0,
                system=SYSTEM,
                tools=[{"name": "submit_result", "description": "Submit the grounded result",
                        "input_schema": schema}],
                tool_choice={"type": "tool", "name": "submit_result"},
                messages=[{"role": "user", "content": content}],
            )
        except APIError as exc:
            status = getattr(exc, "status_code", "Verbindungsfehler")
            raise ValueError(f"Anthropic: {status}. Zugang, Modell, Kontingent und Verbindung prüfen.") from None
        if response.stop_reason == "max_tokens":
            raise ValueError("Modellantwort abgeschnitten. Folie erneut versuchen oder PDF aufteilen.")
        for block in response.content:
            if block.type == "tool_use" and block.name == "submit_result":
                jsonschema.validate(block.input, schema)
                return block.input
        raise ValueError("Das Modell hat kein gültiges strukturiertes Ergebnis geliefert.")

    async def close(self):
        await self.client.close()


def validate_card(card, require_question=True):
    for field in (("question", "answer", "evidence") if require_question else ("answer", "evidence")):
        if not isinstance(card.get(field), str) or not card[field].strip():
            raise ValueError(f"Karte ohne {field}")
    question = card.get("question", "") if require_question else ""
    if re.search(r"\{\{c\d+::", question + card["answer"], re.I):
        raise ValueError("Cloze-Karten sind nicht erlaubt")
    if re.search(r"\b(?:laut|gemäß|auf|in|aus|nach)\s+(?:(?:der|dieser|dem|diesem|den)\s+)?"
                 r"(?:Folie[n]?|PDF|Vorlesung|Präsentation)\b", question + "\n" + card["answer"], re.I):
        raise ValueError("Fragen und Antworten müssen eigenständig sein, ohne Verweis auf Folie/PDF/Vorlesung.")


def validate_boxes(boxes):
    for box in boxes:
        validate_card(box, require_question=False)
        for key in ("x", "y", "w", "h"):
            value = box.get(key)
            if not isinstance(value, (int, float)) or not 0 <= value <= 1:
                raise ValueError("Ungültige Boxkoordinaten")
        if box["w"] <= 0 or box["h"] <= 0 or box["x"] + box["w"] > 1.001 or box["y"] + box["h"] > 1.001:
            raise ValueError("Box außerhalb des Bildes oder ohne Fläche")
