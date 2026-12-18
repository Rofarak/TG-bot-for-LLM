import requests

from func.access_log import is_allowed, log_text


def handle_text(message, bot, lm_studio_url, log_text, is_allowed):
    user_id = message.from_user.id
    user_text = message.text

    log_text(f"USER {user_id}: {user_text}")

    if not is_allowed(user_id):
        bot.reply_to(message, f"Доступ запрещён. Твой ID: {user_id}")
        return

    try:
        response = requests.post(lm_studio_url, json={
            "messages": [{"role": "user", "content": user_text}],
            "temperature": 0.7,
            "max_tokens": 1000
        }, timeout=30)

        answer = response.json()['choices'][0]['message']['content']
        log_text(f"BOT {user_id}: {answer}")

        if not answer or not answer.strip():
            answer = "Ошибка: Пустой ответ от LLM"

        bot.reply_to(message, answer)

    except Exception as e:
        bot.reply_to(message, f"Ошибка: нейросеть не отвечает. {e}")
