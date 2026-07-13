"""Constrained local Codex CLI execution for analysis and copywriting."""

from __future__ import annotations

import asyncio
import os
import shutil
import tempfile
from pathlib import Path

from core.constants import DATA_DIR


class LocalCodexError(RuntimeError):
    pass


class LocalCodex:
    def __init__(self):
        self._semaphore = asyncio.Semaphore(1)
        self.workspace = Path(DATA_DIR) / "codex-advertising"

    def status(self) -> dict[str, object]:
        executable = shutil.which("codex")
        return {
            "available": bool(executable),
            "executable": executable,
            "mode": "local_subscription",
            "api_key_required": False,
        }

    async def run(self, prompt: str, *, timeout: float = 180.0) -> str:
        executable = shutil.which("codex")
        if not executable:
            raise LocalCodexError("Codex CLI is not installed or not available on PATH")
        cleaned = str(prompt or "").strip()
        if not cleaned:
            raise LocalCodexError("Prompt is empty")
        if len(cleaned) > 60_000:
            raise LocalCodexError("Prompt is too large")
        self.workspace.mkdir(parents=True, exist_ok=True)

        async with self._semaphore:
            fd, output_name = tempfile.mkstemp(prefix="advardiya-", suffix=".txt", dir=self.workspace)
            os.close(fd)
            output_path = Path(output_name)
            command = [
                executable,
                "exec",
                "--sandbox",
                "read-only",
                "--ephemeral",
                "--ignore-user-config",
                "--ignore-rules",
                "--skip-git-repo-check",
                "--color",
                "never",
                "--output-last-message",
                str(output_path),
                "-C",
                str(self.workspace),
                "-",
            ]
            try:
                process = await asyncio.create_subprocess_exec(
                    *command,
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                try:
                    stdout, stderr = await asyncio.wait_for(
                        process.communicate(cleaned.encode("utf-8")),
                        timeout=timeout,
                    )
                except asyncio.TimeoutError as exc:
                    process.kill()
                    await process.communicate()
                    raise LocalCodexError("Local Codex timed out") from exc
                if process.returncode != 0:
                    detail = stderr.decode("utf-8", errors="replace").strip()
                    if not detail:
                        detail = stdout.decode("utf-8", errors="replace").strip()
                    raise LocalCodexError(detail[-2000:] or "Local Codex failed")
                result = output_path.read_text(encoding="utf-8", errors="replace").strip()
                if not result:
                    raise LocalCodexError("Local Codex returned an empty response")
                return result[:40_000]
            finally:
                output_path.unlink(missing_ok=True)


_local_codex = LocalCodex()


def get_local_codex() -> LocalCodex:
    return _local_codex
