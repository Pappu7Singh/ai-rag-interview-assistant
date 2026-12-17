# Repository Guidance

## Project

Build an AI-powered document assistant and interview booking system. Treat the
original internship assignment and its acceptance criteria as the source of
truth for implementation decisions.

## Before changing code

- Inspect the existing implementation, repository guidance, and relevant tests
  before implementing any feature.
- Explain the proposed implementation plan before making feature changes.
- Keep the plan grounded in the current codebase and assignment requirements.

## Architecture and stack

- Use Python 3.12 and FastAPI.
- Follow clean architecture and modular programming. Keep responsibilities
  clear across API, application/business logic, infrastructure, and persistence
  code without adding unnecessary layers or abstractions.
- Use asynchronous API endpoints and I/O where appropriate.
- Use type hints and Pydantic validation wherever appropriate.
- Use Qdrant as the vector database and Redis for conversational memory.
- Use PostgreSQL with SQLAlchemy for persistent metadata and interview
  bookings.
- Use the OpenAI API for language model and embedding functionality.
- Implement RAG retrieval manually; do not use `RetrievalQAChain`.
- Provide both fixed-size and recursive character chunking strategies.
- Do not use FAISS or ChromaDB.
- Do not create a frontend.
- Avoid unnecessary dependencies and abstractions.

## Configuration and security

- Read secrets and environment-specific configuration from environment
  variables; do not hard-code them.
- Never commit API keys, passwords, tokens, or other credentials.
- Keep an example environment file limited to placeholder values, if one is
  needed.

## Code quality and tests

- Follow PEP 8 and write readable, documented code.
- Add pytest tests for important functionality, including relevant validation,
  retrieval/chunking, and booking behavior as those features are implemented.
- After implementation, run the relevant tests and report the commands and
  results. Do not claim tests passed if they were not run.
