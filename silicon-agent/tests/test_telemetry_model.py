from silicon_agent.contracts.model_runtime import ModelStepRequest
from silicon_agent.contracts.telemetry import LLMCallRecord
from silicon_agent.telemetry.model_records import ModelRecords


def call(**kw):
    data = dict(run_id="r", request_id="q", agent_id="a", provider="fake", model="fake",
                submitted_at_sim_time=1., accepted_at_sim_time=2., submitted_at_wall_time=1.,
                received_at_wall_time=2., attempt=1, input_tokens=None, output_tokens=None,
                error_code=None, fallback_reason=None, prompt_version="v1")
    data.update(kw)
    return data


def test_original_fifteen_fields_unknown_usage_and_redaction():
    assert len(LLMCallRecord.model_fields) == 15
    records = ModelRecords()
    records.add_calls([call(raw_prompt="secret", raw_reply="secret", error_body="secret")])
    safe = records.export("r")["records"][0]
    assert len(safe) == 15 and safe["accepted_at_sim_time"] is None
    assert safe["input_tokens"] is None and safe["output_tokens"] is None
    assert "secret" not in repr(records.export("r"))
    records.accepted("r", "q", 5.)
    assert records.export("r")["records"][0]["accepted_at_sim_time"] == 5.


def test_independent_v2_stages_do_not_invent_transport_ids():
    records = ModelRecords()
    records.stage(ModelStepRequest(run_id="r", agent_id="a", request_id="q"), "planned", sim_time=0.)
    stage = records.export("r")["stages"][0]
    assert stage["command_id"] is None and stage["provider_request_id"] is None
    assert stage["model_accepted_at"] is None
