# Week1 使用：后端原生观察、固定脚本治理 Mock

## 同步 headless 接缝

以下在同一进程已能导入后端和本模块时使用；不需新服务。后端路径/导入由调用方配置，策略只接局部观察。

仓库布局现为 `silicon-agent/` 与 `silicon-civilization-backend/` 同级；本模块的真实集成测试按此定位后端。普通Python调用仍需由调用方安装模块或设置导入路径，不能把pytest中的路径配置当成系统安装。迁移没有修改后端入口、接通自动调度或建立统一环境。

```python
from backend.app.engine.full_runner import RunConfig, run_headless
from silicon_agent.contracts.mock import MockStep
from silicon_agent.policies.mock import MockPolicy
from silicon_agent.integration.engine import EngineAdapter

config = RunConfig(quota_mode="negotiated", reference_groups=False)
policy = MockPolicy([MockStep(
    run_id="headless", agent_id="a01",
    payload={"action": "apply", "target_id": "a02"},
)])
result = run_headless(config, end_tick=40, policy=EngineAdapter(policy).headless_policy)
```

脚本 ID 必须来自当前运行的合法观察；示例不保证该 seed 下 a01/a02在3m内，因此无输出是正常的。完整 apply→accept→join 需要在后端返回 application_id 后，由调用方提供相应固定步骤；不猜ID、不自动推进脚本或认定成功。join 后由后端等待10tick完成。可执行闭环断言见[真实后端测试](<../tests/test_backend_integration_week1.py>)。

## 现有 Service / PolicyBridge

```python
from silicon_agent.integration.engine import BackendObservationReader
from silicon_agent.observation.builder import build_observation

reader = BackendObservationReader(service.observation, run_id)
observation = build_observation(reader, agent_id)
# bridge 是后端已有的 PolicyBridge；服务 owner loop 已由后端运行。
task = bridge.schedule(agent_id, EngineAdapter(policy).governance_adapter)
# 调用方按后端接口等待 task；不要在策略内调用 asyncio.run 或修改 World。
```

Bridge 可能返回无动作、拒绝或过期原因，不能假定 schedule 就执行成功。后端已有的并发、超时、暂停延迟处理和旧运行隔离不在此重写。

## 既有 decisions 请求体

```python
from silicon_agent.integration.api import build_decision_request
intent = policy.decide_social(observation)
if intent is not None:
    body = build_decision_request(
        intent, observation, command_id="unique-command-1",
        expected_version=current_control_version, expires_tick=observation.tick_id + 200,
    )
    # 调用方发送到既有 /api/runs/{run_id}/decisions；本函数不做网络传输。
```

command_id 必须唯一，版本须读当前后端控制版本，expires_tick 为绝对 tick 且不超过12000；临近结束时调用方应选择合法TTL，不自动钳制。

## 观察与无动作

`parse_observation(raw, agent_id=None)` 直接解析原生局部字典；`build_observation(reader, agent_id)` 只读一次；绑定错误与格式错误抛出。VisibilityFilter 仅校验/复制，不重复做几何或授权。

Mock 无状态，每次从头选首个当前可用步骤；仅捕获正常局部前提不满足的 Week1IntentError，数据错误不吞。空脚本 headless 返回 `()`，Bridge 返回 `None`；模块 `decide` 的 IDLE 不会由适配器发送，不阻断觅食兜底。

## 验证与限制

[测试记录与命令](<TESTING.md>)、[契约](<CONTRACTS.md>)、[架构职责](<ARCHITECTURE.md>)。本周没有新HTTP客户端/路由/服务、真实模型、自主政策或W02—W06实现；离线真实引擎接缝通过也不等于全组GUI、真暂停、WebSocket或正式实验验收。
