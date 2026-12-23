"""Official async SDK adapters with no SDK retries and no persistence.

Custom httpx clients/transports are injection points for offline protocol tests.
No driver fallback, dynamic package install, Azure/Vertex/Bedrock authentication.
"""
from __future__ import annotations

from dataclasses import dataclass
import os
from typing import Mapping

from ..contracts.config import LLMProfile
from ..contracts.llm import LLMRequest


@dataclass(frozen=True)
class NativeUsageDetails:
    """Separate native detail, NOT an extra field on the frozen 15-field record."""
    cache_read_input_tokens: int | None = None
    cache_creation_input_tokens: int | None = None
    thoughts_tokens: int | None = None
    total_tokens: int | None = None


@dataclass(frozen=True)
class ProviderResult:
    text: str | None
    input_tokens: int | None = None
    output_tokens: int | None = None
    usage_details: NativeUsageDetails | None = None


class ProviderFailure(Exception):
    """A sanitized code only. Never expose SDK response/error/header bodies."""
    def __init__(self, code: str, retryable: bool = False):
        super().__init__(code)
        self.code = code
        self.retryable = retryable


def _tokens(value) -> int | None:
    return value if type(value) is int and value >= 0 else None


def classify_error(exc: Exception) -> ProviderFailure:
    if isinstance(exc, ProviderFailure):
        return exc
    status = getattr(exc, "status_code", None)
    if status is None:
        status = getattr(exc, "code", None)
    if status in (401, 403):
        return ProviderFailure("authentication")
    if status == 429:
        return ProviderFailure("rate_limit", True)
    if type(status) is int and 500 <= status < 600:
        return ProviderFailure("server_error", True)
    # SDK/httpx connection failures only; timeout is not an automatic extra bill.
    import httpx
    if isinstance(exc, httpx.ConnectError) or type(exc).__name__ == "APIConnectionError":
        return ProviderFailure("connection", True)
    if isinstance(exc, (TimeoutError, httpx.TimeoutException)) or "Timeout" in type(exc).__name__:
        return ProviderFailure("timeout")
    if isinstance(exc, (ImportError, ModuleNotFoundError)):
        return ProviderFailure("missing_dependency")
    if isinstance(exc, (TypeError, ValueError)) or status in (400, 404, 405, 422):
        return ProviderFailure("unsupported_request")
    if type(exc).__module__.startswith(("openai", "anthropic", "google.genai")):
        return ProviderFailure("sdk_error")
    return ProviderFailure("internal_error")


class SDKProvider:
    def __init__(self, profile: LLMProfile, *, http_client=None, transport=None,
                 environ: Mapping[str, str] | None = None):
        self.profile = profile
        self.http_client = http_client
        self.transport = transport
        self.environ = os.environ if environ is None else environ

    async def generate(self, request: LLMRequest) -> ProviderResult:
        key = self.profile.api_key or self.environ.get(self.profile.env_key)
        if not key:
            raise ProviderFailure("missing_credentials")
        try:
            if self.profile.driver == "openai":
                return await self._openai(request, key)
            if self.profile.driver == "anthropic":
                return await self._anthropic(request, key)
            if self.profile.driver == "google-genai":
                return await self._google(request, key)
            raise ProviderFailure("unsupported_driver")
        except Exception as exc:
            failure = classify_error(exc)
            if failure.code == "internal_error":
                raise RuntimeError("provider_internal_error") from None
            raise failure from None

    async def _openai(self, request: LLMRequest, key: str) -> ProviderResult:
        from openai import AsyncOpenAI
        options = {"api_key": key, "max_retries": 0, "timeout": request.context.timeout_wall_seconds}
        if self.profile.base_url:
            options["base_url"] = self.profile.base_url
        if self.http_client is not None:
            options["http_client"] = self.http_client
        elif self.transport is not None:
            import httpx
            options["http_client"] = httpx.AsyncClient(transport=self.transport)
        usage = None
        fragments = []
        length = 0
        finished = False
        valid = True
        async with AsyncOpenAI(**options) as client:
            options_body = {
                "model": request.model,
                "messages": [{"role": "system", "content": request.prompt.system_text},
                             {"role": "user", "content": request.prompt.user_text}],
                "max_completion_tokens": request.max_output_tokens,
                "stream": True,
            }
            # Opt-in only: a gateway may reject json_object on a streamed request
            # (500) or any non-streamed request (400). The strict parser accepts
            # plain text JSON either way, so "text" is the safe default.
            if self.profile.response_format == "json_object":
                options_body["response_format"] = {"type": "json_object"}
            stream = await client.chat.completions.create(**options_body)
            # Close on cancellation/partial output. No gateway-specific stream_options.
            try:
                async with stream:
                    async for chunk in stream:
                        chunk_usage = getattr(chunk, "usage", None)
                        if chunk_usage is not None:
                            usage = chunk_usage
                        choices = getattr(chunk, "choices", None)
                        if choices == [] and chunk_usage is not None:
                            continue
                        if not isinstance(choices, list) or len(choices) != 1:
                            valid = False
                            continue
                        choice = choices[0]
                        delta = getattr(choice, "delta", None)
                        if (type(getattr(choice, "index", None)) is not int
                                or choice.index != 0 or delta is None):
                            valid = False
                            continue
                        content = getattr(delta, "content", None)
                        reason = getattr(choice, "finish_reason", None)
                        if (getattr(delta, "tool_calls", None) is not None
                                or getattr(delta, "function_call", None) is not None
                                or getattr(delta, "refusal", None) is not None
                                or getattr(delta, "role", None) not in (None, "assistant")):
                            valid = False
                        if content is not None:
                            if not isinstance(content, str) or finished:
                                valid = False
                            elif valid:
                                length += len(content)
                                if length > 12000:
                                    valid = False
                                    fragments.clear()
                                else:
                                    fragments.append(content)
                        if reason is not None:
                            if finished or reason != "stop":
                                valid = False
                            finished = True
            except Exception as exc:
                import httpx
                if isinstance(exc, (httpx.ReadError, httpx.RemoteProtocolError)):
                    raise ProviderFailure("stream_interrupted") from None
                failure = classify_error(exc)
                if failure.retryable:
                    # A stream already opened: no retry of a possibly billable reply.
                    raise ProviderFailure("stream_interrupted") from None
                raise
        text = "".join(fragments) if valid and finished else None
        details = getattr(usage, "prompt_tokens_details", None) if usage else None
        return ProviderResult(text, _tokens(getattr(usage, "prompt_tokens", None)),
                              _tokens(getattr(usage, "completion_tokens", None)),
                              NativeUsageDetails(cache_read_input_tokens=_tokens(getattr(details, "cached_tokens", None)),
                                                 total_tokens=_tokens(getattr(usage, "total_tokens", None))))

    async def _anthropic(self, request: LLMRequest, key: str) -> ProviderResult:
        from anthropic import AsyncAnthropic
        options = {"api_key": key, "max_retries": 0, "timeout": request.context.timeout_wall_seconds}
        if self.profile.base_url:
            options["base_url"] = self.profile.base_url
        if self.http_client is not None:
            options["http_client"] = self.http_client
        elif self.transport is not None:
            import httpx
            options["http_client"] = httpx.AsyncClient(transport=self.transport)
        async with AsyncAnthropic(**options) as client:
            response = await client.messages.create(
                model=request.model, system=request.prompt.system_text,
                messages=[{"role": "user", "content": request.prompt.user_text}],
                max_tokens=request.max_output_tokens,
            )
        usage = getattr(response, "usage", None)
        blocks = getattr(response, "content", None) or []
        text = ("".join(block.text for block in blocks)
                if blocks and all(getattr(block, "type", None) == "text" and
                                  isinstance(getattr(block, "text", None), str) for block in blocks) else None)
        return ProviderResult(text, _tokens(getattr(usage, "input_tokens", None)),
                              _tokens(getattr(usage, "output_tokens", None)),
                              NativeUsageDetails(
                                  cache_read_input_tokens=_tokens(getattr(usage, "cache_read_input_tokens", None)),
                                  cache_creation_input_tokens=_tokens(getattr(usage, "cache_creation_input_tokens", None))))

    async def _google(self, request: LLMRequest, key: str) -> ProviderResult:
        from google import genai
        from google.genai import types
        # google-genai's retry attempts includes the first attempt: 1 disables retries.
        options = {"timeout": max(1, int(request.context.timeout_wall_seconds * 1000)),
                   "retry_options": types.HttpRetryOptions(attempts=1)}
        if self.profile.base_url:
            options["base_url"] = self.profile.base_url
        if self.transport is not None:
            options["async_client_args"] = {"transport": self.transport}
        if self.http_client is not None:
            # Native client supports httpx injection through HttpOptions.
            options["httpx_async_client"] = self.http_client
        client = genai.Client(api_key=key, vertexai=False, http_options=types.HttpOptions(**options))
        async with client.aio as aio:
            response = await aio.models.generate_content(
                model=request.model, contents=request.prompt.user_text,
                config=types.GenerateContentConfig(
                    system_instruction=request.prompt.system_text,
                    max_output_tokens=request.max_output_tokens,
                    response_mime_type="application/json",
                ),
            )
        usage = getattr(response, "usage_metadata", None)
        candidates = response.candidates or []
        parts = candidates[0].content.parts if len(candidates) == 1 and candidates[0].content else []
        text = ("".join(part.text or "" for part in parts if not part.thought)
                if parts and all(part.text is not None for part in parts) else None)
        return ProviderResult(text, _tokens(getattr(usage, "prompt_token_count", None)),
                              _tokens(getattr(usage, "candidates_token_count", None)),
                              NativeUsageDetails(
                                  cache_read_input_tokens=_tokens(getattr(usage, "cached_content_token_count", None)),
                                  thoughts_tokens=_tokens(getattr(usage, "thoughts_token_count", None)),
                                  total_tokens=_tokens(getattr(usage, "total_token_count", None))))
