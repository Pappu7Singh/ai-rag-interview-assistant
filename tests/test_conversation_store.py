"""Tests for Redis conversation history commands without a Redis server."""

from uuid import uuid4

import pytest

from app.schemas.chat import ConversationMessage
from app.services.conversation_store import RedisConversationStore


class FakePipeline:
    def __init__(self, redis) -> None:
        self.redis = redis
        self.commands = []

    def rpush(self, key, *values):
        self.commands.append(("rpush", key, values))
        return self

    def ltrim(self, key, start, end):
        self.commands.append(("ltrim", key, start, end))
        return self

    def expire(self, key, seconds):
        self.commands.append(("expire", key, seconds))
        return self

    async def execute(self):
        for command in self.commands:
            if command[0] == "rpush":
                _, key, values = command
                self.redis.values.setdefault(key, []).extend(values)
            elif command[0] == "ltrim":
                _, key, start, end = command
                values = self.redis.values[key]
                normalized_end = len(values) + end if end < 0 else end
                self.redis.values[key] = values[start : normalized_end + 1]
            elif command[0] == "expire":
                self.redis.ttls[command[1]] = command[2]


class FakeRedis:
    def __init__(self) -> None:
        self.values = {}
        self.ttls = {}

    async def lrange(self, key, start, end):
        return self.values.get(key, [])[start:]

    def pipeline(self, transaction=True):
        assert transaction
        return FakePipeline(self)


@pytest.mark.asyncio
async def test_redis_store_reads_messages_and_appends_turn_with_ttl() -> None:
    redis = FakeRedis()
    store = RedisConversationStore(redis, max_messages=4, ttl_seconds=3600)
    conversation_id = uuid4()

    await store.append_turn(conversation_id, "First question", "First answer")
    history = await store.get_history(conversation_id)

    assert history == [
        ConversationMessage(role="user", content="First question"),
        ConversationMessage(role="assistant", content="First answer"),
    ]
    assert redis.ttls[f"conversation:{conversation_id}:messages"] == 3600
