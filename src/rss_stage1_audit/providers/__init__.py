"""Build a provider from a short, explicit transport specification."""

import os

from .base import BaseProvider, ImagePaths, ProviderResponse, parse_json_object
from .codex_cli import CodexCLIProvider
from .openai_compat import OpenAICompatProvider

__all__ = [
    "BaseProvider", "ImagePaths", "ProviderResponse", "parse_json_object", "CodexCLIProvider",
    "OpenAICompatProvider", "create_provider",
]


def create_provider(spec: str) -> BaseProvider:
    kind, _, model = spec.partition(":")
    if not model.strip():
        raise ValueError("Expected provider:model")
    if kind == "codex":
        name, _, effort = model.partition(":")
        if not name or ":" in effort:
            raise ValueError("Expected codex:model[:effort]")
        return CodexCLIProvider(name, reasoning_effort=effort or None)
    if kind == "openai":
        return OpenAICompatProvider(model)
    if kind == "ollama":
        base_url = os.getenv("OLLAMA_BASE_URL") or "http://localhost:11434/v1"
        return OpenAICompatProvider(model, base_url=base_url, api_key=os.getenv("OLLAMA_API_KEY", ""))
    raise ValueError(f"Unsupported provider: {kind}")
