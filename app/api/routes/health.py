"""Health and readiness endpoints."""

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

router = APIRouter(tags=["health"])


@router.get("/health")
async def health_check() -> dict[str, str]:
    """Report that the API process is responding."""
    return {"status": "ok"}


@router.get("/ready")
async def readiness_check(request: Request) -> dict[str, str]:
    """Check that the application can reach its PostgreSQL database."""
    session_factory: async_sessionmaker[AsyncSession] = (
        request.app.state.session_factory
    )
    try:
        async with session_factory() as session:
            await session.execute(text("SELECT 1"))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database is unavailable",
        ) from exc

    return {"status": "ready", "database": "ok"}
