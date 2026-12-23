import time
import requests
import json

from func.access_log import is_allowed, log_text
from func.memory import (
    build_context,
    build_messages,
    save_dialogue,
    log_exchange,
)

# Выбор режима работы при запуске бота (main.py при этом не трогаем)
print("Выберите режим работы:")
print("1 - Локальная нейросеть (Bionic / LM Studio)")
print("2 - Через API (облако)")
_mode = input("Ваш выбор (1 или 2): ").strip()

if _mode == "2":
    CUSTOM_API_KEY = input("Введите API-ключ: ").strip()
    CUSTOM_API_URL = (
        input("Введите URL API (Enter — стандартный OpenAI): ").strip()
        or "https://" + "api." + "openai.com" + "/v1/chat/completions"

    )
    CUSTOM_MODEL_NAME = (
        input("Введите модель (Enter — gpt-4o-mini): ").strip()
        or "gpt-4o-mini"
    )
else:
    CUSTOM_API_KEY = ""
    CUSTOM_API_URL = ""
    CUSTOM_MODEL_NAME = "google/gemma-4-e4b"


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

def stream_llm(messages, target_url, headers, model):
    """Генератор текстовых чанков от LLM (SSE)."""
    payload = {
        "model": model,
        "messages": messages,
        "temperature": 0.7,
        "max_tokens": 1000,
        "stream": True,
    }
    with requests.post(target_url, json=payload, headers=headers,
                       stream=True, timeout=60) as response:
        response.raise_for_status()
        for line in response.iter_lines(decode_unicode=True):
            if not line or not line.startswith("data:"):
                continue
            data = line[len("data:"):].strip()
            if data == "[DONE]":
                break
            try:
                chunk = json.loads(data)
                delta = chunk["choices"][0]["delta"].get("content")
                if delta:
                    yield delta
            except (json.JSONDecodeError, KeyError, IndexError):
                continue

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

    # Выбираем адрес и ключ в зависимости от выбранного режима
    target_url = CUSTOM_API_URL if _mode == "2" else lm_studio_url
    headers = {"Content-Type": "application/json"}
    if _mode == "2" and CUSTOM_API_KEY:
        headers["Authorization"] = f"Bearer {CUSTOM_API_KEY}"

    # запрос к LLM (потоково)
    try:
        history, context = build_context(
            redis_client, memory_collection, user_id, user_text
        )
        messages = build_messages(history, context, user_text)

        placeholder = bot.send_message(message.chat.id, "⏳ Генерирую ответ…")
        chat_id, msg_id = placeholder.chat.id, placeholder.message_id

        answer = ""
        last_edit = 0.0
        for delta in stream_llm(messages, target_url, headers, CUSTOM_MODEL_NAME):
            answer += delta
            now = time.time()
            if now - last_edit >= 1.0 and len(answer) <= 4096:
                try:
                    bot.edit_message_text(chat_id=chat_id, message_id=msg_id,
                                          text=answer + " ▌")
                    last_edit = now
                except Exception:
                    pass

        if answer.strip():
            bot.edit_message_text(chat_id=chat_id, message_id=msg_id, text=answer)
        else:
            answer = "Ошибка: Пустой ответ от LLM"
            bot.edit_message_text(chat_id=chat_id, message_id=msg_id, text=answer)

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
