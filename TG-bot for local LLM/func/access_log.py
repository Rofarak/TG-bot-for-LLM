import time

# доступ по списку
ALLOWED_USERS = []  # id пользователей

def is_allowed(user_id, public_access=True):
    # если включён общий доступ — пускаем всех
    if public_access:
        return True
    # иначе проверяем, есть ли юзер в белом списке
    return user_id in ALLOWED_USERS


# логи
def log_text(text):
    # запись в файл bot.log
    with open("bot.log", "a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} - {text}\n")
