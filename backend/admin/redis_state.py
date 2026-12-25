"""Administrator state in Redis, for more than one backend replica."""

from secrets import token_hex

from backend.admin.sessions import LOGIN_ATTEMPTS, LOGIN_WINDOW_SECONDS, MAX_SESSIONS, SESSION_SECONDS

RECORD_ATTEMPT = """
local clock = redis.call('TIME')
local now = tonumber(clock[1]) * 1000000 + tonumber(clock[2])
local window = tonumber(ARGV[1])
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now - window * 1000000)
if redis.call('ZCARD', KEYS[1]) >= tonumber(ARGV[2]) then return 0 end
redis.call('ZADD', KEYS[1], now, ARGV[3])
redis.call('EXPIRE', KEYS[1], window)
return 1
"""

CREATE_SESSION = """
local clock = redis.call('TIME')
local now = tonumber(clock[1]) * 1000000 + tonumber(clock[2])
local ttl = tonumber(ARGV[1])
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now - ttl * 1000000)
redis.call('ZREM', KEYS[1], KEYS[3])
redis.call('DEL', KEYS[3])
local overflow = redis.call('ZCARD', KEYS[1]) - tonumber(ARGV[2])
if overflow >= 0 then
    for _, key in ipairs(redis.call('ZRANGE', KEYS[1], 0, overflow)) do
        redis.call('DEL', key)
        redis.call('ZREM', KEYS[1], key)
    end
end
redis.call('SET', KEYS[2], '1', 'EX', ttl)
redis.call('ZADD', KEYS[1], now, KEYS[2])
redis.call('EXPIRE', KEYS[1], ttl)
"""


class RedisAdminState:
    """Shared state for replicas connected to the same Redis primary."""

    sessions_key = "fraudops:admin:sessions"
    attempts_key = "fraudops:admin:login-attempts"

    def __init__(self, client):
        self.client = client
        self.record = client.register_script(RECORD_ATTEMPT)
        self.store = client.register_script(CREATE_SESSION)

    @staticmethod
    def session_key(digest):
        return f"fraudops:admin:session:{digest.hex()}"

    def record_attempt(self):
        return bool(self.record(keys=[self.attempts_key], args=[LOGIN_WINDOW_SECONDS, LOGIN_ATTEMPTS, token_hex(16)]))

    def contains(self, digest):
        return bool(self.client.exists(self.session_key(digest)))

    def create(self, digest, prior):
        self.store(keys=[self.sessions_key, self.session_key(digest), self.session_key(prior)],
                   args=[SESSION_SECONDS, MAX_SESSIONS])

    def revoke(self, digest):
        key = self.session_key(digest)
        with self.client.pipeline() as transaction:
            transaction.delete(key).zrem(self.sessions_key, key).execute()
