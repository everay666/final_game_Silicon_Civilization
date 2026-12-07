"""W05验收占位；测试未来优先用受控Fake SDK，不自动访问真实模型。"""
import pytest

pytestmark = pytest.mark.skip(reason="W05待实现：SDK、异步、预算、兜底、隔离")


def test_timeout_does_not_block_engine_and_uses_fallback():
    """未来：慢模型不阻塞tick，失败有明确兜底来源。"""
    raise NotImplementedError("W05: 补充非阻塞测试")


def test_budget_concurrency_and_single_retry():
    """未来：确认计数口径后测试并发、每场上限和最多一次重试。"""
    raise NotImplementedError("W05: 补充预算测试")


def test_paused_reset_expired_dead_and_invalid_target_responses():
    """未来：按确认的暂停策略处理；旧run/议题/目标失效不污染世界。"""
    raise NotImplementedError("W05: 补充时序隔离测试")


def test_illegal_json_action_and_spoofed_identity_are_rejected():
    """未来：响应结构、社会白名单、身份绑定和合法参数。"""
    raise NotImplementedError("W05: 补充响应校验测试")
