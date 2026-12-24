"""Interchangeable language model backends.

Two implementations: the Anthropic API and a local Ollama. Both get
the same prompt and return JSON matching the same schema, so
the extraction logic does not know which one is used.
"""

from __future__ import annotations

import logging
from typing import Protocol

import httpx

from ..config import Config
from .salvage import salvage_relationships
from .schema import ExtractionResult, validate_payload

log = logging.getLogger(__name__)


class BackendError(RuntimeError):
    """The backend call failed."""


class ExtractionBackend(Protocol):
    """Common interface: prompt in, validated result out."""

    name: str
    max_chunk_chars: int

    def complete(self, system: str, prompt: str) -> ExtractionResult: ...


class AnthropicBackend:
    """Anthropic Messages API with structured output."""

    name = "anthropic"

    def __init__(self, config: Config, *, max_tokens: int = 16_000) -> None:
        import anthropic  # imported here so an Ollama run does not need a key

        self._anthropic = anthropic
        self.client = anthropic.Anthropic(api_key=config.require_anthropic_key())
        self.model = config.anthropic_model
        self.max_tokens = max_tokens
        # Opus reads a long section at once, so chunks need not be small.
        self.max_chunk_chars = config.chunk_chars or 60_000

    def complete(self, system: str, prompt: str) -> ExtractionResult:
        try:
            response = self.client.messages.parse(
                model=self.model,
                max_tokens=self.max_tokens,
                system=system,
                messages=[{"role": "user", "content": prompt}],
                output_format=ExtractionResult,
            )
        except (self._anthropic.RateLimitError, self._anthropic.APIStatusError) as exc:
            raise BackendError(str(exc)) from exc

        if response.stop_reason == "refusal":
            log.warning("the model refused the section")
            return ExtractionResult()
        if response.parsed_output is None:
            raise BackendError("the model did not return a response matching the schema")
        return response.parsed_output


class OllamaBackend:
    """A local model through Ollama.

    Ollama forces the response into the JSON schema (`format`), so parsing is
    as reliable as with the API. Small models degrade in a long context,
    so chunks are smaller than with Anthropic.
    """

    name = "ollama"

    def __init__(self, config: Config) -> None:
        self.host = config.ollama_host.rstrip("/")
        self.model = config.ollama_model
        self.num_ctx = config.ollama_num_ctx
        self.num_predict = config.ollama_num_predict
        self.repeat_penalty = config.ollama_repeat_penalty
        self.max_chunk_chars = config.chunk_chars or 10_000
        self._schema = ExtractionResult.model_json_schema()
        self._client = httpx.Client(timeout=config.ollama_timeout)

    def close(self) -> None:
        self._client.close()

    def complete(self, system: str, prompt: str) -> ExtractionResult:
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "format": self._schema,
            "stream": False,
            # Thinking mode slows things down many times over and does not help extraction.
            "think": False,
            "options": {
                "temperature": 0,
                "num_ctx": self.num_ctx,
                # A small model sometimes gets stuck in a repetition loop and generates the same
                # row until the context fills up. Without this cap a single chunk
                # can take ten minutes.
                "num_predict": self.num_predict,
                # qwen3's own default is 1.0, i.e. no repetition penalty,
                # which directly causes repetition loops in dense text.
                "repeat_penalty": self.repeat_penalty,
            },
        }
        try:
            response = self._client.post(f"{self.host}/api/chat", json=payload)
            response.raise_for_status()
            data = response.json()
        except httpx.HTTPError as exc:
            raise BackendError(f"Ollama did not respond ({self.host}): {exc}") from exc

        content = data.get("message", {}).get("content", "")
        if not content.strip():
            return ExtractionResult()

        if data.get("done_reason") == "length":
            log.warning(
                "%s hit the token limit (%s) - the response was cut off",
                self.model,
                self.num_predict,
            )

        # A truncated response is salvaged row by row; an intact one passes straight through.
        rows = salvage_relationships(content)
        if not rows:
            return ExtractionResult()

        # A small model can produce a row that matches the schema but is invalid
        # in content, so the same validation as elsewhere.
        return validate_payload(rows)


def get_backend(config: Config) -> ExtractionBackend:
    """Choose the backend from the MGT_BACKEND setting."""
    backend = config.backend.lower()
    if backend == "anthropic":
        return AnthropicBackend(config)
    if backend == "ollama":
        return OllamaBackend(config)
    raise ValueError(f"unknown backend: {config.backend} (anthropic or ollama)")
