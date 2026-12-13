"""Headless Claude Code CLI transport with prompts on standard input."""

import logging
import shutil
import subprocess
import time

from ..protocol import ExecutionMode
from .base import BaseProvider, ImagePaths, ProviderResponse

logger = logging.getLogger(__name__)


class ClaudeCLIProvider(BaseProvider):
    execution_mode = ExecutionMode.REMOTE_NO_TOOLS

    def __init__(
        self, model: str = "sonnet", timeout: float = 960.0, max_retries: int = 2,
    ) -> None:
        self.model = model
        self.timeout = timeout
        self.max_retries = max(0, max_retries)
        self._warned_images = False

    def complete(self, prompt: str, image_paths: ImagePaths = ()) -> ProviderResponse:
        if image_paths and not self._warned_images:
            self._warned_images = True
            logger.warning(
                "ClaudeCLIProvider runs in stdin text mode with --tools ''; %d image(s) were not delivered.",
                len(image_paths),
            )
        claude_bin = shutil.which("claude") or "claude"
        args = [
            claude_bin, "-p", "--model", self.model, "--tools", "", "--output-format", "text",
        ]
        last_exc: subprocess.CalledProcessError | None = None
        for attempt in range(self.max_retries + 1):
            try:
                result = subprocess.run(
                    args,
                    input=prompt,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=self.timeout,
                    check=True,
                )
                if result.returncode != 0:
                    raise subprocess.CalledProcessError(
                        result.returncode, args, output=result.stdout, stderr=result.stderr,
                    )
                return ProviderResponse(result.stdout, self.model, self.execution_mode, False)
            except FileNotFoundError as exc:
                raise RuntimeError(
                    "`claude` CLI not found on PATH. Install Claude Code CLI or choose another provider."
                ) from exc
            except subprocess.CalledProcessError as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    time.sleep(2.0 * (attempt + 1))
        assert last_exc is not None
        raise last_exc
