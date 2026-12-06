"""Unit tests for /restart_nginx (mock subprocess only, no real SSH)."""

from __future__ import annotations

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock

from bot import ACCESS_DENIED_TEXT, START_TEXT, on_error, restart_nginx_command
from config import Config
from restart import (
    BUSY_TEXT,
    SUCCESS_TEXT,
    TIMEOUT_TEXT,
    NginxRestarter,
    build_ssh_argv,
)


def sample_config(
    *,
    allowed_ids: frozenset[int] = frozenset({42}),
    restart_timeout_seconds: float = 60.0,
) -> Config:
    return Config(
        bot_token="1:TEST_TOKEN_FOR_BUILD_ONLY",
        allowed_telegram_ids=allowed_ids,
        ssh_host="80.87.193.89",
        ssh_user="nginx-bot",
        ssh_private_key="/home/sysadmin/.ssh/nginx_bot_ed25519",
        ssh_port=22,
        ssh_connect_timeout=10,
        restart_timeout_seconds=restart_timeout_seconds,
    )


class FakeProcess:
    def __init__(
        self,
        *,
        returncode: int = 0,
        stderr: bytes = b"",
        delay: float = 0.0,
        already_exited_on_kill: bool = False,
    ) -> None:
        self.returncode: int | None = None
        self._final_returncode = returncode
        self._stderr = stderr
        self._delay = delay
        self._already_exited_on_kill = already_exited_on_kill
        self.killed = False
        self.communicate_finished = False

    async def communicate(self) -> tuple[bytes, bytes]:
        try:
            if self._delay:
                await asyncio.sleep(self._delay)
            return b"", self._stderr
        finally:
            if self.returncode is None:
                self.returncode = self._final_returncode
            self.communicate_finished = True

    def kill(self) -> None:
        if self._already_exited_on_kill or self.returncode is not None:
            raise ProcessLookupError()
        self.killed = True
        self.returncode = -9


class BuildSshArgvTests(unittest.TestCase):
    def test_argv_has_no_remote_command(self) -> None:
        config = sample_config()
        argv = build_ssh_argv(config)

        self.assertEqual(argv[0], "ssh")
        self.assertEqual(argv[-1], "nginx-bot@80.87.193.89")
        self.assertIn("-i", argv)
        self.assertEqual(
            argv[argv.index("-i") + 1],
            "/home/sysadmin/.ssh/nginx_bot_ed25519",
        )
        self.assertIn("BatchMode=yes", argv)
        self.assertIn("IdentitiesOnly=yes", argv)
        self.assertIn("StrictHostKeyChecking=yes", argv)
        self.assertIn("ConnectTimeout=10", argv)

        # Forced-command key: remote command must not be passed.
        self.assertNotIn("sudo", argv)
        self.assertNotIn("/usr/local/sbin/nginx-bot-restart", argv)
        self.assertTrue(
            all("nginx-bot-restart" not in part for part in argv)
        )
        self.assertEqual(
            argv.count("nginx-bot@80.87.193.89"),
            1,
            "user@host must be the final argv item with nothing after it",
        )


class NginxRestarterTests(unittest.IsolatedAsyncioTestCase):
    async def test_success(self) -> None:
        captured: list[tuple] = []

        async def fake_exec(*args: object, **kwargs: object) -> FakeProcess:
            captured.append(args)
            return FakeProcess(returncode=0)

        restarter = NginxRestarter(
            sample_config(), subprocess_exec=fake_exec
        )
        message = await restarter.restart()

        self.assertEqual(message, SUCCESS_TEXT)
        self.assertEqual(captured[0][0], "ssh")
        self.assertEqual(captured[0][-1], "nginx-bot@80.87.193.89")

    async def test_nonzero_exit_code(self) -> None:
        async def fake_exec(*args: object, **kwargs: object) -> FakeProcess:
            return FakeProcess(
                returncode=255,
                stderr=b"Permission denied (publickey).\n",
            )

        restarter = NginxRestarter(
            sample_config(), subprocess_exec=fake_exec
        )
        message = await restarter.restart()

        self.assertTrue(message.startswith("🔴 Не удалось перезапустить Nginx."))
        self.assertIn("Permission denied (publickey).", message)

    async def test_timeout(self) -> None:
        process = FakeProcess(delay=0.2)

        async def fake_exec(*args: object, **kwargs: object) -> FakeProcess:
            return process

        restarter = NginxRestarter(
            sample_config(restart_timeout_seconds=0.05),
            subprocess_exec=fake_exec,
        )
        message = await restarter.restart()

        self.assertEqual(message, TIMEOUT_TEXT)
        self.assertTrue(process.killed)
        self.assertTrue(process.communicate_finished)
        self.assertNotIn("не удалось", message.lower())
        self.assertIn("/status", message)

    async def test_timeout_when_process_already_exited(self) -> None:
        process = FakeProcess(delay=0.2, already_exited_on_kill=True)

        async def fake_exec(*args: object, **kwargs: object) -> FakeProcess:
            return process

        restarter = NginxRestarter(
            sample_config(restart_timeout_seconds=0.05),
            subprocess_exec=fake_exec,
        )
        message = await restarter.restart()

        self.assertEqual(message, TIMEOUT_TEXT)
        self.assertFalse(process.killed)
        self.assertTrue(process.communicate_finished)

    async def test_cancellation_kills_process_and_propagates(self) -> None:
        process = FakeProcess(delay=1.0)
        started = asyncio.Event()

        async def fake_exec(*args: object, **kwargs: object) -> FakeProcess:
            started.set()
            return process

        restarter = NginxRestarter(
            sample_config(restart_timeout_seconds=60.0),
            subprocess_exec=fake_exec,
        )

        task = asyncio.create_task(restarter.restart())
        await started.wait()
        await asyncio.sleep(0)
        task.cancel()

        with self.assertRaises(asyncio.CancelledError):
            await task

        self.assertTrue(process.killed)
        self.assertTrue(process.communicate_finished)
        self.assertFalse(restarter.busy)

    async def test_ssh_start_failure(self) -> None:
        async def fake_exec(*args: object, **kwargs: object) -> FakeProcess:
            raise FileNotFoundError("ssh")

        restarter = NginxRestarter(
            sample_config(), subprocess_exec=fake_exec
        )
        message = await restarter.restart()

        self.assertTrue(message.startswith("🔴 Не удалось перезапустить Nginx."))
        self.assertIn("failed to start ssh", message)
        self.assertIn("FileNotFoundError", message)

    async def test_concurrent_restart_rejected(self) -> None:
        started = asyncio.Event()
        release = asyncio.Event()

        async def fake_exec(*args: object, **kwargs: object) -> FakeProcess:
            started.set()
            await release.wait()
            return FakeProcess(returncode=0)

        restarter = NginxRestarter(
            sample_config(), subprocess_exec=fake_exec
        )

        first = asyncio.create_task(restarter.restart())
        await started.wait()
        second_message = await restarter.restart()
        release.set()
        first_message = await first

        self.assertEqual(second_message, BUSY_TEXT)
        self.assertEqual(first_message, SUCCESS_TEXT)
        self.assertFalse(restarter.busy)


class RestartAllowlistTests(unittest.IsolatedAsyncioTestCase):
    async def test_unauthorized_user_denied(self) -> None:
        config = sample_config(allowed_ids=frozenset({42}))
        restarter = MagicMock()
        restarter.restart = AsyncMock(
            return_value=SUCCESS_TEXT
        )

        update = MagicMock()
        update.effective_user.id = 99
        update.effective_message.reply_text = AsyncMock()

        context = MagicMock()
        context.bot_data = {
            "config": config,
            "nginx_restarter": restarter,
        }

        await restart_nginx_command(update, context)

        update.effective_message.reply_text.assert_awaited_once_with(
            ACCESS_DENIED_TEXT
        )
        restarter.restart.assert_not_awaited()

    async def test_authorized_user_allowed(self) -> None:
        config = sample_config(allowed_ids=frozenset({42}))
        restarter = MagicMock()
        restarter.restart = AsyncMock(return_value=SUCCESS_TEXT)

        update = MagicMock()
        update.effective_user.id = 42
        update.effective_message.reply_text = AsyncMock()

        context = MagicMock()
        context.bot_data = {
            "config": config,
            "nginx_restarter": restarter,
        }

        await restart_nginx_command(update, context)

        restarter.restart.assert_awaited_once()
        update.effective_message.reply_text.assert_awaited_once_with(
            SUCCESS_TEXT
        )


class ApplicationBuildTests(unittest.TestCase):
    def test_build_application_registers_restart(self) -> None:
        from bot import build_application
        from telegram.ext import CommandHandler

        application = build_application(sample_config())
        commands: set[str] = set()
        for handlers in application.handlers.values():
            for handler in handlers:
                if isinstance(handler, CommandHandler):
                    commands.update(handler.commands)

        self.assertEqual(
            commands, {"start", "help", "status", "restart_nginx"}
        )
        self.assertIsInstance(
            application.bot_data["nginx_restarter"], NginxRestarter
        )

    def test_start_text_mentions_existing_commands(self) -> None:
        self.assertIn("/status", START_TEXT)
        self.assertIn("/restart_nginx", START_TEXT)
        self.assertNotIn("следующих итерациях", START_TEXT)


class OnErrorTests(unittest.IsolatedAsyncioTestCase):
    async def test_on_error_logs_exception_traceback(self) -> None:
        context = MagicMock()
        try:
            raise RuntimeError("boom")
        except RuntimeError as exc:
            context.error = exc

        with self.assertLogs("bot", level="ERROR") as logged:
            await on_error(None, context)

        output = "\n".join(logged.output)
        self.assertIn("Unhandled error while processing update", output)
        self.assertIn("RuntimeError: boom", output)
        self.assertIn("Traceback (most recent call last):", output)


if __name__ == "__main__":
    unittest.main()
