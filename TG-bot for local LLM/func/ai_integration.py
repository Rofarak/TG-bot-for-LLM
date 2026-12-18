import time
import requests

from func.access_log import is_allowed, log_text
from func.memory import (
    build_context,
    build_messages,
    save_dialogue,
    log_exchange,
)


def safe_reply(bot, message, text, retries=3, delay=2):
    """Отправка в Telegram с ретраями при сетевых обрывах."""
    for attempt in range(1, retries + 1):
        try:
            return bot.reply_to(message, text)
        except Exception as e:
            log_text(f"TG SEND ERROR (attempt {attempt}/{retries}): {e}")
            if attempt < retries:
                time.sleep(delay)
    return None


def handle_text(message, bot, lm_studio_url,
                redis_client, memory_collection,
                log_text=log_text, is_allowed=is_allowed):
    user_id = message.from_user.id
    user_text = message.text

    log_text(f"USER {user_id}: {user_text}")

    if not is_allowed(user_id):
        safe_reply(bot, message, f"Доступ запрещён. Твой ID: {user_id}")
        return

    start_time = time.time()

    # запрос к LLM
    try:
        history, context = build_context(
            redis_client, memory_collection, user_id, user_text
        )
        messages = build_messages(history, context, user_text)

        response = requests.post(lm_studio_url, json={
            "messages": messages,
            "temperature": 0.7,
            "max_tokens": 1000
        }, timeout=60)
        response.raise_for_status()

        answer = response.json()['choices'][0]['message']['content']
        if not answer or not answer.strip():
            answer = "Ошибка: Пустой ответ от LLM"

    except Exception as e:
        log_text(f"LLM ERROR {user_id}: {e}")
        safe_reply(bot, message, f"Ошибка: нейросеть не отвечает. {e}")
        return

    # 2. Сохранение в память
    try:
        save_dialogue(redis_client, memory_collection,
                      user_id, user_text, answer)
    except Exception as e:
        log_text(f"MEMORY SAVE ERROR {user_id}: {e}")

    # 3. Логирование
    duration_ms = (time.time() - start_time) * 1000
    log_exchange(user_id, user_text, answer, duration_ms)
    log_text(f"BOT {user_id}: {answer}")

    # 4. Отправка пользователю
    safe_reply(bot, message, answer)