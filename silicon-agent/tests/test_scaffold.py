"""W01实现后的骨架回归：保留W02—W06占位边界，真实W01另行验收。

只允许明确列出的W01文件含实现；防止为通过测试偷偷启用后续周功能。
"""
import ast
import importlib
import inspect
import pkgutil
from pathlib import Path
import tomllib

import pytest
from pydantic import ValidationError

import silicon_agent
from silicon_agent.contracts.config import LLMLimits
from silicon_agent.contracts.decisions import ActionIntent, SocialIntent
from silicon_agent.contracts.enums import ActionKind, ActionState, SocialKind
from silicon_agent.contracts.llm import RequestContext
from silicon_agent.contracts.observation import AgentObservation


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src" / "silicon_agent"


IMPLEMENTED_WEEK1_FILES = {
    "observation/builder.py", "observation/visibility.py", "policies/mock.py", "integration/engine.py", "integration/api.py",
}

# C12-C14 explicitly authorize this one manual integration module, not W02-W06.
# Keep every future business entrypoint and every other file under the AST audit.
APPROVED_MANUAL_INTEGRATION_FILES = {"integration/backend_runtime.py"}


PENDING_ENTRYPOINTS = (
    ("policies.survival", "SurvivalPolicy.decide"),
    ("policies.personalities", "PersonalityPolicy.choose"),
    ("policies.targeting", "TargetSelector.select"),
    ("animals.policy", "AnimalPolicy.decide"),
    ("social.trust", "TrustPolicy.update"),
    ("social.sharing", "SharingPolicy.decide"),
    ("social.threat", "ThreatPolicy.decide"),
    ("social.alliance", "AlliancePolicy.decide"),
    ("social.governance", "GovernancePolicy.decide"),
    ("social.compliance", "CompliancePolicy.decide"),
    ("llm.prompts", "PromptBuilder.build"),
    ("llm.parser", "ResponseParser.parse"),
    ("llm.provider", "SDKProvider.generate"),
    ("llm.scheduler", "LLMScheduler.submit"),
    ("llm.scheduler", "LLMScheduler.close"),
    ("llm.budget", "BudgetManager.reserve"),
    ("llm.retry", "RetryPolicy.should_retry"),
    ("llm.fallback", "FallbackPolicy.decide"),
    ("runtime.validity", "DecisionValidity.validate"),
    ("runtime.inbox", "DecisionInbox.put"),
    ("runtime.inbox", "DecisionInbox.drain"),
    ("runtime.lifecycle", "RunLifecycle.on_pause"),
    ("runtime.lifecycle", "RunLifecycle.on_resume"),
    ("runtime.lifecycle", "RunLifecycle.on_reset"),
    ("runtime.coordinator", "DecisionCoordinator.decide"),
    ("runtime.coordinator", "DecisionCoordinator.request_social"),
    ("runtime.coordinator", "DecisionCoordinator.collect_ready"),
    ("integration.engine", "EngineAdapter.on_tick"),
    ("integration.api", "create_router"),
    ("telemetry.hooks", "DecisionTelemetry.record"),
)


@pytest.mark.parametrize("module_name,symbol_path", PENDING_ENTRYPOINTS)
def test_entrypoint_exists_and_explicitly_unimplemented(module_name, symbol_path):
    """结构审计：函数体只允许文档字符串和raise，不允许周功能实现。"""
    value = importlib.import_module(f"silicon_agent.{module_name}")
    for component in symbol_path.split("."):
        value = getattr(value, component)
    assert callable(value)
    import textwrap
    node = ast.parse(textwrap.dedent(inspect.getsource(value))).body[0]
    body = node.body
    if isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
        assert isinstance(body[0].value.value, str)
        body = body[1:]
    assert len(body) == 1 and isinstance(body[0], ast.Raise)
    assert isinstance(body[0].exc, ast.Call)
    assert isinstance(body[0].exc.func, ast.Name)
    assert body[0].exc.func.id == "NotImplementedError"


def test_all_package_modules_import_without_starting_runtime():
    """导入完整包；不会启动仿真、调用模型或生成真实事件。"""
    modules = list(pkgutil.walk_packages(silicon_agent.__path__, "silicon_agent."))
    assert modules
    for module in modules:
        importlib.import_module(module.name)


def test_no_extra_implemented_functions_hidden_in_business_modules():
    """补充检查不在入口列表中的函数，避免偷偷加入具体实现。"""
    for path in SOURCE.rglob("*.py"):
        relative = path.relative_to(SOURCE)
        if relative.parts[0] == "contracts" or relative.as_posix() in (
            {"ports.py", "policies/base.py"} | IMPLEMENTED_WEEK1_FILES | APPROVED_MANUAL_INTEGRATION_FILES
        ):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            body = node.body
            if isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                body = body[1:]
            assert len(body) == 1 and isinstance(body[0], ast.Raise), str(relative)
            assert isinstance(body[0].exc, ast.Call), str(relative)
            assert isinstance(body[0].exc.func, ast.Name), str(relative)
            assert body[0].exc.func.id == "NotImplementedError", str(relative)


def test_provisional_contract_shape_and_serialization():
    context = RequestContext(
        run_id="shape-only", request_id="shape-only", agent_id="shape-only",
        alliance_id=None, topic_id=None, target_id=None,
        submitted_at_sim_time=0.0, valid_until_sim_time=1.0,
        submitted_at_wall_time=0.0, timeout_wall_seconds=15.0,
    )
    assert RequestContext.model_validate_json(context.model_dump_json()) == context
    with pytest.raises(ValidationError):
        context.run_id = "changed"
    with pytest.raises(ValidationError):
        RequestContext.model_validate({**context.model_dump(), "api_key": "not-allowed"})


def test_action_vocabulary_does_not_allow_agent_to_command_death():
    """仅检查词汇声明；没有实现白名单解析或参数关联验证。"""
    assert "DEAD" not in {item.value for item in ActionKind}
    assert ActionState.DEAD.value == "DEAD"
    assert "vote" in {item.value for item in SocialKind}
    assert "payload" in ActionIntent.model_fields
    assert "payload" in SocialIntent.model_fields
    assert "self_state" in AgentObservation.model_fields


def test_example_toml_is_explicitly_partial_not_runnable():
    data = tomllib.loads((ROOT / "configs" / "agent.example.toml").read_text(encoding="utf-8"))
    assert data["contract_version"] == "backend-week1-v1"
    assert data["implementation_status"] == "week01_backend_adapted"
    assert data["mode"] == "mock"
    assert data["llm_enabled"] is False
    limits = LLMLimits.model_validate(data["limits"])
    assert limits.max_retries == 1
    assert data["unresolved_rules"] == {}


def test_async_entrypoints_are_only_signatures():
    from silicon_agent.llm.provider import SDKProvider
    from silicon_agent.llm.scheduler import LLMScheduler
    assert inspect.iscoroutinefunction(SDKProvider.generate)
    assert inspect.iscoroutinefunction(LLMScheduler.submit)
    assert inspect.iscoroutinefunction(LLMScheduler.close)
