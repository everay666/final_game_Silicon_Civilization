"""Strict JSON identity-bound selection, never arbitrary backend JSON."""
from __future__ import annotations

import json


class InvalidOutput(ValueError):
    pass


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InvalidOutput("duplicate_key")
        result[key] = value
    return result


def _reject_constant(value):
    raise InvalidOutput("nonfinite_number")


def parse_choice(raw_text: str, *, run_id: str, request_id: str, agent_id: str,
                 topic_id: str, candidates: list | tuple):
    if not isinstance(raw_text, str) or len(raw_text) > 12000:
        raise InvalidOutput("invalid_text")
    try:
        body = json.loads(raw_text, object_pairs_hook=_unique_object, parse_constant=_reject_constant)
    except (ValueError, TypeError, RecursionError) as exc:
        raise InvalidOutput("invalid_json") from None
    identity = {"run_id": run_id, "request_id": request_id, "agent_id": agent_id, "topic_id": topic_id}
    if type(body) is not dict or set(body) != {*identity, "candidate_index"}:
        raise InvalidOutput("invalid_fields")
    if any(type(body[k]) is not str or body[k] != value for k, value in identity.items()):
        raise InvalidOutput("identity_mismatch")
    index = body["candidate_index"]
    if index is None:
        return None
    if type(index) is not int or not 0 <= index < len(candidates):
        raise InvalidOutput("invalid_candidate_index")
    return candidates[index]


class ResponseParser:
    def parse(self, raw_text: str, context, candidates=()):
        return parse_choice(raw_text, run_id=context.run_id, request_id=context.request_id,
                            agent_id=context.agent_id, topic_id=context.topic_id, candidates=candidates)
