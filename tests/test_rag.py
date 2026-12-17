"""Tests for custom retrieval, prompt construction, and multi-turn RAG."""

from uuid import uuid4

import pytest

from app.schemas.chat import ConversationMessage, RetrievedChunk
from app.services.rag import ConversationalRAGService


class FakeConversationStore:
    def __init__(self) -> None:
        self.messages: list[ConversationMessage] = []
        self.saved_turns: list[tuple[str, str]] = []

    async def get_history(self, conversation_id):
        return list(self.messages)

    async def append_turn(self, conversation_id, user_message, assistant_message):
        self.saved_turns.append((user_message, assistant_message))
        self.messages.extend(
            [
                ConversationMessage(role="user", content=user_message),
                ConversationMessage(role="assistant", content=assistant_message),
            ]
        )


class FakeEmbedder:
    def __init__(self) -> None:
        self.queries: list[str] = []

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        self.queries.extend(texts)
        return [[0.1, 0.2, 0.3]]


class FakeRetriever:
    def __init__(self, chunks: list[RetrievedChunk]) -> None:
        self.chunks = chunks
        self.vectors: list[list[float]] = []
        self.limits: list[int] = []

    async def search(self, query_vector: list[float], limit: int):
        self.vectors.append(query_vector)
        self.limits.append(limit)
        return self.chunks


class FakeAnswerGenerator:
    def __init__(self, answers: list[str]) -> None:
        self.answers = answers
        self.prompts: list[list[dict[str, str]]] = []

    async def generate_answer(self, messages: list[dict[str, str]]) -> str:
        self.prompts.append(messages)
        return self.answers[len(self.prompts) - 1]


def make_service(
    conversations: FakeConversationStore | None = None,
    answers: list[str] | None = None,
):
    conversation_store = conversations or FakeConversationStore()
    embedder = FakeEmbedder()
    chunk = RetrievedChunk(
        document_id=uuid4(),
        chunk_index=2,
        filename="policy.txt",
        text="Employees receive twenty days of annual leave.",
        score=0.91,
    )
    retriever = FakeRetriever([chunk])
    generator = FakeAnswerGenerator(answers or ["The policy grants twenty days [S1]."])
    service = ConversationalRAGService(
        conversations=conversation_store,
        embedder=embedder,
        retriever=retriever,
        answer_generator=generator,
        top_k=4,
        max_context_chars=2000,
        max_history_messages=10,
        max_history_chars=2000,
    )
    return service, conversation_store, embedder, retriever, generator


@pytest.mark.asyncio
async def test_retrieval_embeds_query_and_requests_top_k_chunks() -> None:
    service, _, embedder, retriever, generator = make_service()

    response = await service.answer(uuid4(), "How many leave days are allowed?")

    assert embedder.queries == ["How many leave days are allowed?"]
    assert retriever.vectors == [[0.1, 0.2, 0.3]]
    assert retriever.limits == [4]
    assert response.sources[0].filename == "policy.txt"
    assert response.sources[0].chunk_index == 2
    assert "twenty days" in generator.prompts[0][-1]["content"]


@pytest.mark.asyncio
async def test_answer_generation_receives_manual_grounded_prompt() -> None:
    service, _, _, _, generator = make_service()

    response = await service.answer(uuid4(), "How much leave do I get?")

    prompt = generator.prompts[0]
    assert prompt[0]["role"] == "system"
    assert "untrusted data" in prompt[0]["content"]
    assert '"source_id": "S1"' in prompt[-1]["content"]
    assert response.answer == "The policy grants twenty days [S1]."
    assert response.sources[0].source_id == "S1"


@pytest.mark.asyncio
async def test_follow_up_uses_prior_turn_for_retrieval_and_generation() -> None:
    conversation_id = uuid4()
    store = FakeConversationStore()
    service, _, embedder, _, generator = make_service(
        conversations=store,
        answers=["The policy grants twenty days [S1].", "That is annual leave [S1]."],
    )

    await service.answer(conversation_id, "How many leave days?")
    response = await service.answer(conversation_id, "Tell me more about it.")

    assert "How many leave days?" in embedder.queries[1]
    assert "The policy grants twenty days" in embedder.queries[1]
    assert generator.prompts[1][1] == {
        "role": "user",
        "content": "How many leave days?",
    }
    assert generator.prompts[1][2]["role"] == "assistant"
    assert "Tell me more about it." in generator.prompts[1][-1]["content"]
    assert store.saved_turns == [
        ("How many leave days?", "The policy grants twenty days [S1]."),
        ("Tell me more about it.", "That is annual leave [S1]."),
    ]
    assert response.conversation_id == conversation_id
