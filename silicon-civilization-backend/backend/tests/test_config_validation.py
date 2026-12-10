"""场景配置入口的 422 校验与合法装配（配置 / QA 保护）。

覆盖：种子范围与类型、场景与模式枚举、性格数量与角色名、布尔标志、
多余字段拒绝；并验证合法 predator / 全 fair 场景能装配出预期实体。
"""
import unittest

from fastapi.testclient import TestClient

from backend.app.demo import ManualTime
from backend.app.main import create_app


class ConfigValidationTest(unittest.TestCase):
    def setUp(self):
        self.clock = ManualTime()
        self.client = self.enterContext(TestClient(create_app(self.clock)))

    def load(self, **body):
        return self.client.post("/api/runs", json=body)

    # --- 非法配置：一律 422 ---

    def test_negative_seed_rejected(self):
        self.assertEqual(self.load(seed=-1).status_code, 422)

    def test_seed_above_uint32_rejected(self):
        self.assertEqual(self.load(seed=2 ** 32).status_code, 422)

    def test_non_integer_seed_rejected(self):
        self.assertEqual(self.load(seed=3.5).status_code, 422)

    def test_unknown_scenario_rejected(self):
        self.assertEqual(self.load(scenario="ocean").status_code, 422)

    def test_unknown_quota_mode_rejected(self):
        self.assertEqual(self.load(quota_mode="free").status_code, 422)

    def test_personalities_wrong_length_rejected(self):
        self.assertEqual(self.load(personalities=["fair"] * 11).status_code, 422)

    def test_personalities_unknown_role_rejected(self):
        self.assertEqual(self.load(personalities=["leader"] * 12).status_code, 422)

    def test_non_boolean_drought_rejected(self):
        self.assertEqual(self.load(drought="yes").status_code, 422)

    def test_non_boolean_predator_rejected(self):
        self.assertEqual(self.load(predator=1).status_code, 422)

    def test_unknown_extra_field_rejected(self):
        self.assertEqual(self.load(pressure=1.5).status_code, 422)

    # --- 合法配置：装配结果符合预期 ---

    def test_valid_full_scenario_with_fair_personalities(self):
        res = self.load(scenario="full", seed=23, quota_mode="negotiated",
                        drought=False, personalities=["fair"] * 12,
                        reference_groups=False)
        self.assertEqual(res.status_code, 201)
        state = res.json()
        self.assertEqual(len(state["agents"]), 12)
        self.assertEqual({a["personality"] for a in state["agents"]}, {"fair"})

    def test_predator_opt_in_adds_predator_animal(self):
        res = self.load(seed=7, predator=True)
        self.assertEqual(res.status_code, 201)
        kinds = [a["kind"] for a in res.json()["animals"]]
        self.assertIn("predator", kinds)
        self.assertEqual(kinds.count("herbivore"), 4)

    def test_full_scenario_loads_twelve_agents_and_four_herbivores(self):
        res = self.load(seed=42)
        self.assertEqual(res.status_code, 201)
        state = res.json()
        self.assertEqual(len(state["agents"]), 12)
        self.assertEqual(
            [a["kind"] for a in state["animals"]].count("herbivore"), 4)


if __name__ == "__main__":
    unittest.main()
