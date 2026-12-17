# AI-Powered Document Assistant & Interview Booking System

An API-only FastAPI backend for ingesting PDF and TXT documents, answering
document-grounded questions with custom retrieval-augmented generation (RAG),
and collecting interview bookings through the chat endpoint. There is no
frontend.

## Objectives

- Accept and validate supported documents, extract text, and make their content
  searchable through embeddings.
- Answer questions from retrieved document chunks and preserve short-lived,
  multi-turn conversation context.
- Collect and validate interview details in a conversation, require explicit
  confirmation, and persist confirmed bookings.

## Features

- PDF/TXT upload validation, text extraction, configurable size limits, and
  selectable fixed-size or recursive character chunking.
- OpenAI embedding generation and Qdrant vector storage with document and chunk
  metadata.
- Manually implemented RAG retrieval and prompt construction, with source
  references and Redis-backed chat history.
- LLM-assisted interview intent and field extraction, Python/Pydantic
  validation, confirmation, and PostgreSQL persistence.
- Async FastAPI routes, SQLAlchemy models/repositories, Alembic migrations, and
  configuration via environment variables.

## Architecture

```mermaid
flowchart LR
    Client[API client] --> API[FastAPI]
    API --> Upload[Document upload route]
    API --> Chat[Chat route]
    Upload --> Ingest[Ingestion service]
    Ingest --> Extract[Validate and extract text]
    Extract --> Chunk[Chunk and embed]
    Chunk --> OpenAI[OpenAI API]
    Chunk --> Qdrant[(Qdrant vectors and chunk payloads)]
    Ingest --> Postgres[(PostgreSQL document metadata)]
    Chat --> Booking[Booking workflow]
    Booking --> OpenAI
    Booking --> Redis[(Redis conversation and booking state)]
    Booking --> Postgres2[(PostgreSQL bookings)]
    Chat --> RAG[Manual RAG service]
    RAG --> Redis
    RAG --> OpenAI
    RAG --> Qdrant
```

## Technology stack

Python 3.12; FastAPI; Pydantic and pydantic-settings; SQLAlchemy async ORM;
PostgreSQL and asyncpg; Alembic; Redis; Qdrant; OpenAI API; pypdf; pytest and
pytest-asyncio; Docker Compose for local data services.

## Project structure

```text
.
├── app/
│   ├── api/routes/          # Health, readiness, document, and chat routes
│   ├── core/                # Centralized settings
│   ├── db/                  # SQLAlchemy base, engine, and session dependency
│   ├── models/              # Document and interview booking models
│   ├── repositories/        # PostgreSQL persistence operations
│   ├── schemas/             # Pydantic request, response, and state models
│   └── services/            # Ingestion, chunking, RAG, booking, and adapters
├── alembic/                 # Database migration environment and revisions
├── docs/                    # Architecture, API, setup, implementation, testing
├── tests/                   # Unit tests (external services are faked)
├── .env.example             # Safe configuration template
├── .gitignore
├── alembic.ini
├── docker-compose.yml       # PostgreSQL, Redis, and Qdrant
├── pytest.ini
├── requirements.txt
└── requirements-dev.txt
```

## Installation and setup

### Prerequisites

- Python 3.12
- Docker Desktop with Docker Compose
- An OpenAI API key for embedding, chat, and booking extraction requests

### Create the Python environment

Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
```

macOS/Linux:

```shell
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
```

Copy `.env.example` to `.env`, then replace the OpenAI key and PostgreSQL
password placeholders. Keep `.env` private; `.gitignore` excludes it. The
`DATABASE_URL` credentials must match the Compose PostgreSQL configuration.
See [Environment and service setup](docs/setup.md) for all variables and steps.

### Start dependencies and application

```powershell
docker compose up -d
alembic upgrade head
uvicorn app.main:app --reload
```

Compose starts PostgreSQL, Redis, and Qdrant only; the API process runs in the
Python environment. The API base URL is `http://127.0.0.1:8000`.

## API overview

Swagger UI: <http://127.0.0.1:8000/docs>

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Process liveness |
| `GET` | `/ready` | PostgreSQL connectivity check |
| `POST` | `/api/v1/documents` | Upload and ingest a PDF or TXT file |
| `POST` | `/api/v1/chat` | Ask a document question or continue an interview booking |

Document upload is multipart form data. Chat accepts JSON with `conversation_id`
and `question`. Booking is part of the chat workflow; there is no separate
booking endpoint. Full validation, response schemas, errors, and cURL examples
are in [API reference](docs/api.md).

Example chat request:

```powershell
curl.exe -X POST "http://127.0.0.1:8000/api/v1/chat" `
  -H "Content-Type: application/json" `
  -d '{"conversation_id":"550e8400-e29b-41d4-a716-446655440000","question":"What does the uploaded document say about leave?"}'
```

## Testing

Run the unit suite after installing development requirements:

```powershell
python -m pytest -q
```

During documentation preparation, the suite completed with **27 passed** in
the available Python 3.14.0 virtual environment. The project targets Python
3.12, which was not available for this run. These are unit tests; external
OpenAI, Qdrant, PostgreSQL, and Redis services are faked or not contacted. No
live integration-test result is claimed. See
[Testing](docs/testing.md) for coverage and a manual live-service verification
procedure.

## Implementation notes

- RAG retrieval and prompt assembly are implemented in project code; no
  `RetrievalQAChain`, FAISS, or ChromaDB is used.
- Qdrant stores vectors with `document_id`, `chunk_index`, `filename`, and
  original chunk text in each point payload.
- Redis stores bounded conversation messages and booking state with a TTL.
- Booking details are written to PostgreSQL only after explicit confirmation;
  a unique conversation constraint supports repeat-confirmation idempotency.
- PDF extraction uses the text layer exposed by pypdf. Scanned PDFs are not
  OCR-processed.

More detail: [Architecture](docs/architecture.md),
[Implementation](docs/implementation.md), and [Setup](docs/setup.md).
