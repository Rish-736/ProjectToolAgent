"""Connections to AI models. The rest of the app only knows the AiProvider interface.

Two kinds are supported: Anthropic, and any service that speaks the OpenAI chat format. The second
covers OpenAI itself and programs such as Ollama that run a model on this computer.
"""

import base64
import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, TypeVar
from urllib.parse import urlsplit

import anthropic
import httpx2
from pydantic import BaseModel, ValidationError

log = logging.getLogger(__name__)
Answer = TypeVar("Answer", bound=BaseModel)

DEFAULT_ANTHROPIC_MODEL = "claude-opus-5-6"
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
_TIMEOUT_SECONDS = 900
_UNUSABLE = "The AI model's answer was incomplete or did not have the expected form. Try again. If it keeps happening, use another model."


class AiError(Exception):
    """The AI step failed. The message is shown to the user as it is."""


@dataclass
class Picture:
    label: str
    path: Path

    @property
    def data(self) -> str:
        return base64.standard_b64encode(self.path.read_bytes()).decode("ascii")


class AiProvider(Protocol):
    name: str
    model: str
    is_local: bool

    def ask(self, instructions: str, text: str, form: type[Answer], pictures: list[Picture] | None = None) -> Answer:
        """Raise AiError if there is no usable answer."""
        ...


class AnthropicProvider:
    name = "Anthropic"
    is_local = False

    def __init__(self, model: str, api_key: str | None) -> None:
        self.model = model
        try:
            # Without a key, the library looks for ANTHROPIC_API_KEY or an existing sign-in.
            self._client = anthropic.Anthropic(api_key=api_key, timeout=_TIMEOUT_SECONDS)
        except anthropic.AnthropicError as exc:
            raise AiError("No Anthropic key or sign-in was found. Add PTA_AI_API_KEY to the .env file.") from exc

    def ask(self, instructions: str, text: str, form: type[Answer], pictures: list[Picture] | None = None) -> Answer:
        content: list[dict[str, object]] = []
        for picture in pictures or []:
            source = {"type": "base64", "media_type": "image/png", "data": picture.data}
            content += [{"type": "text", "text": picture.label}, {"type": "image", "source": source}]
        content.append({"type": "text", "text": text})
        try:
            with self._client.beta.messages.stream(
                model=self.model,
                max_tokens=64000,
                system=instructions,
                messages=[{"role": "user", "content": content}],
                output_config={
                    "effort": "medium",
                    "format": {"type": "json_schema", "schema": anthropic.transform_schema(form)},
                },
                # If a safety filter declines by mistake, another Claude model answers instead.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            ) as stream:
                message = stream.get_final_message()
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as exc:
            raise AiError("Anthropic did not accept the key. Check PTA_AI_API_KEY in the .env file.") from exc
        except anthropic.NotFoundError as exc:
            raise AiError(f"Anthropic does not know the model “{self.model}”. Check PTA_AI_MODEL.") from exc
        except anthropic.RateLimitError as exc:
            raise AiError("Anthropic is limiting requests right now. Wait a few minutes and try again.") from exc
        except anthropic.APIStatusError as exc:
            raise AiError(f"Anthropic reported a problem ({exc.status_code}): {_short(exc.message)}") from exc
        except anthropic.APIConnectionError as exc:
            raise AiError("Anthropic could not be reached. Check your internet connection.") from exc
        except (TypeError, anthropic.AnthropicError) as exc:
            # The library reports missing credentials only when the first request is made.
            log.warning("Anthropic request could not be sent: %s", exc)
            raise AiError("No Anthropic key or sign-in was found. Add PTA_AI_API_KEY to the .env file.") from exc

        if message.stop_reason == "refusal":
            raise AiError("The AI model declined to analyze these documents.")
        if message.stop_reason != "end_turn":
            log.warning("AI answer stopped early: %s", message.stop_reason)
            raise AiError(_UNUSABLE)
        # The answer is the last text block. Read the stop reason first: a stopped answer is cut short.
        answer = next((b.text for b in reversed(message.content) if b.type == "text"), "")
        try:
            return form.model_validate_json(answer)
        except ValidationError as exc:
            log.warning("Unusable AI answer: %s", type(exc).__name__)
            raise AiError(_UNUSABLE) from exc


class OpenAiCompatibleProvider:
    def __init__(self, model: str, api_key: str | None, base_url: str, transport: httpx2.BaseTransport | None = None) -> None:
        parts = urlsplit(base_url)
        self.is_local = parts.hostname in _LOCAL_HOSTS
        if not parts.hostname or parts.scheme not in ("https", "http") or (parts.scheme == "http" and not self.is_local):
            raise AiError("PTA_AI_BASE_URL must start with https://. Only a program on this computer may use http://.")
        self.name = "A model on this computer" if self.is_local else parts.hostname
        self.model = model
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._url = f"{base_url.rstrip('/')}/chat/completions"
        self._client = httpx2.Client(headers=headers, timeout=_TIMEOUT_SECONDS, transport=transport)

    def ask(self, instructions: str, text: str, form: type[Answer], pictures: list[Picture] | None = None) -> Answer:
        content: list[dict[str, object]] = []
        for picture in pictures or []:
            url = f"data:image/png;base64,{picture.data}"
            content += [{"type": "text", "text": picture.label}, {"type": "image_url", "image_url": {"url": url}}]
        content.append({"type": "text", "text": text})
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": instructions}, {"role": "user", "content": content}],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": form.__name__, "strict": True, "schema": form.model_json_schema()},
            },
        }
        try:
            response = self._client.post(self._url, json=body)
        except httpx2.TimeoutException as exc:
            raise AiError(f"{self.name} took too long to answer.") from exc
        except httpx2.HTTPError as exc:
            hint = "Is the program running?" if self.is_local else "Check your internet connection."
            raise AiError(f"{self.name} could not be reached. {hint}") from exc
        if response.status_code in (401, 403):
            raise AiError(f"{self.name} did not accept the key. Check PTA_AI_API_KEY in the .env file.")
        if response.status_code == 404:
            raise AiError(f"{self.name} does not know the model “{self.model}”, or PTA_AI_BASE_URL is wrong.")
        if response.status_code == 429:
            raise AiError(f"{self.name} refused because of a usage or credit limit. Check your account, or wait and try again.")
        if response.is_error:
            raise AiError(f"{self.name} reported a problem ({response.status_code}): {_short(response.text)}")
        try:
            choice = response.json()["choices"][0]
            if choice["message"].get("refusal"):
                raise AiError("The AI model declined to analyze these documents.")
            if choice.get("finish_reason") != "stop":
                raise AiError(_UNUSABLE)
            return form.model_validate_json(choice["message"]["content"])
        except (KeyError, IndexError, TypeError, json.JSONDecodeError, ValidationError) as exc:
            log.warning("Unusable AI answer: %s", type(exc).__name__)
            raise AiError(_UNUSABLE) from exc


def _short(text: str) -> str:
    return " ".join(str(text).split())[:300]


def configured_provider() -> AiProvider | None:
    """None when AI is not set up. Raise AiError when the settings are wrong."""
    kind = os.environ.get("PTA_AI_PROVIDER", "").strip().lower()
    model = os.environ.get("PTA_AI_MODEL", "").strip()
    key = os.environ.get("PTA_AI_API_KEY", "").strip() or None
    if not kind:
        return None
    if kind == "anthropic":
        return AnthropicProvider(model or DEFAULT_ANTHROPIC_MODEL, key)
    if kind == "openai-compatible":
        if not model:
            raise AiError("PTA_AI_MODEL is missing in the .env file. Enter the name of the model to use.")
        base_url = os.environ.get("PTA_AI_BASE_URL", "").strip() or "https://api.openai.com/v1"
        return OpenAiCompatibleProvider(model, key, base_url)
    raise AiError("PTA_AI_PROVIDER must be “anthropic” or “openai-compatible”.")
