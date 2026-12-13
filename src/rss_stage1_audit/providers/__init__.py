"""Build a provider from a short, explicit transport specification."""

import os

from .base import BaseProvider, ImagePaths, ProviderResponse, parse_json_object
from .claude_cli import ClaudeCLIProvider
from .codex_cli import CodexCLIProvider
from .gemini_cli import GeminiCLIProvider
from .openai_compat import OpenAICompatProvider

__all__ = [
    "BaseProvider", "ImagePaths", "ProviderResponse", "parse_json_object",
    "ClaudeCLIProvider", "CodexCLIProvider", "GeminiCLIProvider",
    "OpenAICompatProvider", "create_provider",
]


def create_provider(spec: str) -> BaseProvider:
    cleaned = spec.strip()
    if cleaned == "claude":
        return ClaudeCLIProvider()
    if cleaned == "gemini":
        return GeminiCLIProvider()
    kind, sep, model = cleaned.partition(":")
    if not sep or not model.strip():
        raise ValueError("Expected provider:model")
    model = model.strip()
    if kind == "codex":
        name, _, effort = model.partition(":")
        if not name or ":" in effort:
            raise ValueError("Expected codex:model[:effort]")
        return CodexCLIProvider(name, reasoning_effort=effort or None)
    if kind == "claude":
        return ClaudeCLIProvider(model)
    if kind == "gemini":
        return GeminiCLIProvider(model)
    if kind == "openai":
        return OpenAICompatProvider(model)
    if kind == "ollama":
        base_url = os.getenv("OLLAMA_BASE_URL") or "http://localhost:11434/v1"
        return OpenAICompatProvider(model, base_url=base_url, api_key=os.getenv("OLLAMA_API_KEY", ""))
    raise ValueError(f"Unsupported provider: {kind}")
