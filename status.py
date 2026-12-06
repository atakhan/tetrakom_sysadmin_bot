"""HTTPS availability check for Nginx (no SSH, no remote actions)."""

from __future__ import annotations

import httpx

STATUS_CHECK_URL = "https://supply.tetrakom-crm-miniapp.ru"
STATUS_TIMEOUT_SECONDS = 10.0


def _short_reason(exc: BaseException) -> str:
    if isinstance(exc, httpx.TimeoutException):
        return "timeout"
    if isinstance(exc, httpx.ConnectError):
        return "connection error"
    message = str(exc).strip()
    if not message:
        return type(exc).__name__
    return message[:120]


async def check_nginx_status(
    *,
    url: str = STATUS_CHECK_URL,
    timeout: float = STATUS_TIMEOUT_SECONDS,
    transport: httpx.BaseTransport | httpx.AsyncBaseTransport | None = None,
) -> str:
    """GET url and return a short Telegram-ready status message."""
    client_kwargs: dict[str, object] = {
        "timeout": timeout,
        "follow_redirects": True,
    }
    if transport is not None:
        client_kwargs["transport"] = transport

    try:
        async with httpx.AsyncClient(**client_kwargs) as client:
            response = await client.get(url)
    except httpx.TimeoutException:
        return "🔴 Nginx недоступен\nПричина: timeout"
    except httpx.RequestError as exc:
        return f"🔴 Nginx недоступен\nПричина: {_short_reason(exc)}"

    if response.is_success:
        return f"🟢 Nginx доступен\nHTTP: {response.status_code}"
    return f"🟡 Nginx отвечает\nHTTP: {response.status_code}"
