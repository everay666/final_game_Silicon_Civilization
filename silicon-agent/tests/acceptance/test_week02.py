"""W02验收占位；未实现求生/性格/动物。"""
import pytest

pytestmark = pytest.mark.skip(reason="W02待实现：求生、目标、储备、动物")


def test_food_water_rest_and_target_reselection():
    """未来：需求切换、目标耗尽/失效/不可达时能恢复。"""
    raise NotImplementedError("W02: 补充求生测试")


def test_personalities_share_information_and_physical_capabilities():
    """未来：四类性格只影响选择，不获得额外能力。"""
    raise NotImplementedError("W02: 补充性格边界测试")


def test_animal_behavior_does_not_depend_on_llm():
    """未来：纯代码觅食/移动/休息，资源仍由引擎结算。"""
    raise NotImplementedError("W02: 补充动物策略测试")
