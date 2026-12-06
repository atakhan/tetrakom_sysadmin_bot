"""Unit tests for /status check logic (no production network calls)."""

from __future__ import annotations

import unittest

import httpx

from config import Config
from status import check_nginx_status


def sample_config() -> Config:
    return Config(
        bot_token="1:TEST_TOKEN_FOR_BUILD_ONLY",
        allowed_telegram_ids=frozenset({1}),
        ssh_host="80.87.193.89",
        ssh_user="nginx-bot",
        ssh_private_key="/home/sysadmin/.ssh/nginx_bot_ed25519",
        ssh_port=22,
        ssh_connect_timeout=10,
        restart_timeout_seconds=60.0,
    )


class StatusCheckTests(unittest.IsolatedAsyncioTestCase):
    async def test_http_200_available(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, text="ok")

        message = await check_nginx_status(
            transport=httpx.MockTransport(handler)
        )
        self.assertEqual(message, "🟢 Nginx доступен\nHTTP: 200")

    async def test_http_502_responds(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(502, text="bad gateway")

        message = await check_nginx_status(
            transport=httpx.MockTransport(handler)
        )
        self.assertEqual(message, "🟡 Nginx отвечает\nHTTP: 502")

    async def test_timeout_unavailable(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.TimeoutException("timed out", request=request)

        message = await check_nginx_status(
            transport=httpx.MockTransport(handler)
        )
        self.assertEqual(message, "🔴 Nginx недоступен\nПричина: timeout")

    async def test_connection_error_unavailable(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("Connection refused", request=request)

        message = await check_nginx_status(
            transport=httpx.MockTransport(handler)
        )
        self.assertEqual(
            message, "🔴 Nginx недоступен\nПричина: connection error"
        )


class ApplicationBuildTests(unittest.TestCase):
    def test_build_application_registers_status(self) -> None:
        from bot import build_application

        config = sample_config()
        application = build_application(config)
        self.assertIsNotNone(application)
        self.assertEqual(application.bot_data["config"], config)

        from telegram.ext import CommandHandler

        commands: set[str] = set()
        for handlers in application.handlers.values():
            for handler in handlers:
                if isinstance(handler, CommandHandler):
                    commands.update(handler.commands)

        self.assertEqual(
            commands, {"start", "help", "status", "restart_nginx"}
        )


if __name__ == "__main__":
    unittest.main()
