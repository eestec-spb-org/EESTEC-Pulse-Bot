# Tag All telegram bot (aiogram 3.x)

Бот отмечает участников группы сериями эмодзи-ссылок (`tg://user?id=...`).

## Важно о Bot API

В Bot API **нет метода получить полный список участников чата**. Бот ведёт кэш участников:

- добавляет пользователей при их сообщениях и событиях вступления/обновления статуса;
- удаляет при выходе/кике;
- хранит кэш на диске (`data/members.json`).

## Переменные окружения (`.env`)

```env
ALL_TG_BOT_TELEGRAM_TOKEN=<bot_token>
ALL_TG_BOT_EMOJI_LIMIT=20
ALL_TG_BOT_LOGGER_LEVEL=INFO

    LOGGER_LEVEL ∈ {CRITICAL, ERROR, WARNING, INFO, DEBUG}

    EMOJI_LIMIT ≥ 1
```

Запуск

```
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
python main.py
```

Docker

```
docker build -t tag-all-bot .
docker run -d --name tag-all-bot \
  -v "$(realpath .)/.env:/app/.env:ro" \
  -v "$(realpath .)/logs:/app/logs" \
  -v "$(realpath .)/data:/app/data" \
  tag-all-bot
```

Команды/триггеры

    /start

    @all или Где все? (любые варианты регистра, ?/!)

Требуются права администратора у инициатора. Работает только в группах/супергруппах.
