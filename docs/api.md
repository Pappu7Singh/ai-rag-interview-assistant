# API reference

The application serves OpenAPI documentation at `http://127.0.0.1:8000/docs`
when running locally. All paths below are relative to the API host. There are
four registered endpoints; booking uses the chat endpoint and has no separate
route.

## `GET /health`

Process liveness endpoint. It does not query PostgreSQL, Redis, Qdrant, or
OpenAI.

### Response — `200 OK`

```json
{"status":"ok"}
```

### cURL

```sh
curl -i http://127.0.0.1:8000/health
```

## `GET /ready`

Executes `SELECT 1` using the async SQLAlchemy session. This checks PostgreSQL
only; it is not a readiness check for Redis, Qdrant, or OpenAI.

### Response — `200 OK`

```json
{"status":"ready","database":"ok"}
```

### Error — `503 Service Unavailable`

Returned when the database check fails:

```json
{"detail":"Database is unavailable"}
```

### cURL

```sh
curl -i http://127.0.0.1:8000/ready
```

## `POST /api/v1/documents`

Uploads and ingests a PDF or TXT document. Request encoding is
`multipart/form-data`.

### Form fields

| Field | Type | Required | Validation / default |
|---|---|---:|---|
| `file` | File | Yes | `.pdf` or `.txt`; limited by `MAX_UPLOAD_FILE_SIZE_BYTES` (default 10 MiB) |
| `strategy` | String enum | No | `fixed_size` or `recursive_character`; default `fixed_size` |
| `chunk_size` | Integer | No | 1–10,000; default 1,000 |
| `overlap` | Integer | No | 0–9,999 and less than `chunk_size`; default 200 |

PDF upload also requires the `application/pdf` media type and a `%PDF-` signature
within the first 1,024 bytes. TXT accepts `text/plain` or
`application/octet-stream` and must decode as UTF-8 (a UTF-8 BOM is supported).
The filename is reduced to its basename.

### Success — `201 Created`

Response is a `DocumentIngestionResponse`:

```json
{
  "id": "550e8400-e29b-41d4-a716-446655440000",
  "filename": "notes.txt",
  "content_type": "text/plain",
  "file_size_bytes": 25,
  "chunking_strategy": "fixed_size",
  "chunk_size": 1000,
  "chunk_overlap": 200,
  "chunk_count": 1,
  "status": "ready",
  "created_at": "2030-01-15T10:00:00Z"
}
```

### Errors

- `413`: upload exceeds the configured byte limit.
- `415`: unsupported extension, media type, or invalid PDF type/signature.
- `422`: empty file, invalid UTF-8, invalid/unextractable text, or invalid
  chunk settings. Invalid request form values also use FastAPI's `422` response.
- `502`: an embedding/vector storage/ingestion processing error handled by the
  route.

FastAPI/Pydantic validation responses have the standard `detail` format, for
example:

```json
{"detail":[{"type":"enum","loc":["body","strategy"],"msg":"Input should be 'fixed_size' or 'recursive_character'"}]}
```

Exact validation messages can vary by invalid field and installed Pydantic
version.

### cURL

```sh
curl -i -X POST http://127.0.0.1:8000/api/v1/documents \
  -F 'file=@./notes.txt;type=text/plain' \
  -F 'strategy=recursive_character' \
  -F 'chunk_size=1000' \
  -F 'overlap=150'
```

## `POST /api/v1/chat`

Answers a document question or handles an interview booking turn. Request
encoding is `application/json`.

### Request body — `ChatRequest`

| Field | Type | Validation |
|---|---|---|
| `conversation_id` | UUID string | Required |
| `question` | String | Required, 1–4,000 characters; surrounding whitespace is stripped and blank-only content is rejected |

Example:

```json
{
  "conversation_id": "550e8400-e29b-41d4-a716-446655440000",
  "question": "What does the uploaded document say about leave?"
}
```

### RAG success — `200 OK`

`booking` is omitted for an ordinary RAG response. `sources` may be empty if
Qdrant returns no valid payloads.

```json
{
  "conversation_id": "550e8400-e29b-41d4-a716-446655440000",
  "question": "What does the uploaded document say about leave?",
  "answer": "The policy describes annual leave [S1].",
  "sources": [
    {
      "source_id": "S1",
      "document_id": "a38d590a-33c2-4ef3-8c60-c7f26f9de6ef",
      "chunk_index": 4,
      "filename": "handbook.pdf",
      "score": 0.91,
      "excerpt": "Employees receive annual leave..."
    }
  ]
}
```

### Booking turns

Send a booking request as a normal `question`. The LLM extracts fields stated in
the latest message. The service asks for missing fields, validates them, then
returns a confirmation prompt. Send an affirmative confirmation as a new
request with the same `conversation_id` to persist the booking.

Example initial turn:

```json
{
  "conversation_id": "80b5fe27-75d1-42f1-8aa5-d564a7eb14b4",
  "question": "Book an interview for Alex Morgan, alex@example.com, on 2030-01-20 at 14:30."
}
```

After the user has confirmed, the response contains `booking`:

```json
{
  "conversation_id": "80b5fe27-75d1-42f1-8aa5-d564a7eb14b4",
  "question": "confirm",
  "answer": "Interview booked. Booking ID: 49d7ff69-611c-4ead-bf7d-54c279f46da8.",
  "sources": [],
  "booking": {
    "booking_id": "49d7ff69-611c-4ead-bf7d-54c279f46da8",
    "candidate_name": "Alex Morgan",
    "candidate_email": "alex@example.com",
    "scheduled_at": "2030-01-20T14:30:00Z",
    "timezone_name": "UTC",
    "status": "confirmed"
  }
}
```

The example uses `BOOKING_TIMEZONE=UTC`; `scheduled_at` is serialized as a
timezone-aware timestamp and is persisted in UTC. With another configured
timezone, the returned timestamp may have a different UTC offset.

**OpenAPI schema note:** the runtime response serializes the booking identifier
as `booking_id`, as shown above. `BookingInfo` currently declares
`validation_alias="id"`, so its generated Pydantic/OpenAPI schema names that
property `id`. This is a schema/serialization naming inconsistency in the
existing application code; the documentation records the runtime response
shape and does not change application logic.

### Errors

- `422`: invalid JSON, UUID, blank/oversized question, or other request schema
  validation error.
- `502`: RAG retrieval/generation or an active booking workflow/persistence
  operation failed.
- `503`: Redis conversation or booking state is unavailable.

### cURL

```sh
curl -i -X POST http://127.0.0.1:8000/api/v1/chat \
  -H 'Content-Type: application/json' \
  -d '{"conversation_id":"550e8400-e29b-41d4-a716-446655440000","question":"What does the document say about leave?"}'
```

## General behavior

- There is no authentication layer in the current routes.
- `GET /ready` checks PostgreSQL only.
- OpenAI, Qdrant, PostgreSQL, and Redis must be configured for the workflows
  that use them. The application constructs their clients during startup;
  external calls occur when the related operation is requested.
