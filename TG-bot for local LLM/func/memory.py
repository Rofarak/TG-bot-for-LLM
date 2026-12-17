def connect_redis(host="localhost", port=6379):
    # Подключается к RedisDB (горячая память).
    client = redis.Redis(host=host, port=port, decode_responses=True)
    client.ping()
    print("RedisDB подключён")
    return client