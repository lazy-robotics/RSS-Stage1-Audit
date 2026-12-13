"""Ephemeral Codex CLI transport with prompts on standard input."""

import subprocess
import time
from pathlib import Path

from ..protocol import ExecutionMode
from .base import BaseProvider, ImagePaths, ProviderResponse


class CodexCLIProvider(BaseProvider):
    execution_mode = ExecutionMode.REMOTE_NO_TOOLS

    def __init__(
        self, model: str, reasoning_effort: str | None = None,
        timeout: float = 960.0, max_retries: int = 2,
    ):
        self.model = model
        self.reasoning_effort = reasoning_effort
        self.timeout = timeout
        self.max_retries = max(0, max_retries)

    def complete(self, prompt: str, image_paths: ImagePaths = ()) -> ProviderResponse:
        args = [
            "codex", "exec", "--ephemeral", "--skip-git-repo-check", "-s", "read-only",
            "-m", self.model, "-c", 'web_search="disabled"', "-c", "features.shell_tool=false",
        ]
        if self.reasoning_effort:
            args.extend(["-c", f'model_reasoning_effort="{self.reasoning_effort}"'])
        for path in image_paths:
            args.extend(["-i", str(Path(path))])
        last_exc: subprocess.CalledProcessError | None = None
        for attempt in range(self.max_retries + 1):
            try:
                result = subprocess.run(
                    [*args, "-"], input=prompt, capture_output=True, encoding="utf-8",
                    timeout=self.timeout, check=True,
                )
                return ProviderResponse(result.stdout, self.model, self.execution_mode, bool(image_paths))
            except subprocess.CalledProcessError as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    time.sleep(2.0 * (attempt + 1))
        assert last_exc is not None
        raise last_exc
