# Local setup

This guide follows the current settings, `docker-compose.yml`, and Alembic
configuration. The API runs in a local Python environment; Docker Compose runs
only PostgreSQL, Redis, and Qdrant.

## Prerequisites

- Python 3.12 and pip
- Docker Desktop with Docker Compose
- An OpenAI API key for embedding, answer generation, and booking extraction
- Available local ports: 5432 (PostgreSQL), 6379 (Redis), 6333 (Qdrant HTTP)

## Create a Python environment

Windows PowerShell, from the repository root:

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

`requirements-dev.txt` installs the application requirements and pytest plus
pytest-asyncio.

## Configure environment variables

Copy the example and edit the local copy. Do not commit `.env`.

```powershell
Copy-Item .env.example .env
```

The `.env.example` values are placeholders/defaults for local setup. Set a
private PostgreSQL password and a valid OpenAI key. Keep `POSTGRES_PASSWORD`
and the password in `DATABASE_URL` consistent. Use a URL-safe password or
percent-encode reserved URL characters in the URL.

| Variable | Used by | Current default/example | Notes |
|---|---|---|---|
| `APP_NAME` | FastAPI title | Project name | Optional override |
| `APP_ENV` | Application setting | `development` | Read by settings; not used to change route behavior |
| `LOG_LEVEL` | Logging | `INFO` | Used by `create_app` |
| `POSTGRES_DB` | Compose | `document_assistant` | Compose default if unset |
| `POSTGRES_USER` | Compose | `app_user` | Compose default if unset |
| `POSTGRES_PASSWORD` | Compose PostgreSQL | Placeholder in `.env.example` | Must be replaced; Compose requires it |
| `DATABASE_URL` | SQLAlchemy and Alembic | Example local async PostgreSQL URL | Credentials must match Compose |
| `REDIS_URL` | Redis client | `redis://localhost:6379/0` | Local Compose endpoint |
| `QDRANT_URL` | Qdrant client | `http://localhost:6333` | Local Compose HTTP endpoint |
| `QDRANT_API_KEY` | Qdrant client | Unset | Optional; only configure if Qdrant requires authentication |
| `QDRANT_COLLECTION` | Vector store | `document_chunks` | Collection is created on use if absent |
| `OPENAI_API_KEY` | OpenAI clients | Placeholder in `.env.example` | Replace with a valid private key |
| `OPENAI_EMBEDDING_MODEL` | Embedding service | `text-embedding-3-small` | Must support configured dimensions |
| `OPENAI_CHAT_MODEL` | Chat and extraction service | `gpt-4o-mini` | Used for answer generation and booking extraction |
| `EMBEDDING_DIMENSIONS` | Embeddings and Qdrant | `1536` | Must match model and collection vectors |
| `MAX_UPLOAD_FILE_SIZE_BYTES` | Upload route/service | `10485760` | 10 MiB |
| `EMBEDDING_BATCH_SIZE` | Embedding adapter | `100` | Valid range 1–2,048 |
| `RAG_TOP_K` | RAG retrieval | `5` | Valid range 1–20 |
| `MAX_RAG_CONTEXT_CHARS` | RAG prompt construction | `24000` | Minimum 1,000 |
| `MAX_CONVERSATION_HISTORY_MESSAGES` | Redis store and prompt | `20` | Even number from 2–200 |
| `MAX_CONVERSATION_HISTORY_CHARS` | RAG prompt construction | `12000` | Minimum 1,000 |
| `CONVERSATION_TTL_SECONDS` | Redis memory/state | `86400` | Minimum 60 seconds |
| `MAX_ANSWER_TOKENS` | OpenAI generation | `800` | Range 1–8,192 |
| `BOOKING_TIMEZONE` | Booking workflow | `UTC` | Must be a valid IANA timezone |

All runtime settings are defined in `app/core/config.py`. The OpenAI key is
optional when constructing settings, but OpenAI-dependent operations raise an
error if it is not configured. Qdrant API key is optional for local Compose.

## OpenAI configuration

Set `OPENAI_API_KEY` in `.env`. The same key is used by the embeddings adapter
and the chat adapter (RAG answer generation and structured booking extraction).
The clients are initialized lazily on their first API call and closed during
FastAPI lifespan shutdown. The API can start without the key; provider-dependent
operations cannot complete without it.

## PostgreSQL configuration

Compose reads `POSTGRES_DB`, `POSTGRES_USER`, and `POSTGRES_PASSWORD` from the
root `.env` file. `POSTGRES_PASSWORD` is required by the Compose file. Set
`DATABASE_URL` to the matching async URL, normally:

```text
postgresql+asyncpg://app_user:<your-local-password>@localhost:5432/document_assistant
```

`DATABASE_URL` is consumed by the application and Alembic. The PostgreSQL
models are installed by the migration command below; the application does not
create tables automatically at startup.

## Redis configuration

The local Compose Redis service listens on port 6379 without a configured
password. The application default is `redis://localhost:6379/0`; set
`REDIS_URL` to another reachable Redis URL if needed. Redis is used for chat
messages and booking state, both with `CONVERSATION_TTL_SECONDS` expiry.

## Qdrant configuration

The local Compose service exposes HTTP on port 6333 and gRPC on 6334. The
application's async Qdrant client uses `QDRANT_URL` (default
`http://localhost:6333`). Local Compose has no API key; set `QDRANT_API_KEY` if
using an authenticated Qdrant deployment. `QDRANT_COLLECTION` names the vector
collection. The collection is created and checked when ingestion or search
uses it.

## Start Docker services

After setting `.env`:

```powershell
docker compose up -d
docker compose ps
```

Equivalent shell commands work on macOS/Linux. The Compose file defines
PostgreSQL 17 Alpine, Redis 7 Alpine, and Qdrant `v1.20.4`, with named data
volumes. PostgreSQL and Redis have health checks; Qdrant does not have a
Compose health check in the current file.

Stop the services and retain volume data:

```powershell
docker compose down
```

Delete the named volume data as well only when intended:

```powershell
docker compose down -v
```

## Apply migrations

With PostgreSQL running and `.env` configured:

```powershell
alembic upgrade head
```

The migrations create the `documents` and `interview_bookings` tables and
their indexes/constraints. Alembic uses `DATABASE_URL` from application
settings.

## Start FastAPI

From the active virtual environment and repository root:

```powershell
uvicorn app.main:app --reload
```

The server listens at `http://127.0.0.1:8000`. Swagger UI is at
`http://127.0.0.1:8000/docs`; ReDoc is at `http://127.0.0.1:8000/redoc`.
`/health` checks process liveness and `/ready` checks PostgreSQL only.

See [API reference](api.md) for requests and responses.
