import telebot
import tg_token

bot = telebot.TeleBot(tg_token.TELEGRAM_TOKEN)

@bot.message_handler(commands=['start'])
def cmd_start(message):
    user_id = message.from_user.id
    
    bot.reply_to(message,
        f"Привет, это меню бота \n"
         f"Пока здесь ничего нет, но это только начало.\n"
        f"Скоро здесь появтся команды для управления ботом\n"
    )

while True:
    try:
        bot.infinity_polling(timeout=30, long_polling_timeout=30)
    except Exception as e:
        print(f"Ошибка соединения: {e}")
        print("Переподключение через 5 секунд...")
        time.sleep(5)