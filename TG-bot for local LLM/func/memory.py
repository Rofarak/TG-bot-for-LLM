def connect_redis(host="localhost", port=6379):
    # Подключается к RedisDB (горячая память).
    client = redis.Redis(host=host, port=port, decode_responses=True)
    client.ping()
    print("RedisDB подключён")
    return client

def connect_chroma(host="localhost", port=8000,
                   path="./long_term_memory",
                   collection_name="user_memories"):
    # Подключается к ChromaDB (холодная память): Docker HTTP или локально.
    try:
        client = chromadb.HttpClient(host=host, port=port)
        client.heartbeat()
        print("ChromaDB (Docker) подключена")
    except Exception:
        client = chromadb.PersistentClient(path=path)
        print("ChromaDB (локально) подключена")
    collection = client.get_or_create_collection(collection_name)
    return collection

def save_message(redis_client, user_id, role, content,
                 max_history=15, ttl_days=7):
    # Сохраняет сообщение диалога в RedisDB.
    key = f"chat_history:{user_id}"
    message_data = json.dumps({
        "role": role,
        "content": content,
        "timestamp": time.time(),
    })
    redis_client.rpush(key, message_data)
    redis_client.ltrim(key, -max_history, -1)
    redis_client.expire(key, ttl_days * 86400)

def get_history(redis_client, user_id, limit=10):
    # Читает последние сообщения диалога из RedisDB.
    key = f"chat_history:{user_id}"
    messages_data = redis_client.lrange(key, -limit, -1)
    history = []
    for msg_data in messages_data:
        try:
            msg = json.loads(msg_data)
            history.append({
                "role": msg.get("role"),
                "content": msg.get("content"),
            })
        except Exception as e:
            print(f"Ошибка чтения из RedisDB: {e}")
    return history

def get_history_count(redis_client, user_id):
    # Возвращает количество сообщений пользователя в RedisDB.
    key = f"chat_history:{user_id}"
    return redis_client.llen(key)

def clear_history(redis_client, user_id):
    # Удаляет историю диалога пользователя из RedisDB .
    key = f"chat_history:{user_id}"
    redis_client.delete(key)

def get_embedding(text,
                  embed_url="http://localhost:1234/v1/embeddings",
                  model="text-embedding-nomic-embed-text-v1.5"):
    # Получает эмбеддинг текста для сохранения в ChromaDB.
    if not text:
        return None
    try:
        response = requests.post(
            embed_url,
            json={"input": text, "model": model},
            timeout=10,
        )
        if response.status_code == 200:
            return response.json()["data"][0]["embedding"]
    except Exception as e:
        print(f"Ошибка эмбеддинга: {e}")
    return None