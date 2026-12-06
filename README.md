# SysAdmin Bot

Минимальный Telegram-бот для управления перезапуском Nginx на сервере.

Текущая итерация: `/start`, `/help`, `/status` (HTTPS), `/restart_nginx` (SSH с forced command), доступ только для Telegram ID из allowlist.

## Требования

- Python 3.12+
- Токен Telegram-бота от [@BotFather](https://t.me/BotFather)
- Системный OpenSSH-клиент (`ssh`)
- Приватный ключ и запись в `known_hosts` на машине, где запускается бот

## Установка

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Конфигурация

```bash
cp .env.example .env
```

Отредактируйте `.env`:

- `BOT_TOKEN` — токен бота
- `ALLOWED_TELEGRAM_IDS` — разрешённые Telegram ID через запятую
- `SSH_HOST` — хост сервера (например `80.87.193.89`)
- `SSH_USER` — SSH-пользователь (`nginx-bot`)
- `SSH_PRIVATE_KEY` — путь к приватному ключу
- `SSH_PORT` — порт SSH (по умолчанию `22`)
- `SSH_CONNECT_TIMEOUT` — таймаут SSH-подключения в секундах
- `RESTART_TIMEOUT_SECONDS` — общий лимит выполнения перезапуска

Узнать свой Telegram ID можно у [@userinfobot](https://t.me/userinfobot).

### Важно про `/restart_nginx`

На сервере в `authorized_keys` для ключа задана принудительная команда перезапуска Nginx. Бот подключается по SSH **без удалённой команды** — любая успешная аутентификация этим ключом запускает перезапуск. Ключ нельзя использовать для других операций.

## Запуск

```bash
source .venv/bin/activate
python bot.py
```

При отсутствии или некорректной конфигурации бот завершится с понятным сообщением об ошибке.

## Команды

| Команда | Описание |
|---------|----------|
| `/start` | Приветствие и краткое описание |
| `/help` | Список доступных команд |
| `/status` | HTTPS-проверка доступности Nginx (`https://supply.tetrakom-crm-miniapp.ru`, timeout 10 с) |
| `/restart_nginx` | Перезапуск Nginx через SSH (без удалённой команды, timeout 60 с) |

## Тесты

```bash
source .venv/bin/activate
python -m unittest discover -v
```

Тесты используют mock и не выполняют реальный SSH и не обращаются к production.
