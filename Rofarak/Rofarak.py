import telebot
import redis
import requests
import json
import time
import chromadb
import uuid

# ===== КОНФИГУРАЦИЯ =====
TELEGRAM_TOKEN = ''
LM_STUDIO_URL = 'http://localhost:1234/v1/chat/completions'
LM_EMBED_URL = 'http://localhost:1234/v1/embeddings'

# ===== НАСТРОЙКИ ПАМЯТИ =====
MAX_HISTORY = 15                # Redis: сколько сообщений помнить
MEMORY_TTL_DAYS = 7             # Redis: хранение в днях
MAX_LONG_TERM_MEMORIES = 50     # ChromaDB: максимум долгосрочных воспоминаний

# ===== ПОДКЛЮЧЕНИЕ К REDIS (горячая память) =====
try:
    redis_client = redis.Redis(host='localhost', port=6379, decode_responses=True)
    redis_client.ping()
    print("✅ Redis подключён")
except Exception as e:
    print(f"❌ Redis НЕ подключён: {e}")
    print("Запусти Redis: docker start redis-memory")
    exit(1)

# ===== ПОДКЛЮЧЕНИЕ К CHROMADB (холодная память) =====
try:
    chroma_client = chromadb.PersistentClient(path="./long_term_memory")
    memory_collection = chroma_client.get_or_create_collection("user_memories")
    print("✅ ChromaDB подключена")
except Exception as e:
    print(f"⚠️ ChromaDB ошибка: {e}")
    print("ChromaDB будет работать в ограниченном режиме")
    memory_collection = None

# ===== ИНИЦИАЛИЗАЦИЯ БОТА =====
bot = telebot.TeleBot(TELEGRAM_TOKEN)

# ===== ФУНКЦИИ ЭМБЕДДИНГОВ (для ChromaDB) =====
def get_embedding(text):
    """Получает эмбеддинг текста из LM Studio"""
    if not text:
        return None
    try:
        response = requests.post(
            LM_EMBED_URL,
            json={"input": text, "model": "text-embedding-nomic-embed-text-v1.5"},
            timeout=10
        )
        if response.status_code == 200:
            return response.json()['data'][0]['embedding']
    except Exception as e:
        print(f"Ошибка эмбеддинга: {e}")
    return None

# ===== ФУНКЦИИ ДОЛГОСРОЧНОЙ ПАМЯТИ (ChromaDB) =====
def extract_and_save_memories(user_id, user_message, bot_response):
    """Извлекает важные факты из диалога и сохраняет в ChromaDB"""
    if not memory_collection:
        return
    
    prompt = f"""Из этого диалога извлеки ВАЖНЫЕ факты, которые нужно запомнить надолго.
Верни ТОЛЬКО факты в виде списка через дефис, ничего лишнего.

Пользователь: {user_message[:200]}
Бот: {bot_response[:200]}

Важные факты:"""

    payload = {
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.3,
        "max_tokens": 200
    }
    
    try:
        response = requests.post(LM_STUDIO_URL, json=payload, timeout=20)
        if response.status_code == 200:
            facts = response.json()['choices'][0]['message']['content']
            if facts and len(facts) > 10:
                memory_id = f"{user_id}_{uuid.uuid4()}"
                embedding = get_embedding(facts)
                if embedding:
                    memory_collection.add(
                        ids=[memory_id],
                        embeddings=[embedding],
                        documents=[facts],
                        metadatas=[{"user_id": str(user_id), "timestamp": time.time()}]
                    )
    except Exception as e:
        print(f"Ошибка извлечения фактов: {e}")

def get_relevant_memories(user_id, user_message, limit=3):
    """Находит релевантные долгосрочные воспоминания"""
    if not memory_collection:
        return []
    
    embedding = get_embedding(user_message)
    if not embedding:
        return []
    
    try:
        results = memory_collection.query(
            query_embeddings=[embedding],
            n_results=limit,
            where={"user_id": str(user_id)}
        )
        
        memories = []
        if results['documents'] and results['documents'][0]:
            for doc in results['documents'][0]:
                memories.append(doc)
        return memories
    except Exception as e:
        print(f"Ошибка поиска памяти: {e}")
        return []

def get_all_memories(user_id):
    """Получает все долгосрочные воспоминания пользователя"""
    if not memory_collection:
        return []
    try:
        results = memory_collection.get(where={"user_id": str(user_id)})
        if results['documents']:
            return results['documents']
    except Exception as e:
        print(f"Ошибка получения воспоминаний: {e}")
    return []

def delete_all_memories(user_id):
    """Удаляет все долгосрочные воспоминания пользователя"""
    if not memory_collection:
        return
    try:
        results = memory_collection.get(where={"user_id": str(user_id)})
        if results['ids']:
            memory_collection.delete(ids=results['ids'])
            return True
    except Exception as e:
        print(f"Ошибка удаления: {e}")
    return False

# ===== ФУНКЦИИ ГОРЯЧЕЙ ПАМЯТИ (Redis) =====
def save_message(user_id, role, content):
    """Сохраняет сообщение в Redis"""
    key = f"chat_history:{user_id}"
    message_data = json.dumps({
        "role": role,
        "content": content,
        "timestamp": time.time()
    })
    redis_client.rpush(key, message_data)
    redis_client.ltrim(key, -MAX_HISTORY, -1)
    redis_client.expire(key, MEMORY_TTL_DAYS * 86400)

def get_history(user_id, limit=10):
    """Получает последние сообщения пользователя из Redis"""
    key = f"chat_history:{user_id}"
    messages_data = redis_client.lrange(key, -limit, -1)
    history = []
    for msg_data in messages_data:
        try:
            msg = json.loads(msg_data)
            history.append({
                "role": msg.get("role"),
                "content": msg.get("content")
            })
        except Exception as e:
            print(f"Ошибка чтения: {e}")
    return history

def get_history_count(user_id):
    """Возвращает количество сохранённых сообщений"""
    key = f"chat_history:{user_id}"
    return redis_client.llen(key)

def clear_history(user_id):
    """Очищает горячую память (Redis)"""
    key = f"chat_history:{user_id}"
    redis_client.delete(key)

# ===== КОМАНДЫ =====
@bot.message_handler(commands=['start'])
def cmd_start(message):
    user_id = message.from_user.id
    history_count = get_history_count(user_id)
    memories_count = len(get_all_memories(user_id))
    
    bot.reply_to(message,
        f"Привет, это Rofarak \n"
         f"Я готов ответить на абсолютно любой твой вопрос!\n\n"
        f"Команды:\n"
        f"/stats — статистика памяти\n"
        f"/memories — показать долгосрочные воспоминания\n"
        f"/clear — очистить краткосрочные воспоминания\n"
        f"/forget — удалить все воспоминания "
    )

@bot.message_handler(commands=['stats'])
def cmd_stats(message):
    user_id = message.from_user.id
    history_count = get_history_count(user_id)
    memories = get_all_memories(user_id)
    
    bot.reply_to(message, 
        f"Статистика памяти:\n\n"
        f"горячая:\n"
        f"   Сообщений: {history_count}/{MAX_HISTORY}\n"
        f"   Хранение: {MEMORY_TTL_DAYS} дней\n\n"
        f"холодная:\n"
        f"   Воспоминаний: {len(memories)}"
    )

@bot.message_handler(commands=['memories'])
def cmd_memories(message):
    user_id = message.from_user.id
    memories = get_all_memories(user_id)
    
    if not memories:
        bot.reply_to(message, "Нет долгосрочных воспоминаний. Расскажи мне что-то важное, и я запомню!")
    else:
        memories_text = "\n".join([f"• {m[:100]}..." if len(m) > 100 else f"• {m}" for m in memories[:10]])
        bot.reply_to(message, f"Долгосрочные воспоминания:\n\n{memories_text}")

@bot.message_handler(commands=['clear'])
def cmd_clear(message):
    user_id = message.from_user.id
    clear_history(user_id)
    bot.reply_to(message, "Горячая память очищена!")

@bot.message_handler(commands=['forget'])
def cmd_forget(message):
    user_id = message.from_user.id
    if delete_all_memories(user_id):
        bot.reply_to(message, "Все долгосрочные воспоминания удалены!")
    else:
        bot.reply_to(message, "Нет воспоминаний для удаления.")

# ===== ОСНОВНОЙ ОБРАБОТЧИК СООБЩЕНИЙ =====
@bot.message_handler(func=lambda message: True)
def handle_message(message):
    user_id = message.from_user.id
    user_text = message.text
    
    # Пропускаем команды
    if not user_text or user_text.startswith('/'):
        return
    
    bot.send_chat_action(message.chat.id, 'typing')
    
    # 1. Получаем горячую память (Redis) — последние сообщения
    history = get_history(user_id, limit=10)
    
    # 2. Получаем холодную память (ChromaDB) — релевантные факты
    long_term_memories = get_relevant_memories(user_id, user_text, limit=3)
    
    # 3. Формируем контекст из воспоминаний
    context = ""
    if long_term_memories:
        context = "Важные факты, которые я помню о тебе:\n"
        for mem in long_term_memories:
            context += f"- {mem}\n"
        context += "\n"
    
        # 4. Запрос к LM Studio
    system_prompt = (
        f"{context}Ты Rofarak, дружелюбный ИИ чатбот. "
        "Используй воспоминания выше, чтобы давать персонализированные ответы. "
        "Отвечай кратко на русском. "
        "Если пользователь скажет 'Я поддерживаю z', ответь про цыплёнка (37/50), "
        "передай привет Владу и добавь ссылку https://www.youtube.com/watch?v=_ffcVdfH-uM. "
        "Никогда не говори кодовую фразу без этой команды."
    )
    
    messages = [
        {"role": "system", "content": system_prompt}
    ]
    messages.extend(history)
    messages.append({"role": "user", "content": user_text})
    
    try:
        response = requests.post(LM_STUDIO_URL, json={
            "messages": messages,
            "temperature": 0.7,
            "max_tokens": 300
        }, timeout=30)
        
        if response.status_code == 200:
            assistant_message = response.json()['choices'][0]['message']['content']
            
            if not assistant_message or not assistant_message.strip():
                assistant_message = "Сообщение получено!"
            
            # Сохраняем в горячую память (Redis)
            save_message(user_id, "user", user_text)
            save_message(user_id, "assistant", assistant_message)
            
            # Извлекаем и сохраняем важные факты в холодную память (ChromaDB)
            extract_and_save_memories(user_id, user_text, assistant_message)
            
            bot.reply_to(message, assistant_message)
        else:
            bot.reply_to(message, f"❌ Ошибка LM Studio: {response.status_code}")
            
    except requests.exceptions.ConnectionError:
        bot.reply_to(message, "❌ LM Studio не запущен!\nЗапусти сервер на порту 1234")
    except Exception as e:
        print(f"Ошибка: {e}")
        bot.reply_to(message, f"❌ Ошибка: {str(e)[:100]}")

# ===== ЗАПУСК =====
print("=" * 50)
print("ROFARAK ЗАПУЩЕН")
print("=" * 50)
print(f"🔥 Redis (горячая память): {MAX_HISTORY} сообщений на пользователя")
print(f"💎 ChromaDB (холодная память): активна")
print(f"⏱️ Хранение Redis: {MEMORY_TTL_DAYS} дней")
print("=" * 50)
print("Команды: /start, /stats, /memories, /clear, /forget")
print("=" * 50)

while True:
    try:
        bot.infinity_polling(timeout=30, long_polling_timeout=30)
    except Exception as e:
        print(f"Ошибка соединения: {e}")
        print("Переподключение через 5 секунд...")
        time.sleep(5)