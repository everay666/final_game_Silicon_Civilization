"""Official OpenAI SSE over in-memory transports; never a real network call."""
import asyncio
import json

import httpx
import pytest

from silicon_agent.contracts.config import LLMProfile
from silicon_agent.contracts.llm import LLMRequest, RequestContext
from silicon_agent.llm.prompts import build_prompt
from silicon_agent.llm.provider import ProviderFailure, SDKProvider

pytest.importorskip("openai")
ID = {"run_id": "r", "request_id": "q", "agent_id": "a", "topic_id": "p"}
OUTPUT = json.dumps({**ID, "candidate_index": 0})
USAGE = {"prompt_tokens": 21, "completion_tokens": 8, "total_tokens": 29,
         "prompt_tokens_details": {"cached_tokens": 5}}


def request():
    return LLMRequest(context=RequestContext(
        run_id="r", request_id="q", agent_id="a", alliance_id=None, topic_id="p", target_id=None,
        submitted_at_sim_time=0.0, valid_until_sim_time=10.0, submitted_at_wall_time=1.0,
        timeout_wall_seconds=3.0), prompt=build_prompt(**ID, candidates=[{"kind": "vote"}]),
        provider="controlled", model="test-model", max_output_tokens=300)


def choice(delta=None, reason=None, index=0):
    return {"index": index, "delta": {} if delta is None else delta, "finish_reason": reason}


def chunk(*choices, usage=None):
    value = {"id": "chatcmpl-offline", "object": "chat.completion.chunk", "created": 1,
             "model": "test-model", "choices": list(choices)}
    if usage is not None:
        value["usage"] = usage
    return value


def encode(chunks, done=True):
    return ("".join("data: " + json.dumps(c, ensure_ascii=False) + "\n\n" for c in chunks)
            + ("data: [DONE]\n\n" if done else "")).encode()


class ControlledStream(httpx.AsyncByteStream):
    def __init__(self, pieces, *, error=None, entered=None):
        self.pieces, self.error, self.entered = pieces, error, entered
        self.closed = False

    async def __aiter__(self):
        for piece in self.pieces:
            yield piece
        if self.entered is not None:
            self.entered.set()
            await asyncio.Event().wait()
        if self.error is not None:
            raise self.error

    async def aclose(self):
        self.closed = True


def provider(stream, seen, *, response_format="json_object"):
    def handler(req):
        seen.append(req)
        assert req.url.host == "controlled.invalid"
        body = json.loads(req.content)
        assert body["stream"] is True and "stream_options" not in body
        assert body["max_completion_tokens"] == 300
        if response_format == "json_object":
            assert body["response_format"] == {"type": "json_object"}
        else:
            assert "response_format" not in body
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=stream)
    return SDKProvider(LLMProfile(enabled=True, driver="openai", provider="controlled",
        model="test-model", env_key="OFFLINE_ONLY_KEY", base_url="https://controlled.invalid",
        response_format=response_format),
        transport=httpx.MockTransport(handler), environ={"OFFLINE_ONLY_KEY": "dummy-offline"})


def test_default_text_omits_response_format():
    # "text" is the safe default: the request must NOT carry response_format.
    result = run([chunk(choice({"role": "assistant", "content": ""})),
                  chunk(choice({"content": OUTPUT})), chunk(choice(reason="stop"))],
                 response_format="text")
    assert result.text == OUTPUT


def run(chunks, *, response_format="json_object"):
    stream, seen = ControlledStream([encode(chunks)]), []
    result = asyncio.run(provider(stream, seen, response_format=response_format).generate(request()))
    assert stream.closed and len(seen) == 1
    return result


def test_aggregates_and_usage_tail():
    result = run([chunk(choice({"role": "assistant", "content": ""})),
                  chunk(choice({"content": OUTPUT[:20]})), chunk(choice({"content": OUTPUT[20:]})),
                  chunk(choice(reason="stop")), chunk(usage=USAGE)])
    assert result.text == OUTPUT
    assert (result.input_tokens, result.output_tokens) == (21, 8)
    assert result.usage_details.cache_read_input_tokens == 5
    assert result.usage_details.total_tokens == 29


def test_no_usage_unknown_not_zero():
    result = run([chunk(choice({"content": OUTPUT}, reason="stop"))])
    assert result.text == OUTPUT
    assert result.input_tokens is result.output_tokens is result.usage_details.total_tokens is None


def test_usage_on_finish_chunk():
    result = run([chunk(choice({"content": OUTPUT}, reason="stop"), usage=USAGE)])
    assert result.text == OUTPUT and result.input_tokens == 21


def test_arbitrary_byte_boundaries_and_unicode():
    text = '{"untrusted":"中文","candidate_index":null}'
    data = encode([chunk(choice({"content": text})), chunk(choice(reason="stop"))])
    stream, seen = ControlledStream([data[i:i + 3] for i in range(0, len(data), 3)]), []
    result = asyncio.run(provider(stream, seen).generate(request()))
    assert result.text == text and stream.closed and len(seen) == 1


@pytest.mark.parametrize("chunks", [
    [chunk(choice({"content": OUTPUT}))],
    [chunk(choice({"content": OUTPUT})), chunk(choice(reason="length"))],
    [chunk(choice({"content": OUTPUT})), chunk(choice(reason="content_filter"))],
    [chunk(choice({"content": OUTPUT}), choice({"content": OUTPUT}, index=1)), chunk(choice(reason="stop"))],
    [chunk(choice({"content": OUTPUT}, index=1)), chunk(choice(reason="stop", index=1))],
    [chunk(choice({"content": OUTPUT, "refusal": "private-refusal"})), chunk(choice(reason="stop"))],
    [chunk(choice({"tool_calls": [{"index": 0, "id": "t", "type": "function", "function": {
        "name": "forbidden", "arguments": "{}"}}]})), chunk(choice({"content": OUTPUT}, reason="stop"))],
    [chunk(choice({"function_call": {"name": "forbidden", "arguments": "{}"}})),
     chunk(choice({"content": OUTPUT}, reason="stop"))],
    [chunk(choice({"role": "user", "content": OUTPUT})), chunk(choice(reason="stop"))],
    [chunk(choice({"content": OUTPUT}, reason="stop")), chunk(choice({"content": "more"}))],
    [chunk(choice({"content": OUTPUT}, reason="stop")), chunk(choice(reason="stop"))],
    [chunk(), chunk(choice({"content": OUTPUT}, reason="stop"))],
])
def test_rejects_unsafe_truncated_or_ambiguous(chunks):
    result = run([*chunks, chunk(usage=USAGE)])
    assert result.text is None
    assert (result.input_tokens, result.output_tokens) == (21, 8)


@pytest.mark.parametrize("size", [12000, 12001])
def test_text_bound(size):
    result = run([chunk(choice({"content": "x" * size}, reason="stop"))])
    assert result.text == ("x" * size if size == 12000 else None)


def test_json_left_to_strict_parser():
    assert run([chunk(choice({"content": "not-json"}, reason="stop"))]).text == "not-json"


@pytest.mark.parametrize("finished", [False, True])
@pytest.mark.parametrize("error_type,code", [(httpx.ReadError, "stream_interrupted"),
    (httpx.RemoteProtocolError, "stream_interrupted"), (httpx.ConnectError, "stream_interrupted"),
    (httpx.ReadTimeout, "timeout")])
def test_interruption_closed_sanitized_never_retried(error_type, code, finished):
    chunks = [chunk(choice({"content": OUTPUT}))]
    if finished:
        chunks.append(chunk(choice(reason="stop")))
    stream = ControlledStream([encode(chunks, done=False)], error=error_type("secret-key/private-detail"))
    seen = []
    with pytest.raises(ProviderFailure) as caught:
        asyncio.run(provider(stream, seen).generate(request()))
    assert caught.value.code == code and not caught.value.retryable
    assert "secret" not in str(caught.value) and "private" not in str(caught.value)
    assert stream.closed and len(seen) == 1


def test_cancellation_closes_resource_and_propagates():
    async def scenario():
        entered = asyncio.Event()
        stream = ControlledStream([encode([chunk(choice({"content": OUTPUT[:10]}))], done=False)], entered=entered)
        seen = []
        task = asyncio.create_task(provider(stream, seen).generate(request()))
        try:
            await asyncio.wait_for(entered.wait(), 2)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert stream.closed and len(seen) == 1
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
    asyncio.run(scenario())
