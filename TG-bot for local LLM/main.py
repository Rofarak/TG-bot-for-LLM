import sys
import os
import telebot
import tg_token
import requests
import logging

from telebot.types import BotCommand

from func.ai_integration import handle_text
from func.access_log import is_allowed, log_text
from func.memory import (
    connect_redis,
    connect_chroma,
    get_history_count,
    get_history,
    get_all_memories,
    clear_history,
    delete_all_memories,
)

# Режим доступа к боту:
# True  — общий доступ (отвечает всем пользователям)
# False — белый список (отвечает только ID из ALLOWED_USERS в access_log.py)
PUBLIC_ACCESS = True

def check_access(user_id):
    return is_allowed(user_id, PUBLIC_ACCESS)

# Чтобы ввести tg_token, его нужно сначала создать в папке проекта
# создаем бота
bot = telebot.TeleBot(tg_token.TELEGRAM_TOKEN)

# адрес локальной нейронки
LM_STUDIO_URL = 'http://localhost:1234/v1/chat/completions'

redis_client = connect_redis()
memory_collection = connect_chroma()

# Mеню команд
def set_commands():
    commands = [
        BotCommand('help', 'описание продукта и команд'),
        BotCommand('stats', 'статистика памяти'),
        BotCommand('hot', 'горячая память (Redis)'),
        BotCommand('cold', 'холодная память (ChromaDB)'),
        BotCommand('clear', 'очистить память'),
    ]
    bot.set_my_commands(commands)

# /help 
@bot.message_handler(commands=['help'])
def cmd_help(message):
    user_id = message.from_user.id
    log_text(f"/help от {user_id}")

    if not check_access(user_id):
        bot.reply_to(message, f"Доступ запрещён. Твой ID: {user_id}")
        return

    text = (
        "🤖 eBot — ИИ-чатбот с памятью\n\n"
        "Я запоминаю важные факты о тебе и историю диалога.\n\n"
        "Доступные команды:\n"
        "/help - это сообщение\n"
        "/stats - статистика памяти\n"
        "/hot - горячая память (последние сообщения)\n"
        "/cold - холодная память (сохранённые факты)\n"
        "/clear - очистить всю память"
    )
    bot.reply_to(message, text)

# /stats
@bot.message_handler(commands=['stats'])
def cmd_stats(message):
    user_id = message.from_user.id
    log_text(f"/stats от {user_id}")

    if not check_access(user_id):
        bot.reply_to(message, f"Доступ запрещён. Твой ID: {user_id}")
        return

    hot_count = get_history_count(redis_client, user_id)
    cold_facts = get_all_memories(memory_collection, user_id)
    cold_count = len(cold_facts)

    text = (
        "Статистика памяти\n\n"
        f"Горячая память (Redis): {hot_count} сообщений\n"
        f"Холодная память (ChromaDB): {cold_count} фактов"
    )
    bot.reply_to(message, text)

# /hot
@bot.message_handler(commands=['hot'])
def cmd_hot(message):
    user_id = message.from_user.id
    log_text(f"/hot от {user_id}")

    if not check_access(user_id):
        bot.reply_to(message, f"Доступ запрещён. Твой ID: {user_id}")
        return

    history = get_history(redis_client, user_id, limit=15)
    if not history:
        bot.reply_to(message, "Горячая память пуста.")
        return

    lines = ["Горячая память (последние сообщения):\n"]
    for msg in history:
        role = "👤" if msg["role"] == "user" else "🤖"
        content = msg["content"][:300].replace("\n", " ")
        lines.append(f"{role} {content}")

    bot.reply_to(message, "\n".join(lines))

# /cold
@bot.message_handler(commands=['cold'])
def cmd_cold(message):
    user_id = message.from_user.id
    log_text(f"/cold от {user_id}")

    if not check_access(user_id):
        bot.reply_to(message, f"Доступ запрещён. Твой ID: {user_id}")
        return

    facts = get_all_memories(memory_collection, user_id)
    if not facts:
        bot.reply_to(message, "Холодная память пуста.")
        return

    lines = ["Холодная память (сохранённые факты):\n"]
    for i, fact in enumerate(facts, 1):
        lines.append(f"{i}. {fact}")

    bot.reply_to(message, "\n".join(lines))

# /clear
@bot.message_handler(commands=['clear'])
def cmd_clear(message):
    user_id = message.from_user.id
    log_text(f"/clear от {user_id}")

    if not check_access(user_id):
        bot.reply_to(message, f"Доступ запрещён. Твой ID: {user_id}")
        return

    clear_history(redis_client, user_id)
    delete_all_memories(memory_collection, user_id)

    bot.reply_to(
        message,
        "Память очищена:\n"
        "• Горячая память — удалена\n"
        "• Холодная память — удалена"
    )

# Обработчик сообщений ИИ
@bot.message_handler(func=lambda message: True)
def _handle_text_wrapper(message):
    handle_text(
        message, bot, LM_STUDIO_URL,
        redis_client, memory_collection,
        log_text, check_access
    )

# запуск бота
logging.getLogger("TeleBot").setLevel(logging.CRITICAL)

set_commands()
print("Бот Запущен")
bot.infinity_polling(timeout=60, long_polling_timeout=60)