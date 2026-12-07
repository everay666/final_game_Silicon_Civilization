"""W04验收占位；不含联盟、配额或投票结算。"""
import pytest

pytestmark = pytest.mark.skip(reason="W04待实现：联盟与治理决策")


def test_alliance_intents_do_not_write_authoritative_membership():
    """未来：创建/申请/退盟仅输出意图，成员关系由引擎维护。"""
    raise NotImplementedError("W04: 补充联盟边界测试")


def test_proposal_vote_and_effective_rule_flow_with_mock():
    """未来：Mock提案、投票、引擎生效、观察更新的完整流程。"""
    raise NotImplementedError("W04: 补充规则闭环测试")


def test_quota_is_not_a_physical_barrier_and_evidence_is_real():
    """未来：允许违约，但不能虚构证据处罚。"""
    raise NotImplementedError("W04: 补充配额响应测试")
