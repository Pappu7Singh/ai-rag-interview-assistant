# Architecture

## System overview

The application is a single FastAPI backend organized into API routes, Pydantic
schemas, services, repositories, SQLAlchemy models, and infrastructure clients.
`app/main.py` creates shared database, Redis, Qdrant, and OpenAI adapter
resources in the application lifespan and closes them during shutdown.

```mermaid
flowchart LR
    User[API client] --> Routes[FastAPI routes]
    Routes --> Ingestion[Document ingestion service]
    Routes --> Conversation[Chat and booking orchestration]
    Ingestion --> Extract[Validation and text extraction]
    Extract --> Chunk[Chunking]
    Chunk --> Embed[OpenAI embeddings]
    Embed --> Vector[(Qdrant)]
    Ingestion --> DocRepo[Document repository]
    DocRepo --> SQL[(PostgreSQL)]
    Conversation --> Booking[Interview booking service]
    Conversation --> RAG[Conversational RAG service]
    Booking --> ChatLLM[OpenAI chat / structured extraction]
    RAG --> ChatLLM
    Booking --> State[(Redis booking state)]
    RAG --> Memory[(Redis chat history)]
    RAG --> Vector
    Booking --> BookingRepo[Booking repository]
    BookingRepo --> SQL
```

## Document ingestion workflow

`POST /api/v1/documents` accepts a multipart upload and optional chunk settings.
The route reads at most the configured file-size limit plus one byte, validates
the chunk options, and delegates to `DocumentIngestionService`.

1. Sanitize the upload filename and validate extension, declared content type,
   size, and basic PDF signature or TXT UTF-8 encoding.
2. Extract text using pypdf for PDFs or UTF-8 decoding for TXT. Encrypted PDFs
   and documents with no extractable text are rejected. There is no OCR path.
3. Split the text using the selected strategy.
4. Persist a PostgreSQL document record in `processing` state.
5. Generate embeddings with the OpenAI embeddings API, ensure the configured
   Qdrant collection exists and has the expected vector dimension, and upsert
   each chunk with its payload.
6. Mark the document record `ready` with its chunk count. On errors during the
   provider/vector/ready portion, attempt vector cleanup and mark the record
   `failed`.

The PostgreSQL `documents` model stores filename, normalized content type, byte
size, SHA-256, chunking strategy and settings, chunk count, status, and creation
time. Chunk text and vectors live in Qdrant, not PostgreSQL.

## Chunking strategies

Both strategies operate on characters, not model tokens. The request schema
requires a positive `chunk_size` no greater than 10,000, a non-negative
`overlap` no greater than 9,999, and overlap smaller than chunk size.

### Fixed-size

`fixed_size_chunks` emits character windows no longer than `chunk_size`. Each
subsequent window starts `overlap` characters before the previous one ended.
Whitespace-only windows are skipped.

### Recursive character

`recursive_character_chunks` uses the default separator priority: paragraph
break (`\n\n`), line break (`\n`), space, then character fallback. Sections that
exceed the chunk size recurse through lower-priority separators. Selected
boundaries are packed into bounded output windows with the configured overlap.
Whitespace-only windows are skipped.

## Embeddings and vector storage

`OpenAIEmbeddingService` calls the asynchronous OpenAI embeddings API in
configured batches and orders returned items by their provider index. The
embedding model and vector dimensions are configuration settings. The default
model is `text-embedding-3-small`, with 1,536 dimensions.

`QdrantVectorStore` creates the configured collection with cosine distance when
it is absent, then checks that it uses the expected unnamed vector dimension.
Point IDs are deterministic UUID5 values based on document ID and chunk index.
Each point payload contains `document_id`, `chunk_index`, `original_text`, and
`filename`. Search uses Qdrant point queries and maps valid payloads into
`RetrievedChunk` objects.

## Custom RAG workflow

The RAG pipeline is explicit in `app/services/rag.py`:

1. Load recent messages from Redis, unless history was already loaded by the
   chat route.
2. Bound history by configured message and character limits.
3. Include recent turns with the current question for query embedding, helping
   with references in follow-up questions.
4. Embed the combined query and ask Qdrant for the configured top-k results.
5. Construct the prompt manually with history and bounded retrieved evidence.
   The system prompt treats document text as untrusted data, requests citations
   from the current source IDs, and tells the model to state when evidence is
   insufficient.
6. Generate a response, return source references, and append the user and
   assistant messages to Redis.

No prebuilt RetrievalQA chain is used. Returned source references include the
Qdrant payload's document ID, chunk index, filename, similarity score, and an
excerpt.

## Redis conversational memory

`RedisConversationStore` stores JSON messages in a list under
`conversation:{conversation_id}:messages`. It appends a user/assistant pair in
a Redis transaction, trims to the configured maximum message count, and
refreshes the TTL. Read history is returned chronologically; malformed entries
are ignored with a warning.

`RedisBookingStateStore` stores booking collection state separately under
`conversation:{conversation_id}:booking`, also with a TTL. The configured
conversation TTL applies to both stores.

## Interview booking workflow

Booking is integrated into `POST /api/v1/chat`; there is no independent booking
route.

1. The chat route reads message history and invokes
   `BookingConversationService` before RAG.
2. The OpenAI chat adapter classifies booking intent and extracts only fields
   present in the latest user message into a strict JSON schema. Existing state
   and recent history are supplied for context.
3. Python/Pydantic validates candidate name, email, date, time, and that the
   local schedule is in the future. The configured IANA timezone determines
   local date/time interpretation.
4. Redis stores incomplete fields. The service asks for the first missing
   field, then presents all fields for confirmation.
5. Only explicit affirmative phrases confirm a pending booking. The repository
   persists it and the response includes the booking ID and booking details.
   Repeated confirmation returns the existing booking.

For an unrelated question while fields are being collected, the booking
workflow can return control to the document RAG path without clearing the
pending state. A cancellation clears unconfirmed Redis state.

## Database interactions

The async SQLAlchemy models are `Document` and `InterviewBooking`. Alembic
migrations create the corresponding PostgreSQL tables. Document ingestion
persists lifecycle metadata in `documents`; booking confirmation persists
candidate details and a timezone-aware scheduled timestamp in
`interview_bookings`.

`interview_bookings.conversation_id` has a unique constraint. The repository
checks for an existing record and handles a uniqueness race by reloading it,
which provides conversation-level idempotency. Booking timestamps are stored
in UTC and the interpretation timezone is stored separately.
