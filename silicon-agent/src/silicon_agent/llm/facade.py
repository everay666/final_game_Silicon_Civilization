"""Bounded, single-shot governance choice. No world writes or background polling."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
import json
import math
import time
from typing import Any

from ..contracts.config import LLMProfile
from ..contracts.llm import LLMRequest, RequestContext
from ..contracts.telemetry import LLMCallRecord
from .budget import SharedBudget
from .config import profile_status
from .parser import InvalidOutput, parse_choice
from .prompts import InputTooLarge, PROMPT_VERSION, build_prompt
from .provider import NativeUsageDetails, ProviderFailure, SDKProvider
from .retry import RetryPolicy


@dataclass(frozen=True)
class DecisionResult:
    payload: dict | None
    source: str
    reasons: tuple[str, ...]
    call_records: tuple[LLMCallRecord, ...]


class LLMFacade:
    """All production instances in one runtime must receive its ONE SharedBudget.

    An injected provider is a trusted offline/test seam implementing async
    generate(LLMRequest). Production SDKProvider readiness is always checked.
    Records contain no prompts, replies, SDK error bodies, credentials or headers.
    """

    def __init__(self, profile: LLMProfile, budget: SharedBudget | None = None, provider=None):
        self.profile = profile
        self.budget = budget if budget is not None else SharedBudget()
        self.provider = provider if provider is not None else SDKProvider(profile)
        self._records: dict[tuple[str, str], list[LLMCallRecord]] = {}
        self._native_usage: dict[tuple[str, str, int], NativeUsageDetails] = {}

    def records_for(self, run_id: str, request_id: str) -> tuple[LLMCallRecord, ...]:
        return tuple(self._records.get((run_id, request_id), ()))

    def native_usage_for(self, run_id: str, request_id: str) -> dict[int, NativeUsageDetails]:
        return {attempt: value for (run, request, attempt), value in self._native_usage.items()
                if run == run_id and request == request_id}

    async def decide(self, run_id: str, request_id: str, agent_id: str, sim_time: float,
                     topic_id: str, candidates, fallback, required: dict | None = None,
                     dedup_topics: tuple[str, ...] = (), system_text: str | None = None,
                     prompt_version: str | None = None,
                     cooldown_sim_seconds: float = 30.0) -> DecisionResult:
        started = time.monotonic()
        for value in (run_id, request_id, agent_id, topic_id, *dedup_topics):
            if type(value) is not str or not value.strip():
                raise ValueError("nonempty identity strings required")
        if type(sim_time) not in (float, int) or not math.isfinite(sim_time) or sim_time < 0:
            raise ValueError("finite nonnegative sim_time required")
        # Snapshot the approved candidate set before queueing/network awaits.
        choices = json.loads(json.dumps(list(candidates), allow_nan=False))
        if any(type(candidate) is not dict for candidate in choices):
            raise ValueError("candidates must be JSON objects")
        if fallback is not None and fallback not in choices:
            raise ValueError("fallback must be one of the supplied legal candidates")
        safe_fallback = None if fallback is None else choices[choices.index(fallback)]
        key = (run_id, request_id)
        records = self._records.setdefault(key, [])
        if records:
            # Runtime owns full request-id fingerprint/idempotence; fail closed here too.
            return DecisionResult(safe_fallback, "llm_fallback", ("request_already_attempted",), tuple(records))

        def failed(*reasons: str):
            return DecisionResult(safe_fallback, "llm_fallback", tuple(reasons), tuple(records))

        if not self.profile.enabled:
            return failed("disabled")
        if not self.profile.provider or not self.profile.model:
            return failed("missing_configuration")
        if isinstance(self.provider, SDKProvider):
            status = profile_status(self.profile, self.provider.environ)
            if not status["ready"]:
                return failed(*status["reasons"])
        try:
            prompt = build_prompt(run_id=run_id, request_id=request_id, agent_id=agent_id,
                                  topic_id=topic_id, candidates=choices, required=required,
                                  max_characters=self.profile.max_input_characters,
                                  system_text=system_text)
        except InputTooLarge:
            return failed("mandatory_input_too_large")
        # 1.5 seconds below the Bridge ceiling, including slot queue and retry backoff.
        timeout = min(13.5, self.profile.timeout_wall_seconds)
        deadline = started + timeout
        if deadline <= time.monotonic():
            return failed("timeout")
        try:
            async with asyncio.timeout_at(asyncio.get_running_loop().time() + max(0, deadline - time.monotonic())):
                async with self.budget.slot(self.profile.max_concurrency):
                    for attempt in range(1, self.profile.max_retries + 2):
                        reason = self.budget.start_attempt(run_id, agent_id, topic_id, float(sim_time),
                                                           first=attempt == 1,
                                                           limit=self.profile.max_requests_per_run,
                                                           topic_ids=dedup_topics,
                                                           cooldown_sim_seconds=cooldown_sim_seconds)
                        if reason:
                            return failed(reason)
                        submitted = time.time()
                        received = None
                        input_tokens = output_tokens = None
                        error = fallback_reason = None
                        response = None
                        try:
                            request = LLMRequest(
                                context=RequestContext(
                                    run_id=run_id, request_id=request_id, agent_id=agent_id,
                                    alliance_id=None, topic_id=topic_id, target_id=None,
                                    submitted_at_sim_time=float(sim_time), valid_until_sim_time=float(sim_time) + 10,
                                    submitted_at_wall_time=submitted,
                                    timeout_wall_seconds=max(0.001, deadline - time.monotonic())),
                                prompt=prompt, provider=self.profile.provider, model=self.profile.model,
                                max_output_tokens=self.profile.max_output_tokens)
                            response = await self.provider.generate(request)
                            received = time.time()
                            input_tokens = self._usage(getattr(response, "input_tokens", None))
                            output_tokens = self._usage(getattr(response, "output_tokens", None))
                            usage_details = getattr(response, "usage_details", None)
                            if usage_details is not None:
                                self._native_usage[run_id, request_id, attempt] = usage_details
                            if getattr(response, "error_code", None):
                                raise ProviderFailure("sdk_error")
                            raw_text = getattr(response, "text", getattr(response, "raw_text", None))
                            payload = parse_choice(raw_text, run_id=run_id, request_id=request_id,
                                                   agent_id=agent_id, topic_id=topic_id, candidates=choices)
                        except InvalidOutput:
                            error = fallback_reason = "invalid_output"
                            retry = False
                        except ProviderFailure as exc:
                            error = exc.code
                            fallback_reason = exc.code
                            retry = (exc.retryable and RetryPolicy().should_retry(
                                exc.code, attempt, remaining=deadline - time.monotonic(),
                                max_retries=self.profile.max_retries))
                        except asyncio.CancelledError:
                            error = fallback_reason = "cancelled"
                            raise
                        except Exception:
                            error = fallback_reason = "internal_error"
                            raise
                        finally:
                            records.append(LLMCallRecord(
                                run_id=run_id, request_id=request_id, agent_id=agent_id,
                                provider=self.profile.provider, model=self.profile.model,
                                submitted_at_sim_time=float(sim_time), accepted_at_sim_time=None,
                                submitted_at_wall_time=submitted, received_at_wall_time=received,
                                attempt=attempt, input_tokens=input_tokens, output_tokens=output_tokens,
                                error_code=error, fallback_reason=fallback_reason,
                                prompt_version=prompt_version or PROMPT_VERSION))
                        if error is None:
                            return DecisionResult(payload, "llm", (), tuple(records))
                        if error == "invalid_output":
                            return failed(error)
                        if not retry:
                            return failed(error)
                        # Slot remains occupied through backoff, still part of the total deadline.
                        await asyncio.sleep(0.5)
        except TimeoutError:
            if records and records[-1].error_code == "cancelled":
                records[-1] = records[-1].model_copy(update={"error_code": "timeout", "fallback_reason": "timeout"})
            return failed("timeout")
        return failed("sdk_error")

    @staticmethod
    def _usage(value: Any) -> int | None:
        return value if type(value) is int and value >= 0 else None
