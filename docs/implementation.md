# Implementation details

This document describes the implementation currently in `app/`. The service
adapters are written for OpenAI, Qdrant, Redis, and PostgreSQL; checked-in tests
use test doubles for external dependencies and do not establish live service
connectivity.

## Custom RAG

`ConversationalRAGService.answer` performs the retrieval and generation steps
directly; there is no `RetrievalQAChain` or prebuilt RAG chain.

1. Read the conversation history from `RedisConversationStore` (the route may
   pass history it already loaded).
2. Bound prompt history by `MAX_CONVERSATION_HISTORY_MESSAGES` and
   `MAX_CONVERSATION_HISTORY_CHARS`.
3. Build a query from the current question and recent conversation turns.
4. Generate a query vector with `OpenAIEmbeddingService`.
5. Retrieve up to `RAG_TOP_K` Qdrant points.
6. Create the system/user prompt manually, passing the retrieved excerpts as
   JSON evidence and labeling them with temporary source IDs such as `S1`.
   Context is bounded by `MAX_RAG_CONTEXT_CHARS`.
7. Call the OpenAI chat completion adapter with those messages.
8. Return the answer and source references; append the user and assistant
   messages to Redis.

The system prompt says that retrieved text is untrusted data, directs the model
to cite only source IDs in the current evidence, and asks it to say when the
evidence is insufficient. The implementation does not apply a configured
minimum similarity score; it uses the Qdrant top-k results returned by search.

## Fixed-size chunking

`fixed_size_chunks(text, chunk_size, overlap)` slices by Python string
characters. It emits a window ending at `start + chunk_size` (or the end of the
text); the next window begins at the prior end minus overlap. It skips windows
whose content is whitespace only. It is predictable but does not try to keep
sentences or paragraphs together.

## Recursive character chunking

`recursive_character_chunks` uses the default separator order `("\n\n", "\n",
" ", "")`: paragraph breaks, line breaks, spaces, then character fallback.
For a section longer than `chunk_size`, it recurses through lower-priority
separators to find boundaries. It then selects available boundaries within the
current maximum-size window and applies the configured overlap. Both chunkers
validate that size is positive and overlap is non-negative and smaller than
size. Chunk sizes count characters, not tokens.

## Embedding generation

`OpenAIEmbeddingService.embed_texts` returns an empty list for empty input.
Otherwise it batches input according to `EMBEDDING_BATCH_SIZE`, requests the
configured `OPENAI_EMBEDDING_MODEL` and `EMBEDDING_DIMENSIONS`, sorts each
response batch by item index, and concatenates the vectors in input order.
Document ingestion verifies that the number of vectors matches the number of
chunks before storage.

## Vector similarity search and storage

`QdrantVectorStore.ensure_collection` creates the configured collection with
cosine distance and the configured vector dimension when it does not exist. It
rejects existing collections with an incompatible named-vector or dimension
configuration.

For each chunk, the store upserts a point with a deterministic UUID5 ID and
payload fields `document_id`, `chunk_index`, `original_text`, and `filename`.
Search calls Qdrant `query_points` with a query vector, result limit, and
payloads enabled. Valid payloads become `RetrievedChunk` instances; malformed
payloads are skipped. Ingestion attempts to delete points for the document if
storage/mark-ready operations fail.

## Redis chat memory and multi-turn questions

`RedisConversationStore` stores chronological JSON messages in a Redis list
named `conversation:{conversation_id}:messages`. Appending a turn uses one
transactional pipeline to append the user and assistant messages, trim the
list, and reset the TTL. The same conversation ID in subsequent chat requests
loads that history. Recent history is included in query embedding to help
resolve follow-up phrases and in the LLM prompt to retain conversational
context. The configured history count is even so trimming retains whole
user/assistant pairs when the list is healthy.

Malformed stored history entries are logged and skipped. Redis history is
expiring memory, not permanent chat storage.

## LLM-powered interview booking

There is no separate booking route. Each chat message is first passed to the
booking workflow, which reads its Redis state and calls the OpenAI chat adapter
for intent classification and extraction when appropriate. The adapter
requests strict JSON-schema output matching `BookingExtraction`. It supplies
recent history, existing fields, the latest message, current date, and
configured timezone; the prompt asks the model to extract fields from the
latest user message and not infer missing values.

The service preserves collected fields in a separate Redis booking-state key.
It asks for the first missing value, validates any extracted values in Python,
and then presents a confirmation prompt. Direct affirmative strings are checked
in Python rather than relying on model classification to confirm persistence.
Cancellation phrases clear pending state. Unrelated non-booking chat can return
to RAG while a booking is incomplete.

## Booking validation and database persistence

Pydantic/Python validation checks a trimmed candidate name (1–200 characters),
`EmailStr`, parseable date and time, and a date/time in the future in
`BOOKING_TIMEZONE`. Time values with an explicit timezone offset are rejected;
the configured timezone is the interpretation context. State is not committed
to PostgreSQL until confirmation.

On confirmation, `BookingRepository.create_once` looks up an existing record by
conversation ID, inserts a record if absent, commits, and returns the generated
UUID booking ID. A database unique constraint on `conversation_id` handles a
concurrent duplicate insert; after an integrity error, the repository reloads
and returns the existing row. `scheduled_at` is stored in UTC and the original
IANA timezone name is persisted in `timezone_name`.

## Document metadata persistence

`DocumentRepository` first commits a `processing` row before external
embedding/vector work. After successful upsert, it commits the chunk count and
`ready` status. On handled ingestion failures, it attempts to mark the row
`failed`. The metadata fields and booking fields are defined in the SQLAlchemy
models and created by Alembic migrations. The API currently has no document
listing or document-detail endpoint.
