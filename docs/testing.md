# Testing

## Framework and command

The repository uses pytest and pytest-asyncio. Install the development
dependencies and run from the repository root:

```powershell
pip install -r requirements-dev.txt
python -m pytest -q
```

The equivalent command works in an activated Python environment on macOS/Linux.

## Existing unit-test coverage

| Test module | Covered behavior |
|---|---|
| `tests/test_file_validation.py` | PDF/TXT type and signature checks, UTF-8, empty/oversized/unsupported uploads |
| `tests/test_text_extraction.py` | UTF-8 TXT extraction, PDF page extraction behavior, textless PDF rejection (PDF reader is mocked) |
| `tests/test_chunking.py` | Fixed-size overlap and invalid overlap; recursive boundaries, overlap, fallback, and recursive splitting |
| `tests/test_ingestion.py` | Ingestion orchestration, metadata state transitions, vector cleanup on a simulated failure (repository, embedding, and vector store are fakes) |
| `tests/test_rag.py` | Query embedding flow, top-k request, manual prompt/source construction, follow-up history, and turn persistence (all providers are fakes) |
| `tests/test_conversation_store.py` | Redis list/history command behavior and TTL using fake Redis |
| `tests/test_booking_state_store.py` | Booking-state serialization, TTL, and clear behavior using fake Redis |
| `tests/test_booking.py` | Missing fields, unrelated chat fallback, invalid email/past date, explicit confirmation, and duplicate confirmation (extractor and repository are fakes) |

There are no checked-in tests that start or connect to real OpenAI, Qdrant,
PostgreSQL, or Redis services. There are also no API route/TestClient tests in
the current `tests/` directory.

## Observed test result

During preparation of this documentation, the full suite was run using the
repository virtual environment (Python 3.14.0):

```text
27 passed
```

This is the unit-test result only. It does not verify credentials, network
access, external API behavior, Docker startup, or persistence against live
services. The project's target version is Python 3.12; that interpreter was not
available for this run, so Python 3.12 test compatibility remains unverified.
No live integration result is claimed.

## Manual live-service smoke verification

The project does not currently contain an automated integration-test suite.
When dependencies and credentials are available, these manual checks exercise
the real configured adapters:

1. Complete [local setup](setup.md), configure a valid `OPENAI_API_KEY`, start
   Docker services, and run `alembic upgrade head`.
2. Start the API with `uvicorn app.main:app --reload`.
3. Upload a small text-bearing PDF or UTF-8 TXT document using the cURL example
   in [API reference](api.md). A successful response should have `status` set
   to `ready` and a positive `chunk_count`.
4. Ask a question whose answer appears in the uploaded document, then ask a
   follow-up using the same conversation ID. Inspect the returned `sources` and
   answer. This traverses the real embedding, Qdrant, OpenAI chat, and Redis
   adapters when configured.
5. Check PostgreSQL metadata using the Compose defaults (adjust database/user
   if `.env` overrides them):

   ```powershell
   docker compose exec -T postgres psql -U app_user -d document_assistant -c "SELECT id, filename, status, chunk_count FROM documents ORDER BY created_at DESC LIMIT 5;"
   ```

6. Check that Redis has the conversation key written by the chat request
   (replace the UUID with the one used in the request):

   ```powershell
   docker compose exec redis redis-cli LRANGE conversation:550e8400-e29b-41d4-a716-446655440000:messages 0 -1
   ```

7. Send a booking-intent message through chat with candidate name, email,
   future date, and time. Use the same conversation ID for the confirmation
   reply. Check the persisted booking (again, adjust Compose defaults if
   changed):

   ```powershell
   docker compose exec -T postgres psql -U app_user -d document_assistant -c "SELECT id, conversation_id, candidate_name, candidate_email, scheduled_at, timezone_name, status FROM interview_bookings ORDER BY created_at DESC LIMIT 5;"
   ```

These are manual smoke checks, not commands for an automated integration
test. OpenAI calls require a valid key, model access, network access, and may
incur API costs. The booking workflow depends on model extraction and may ask
for clarification if a field is ambiguous. Do not use real candidate personal
data in disposable test environments.
