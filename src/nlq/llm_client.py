"""
llm_client.py
-------------
The only file that talks to the LLM provider. Everything else calls `generate(instructions, prompt, shape)` and gets back
a checked Pydantic object, or one of two errors:

  LLMUnavailable  no key, no internet, rate limit, or any other provider problem
  LLMBadReply     the model answered twice, but never in the expected shape

Tests use a fake client with the same `generate` method, so they need no key and no internet.
"""

from typing import Optional, Type, TypeVar

from pydantic import BaseModel, ValidationError

from nlq import config

Shape = TypeVar("Shape", bound=BaseModel)


class LLMError(Exception):
    pass


class LLMUnavailable(LLMError):
    pass


class LLMRateLimited(LLMUnavailable):
    pass


class LLMBadReply(LLMError):
    pass


class GeminiClient:
    def __init__(self, api_key: Optional[str] = None, model: str = config.MODEL):
        self.model = model
        self.calls = 0                                  # counted so the benchmark can report calls per question
        self._key = api_key or config.api_key()
        self._client = None

    def _connect(self):
        if not self._key:
            raise LLMUnavailable(f"No API key. Add {config.KEY_NAME} to the .env file.")
        if self._client is None:
            from google import genai                    # imported here so the rest of the project works without it
            from google.genai import types
            self._client = genai.Client(api_key=self._key, http_options=types.HttpOptions(timeout=config.LLM_TIMEOUT_SECONDS * 1000))
        return self._client

    def _send(self, instructions: str, prompt: str, shape: Type[Shape], temperature: float) -> str:
        client = self._connect()
        from google.genai import types
        self.calls += 1
        try:
            reply = client.models.generate_content(model=self.model, contents=prompt, config=types.GenerateContentConfig(
                system_instruction=instructions, temperature=temperature, response_mime_type="application/json", response_schema=shape))
        except Exception as error:                      # network, rate limit, bad key, server error
            kind = LLMRateLimited if getattr(error, "code", None) == 429 else LLMUnavailable
            raise kind(f"{type(error).__name__}: {str(error).replace(self._key, '<key>')[:600]}") from None
        return reply.text or ""

    def generate(self, instructions: str, prompt: str, shape: Type[Shape], temperature: float = config.TEMPERATURE) -> Shape:
        problem = ""
        for _ in range(config.LLM_ATTEMPTS):
            text = self._send(instructions, prompt, shape, temperature)
            try:
                return shape.model_validate_json(text)
            except ValidationError as error:
                problem = str(error)[:200]
        raise LLMBadReply(f"The reply did not match {shape.__name__}: {problem}")
