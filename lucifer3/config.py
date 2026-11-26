import os
import sys
from pathlib import Path

from dotenv import dotenv_values

DEFAULT_MODEL = "gpt-6-luna"
DEFAULT_PROVIDER = "sap"
MODELS = {"sap": DEFAULT_MODEL, "openrouter": "openai/gpt-6-luna", "anthropic": "claude-opus-4-6"}


def home() -> Path:
    default = Path.home() / "Library/Application Support/Lucifer3"
    if sys.platform != "darwin":
        default = Path.home() / ".local/share/Lucifer3"
    path = Path(os.environ.get("LUCIFER3_HOME", default)).expanduser()
    path.mkdir(parents=True, exist_ok=True)
    return path


def credentials(provider=None) -> dict:
    # Read afresh for each operation; adding/changing .env needs no restart.
    values = {}
    if not getattr(sys, "frozen", False):
        values.update(dotenv_values(Path(__file__).resolve().parent.parent / ".env"))
    values.update(dotenv_values(home() / ".env"))
    values.update(os.environ)
    provider = provider or values.get("LUCIFER_PROVIDER") or DEFAULT_PROVIDER
    if provider not in MODELS:
        raise ValueError("LUCIFER_PROVIDER muss sap, openrouter oder anthropic sein")
    if provider == "sap":
        key = values.get("LUCIFER_API_KEY") or ""
        model = values.get("LUCIFER_MODEL") or MODELS[provider]
        base = values.get("LUCIFER_BASE_URL") or ""
    elif provider == "openrouter":
        key = values.get("OPENROUTER_API_KEY") or ""
        model = values.get("OPENROUTER_MODEL") or MODELS[provider]
        base = "https://openrouter.ai/api/v1"
    else:
        key = values.get("ANTHROPIC_API_KEY") or ""
        model = values.get("ANTHROPIC_MODEL") or MODELS[provider]
        base = ""
    return {"provider": provider, "api_key": key, "model": model, "base_url": base,
            "timeout": float(values.get("LUCIFER_TIMEOUT_SECONDS") or 180),
            "max_retries": int(values.get("LUCIFER_MAX_RETRIES") or 2)}
