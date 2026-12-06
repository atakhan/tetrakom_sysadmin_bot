"""Load bot configuration from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(frozen=True)
class Config:
    bot_token: str
    allowed_telegram_ids: frozenset[int]
    ssh_host: str
    ssh_user: str
    ssh_private_key: str
    ssh_port: int
    ssh_connect_timeout: int
    restart_timeout_seconds: float


def _require_str(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise SystemExit(f"Configuration error: {name} is missing or empty")
    return value


def _require_int(name: str, default: str | None = None) -> int:
    raw = os.getenv(name, default if default is not None else "").strip()
    if not raw:
        raise SystemExit(f"Configuration error: {name} is missing or empty")
    try:
        return int(raw)
    except ValueError:
        raise SystemExit(
            f"Configuration error: {name} must be an integer, got {raw!r}"
        ) from None


def load_config() -> Config:
    """Load and validate configuration. Raises SystemExit on invalid config."""
    load_dotenv()

    token = _require_str("BOT_TOKEN")

    ids_raw = _require_str("ALLOWED_TELEGRAM_IDS")
    allowed_ids: set[int] = set()
    for part in ids_raw.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            allowed_ids.add(int(part))
        except ValueError:
            raise SystemExit(
                f"Configuration error: invalid Telegram ID in "
                f"ALLOWED_TELEGRAM_IDS: {part!r}"
            ) from None

    if not allowed_ids:
        raise SystemExit(
            "Configuration error: ALLOWED_TELEGRAM_IDS has no valid IDs"
        )

    ssh_port = _require_int("SSH_PORT", "22")
    if ssh_port <= 0 or ssh_port > 65535:
        raise SystemExit(
            f"Configuration error: SSH_PORT out of range: {ssh_port}"
        )

    ssh_connect_timeout = _require_int("SSH_CONNECT_TIMEOUT", "10")
    if ssh_connect_timeout <= 0:
        raise SystemExit(
            "Configuration error: SSH_CONNECT_TIMEOUT must be positive"
        )

    restart_timeout = _require_int("RESTART_TIMEOUT_SECONDS", "60")
    if restart_timeout <= 0:
        raise SystemExit(
            "Configuration error: RESTART_TIMEOUT_SECONDS must be positive"
        )

    return Config(
        bot_token=token,
        allowed_telegram_ids=frozenset(allowed_ids),
        ssh_host=_require_str("SSH_HOST"),
        ssh_user=_require_str("SSH_USER"),
        ssh_private_key=_require_str("SSH_PRIVATE_KEY"),
        ssh_port=ssh_port,
        ssh_connect_timeout=ssh_connect_timeout,
        restart_timeout_seconds=float(restart_timeout),
    )
