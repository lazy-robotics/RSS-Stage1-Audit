"""Provider transport contract and strict response parsing."""

import json
from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Never

from ..protocol import ExecutionMode

ImagePaths = Sequence[str | Path]


@dataclass(frozen=True)
class ProviderResponse:
    raw_text: str
    model: str
    execution_mode: ExecutionMode
    images_delivered: bool


class BaseProvider(ABC):
    model: str
    execution_mode: ExecutionMode

    @abstractmethod
    def complete(self, prompt: str, image_paths: ImagePaths = ()) -> ProviderResponse:
        """Submit a single prompt and return the unmodified assistant response."""


def _reject_constant(token: str) -> Never:
    raise ValueError(f"Invalid JSON constant: {token}")


def parse_json_object(raw_text: str) -> dict[str, Any]:
    if not isinstance(raw_text, str) or not raw_text.strip():
        raise ValueError("Empty model response")
    value = json.loads(raw_text, parse_constant=_reject_constant)
    if not isinstance(value, dict) or not value:
        raise ValueError("Expected one non-empty JSON object")
    return value
