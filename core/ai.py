"""Thin wrapper around the LLM provider (Google Gemini).

Every AI call in the project goes through :func:`generate_text`, so switching
provider or mocking in tests only touches this module.
"""

import logging

from django.conf import settings

logger = logging.getLogger(__name__)


class AIError(Exception):
    """Raised when the AI provider is not configured or the call fails."""


def generate_text(prompt: str, timeout: int | None = None) -> str:
    """Call the model and return its text.

    ``timeout`` is in seconds. Calls made inside a web request must stay under
    Heroku's 30-second router limit (AI_TIMEOUT_SECONDS); long generations run
    in the background with AI_BACKGROUND_TIMEOUT_SECONDS instead.
    """
    if not settings.GEMINI_API_KEY:
        raise AIError("GEMINI_API_KEY não configurada. Defina a variável de ambiente para usar a IA.")
    seconds = timeout or settings.AI_TIMEOUT_SECONDS
    try:
        from google import genai
        from google.genai import types

        client = genai.Client(
            api_key=settings.GEMINI_API_KEY,
            http_options=types.HttpOptions(timeout=seconds * 1000),
        )
        response = client.models.generate_content(model=settings.GEMINI_MODEL, contents=prompt)
    except Exception as exc:  # network / timeout / quota / auth errors from the SDK
        logger.exception("AI generation failed")
        if "timeout" in type(exc).__name__.lower() or "timed out" in str(exc).lower():
            raise AIError(f"A IA demorou mais de {seconds} segundos para responder. Tente novamente.") from exc
        raise AIError(f"Falha ao consultar a IA: {exc}") from exc
    text = (response.text or "").strip()
    if not text:
        raise AIError("A IA retornou uma resposta vazia.")
    return text
