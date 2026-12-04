"""The language model, behind a small interface so the provider can be swapped.

Anything with stream(system, prompt) -> iterator of text pieces and
complete(system, prompt) -> text works. Tests use a fake one.

For agentic Ask (Phase 10) a model may also have agent(system, prompt, tools),
which returns a session: stream(final) gives one turn's text, after which `calls`
holds the tools the model asked for (empty when it answered), and respond(results)
sends our results back. Only our code runs tools (preppath/chat/tools.py); Gemini's
own automatic function calling is switched off.
"""

import json
import os
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Protocol

from preppath import config
from preppath.chat import prompt


class LLM(Protocol):
    def stream(self, system: str, prompt: str) -> Iterator[str]: ...

    def complete(self, system: str, prompt: str) -> str: ...


class LLMError(RuntimeError):
    """The AI service failed. The message is safe to show to a student."""


@dataclass
class ToolCall:
    name: str
    args: dict = field(default_factory=dict)


class CountedLLM:
    """A model, counting the calls one answer makes (monitoring and evaluation).
    Every agent turn counts as a call."""

    def __init__(self, llm):
        self.llm, self.calls = llm, 0

    def __getattr__(self, name):
        # Only a model that has agent() gets one here, so hasattr(counted, "agent") tells.
        if name == "agent":
            start = getattr(self.llm, "agent")
            return lambda *args, **kwargs: _CountedSession(self, start(*args, **kwargs))
        return getattr(self.llm, name)

    def complete(self, *args, **kwargs):
        self.calls += 1
        return self.llm.complete(*args, **kwargs)

    def stream(self, *args, **kwargs):
        self.calls += 1
        return self.llm.stream(*args, **kwargs)


class _CountedSession:
    def __init__(self, counter: CountedLLM, session):
        self.counter, self.session = counter, session

    @property
    def calls(self) -> list[ToolCall]:
        return self.session.calls

    def stream(self, final: bool = False) -> Iterator[str]:
        self.counter.calls += 1
        return self.session.stream(final)

    def respond(self, results: list[tuple[str, dict]]) -> None:
        self.session.respond(results)


class GeminiLLM:
    """Gemini through the google-genai SDK."""

    def __init__(self, api_key: str, model: str = config.LLM_MODEL):
        from google import genai

        self.model = model
        self._client = genai.Client(api_key=api_key)

    def stream(self, system: str, prompt: str) -> Iterator[str]:
        """A busy model is asked again (config.LLM_RETRIES) if nothing was shown yet."""
        from google.genai import errors

        for attempt in range(config.LLM_RETRIES + 1):
            shown = False
            try:
                for piece in self._client.models.generate_content_stream(
                    model=self.model, contents=prompt, config=self._config(system)
                ):
                    if piece.text:
                        shown = True
                        yield piece.text
                return
            except errors.APIError as error:
                if shown or attempt == config.LLM_RETRIES or error.code not in config.LLM_RETRY_CODES:
                    raise LLMError(_explain(error.code)) from error
            except OSError as error:  # network problems
                raise LLMError("Could not reach the AI service. Check the connection.") from error
            getattr(self, "sleep", time.sleep)(config.LLM_RETRY_SECONDS)

    def complete(self, system: str, prompt: str) -> str:
        return "".join(self.stream(system, prompt))

    def complete_json(self, system: str, prompt: str, schema: dict,
                      max_output_tokens: int = config.LLM_MAX_OUTPUT_TOKENS):
        """The model's reply as parsed JSON that follows `schema` (a JSON Schema).

        Used for laptop jobs such as drafting topics, never for chat answers.
        """
        from google.genai import errors, types

        settings = types.GenerateContentConfig(
            system_instruction=system,
            temperature=config.LLM_TEMPERATURE,
            max_output_tokens=max_output_tokens,
            response_mime_type="application/json",
            response_json_schema=schema,
        )
        try:
            response = self._client.models.generate_content(
                model=self.model, contents=prompt, config=settings)
        except errors.APIError as error:
            raise LLMError(_explain(error.code)) from error
        except OSError as error:
            raise LLMError("Could not reach the AI service. Check the connection.") from error
        text = response.text or ""
        try:
            return json.loads(text)
        except json.JSONDecodeError as error:
            raise LLMError("The AI service's reply was not complete JSON (it may have been cut "
                           "off by the output limit).") from error

    def agent(self, system: str, prompt: str, tools: list[dict]) -> "GeminiAgent":
        """A tool-using conversation for one answer (preppath/chat/chat.py runs the loop)."""
        return GeminiAgent(self, system, prompt, tools)

    def _config(self, system: str):
        from google.genai import types

        return types.GenerateContentConfig(
            system_instruction=system,
            temperature=config.LLM_TEMPERATURE,
            max_output_tokens=config.LLM_MAX_OUTPUT_TOKENS,
        )


class GeminiAgent:
    """One answer's turns with tools. Checked with real calls in Phase 10a: the
    model's turn must be sent back exactly as received (its thought signatures,
    empty parts included), or Gemini refuses it with error 400."""

    def __init__(self, llm: GeminiLLM, system: str, prompt: str, tools: list[dict]):
        from google.genai import types

        self.llm, self.system = llm, system
        self.declarations = [types.FunctionDeclaration(
            name=tool["name"], description=tool["description"], parameters_json_schema=tool["parameters"])
            for tool in tools]
        self.contents = [types.Content(role="user", parts=[types.Part(text=prompt)])]
        self.calls: list[ToolCall] = []
        self._parts = []

    def stream(self, final: bool = False) -> Iterator[str]:
        """One turn. final: no tools are sent, with a note to answer now (checked in
        10d: with the tools still declared, mode NONE did not stop a call after
        earlier tool turns). A busy model is asked again (config.LLM_RETRIES) if
        nothing was shown yet."""
        from google.genai import errors, types

        self.calls, self._parts = [], []
        contents = self.contents
        if final:
            last = self.contents[-1]
            contents = self.contents[:-1] + [types.Content(
                role="user", parts=[*last.parts, types.Part(text=prompt.TOOLS_DONE)])]
        for attempt in range(config.LLM_RETRIES + 1):
            parts, shown = [], False
            try:
                for chunk in self.llm._client.models.generate_content_stream(
                    model=self.llm.model, contents=contents, config=self._config(final)
                ):
                    candidate = chunk.candidates[0] if chunk.candidates else None
                    for part in (candidate.content.parts or []) if candidate and candidate.content else []:
                        parts.append(part)
                        if part.text and not part.thought:
                            shown = True
                            yield part.text
                self._parts = parts
                self.calls = [ToolCall(p.function_call.name or "", dict(p.function_call.args or {}))
                              for p in parts if p.function_call]
                return
            except errors.APIError as error:
                if shown or attempt == config.LLM_RETRIES or error.code not in config.LLM_RETRY_CODES:
                    raise LLMError(_explain(error.code)) from error
            except OSError as error:
                raise LLMError("Could not reach the AI service. Check the connection.") from error
            getattr(self.llm, "sleep", time.sleep)(config.LLM_RETRY_SECONDS)

    def respond(self, results: list[tuple[str, dict]]) -> None:
        """The model's last turn, unchanged, then our result for each of its calls."""
        from google.genai import types

        self.contents.append(types.Content(role="model", parts=self._parts))
        self.contents.append(types.Content(role="user", parts=[
            types.Part.from_function_response(name=name, response=response) for name, response in results]))

    def _config(self, final: bool):
        from google.genai import types

        settings = dict(system_instruction=self.system, temperature=config.LLM_TEMPERATURE,
                        max_output_tokens=config.LLM_MAX_OUTPUT_TOKENS)
        if final:
            return types.GenerateContentConfig(**settings)
        return types.GenerateContentConfig(
            **settings,
            tools=[types.Tool(function_declarations=self.declarations)],
            tool_config=types.ToolConfig(function_calling_config=types.FunctionCallingConfig(mode="AUTO")),
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )


def _explain(code: int | None) -> str:
    if code == 429:
        return "The AI service's free limit is used up for now. Try again in a minute."
    if code in (401, 403):
        return "The AI service refused the API key. Check GEMINI_API_KEY in .env."
    if code == 503:
        return "The AI service is busy right now. Try again in a minute."
    return f"The AI service failed (error {code}). Try again."


def load_llm(env=None) -> GeminiLLM | None:
    """Gemini if the owner has allowed it and a key is set, else None."""
    if not config.LLM_ALLOWED:
        return None
    env = os.environ if env is None else env
    key = env.get("GEMINI_API_KEY", "").strip()
    return GeminiLLM(key) if key else None
