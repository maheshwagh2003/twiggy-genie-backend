import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from functools import lru_cache
from typing import AsyncIterator

from openai import AsyncOpenAI

from app.config import get_settings
from app.core.exceptions import AppError

log = logging.getLogger("twiggy.llm")


@dataclass
class TextDelta:
    text: str


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str  # raw JSON string, exactly as the model produced it


@dataclass
class Usage:
    prompt_tokens: int
    completion_tokens: int


class LLMProvider(ABC):
    name: str = "llm"

    @abstractmethod
    def stream(self, messages: list[dict], tools: list[dict]) -> AsyncIterator[TextDelta | ToolCall | Usage]:
        """Yield TextDelta as text arrives, then ToolCall objects, then Usage."""


class OpenAICompatibleProvider(LLMProvider):
    def __init__(self, *, name, base_url, api_key, model, temperature, max_tokens, timeout, extra_body=None):
        self.name = name
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.extra_body = extra_body
        self.client = AsyncOpenAI(base_url=base_url, api_key=api_key, timeout=timeout, max_retries=2)

    async def stream(self, messages, tools):
        kwargs = dict(model=self.model, messages=messages, temperature=self.temperature,
                      max_tokens=self.max_tokens, stream=True, stream_options={"include_usage": True})
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        if self.extra_body:
            kwargs["extra_body"] = self.extra_body
        response = await self.client.chat.completions.create(**kwargs)

        pending: dict[int, dict] = {}
        usage = None
        async for chunk in response:
            if getattr(chunk, "usage", None):
                usage = chunk.usage
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            if delta.content:                       # reasoning_content is deliberately ignored
                yield TextDelta(delta.content)
            for tc in (delta.tool_calls or []):
                slot = pending.setdefault(tc.index, {"id": "", "name": "", "args": ""})
                if tc.id:
                    slot["id"] = tc.id
                if tc.function:
                    slot["name"] = slot["name"] or (tc.function.name or "")
                    if tc.function.arguments:
                        slot["args"] += tc.function.arguments
        for index in sorted(pending):
            slot = pending[index]
            if slot["name"]:
                yield ToolCall(slot["id"], slot["name"], slot["args"])
        if usage:
            yield Usage(getattr(usage, "prompt_tokens", 0) or 0, getattr(usage, "completion_tokens", 0) or 0)


_ALIASES = {
    "nvidia": "nvidia", "nvdia-nmi": "nvidia", "nvidia-nim": "nvidia", "nvidia_nim": "nvidia", "nim": "nvidia",
    "gemini": "gemini", "google": "gemini",
    "groq": "groq", "openrouter": "openrouter", "ollama": "ollama",
    "openai": "openai_compatible", "openai_compatible": "openai_compatible",
}
_DEFAULT_BASE_URLS = {
    "nvidia": "https://integrate.api.nvidia.com/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/",
    "groq": "https://api.groq.com/openai/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "ollama": "http://localhost:11434/v1",
}


def _not_configured(msg: str) -> AppError:
    return AppError(msg, code="llm_not_configured", status_code=503)


@lru_cache
def get_provider() -> LLMProvider:
    s = get_settings()
    kind = _ALIASES.get(s.llm_provider.strip().lower())
    if kind is None:
        raise _not_configured(f"Unsupported LLM_PROVIDER '{s.llm_provider}'")
    base_url = s.llm_base_url or _DEFAULT_BASE_URLS.get(kind, "")
    api_key = s.llm_api_key or ("ollama" if kind == "ollama" else "")
    if not base_url:
        raise _not_configured("LLM_BASE_URL is not set")
    if not api_key:
        raise _not_configured("LLM_API_KEY is not set")
    if not s.llm_model:
        raise _not_configured("LLM_MODEL is not set")
    extra_body = None
    if kind == "nvidia":  # provider-specific switch; other providers would reject unknown fields
        extra_body = {"chat_template_kwargs": {"enable_thinking": s.llm_enable_thinking}}
        if s.llm_enable_thinking:
            extra_body["reasoning_budget"] = 4096
    return OpenAICompatibleProvider(
        name=kind, base_url=base_url, api_key=api_key, model=s.llm_model, temperature=s.llm_temperature,
        max_tokens=s.llm_max_tokens, timeout=s.llm_timeout_seconds, extra_body=extra_body)