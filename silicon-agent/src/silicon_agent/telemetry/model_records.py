"""Memory-only allowlisted telemetry: never retain prompts, replies or error bodies."""
from copy import deepcopy
from time import time

from ..contracts.telemetry import LLMCallRecord
from ..contracts.telemetry_v2 import ModelStageRecord, NativeUsageRecord


class ModelRecords:
    def __init__(self):
        self.calls: list[dict] = []
        self.stages: list[dict] = []
        self.native_usage: list[dict] = []

    def clear(self):
        self.calls.clear()
        self.stages.clear()
        self.native_usage.clear()

    def stage(self, body, stage, *, sim_time=None, **values):
        record = ModelStageRecord(run_id=body.run_id, request_id=body.request_id,
                                  agent_id=body.agent_id, stage=stage,
                                  sim_time=None if sim_time is None else float(sim_time),
                                  wall_time=time(), **values)
        self.stages.append(record.model_dump(mode="json"))

    def add_calls(self, records):
        fields = LLMCallRecord.model_fields
        for record in records:
            if hasattr(record, "model_dump"):
                record = record.model_dump(mode="python")
            elif not isinstance(record, dict):
                record = {name: getattr(record, name, None) for name in fields}
            safe = {name: record.get(name) for name in fields}
            # An SDK response is not evidence of engine acceptance.
            safe["accepted_at_sim_time"] = None
            safe = LLMCallRecord.model_validate(safe).model_dump(mode="json")
            key = tuple(safe[name] for name in ("run_id", "request_id", "agent_id", "attempt"))
            if any(tuple(item[name] for name in ("run_id", "request_id", "agent_id", "attempt")) == key
                   for item in self.calls):
                continue
            self.calls.append(safe)

    def add_native_usage(self, body, usage):
        fields = ("cache_read_input_tokens", "cache_creation_input_tokens", "thoughts_tokens", "total_tokens")
        for attempt, detail in usage.items():
            if any(item["run_id"] == body.run_id and item["request_id"] == body.request_id
                   and item["attempt"] == attempt for item in self.native_usage):
                continue
            values = {}
            for name in fields:
                value = detail.get(name) if isinstance(detail, dict) else getattr(detail, name, None)
                values[name] = value if type(value) is int and value >= 0 else None
            record = NativeUsageRecord(run_id=body.run_id, request_id=body.request_id,
                                       agent_id=body.agent_id, attempt=attempt, **values)
            self.native_usage.append(record.model_dump(mode="json"))

    def accepted(self, run_id, request_id, sim_time):
        # Only the successful model attempt can have engine acceptance attached.
        for record in reversed(self.calls):
            if (record["run_id"] == run_id and record["request_id"] == request_id
                    and record["error_code"] is None and record["fallback_reason"] is None):
                record["accepted_at_sim_time"] = float(sim_time)
                break

    def export(self, run_id, request_id=None):
        def selected(items):
            return deepcopy([item for item in items if item["run_id"] == run_id
                             and (request_id is None or item["request_id"] == request_id)])
        return {"run_id": run_id, "records": selected(self.calls), "stages": selected(self.stages),
                "native_usage": selected(self.native_usage)}
