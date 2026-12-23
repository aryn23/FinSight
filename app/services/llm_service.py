from typing import Any

import httpx
from fastapi import HTTPException, status
from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.core.config import Settings, settings


def get_gemini_client(config: Settings | None = None) -> genai.Client:
    """Initialize a Google GenAI client using the configured API key.

    The API key is read exclusively from settings/.env and is never logged or
    returned in API error responses.
    """
    cfg = config or settings
    api_key = (cfg.gemini_api_key or "").strip()
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Gemini API key is not configured on the server.",
        )

    timeout_ms = max(1000, int(cfg.gemini_timeout_seconds * 1000))
    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=timeout_ms),
    )


def _map_api_error(exc: genai_errors.APIError) -> HTTPException:
    """Convert upstream Gemini API errors into safe, user-friendly HTTP errors."""
    code = getattr(exc, "code", None)
    if code in (401, 403):
        return HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Gemini API authentication failed. Please check the configured API key.",
        )
    if code == 429:
        return HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Gemini API rate limit exceeded. Please try again later.",
        )
    if code in (408, 504):
        return HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Gemini API request timed out. Please try again.",
        )
    return HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail="Gemini API returned an error while generating the response.",
    )


def generate_text(
    prompt: str,
    system_instruction: str | None = None,
    model: str | None = None,
    temperature: float | None = None,
    max_output_tokens: int | None = None,
    config: Settings | None = None,
    client: Any | None = None,
) -> str:
    """Generate text using Gemini with configurable parameters and error handling.

    This service is intentionally independent of ChromaDB and the RAG pipeline.
    """
    cleaned_prompt = (prompt or "").strip()
    if not cleaned_prompt:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Prompt cannot be empty.",
        )

    cfg = config or settings
    chosen_model = model or cfg.gemini_model
    chosen_temp = cfg.gemini_temperature if temperature is None else temperature
    chosen_max_tokens = (
        cfg.gemini_max_output_tokens
        if max_output_tokens is None
        else max_output_tokens
    )

    active_client = client if client is not None else get_gemini_client(config=cfg)
    gen_config = types.GenerateContentConfig(
        system_instruction=system_instruction,
        temperature=chosen_temp,
        max_output_tokens=chosen_max_tokens,
    )

    try:
        response = active_client.models.generate_content(
            model=chosen_model,
            contents=cleaned_prompt,
            config=gen_config,
        )
    except HTTPException:
        raise
    except genai_errors.APIError as exc:
        raise _map_api_error(exc)
    except (TimeoutError, httpx.TimeoutException):
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Gemini API request timed out. Please try again.",
        )
    except (ConnectionError, OSError, httpx.RequestError):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to reach the Gemini API due to a network error.",
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="An unexpected error occurred while calling the Gemini API.",
        )

    text = getattr(response, "text", None)
    if not isinstance(text, str) or not text.strip():
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Gemini API returned an empty or invalid response.",
        )

    return text.strip()
