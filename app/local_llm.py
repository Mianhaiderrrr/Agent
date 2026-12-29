from __future__ import annotations

from urllib.parse import urlparse
from typing import Any

import requests


class LocalLLMError(RuntimeError):
    """Raised when the configured local model cannot safely answer."""


def _validated_endpoint(config: dict[str, Any]) -> str:
    raw = config.get("llm_base_url", "http://127.0.0.1:11434")
    if not isinstance(raw, str) or len(raw) > 300:
        raise LocalLLMError("Invalid local model endpoint.")
    parsed = urlparse(raw)
    if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise LocalLLMError("Only a loopback HTTP model endpoint is permitted.")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise LocalLLMError("Model endpoint contains unsupported URL components.")
    return raw.rstrip("/")


def generate_local_response(
    message: str,
    config: dict[str, Any],
    *,
    timeout: tuple[float, float] = (3.0, 90.0),
    session: Any = requests,
    history: list[dict[str, str]] | None = None,
) -> str | None:
    """Generate a response exclusively through a loopback Ollama endpoint.

    Disabled/missing model configuration returns None. No cloud fallback exists.
    """
    if not isinstance(config, dict) or config.get("llm_enabled") is not True:
        return None
    if not isinstance(message, str) or not message.strip():
        raise LocalLLMError("A non-empty message is required.")
    if len(message) > 5000:
        raise LocalLLMError("Message exceeds the local model input limit.")

    model = config.get("llm_model")
    if not isinstance(model, str) or not model.strip() or len(model) > 120:
        raise LocalLLMError("No local model name is configured.")

    endpoint = _validated_endpoint(config)
    messages = [{"role": "system", "content": (
        "You are JARVIS, a helpful local desktop assistant. Be accurate, concise, "
        "and transparent about limitations. You may explain and plan actions, but "
        "never claim to have changed files, executed commands, or completed tasks "
        "unless the application confirms it. Ask for human approval before any "
        "external communication, account change, deletion, purchase, or other "
        "meaningful irreversible action."
    )}]
    if history is not None:
        if not isinstance(history, list) or len(history) > 12:
            raise LocalLLMError("Conversation history is invalid.")
        bounded_history = []
        history_chars = 0
        for item in reversed(history):
            if (not isinstance(item, dict)
                    or item.get("role") not in {"user", "assistant"}
                    or not isinstance(item.get("content"), str)
                    or len(item["content"]) > 12000):
                raise LocalLLMError("Conversation history contains an invalid message.")
            content = item["content"]
            if history_chars + len(content) > 20000:
                break
            bounded_history.append({"role": item["role"], "content": content})
            history_chars += len(content)
        messages.extend(reversed(bounded_history))
    messages.append({"role": "user", "content": message.strip()})
    endpoint = _validated_endpoint(config)
    try:
        response = session.post(
            endpoint + "/api/chat",
            json={
                "model": model.strip(),
                "messages": messages,
                "stream": False,
                "options": {"num_predict": 700},
            },
            timeout=timeout,
        )
        response.raise_for_status()
        data = response.json()
    except (requests.RequestException, ValueError, TypeError) as exc:
        raise LocalLLMError("The local Ollama service did not return a valid response.") from exc

    answer = data.get("message", {}).get("content") if isinstance(data, dict) else None
    if not isinstance(answer, str) or not answer.strip():
        raise LocalLLMError("The local model returned an empty response.")
    return answer.strip()[:12000]



def get_local_model_status(
    config: dict[str, Any],
    *,
    timeout: tuple[float, float] = (1.0, 1.0),
    session: Any = requests,
) -> dict[str, Any]:
    """Check that the configured model is installed in the loopback Ollama service."""
    if not isinstance(config, dict) or config.get("llm_enabled") is not True:
        return {"enabled": False, "available": False, "model": None, "reason": "Local AI is disabled."}
    model = config.get("llm_model")
    if not isinstance(model, str) or not model.strip():
        return {"enabled": True, "available": False, "model": None, "reason": "No local model is configured."}
    try:
        endpoint = _validated_endpoint(config)
        response = session.get(endpoint + "/api/tags", timeout=timeout)
        response.raise_for_status()
        data = response.json()
    except (requests.RequestException, LocalLLMError, ValueError, TypeError):
        return {"enabled": True, "available": False, "model": model.strip(), "reason": "Ollama is not responding on the local endpoint."}
    models = data.get("models") if isinstance(data, dict) else None
    if not isinstance(models, list):
        return {"enabled": True, "available": False, "model": model.strip(), "reason": "Ollama returned an invalid model list."}
    installed = {
        item.get("name") or item.get("model")
        for item in models if isinstance(item, dict)
    }
    available = model.strip() in installed
    return {
        "enabled": True,
        "available": available,
        "model": model.strip(),
        "reason": "Local model ready." if available else "Configured model is not installed in Ollama.",
    }
