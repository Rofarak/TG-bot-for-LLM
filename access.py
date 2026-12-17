# список тех, кому можно пользоваться ботом
ALLOWED_USERS = {
    111111111,  # пока тестовый ID, потом впишем наши
}

# проверяет, можно ли пустить человека
def is_allowed(user_id: int) -> bool:
    return user_id in ALLOWED_USERS