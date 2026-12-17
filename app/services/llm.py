"""OpenAI chat completion adapter for answer generation."""

import json
from datetime import date

from openai import AsyncOpenAI

from app.core.config import Settings
from app.schemas.bookings import BookingExtraction
from app.schemas.chat import ConversationMessage


class OpenAIChatService:
    """Generate assistant text with OpenAI chat completions."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client: AsyncOpenAI | None = None

    async def generate_answer(self, messages: list[dict[str, str]]) -> str:
        """Submit a manually constructed message list and return its answer."""
        if self._settings.openai_api_key is None:
            raise RuntimeError("OPENAI_API_KEY is required for chat generation")
        if self._client is None:
            self._client = AsyncOpenAI(
                api_key=self._settings.openai_api_key.get_secret_value()
            )
        response = await self._client.chat.completions.create(
            model=self._settings.openai_chat_model,
            messages=messages,
            max_tokens=self._settings.max_answer_tokens,
        )
        answer = response.choices[0].message.content
        if not answer or not answer.strip():
            raise RuntimeError("OpenAI returned an empty answer")
        return answer.strip()

    async def extract_booking_fields(
        self,
        *,
        user_message: str,
        history: list[ConversationMessage],
        existing_fields: dict[str, str | None],
        current_date: date,
        timezone_name: str,
        booking_active: bool,
    ) -> BookingExtraction:
        """Classify booking intent and extract fields from the latest message."""
        if self._settings.openai_api_key is None:
            raise RuntimeError("OPENAI_API_KEY is required for booking extraction")
        if self._client is None:
            self._client = AsyncOpenAI(
                api_key=self._settings.openai_api_key.get_secret_value()
            )

        schema = BookingExtraction.model_json_schema()
        response = await self._client.chat.completions.create(
            model=self._settings.openai_chat_model,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Set booking_intent=true only when the user wants to "
                        "schedule an interview or clearly accepts an assistant's "
                        "offer to book one. Set it false for general questions "
                        "about interviews or booking policies. Extract only fields "
                        "stated or corrected in the latest user message. "
                        "When booking_active=true, also classify a direct answer "
                        "to a missing-field question as booking intent. "
                        "Use prior conversation only to interpret a short affirmative "
                        "response to an interview booking offer. Do not infer missing "
                        "details. Normalize dates to YYYY-MM-DD and times to 24-hour "
                        "HH:MM in the configured timezone. Resolve relative "
                        "dates using "
                        f"today={current_date.isoformat()} and "
                        f"timezone={timezone_name}. "
                        "If a date or time is ambiguous, return null for that field. "
                        "Return every field in the required JSON schema."
                    ),
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "recent_history": [
                                message.model_dump() for message in history[-8:]
                            ],
                            "existing_booking_fields": existing_fields,
                            "booking_active": booking_active,
                            "latest_user_message": user_message,
                        },
                        ensure_ascii=False,
                    ),
                },
            ],
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": "booking_field_extraction",
                    "strict": True,
                    "schema": schema,
                },
            },
            max_tokens=350,
        )
        content = response.choices[0].message.content
        if not content:
            raise RuntimeError("OpenAI returned no booking extraction data")
        return BookingExtraction.model_validate_json(content)

    async def close(self) -> None:
        """Close the OpenAI HTTP client when it has been initialized."""
        if self._client is not None:
            await self._client.close()
