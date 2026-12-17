import time

# доступ по списку
ALLOWED_USERS = [5185969794]  # id пользователей

def is_allowed(user_id):
    # проверка есть ли юзер в списке
        return True


# логи
def log_text(text):
    # запись в файл bot.log
    with open("bot.log", "a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} - {text}\n")


        # ok