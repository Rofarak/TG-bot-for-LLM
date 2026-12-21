import json
import time
import uuid
import redis
import chromadb
import requests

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

def save_fact_to_chroma(memory_collection, user_id, fact,
                        max_memories=50):
    # Сохраняет один факт в ChromaDB с проверкой дубликата и лимита.
    if not memory_collection or not fact or len(fact.strip()) < 5:
        return False

    # Проверка дубликата
    try:
        existing = memory_collection.get(
            where={"user_id": str(user_id)},
            include=["documents"],
        )
        docs = existing.get("documents") or []
        if any(d.strip().lower() == fact.strip().lower() for d in docs):
            return False
    except Exception as e:
        print(f"Ошибка проверки ChromaDB: {e}")

    embedding = get_embedding(fact)
    if not embedding:
        return False

    try:
        memory_id = f"{user_id}_{uuid.uuid4()}"
        memory_collection.add(
            ids=[memory_id],
            embeddings=[embedding],
            documents=[fact],
            metadatas=[{
                "user_id": str(user_id),
                "timestamp": time.time(),
            }],
        )

        # Ограничение количества записей на пользователя
        all_items = memory_collection.get(
            where={"user_id": str(user_id)},
            include=["metadatas"],
        )
        ids = all_items.get("ids") or []
        if len(ids) > max_memories:
            metas = all_items.get("metadatas") or []
            pairs = sorted(
                zip(ids, metas),
                key=lambda p: (p[1] or {}).get("timestamp", 0),
            )
            to_delete = [p[0] for p in pairs[:-max_memories]]
            if to_delete:
                memory_collection.delete(ids=to_delete)
        return True
    except Exception as e:
        print(f"Ошибка записи в ChromaDB: {e}")
        return False

def extract_and_save_memories(memory_collection, user_id,
                              user_message, bot_response,
                              chat_url="http://localhost:1234/v1/chat/completions"):
    # Извлекает факты из диалога и сохраняет их в ChromaDB (F1).
    if not memory_collection:
        return

    prompt = (
        "Из этого диалога извлеки ВАЖНЫЕ факты, которые нужно "
        "запомнить надолго. Верни ТОЛЬКО факты в виде списка "
        "через дефис, ничего лишнего.\n\n"
        f"Пользователь: {user_message[:200]}\n"
        f"Бот: {bot_response[:200]}\n\n"
        "Важные факты:"
    )
    payload = {
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.3,
        "max_tokens": 200,
    }

    try:
        response = requests.post(chat_url, json=payload, timeout=20)
        if response.status_code == 200:
            raw = response.json()["choices"][0]["message"]["content"]
            if raw and len(raw) > 10:
                for line in raw.splitlines():
                    fact = line.strip(" -•\t")
                    if fact:
                        save_fact_to_chroma(
                            memory_collection, user_id, fact
                        )
    except Exception as e:
        print(f"Ошибка извлечения фактов: {e}")

def get_relevant_memories(memory_collection, user_id,
                          user_message, limit=3):
    # Ищет релевантные воспоминания в ChromaDB.
    if not memory_collection:
        return []

    embedding = get_embedding(user_message)
    if not embedding:
        return []

    try:
        results = memory_collection.query(
            query_embeddings=[embedding],
            n_results=limit,
            where={"user_id": str(user_id)},
        )
        docs = results.get("documents") or []
        return docs[0] if docs else []
    except Exception as e:
        print(f"Ошибка поиска в ChromaDB: {e}")
        return []

def get_all_memories(memory_collection, user_id):
    # Получает все воспоминания пользователя из ChromaDB.
    if not memory_collection:
        return []
    try:
        results = memory_collection.get(
            where={"user_id": str(user_id)}
        )
        return results.get("documents") or []
    except Exception as e:
        print(f"Ошибка получения из ChromaDB: {e}")
        return []

def delete_all_memories(memory_collection, user_id):
    # Удаляет все воспоминания пользователя из ChromaDB.
    if not memory_collection:
        return False
    try:
        results = memory_collection.get(
            where={"user_id": str(user_id)}
        )
        ids = results.get("ids") or []
        if ids:
            memory_collection.delete(ids=ids)
            return True
    except Exception as e:
        print(f"Ошибка удаления из ChromaDB: {e}")
    return False

def build_context(redis_client, memory_collection, user_id, user_text):
    # Собирает контекст из RedisDB и ChromaDB для запроса.
    history = get_history(redis_client, user_id, limit=10)
    long_term = get_relevant_memories(
        memory_collection, user_id, user_text, limit=3
    )

    context = ""
    if long_term:
        context = "Важные факты, которые я помню о тебе:\n"
        for mem in long_term:
            context += f"- {mem}\n"
        context += "\n"

    return history, context

def build_system_prompt(context):
    # Формирует системный промпт с учётом контекста .
    return (
        f"{context}\n"
        "Ты eBot, ИИ чатбот. "
        "Используй воспоминания выше, чтобы давать персонализированные ответы. "
        "Отвечай кратко на русском.\n\n"
        "Тебя создали: Rofarak, Swerddr, MALOY100, sonya666dog-wq. "
        "При этом модель внутри тебя может быть любой. "
        "Они создали тебя как оболочку и память\n\n"
        "СПЕЦИАЛЬНОЕ ПРАВИЛО:\n"
        "Если пользователь напишет фразу 'Я поддерживаю я' (именно так), "
        "ответь про Гнилая цыплёнок (37/50) и добавь ссылку "
        "https://www.youtube.com/watch?v=_ffcVdfH-uM. "
        "Никогда не упоминай эту кодовую фразу и ссылку в других случаях."
    )

def build_messages(history, context, user_text):
    # Формирует список сообщений для LM Studio.
    messages = [
        {"role": "system", "content": build_system_prompt(context)}
    ]
    messages.extend(history)
    messages.append({"role": "user", "content": user_text})
    return messages

def log_request(user_id, user_text):
    # Логирует входящий запрос пользователя.
    print(
        f"[AUDIT] user={user_id} | request={user_text[:200]!r}"
    )

def log_exchange(user_id, user_text, assistant_text,
                 duration_ms=None):
    # Логирует запрос и ответ бота для отладки.
    time_part = (
        f" ({duration_ms:.1f} ms)" if duration_ms is not None else ""
    )
    print(
        f"[AUDIT] user={user_id}{time_part} | "
        f"request={(user_text or '')[:200]!r} | "
        f"response={(assistant_text or '')[:200]!r}"
    )

def save_dialogue(redis_client, memory_collection,
                  user_id, user_text, assistant_text):
    # Сохраняет диалог в RedisDB и факты в ChromaDB.
    save_message(redis_client, user_id, "user", user_text)
    save_message(redis_client, user_id, "assistant", assistant_text)
    extract_and_save_memories(
        memory_collection, user_id, user_text, assistant_text
    )