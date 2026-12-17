import sys
import os
import telebot
import tg_token
import requests

# добавляем путь к папке func, чтобы импорт сработал
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# наши функции из access_log (доступ и логи)
from func.access_log import is_allowed, log_text

# Чтобы ввести tg_token, его нужно сначала создать в папке проекта
# создаем бота
bot = telebot.TeleBot(tg_token.TELEGRAM_TOKEN)

# адрес локальной нейронки
LM_STUDIO_URL = 'http://localhost:1234/v1/chat/completions'

# команда /start
@bot.message_handler(commands=['start'])
def cmd_start(message):
    user_id = message.from_user.id
    
    # пишем в лог что нажали старт
    log_text(f"/start от {user_id}")
    
    # проверяем есть ли юзер в списке
    if not is_allowed(user_id):
        bot.reply_to(message, f"Доступ запрещён. Твой ID: {user_id}")
        return
        
    bot.reply_to(message, "Привет! Напиши мне что-нибудь.")

# ловим все обычные сообщения
@bot.message_handler(func=lambda message: True)
def handle_text(message):
    user_id = message.from_user.id
    user_text = message.text
    
    # сохраняем вопрос в лог
    log_text(f"USER {user_id}: {user_text}")

    # снова проверка доступа
    if not is_allowed(user_id):
        bot.reply_to(message, f"Доступ запрещён. Твой ID: {user_id}")
        return

    try:
        # отправляем текст в lm studio
        response = requests.post(LM_STUDIO_URL, json={
            "messages": [{"role": "user", "content": user_text}],
            "temperature": 0.7,
            "max_tokens": 1000
        }, timeout=30)

        # достаем ответ нейронки
        answer = response.json()['choices'][0]['message']['content']
        
        # пишем ответ в лог
        log_text(f"BOT {user_id}: {answer}")
        
        # отвечаем юзеру в тг
        if not answer or not answer.strip():
            answer = "Извини, нейросеть не дала ответ. Попробуй ещё раз."

        bot.reply_to(message, answer)

    except Exception as e:
        # если нейронка выключена или ошибка
        bot.reply_to(message, f"Ошибка: нейросеть не отвечает. {e}")

# запуск бота
bot.infinity_polling(timeout=30, long_polling_timeout=30)