from dataclasses import dataclass
import time
import uuid

from redis.exceptions import RedisError, WatchError


SLIDING_WINDOW_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window_ms = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local member = ARGV[4]

local window_start = now - window_ms
redis.call("ZREMRANGEBYSCORE", key, 0, window_start)

local count = redis.call("ZCARD", key)
if count < limit then
    redis.call("ZADD", key, now, member)
    redis.call("PEXPIRE", key, window_ms + 1000)
    return {1, count + 1}
end

return {0, count}
"""


@dataclass(frozen=True)
class RateLimitDecision:
    allowed: bool
    count: int


class RedisSlidingWindowRateLimiter:
    def __init__(
        self,
        redis_client,
        key_prefix: str,
        limit_per_window: int,
        window_seconds: int,
        fail_open: bool = False,
    ) -> None:
        self.redis_client = redis_client
        self.key_prefix = key_prefix
        self.limit_per_window = limit_per_window
        self.window_seconds = window_seconds
        self.fail_open = fail_open

    def allow(self, bucket: str = "global", now_ms: int | None = None) -> RateLimitDecision:
        now_ms = now_ms or int(time.time() * 1000)
        key = f"{self.key_prefix}:{bucket}"
        member = f"{now_ms}:{uuid.uuid4().hex}"
        window_ms = self.window_seconds * 1000

        try:
            allowed, count = self.redis_client.eval(
                SLIDING_WINDOW_LUA,
                1,
                key,
                now_ms,
                window_ms,
                self.limit_per_window,
                member,
            )
            return RateLimitDecision(bool(int(allowed)), int(count))
        except RedisError:
            # Fallback for environments without Lua support (for example some fake Redis backends).
            try:
                return self._allow_with_watch(key=key, now_ms=now_ms, member=member, window_ms=window_ms)
            except RedisError:
                return RateLimitDecision(self.fail_open, -1)

    def _allow_with_watch(self, key: str, now_ms: int, member: str, window_ms: int) -> RateLimitDecision:
        window_start = now_ms - window_ms

        while True:
            try:
                with self.redis_client.pipeline() as pipe:
                    pipe.watch(key)
                    pipe.zremrangebyscore(key, 0, window_start)
                    count = pipe.zcard(key)

                    if count >= self.limit_per_window:
                        pipe.unwatch()
                        return RateLimitDecision(False, int(count))

                    pipe.multi()
                    pipe.zadd(key, {member: now_ms})
                    pipe.pexpire(key, window_ms + 1000)
                    pipe.execute()
                    return RateLimitDecision(True, int(count) + 1)
            except WatchError:
                continue
