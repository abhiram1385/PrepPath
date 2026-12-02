"""The language model, behind a small interface so the provider can be swapped.

Anything with stream(system, prompt) -> iterator of text pieces and
complete(system, prompt) -> text works. Tests use a fake one.
"""

import os
from collections.abc import Iterator
from typing import Protocol

from preppath import config


class LLM(Protocol):
    def stream(self, system: str, prompt: str) -> Iterator[str]: ...

    def complete(self, system: str, prompt: str) -> str: ...


class LLMError(RuntimeError):
    """The AI service failed. The message is safe to show to a student."""


class GeminiLLM:
    """Gemini through the google-genai SDK."""

    def __init__(self, api_key: str, model: str = config.LLM_MODEL):
        from google import genai

        self.model = model
        self._client = genai.Client(api_key=api_key)

    def stream(self, system: str, prompt: str) -> Iterator[str]:
        from google.genai import errors

        try:
            for piece in self._client.models.generate_content_stream(
                model=self.model, contents=prompt, config=self._config(system)
            ):
                if piece.text:
                    yield piece.text
        except errors.APIError as error:
            raise LLMError(_explain(error.code)) from error
        except OSError as error:  # network problems
            raise LLMError("Could not reach the AI service. Check the connection.") from error

    def complete(self, system: str, prompt: str) -> str:
        return "".join(self.stream(system, prompt))

    def _config(self, system: str):
        from google.genai import types

        return types.GenerateContentConfig(
            system_instruction=system,
            temperature=config.LLM_TEMPERATURE,
            max_output_tokens=config.LLM_MAX_OUTPUT_TOKENS,
        )


def _explain(code: int | None) -> str:
    if code == 429:
        return "The AI service's free limit is used up for now. Try again in a minute."
    if code in (401, 403):
        return "The AI service refused the API key. Check GEMINI_API_KEY in .env."
    return f"The AI service failed (error {code}). Try again."


def load_llm(env=None) -> GeminiLLM | None:
    """Gemini if the owner has allowed it and a key is set, else None."""
    if not config.LLM_ALLOWED:
        return None
    env = os.environ if env is None else env
    key = env.get("GEMINI_API_KEY", "").strip()
    return GeminiLLM(key) if key else None
