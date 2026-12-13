"""Chat completions using only the standard library."""

import base64
import json
import mimetypes
import os
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from ..protocol import ExecutionMode
from .base import BaseProvider, ImagePaths, ProviderResponse


def _image_url(path: Path) -> str:
    mime = mimetypes.guess_type(path.name)[0]
    if not mime or not mime.startswith("image/"):
        raise ValueError(f"Unknown image type: {path.name}")
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{data}"


class OpenAICompatProvider(BaseProvider):
    def __init__(
        self, model: str, base_url: str | None = None,
        api_key: str | None = None, timeout: float = 960.0,
    ):
        self.model = model
        self.base_url = (base_url or os.getenv("OPENAI_BASE_URL") or
                         "https://api.openai.com/v1").rstrip("/")
        self.timeout = timeout
        host = urlsplit(self.base_url).hostname
        local = host in {"localhost", "127.0.0.1", "::1"}
        self.execution_mode = ExecutionMode.LOCAL_OFFLINE if local else ExecutionMode.REMOTE_NO_TOOLS
        if api_key is None and not local:
            env = "GEMINI_API_KEY" if host == "generativelanguage.googleapis.com" else "OPENAI_API_KEY"
            api_key = os.getenv(env)
        self.api_key = api_key

    def complete(self, prompt: str, image_paths: ImagePaths = ()) -> ProviderResponse:
        content: str | list[dict] = prompt
        if image_paths:
            content = [{"type": "text", "text": prompt}]
            for path in image_paths:
                content.append({"type": "image_url", "image_url": {"url": _image_url(Path(path))}})
        payload = {"model": self.model, "messages": [{"role": "user", "content": content}]}
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = Request(
            f"{self.base_url}/chat/completions", data=json.dumps(payload).encode(), headers=headers,
        )
        with urlopen(request, timeout=self.timeout) as response:
            raw = json.load(response)["choices"][0]["message"]["content"]
        if not isinstance(raw, str):
            raise ValueError("Missing assistant text")
        return ProviderResponse(raw, self.model, self.execution_mode, bool(image_paths))
