"""Restart Nginx via forced-command SSH key (no remote command argument)."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Coroutine
from typing import Any

from config import Config

logger = logging.getLogger(__name__)

SUCCESS_TEXT = "🟢 Команда перезапуска Nginx выполнена успешно."
BUSY_TEXT = "🟡 Перезапуск Nginx уже выполняется. Дождитесь завершения."
FAILURE_PREFIX = "🔴 Не удалось перезапустить Nginx.\nПричина: "
TIMEOUT_TEXT = (
    "🟡 Время ожидания перезапуска Nginx истекло.\n"
    "Результат операции неизвестен.\n"
    "Проверьте состояние через /status, прежде чем повторять команду."
)


SubprocessFactory = Callable[..., Coroutine[Any, Any, asyncio.subprocess.Process]]


def build_ssh_argv(config: Config) -> list[str]:
    """Build OpenSSH argv. Must not include a remote command."""
    return [
        "ssh",
        "-i",
        config.ssh_private_key,
        "-p",
        str(config.ssh_port),
        "-o",
        "BatchMode=yes",
        "-o",
        "IdentitiesOnly=yes",
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        f"ConnectTimeout={config.ssh_connect_timeout}",
        f"{config.ssh_user}@{config.ssh_host}",
    ]


def _short_stderr(stderr: bytes) -> str:
    text = stderr.decode("utf-8", errors="replace").strip()
    if not text:
        return ""
    # Never echo private key material; keep reason short.
    first_line = text.splitlines()[0].strip()
    return first_line[:160]


class NginxRestarter:
    """Runs at most one SSH restart at a time."""

    def __init__(
        self,
        config: Config,
        *,
        subprocess_exec: SubprocessFactory | None = None,
    ) -> None:
        self._config = config
        self._busy = False
        self._subprocess_exec = (
            subprocess_exec or asyncio.create_subprocess_exec
        )

    @property
    def busy(self) -> bool:
        return self._busy

    async def restart(self) -> str:
        if self._busy:
            return BUSY_TEXT

        self._busy = True
        try:
            return await self._run_ssh()
        finally:
            self._busy = False

    async def _run_ssh(self) -> str:
        argv = build_ssh_argv(self._config)
        logger.info(
            "Starting nginx restart via SSH (user=%s host=%s port=%s)",
            self._config.ssh_user,
            self._config.ssh_host,
            self._config.ssh_port,
        )

        try:
            process = await self._subprocess_exec(
                *argv,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except OSError as exc:
            logger.error("Failed to start ssh process: %s", type(exc).__name__)
            return f"{FAILURE_PREFIX}failed to start ssh ({type(exc).__name__})"

        communicate_task = asyncio.create_task(process.communicate())
        try:
            _stdout, stderr = await asyncio.wait_for(
                asyncio.shield(communicate_task),
                timeout=self._config.restart_timeout_seconds,
            )
        except asyncio.TimeoutError:
            logger.warning(
                "SSH nginx restart timed out; operation result is unknown"
            )
            try:
                process.kill()
            except ProcessLookupError:
                # Process already exited between timeout and kill.
                pass
            try:
                await communicate_task
            except Exception:
                logger.exception(
                    "Error while finishing timed-out ssh communicate task"
                )
            return TIMEOUT_TEXT
        except asyncio.CancelledError:
            logger.info("SSH nginx restart cancelled; stopping local ssh process")
            try:
                process.kill()
            except ProcessLookupError:
                pass
            try:
                await communicate_task
            except Exception:
                logger.exception(
                    "Error while finishing cancelled ssh communicate task"
                )
            raise

        if process.returncode == 0:
            logger.info("SSH nginx restart finished successfully")
            return SUCCESS_TEXT

        reason = _short_stderr(stderr)
        if not reason:
            reason = f"ssh exit code {process.returncode}"
        logger.error(
            "SSH nginx restart failed (exit_code=%s)", process.returncode
        )
        return f"{FAILURE_PREFIX}{reason}"
