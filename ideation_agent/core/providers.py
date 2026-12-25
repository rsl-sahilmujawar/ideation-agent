"""The model services the agent can run on. Everything that differs between them is here.

To add a service with an OpenAI-compatible API, add a `Provider` that uses `_openai_compatible`.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .errors import ProviderError

if TYPE_CHECKING:  # Strands is slow to import, so it is loaded only when a model is built
    from strands.models import Model

TEMPERATURE = 0.2
CLIENT_RETRIES = 4  # the OpenAI client waits as long as a rate-limited service asks before each of these


@dataclass(frozen=True)
class Provider:
    name: str  # the value of --provider
    title: str
    default_model: str
    default_host: str
    default_num_ctx: int  # the longest prompt plus reply, in tokens, that the agent will send
    build: Callable[[str, str, int], Model]  # model ID, host, context window
    unreachable_hint: str
    missing_model_hint: str  # may use {model}
    host_env: str | None = None  # environment variable that overrides default_host
    api_key_env: str | None = None
    remote: bool = False  # whether what the user types leaves this machine

    def api_key(self) -> str:
        key = os.environ.get(self.api_key_env, "").strip() if self.api_key_env else ""
        if not key:
            raise ProviderError(f"{self.title} needs an API key. Set {self.api_key_env} and run again.")
        return key

    def is_permanent(self, exc: BaseException) -> bool:
        """True if trying again cannot help: a missing model, a refused key, or a request that is too large."""
        return _is_missing_model(exc) or _status(exc) in (401, 403, 413)

    def describe_failure(self, exc: BaseException, model_id: str, host: str) -> str:
        """A short, actionable explanation of why a model call failed."""
        status = _status(exc)
        if status in (401, 403):
            return f"{self.title} refused the API key. Check {self.api_key_env}, and that it may use '{model_id}'."
        if status == 413:
            return f"The prompt is larger than {self.title} accepts from your plan. Use a plan with higher limits."
        if status == 429:
            return f"{self.title}'s rate limit was reached. Wait and try again, or use a plan with higher limits."
        if _is_missing_model(exc):
            hint = self.missing_model_hint.format(model=model_id)
            return f"The model '{model_id}' is not available on {host}. {hint}"
        if _is_connection_error(exc):
            return f"Could not reach {self.title} at {host}. {self.unreachable_hint}"
        detail = " ".join(str(exc).split())[:200] or type(exc).__name__
        return f"The model did not return a usable reply ({detail})."


# ---------------------------------------------------------------- reading errors


def _chain(exc: BaseException | None) -> Iterator[BaseException]:
    """The error and its causes. Strands wraps the client's errors, and only the original has the HTTP status."""
    while exc is not None:
        yield exc
        exc = exc.__cause__


def _status(exc: BaseException) -> int | None:
    codes = (getattr(e, "status_code", None) for e in _chain(exc))
    return next((code for code in codes if isinstance(code, int)), None)


def _is_missing_model(exc: BaseException) -> bool:
    text = str(exc).lower()
    return _status(exc) == 404 or ("model" in text and "not found" in text)


def _is_connection_error(exc: BaseException) -> bool:
    names = {cls.__name__ for e in _chain(exc) for cls in type(e).__mro__}
    known = {"ConnectError", "ConnectionError", "ConnectTimeout", "APIConnectionError"}
    return bool(names & known) or "connection refused" in str(exc).lower()


# ---------------------------------------------------------------- the services


def _build_ollama(model_id: str, host: str, num_ctx: int) -> Model:
    from strands.models.ollama import OllamaModel

    return OllamaModel(host=host, model_id=model_id, temperature=TEMPERATURE, options={"num_ctx": num_ctx})


def _openai_compatible(model_id: str, host: str, api_key: str) -> Model:
    try:
        from strands.models.openai import OpenAIModel
    except ImportError as exc:
        raise ProviderError('This provider needs an extra package. Run: pip install -e ".[groq]"') from exc

    return OpenAIModel(
        client_args={"base_url": host, "api_key": api_key, "max_retries": CLIENT_RETRIES},
        model_id=model_id,
        params={"temperature": TEMPERATURE},
    )


def _build_groq(model_id: str, host: str, _num_ctx: int) -> Model:
    return _openai_compatible(model_id, host, GROQ.api_key())


OLLAMA = Provider(
    name="ollama",
    title="Ollama",
    default_model="llama3.1:latest",
    default_host="http://localhost:11434",
    # Asked of Ollama for every call. Its own default is small (2,048 or 4,096, depending on version and free
    # memory) and it cuts longer prompts from the start without an error, which drops the system prompt.
    # llama3.1 supports 131,072; 16,384 fits every prompt measured so far, with room for output.
    default_num_ctx=16384,
    build=_build_ollama,
    unreachable_hint="Check that `ollama serve` is running.",
    missing_model_hint="Run `ollama pull {model}`, or pass --model.",
    host_env="OLLAMA_HOST",
)

GROQ = Provider(
    name="groq",
    title="Groq",
    # The model must support JSON-schema output, and on Groq only some do.
    default_model="openai/gpt-oss-120b",
    default_host="https://api.groq.com/openai/v1",
    default_num_ctx=131072,
    build=_build_groq,
    unreachable_hint="Check your internet connection.",
    missing_model_hint="Pass --model with one listed at https://console.groq.com/docs/structured-outputs.",
    api_key_env="GROQ_API_KEY",
    remote=True,
)

PROVIDERS = {provider.name: provider for provider in (OLLAMA, GROQ)}
