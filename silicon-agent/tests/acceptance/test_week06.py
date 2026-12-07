"""W06验收占位；不声称冻结、回放或集成已完成。"""
import pytest

pytestmark = pytest.mark.skip(reason="W06待实现：冻结、回归和交付")


def test_versions_and_decision_source_are_traceable():
    """未来：配置/Prompt/策略版本与真实模型、Mock、兜底来源可区分。"""
    raise NotImplementedError("W06: 补充可追溯性测试")


def test_code_mode_runs_without_model_and_replay_does_not_call_llm():
    """未来：通过团队集成测试验证无模型与回放行为。"""
    raise NotImplementedError("W06: 补充离线与回放测试")


def test_clean_environment_handoff_and_failure_examples():
    """未来：新成员按文档启动团队系统，失败样例可复现。"""
    raise NotImplementedError("W06: 补充交付验收测试")
