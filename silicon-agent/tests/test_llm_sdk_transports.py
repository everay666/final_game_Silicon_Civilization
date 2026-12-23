"""Real official SDKs over httpx.MockTransport: never a paid API/network."""
import asyncio
import importlib
import json

import httpx
import pytest

from silicon_agent.contracts.config import LLMProfile
from silicon_agent.contracts.llm import LLMRequest, RequestContext
from silicon_agent.llm.provider import ProviderFailure, SDKProvider
from silicon_agent.llm.prompts import build_prompt


DRIVERS = ("openai", "anthropic", "google-genai")
ID = {"run_id": "r", "request_id": "q", "agent_id": "a", "topic_id": "p"}
OUTPUT = json.dumps({**ID, "candidate_index": 0})


def require_sdk(driver):
    pytest.importorskip({"google-genai": "google.genai"}.get(driver, driver))


def request():
    return LLMRequest(
        context=RequestContext(run_id="r", request_id="q", agent_id="a", alliance_id=None,
                               topic_id="p", target_id=None, submitted_at_sim_time=0.0,
                               valid_until_sim_time=10.0, submitted_at_wall_time=1.0,
                               timeout_wall_seconds=3.0),
        prompt=build_prompt(**ID, candidates=[{"kind": "vote"}]),
        provider="controlled", model="test-model", max_output_tokens=300)


def success_body(driver, *, text=OUTPUT, usage=True):
    if driver == "openai":
        body = {"id": "chatcmpl-test", "object": "chat.completion", "created": 1,
                "model": "test-model", "choices": [{"index": 0, "finish_reason": "stop",
                  "message": {"role": "assistant", "content": text}}]}
        if usage:
            body["usage"] = {"prompt_tokens": 21, "completion_tokens": 8, "total_tokens": 29,
                             "prompt_tokens_details": {"cached_tokens": 5}}
        return body
    if driver == "anthropic":
        body = {"id": "msg-test", "type": "message", "role": "assistant", "model": "test-model",
                "content": [{"type": "text", "text": text}], "stop_reason": "end_turn",
                "stop_sequence": None}
        if usage:
            body["usage"] = {"input_tokens": 21, "output_tokens": 8,
                             "cache_read_input_tokens": 5, "cache_creation_input_tokens": 2}
        return body
    body = {"candidates": [{"content": {"role": "model", "parts": [{"text": text}]},
                            "finishReason": "STOP", "index": 0}]}
    if usage:
        body["usageMetadata"] = {"promptTokenCount": 21, "candidatesTokenCount": 8,
                                 "cachedContentTokenCount": 5, "thoughtsTokenCount": 3,
                                 "totalTokenCount": 32}
    return body


def success_response(driver, *, text=OUTPUT, usage=True):
    body = success_body(driver, text=text, usage=usage)
    if driver != "openai":
        return httpx.Response(200, json=body)
    base = {"id": "chatcmpl-test", "object": "chat.completion.chunk", "created": 1,
            "model": "test-model"}
    chunks = [
        {**base, "choices": [{"index": 0, "delta": {"role": "assistant", "content": text},
                              "finish_reason": None}]},
        {**base, "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]},
    ]
    if usage:
        chunks.append({**base, "choices": [], "usage": body["usage"]})
    sse = "".join("data: " + json.dumps(chunk) + "\n\n" for chunk in chunks)
    return httpx.Response(200, headers={"content-type": "text/event-stream"},
                          content=(sse + "data: [DONE]\n\n").encode())


def make_provider(driver, handler, *, response_format=None):
    extra = {} if response_format is None else {"response_format": response_format}
    return SDKProvider(LLMProfile(enabled=True, driver=driver, provider="controlled",
                                 model="test-model", env_key="CONTROLLED_KEY",
                                 base_url="https://controlled.invalid", **extra),
                       transport=httpx.MockTransport(handler), environ={"CONTROLLED_KEY": "dummy-offline-key"})


@pytest.mark.parametrize("driver", DRIVERS)
def test_official_native_mapping_and_output_cap(driver):
    require_sdk(driver)
    seen = []
    def handler(req):
        body = json.loads(req.content)
        seen.append(req)
        assert req.url.host == "controlled.invalid"
        if driver == "openai":
            assert req.url.path.endswith("/chat/completions")
            assert body["max_completion_tokens"] == 300
            assert "max_tokens" not in body
            # Default "text" means the gateway-incompatible field is NOT sent.
            assert "response_format" not in body
            assert body["stream"] is True
            assert "stream_options" not in body
            assert [m["role"] for m in body["messages"]] == ["system", "user"]
        elif driver == "anthropic":
            assert req.url.path.endswith("/v1/messages")
            assert body["max_tokens"] == 300 and "max_completion_tokens" not in body
            assert body["system"] and body["messages"][0]["role"] == "user"
            assert req.headers.get("anthropic-version")
        else:
            assert ":generateContent" in req.url.path
            assert body["generationConfig"]["maxOutputTokens"] == 300
            assert body["generationConfig"]["responseMimeType"] == "application/json"
            assert body["systemInstruction"]["parts"][0]["text"]
            assert "messages" not in body
        return success_response(driver)
    result = asyncio.run(make_provider(driver, handler).generate(request()))
    assert len(seen) == 1 and result.text == OUTPUT
    assert result.input_tokens == 21 and result.output_tokens == 8
    assert result.usage_details.cache_read_input_tokens == 5
    if driver == "google-genai":
        assert result.usage_details.thoughts_tokens == 3 and result.usage_details.total_tokens == 32
    if driver == "anthropic":
        assert result.usage_details.cache_creation_input_tokens == 2


@pytest.mark.parametrize("response_format,expected", [
    ("text", None), ("json_object", {"type": "json_object"}),
])
def test_openai_response_format_is_opt_in(response_format, expected):
    require_sdk("openai")
    seen = []
    def handler(req):
        seen.append(json.loads(req.content))
        return success_response("openai")
    profile_format = None if response_format == "text" else response_format
    result = asyncio.run(make_provider("openai", handler, response_format=profile_format)
                         .generate(request()))
    assert result.text == OUTPUT and len(seen) == 1
    body = seen[0]
    if expected is None:
        assert "response_format" not in body
    else:
        assert body["response_format"] == expected
    # The rest of the streamed request shape is unchanged either way.
    assert body["stream"] is True and body["max_completion_tokens"] == 300
    assert "stream_options" not in body


@pytest.mark.parametrize("driver", DRIVERS)
@pytest.mark.parametrize("status,code,retryable", [
    (401, "authentication", False), (400, "unsupported_request", False),
    (429, "rate_limit", True), (503, "server_error", True),
])
def test_official_sdk_hidden_retries_disabled_and_errors_sanitized(driver, status, code, retryable):
    require_sdk(driver)
    seen = []
    def handler(req):
        seen.append(req)
        if driver == "google-genai":
            body = {"error": {"code": status, "message": "DO-NOT-PERSIST secret-body", "status": "ERROR"}}
        else:
            body = {"type": "error", "error": {"type": "api_error", "message": "DO-NOT-PERSIST secret-body"}}
        return httpx.Response(status, json=body)
    with pytest.raises(ProviderFailure) as caught:
        asyncio.run(make_provider(driver, handler).generate(request()))
    assert caught.value.code == code and caught.value.retryable == retryable
    assert len(seen) == 1
    assert "secret-body" not in str(caught.value)


@pytest.mark.parametrize("driver", DRIVERS)
def test_official_usage_unknown_and_invalid_text_preserved_for_validation(driver):
    require_sdk(driver)
    def handler(req):
        return success_response(driver, text="bad-json", usage=False)
    result = asyncio.run(make_provider(driver, handler).generate(request()))
    assert result.text == "bad-json" and result.input_tokens is None and result.output_tokens is None


@pytest.mark.parametrize("driver", DRIVERS)
def test_official_cancellation_propagates_not_retried(driver):
    require_sdk(driver)
    async def scenario():
        entered = asyncio.Event()
        seen = []
        async def handler(req):
            seen.append(req)
            entered.set()
            await asyncio.Event().wait()
        task = asyncio.create_task(make_provider(driver, handler).generate(request()))
        await asyncio.wait_for(entered.wait(), 2)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert len(seen) == 1
    asyncio.run(scenario())


@pytest.mark.parametrize("driver", DRIVERS)
def test_official_connection_error_retriable(driver):
    require_sdk(driver)
    seen = []
    def handler(req):
        seen.append(req)
        raise httpx.ConnectError("private transport detail", request=req)
    with pytest.raises(ProviderFailure) as caught:
        asyncio.run(make_provider(driver, handler).generate(request()))
    assert caught.value.code == "connection" and caught.value.retryable
    assert len(seen) == 1
