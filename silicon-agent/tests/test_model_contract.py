import pytest
from pydantic import ValidationError
from silicon_agent.contracts.model_runtime import ModelStepRequest


def body(**values):
    return dict(run_id="run-1", agent_id="a", request_id="request-1", **values)


def test_preview_defaults_and_explicit_network_consent():
    assert ModelStepRequest(**body()).mode == "preview"
    for mode in ("suggest", "submit"):
        with pytest.raises(ValidationError):
            ModelStepRequest(**body(mode=mode))
        assert ModelStepRequest(**body(mode=mode, confirm_network=True)).mode == mode
    with pytest.raises(ValidationError):
        ModelStepRequest(**body(confirm_network=True))


@pytest.mark.parametrize("extra", [{"api_key": "secret"}, {"base_url": "https://invalid"},
    {"path": "profile.toml"}, {"profile": "../secret"}, {"profile": "x" * 65},
    {"run_id": "bad/path"}, {"agent_id": ""}, {"ttl_ticks": 199}, {"ttl_ticks": 200.0},
    {"confirm_network": 1}])
def test_profile_only_strict_wire(extra):
    raw = body(); raw.update(extra)
    with pytest.raises(ValidationError):
        ModelStepRequest(**raw)
