"""Headless Gemini CLI transport with prompts on standard input."""

import logging
import shutil
import subprocess
import time

from ..protocol import ExecutionMode
from .base import BaseProvider, ImagePaths, ProviderResponse

logger = logging.getLogger(__name__)


class GeminiCLIProvider(BaseProvider):
    execution_mode = ExecutionMode.REMOTE_NO_TOOLS

    def __init__(
        self, model: str = "gemini-2.5-pro", timeout: float = 960.0, max_retries: int = 2,
    ) -> None:
        self.model = model
        self.timeout = timeout
        self.max_retries = max(0, max_retries)
        self._warned_images = False

    def complete(self, prompt: str, image_paths: ImagePaths = ()) -> ProviderResponse:
        if image_paths and not self._warned_images:
            self._warned_images = True
            logger.warning(
                "GeminiCLIProvider runs in stdin text mode; %d image(s) were not delivered.",
                len(image_paths),
            )
        gemini_bin = shutil.which("gemini") or "gemini"
        args = [gemini_bin, "--model", self.model, "-p", ""]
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
                    "`gemini` CLI not found on PATH. Install Gemini CLI or choose another provider."
                ) from exc
            except subprocess.CalledProcessError as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    time.sleep(2.0 * (attempt + 1))
        assert last_exc is not None
        raise last_exc
