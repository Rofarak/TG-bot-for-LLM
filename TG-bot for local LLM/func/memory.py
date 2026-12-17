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
        print("✅ ChromaDB (Docker) подключена")
    except Exception:
        client = chromadb.PersistentClient(path=path)
        print("✅ ChromaDB (локально) подключена")
    collection = client.get_or_create_collection(collection_name)
    return collection