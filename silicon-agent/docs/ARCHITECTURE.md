# 架构与职责边界（后端适配 Week1）

```text
后端 World / Service.observation(run_id, agent_id)
    → BackendObservationReader / parse_observation（校验、脱离引用）
    → MockPolicy（固定脚本、仅局部信息）
    → EngineAdapter
       ├─ headless_policy → 既有 run_headless 的 governance channel
       ├─ governance_adapter → 既有 PolicyBridge.schedule
       └─ build_decision_request → 既有 decisions 请求体（调用方负责传输）
    → 后端重验、排程、执行及结算
```

策略和适配器只收后端已授权局部字典，不接收 World、全局 snapshot、可写引擎引用或前端全局视野。测试可以创建内存 World 设置夹具，不构成策略越权。

## 所有权

- **后端已有**：20Hz 时钟（0.05s）、headless runner、LOS、资源/伤害/死亡、动物、觅食兜底、联盟治理和消息授权。
- **后端已有 PolicyBridge/Service**：并发、超时、每场限制、运行隔离、控制版本、command_id 去重、暂停返回延迟接收、reset/finish 失效；本周复用，不认领为陈模块实现。
- **本模块本周**：原生 typed observation、固定脚本治理 Mock、可由局部观察证明的意图预检、薄适配和测试。
- **未实现**：自主求生/性格/联盟决策、真实模型、Prompt/解析、模型重试/费用与遥测写盘。未来是否扩展动物、调度及生命周期必须先与后端负责人确认。

## 重要语义

几何与授权只在权威后端决定一次；本模块不自建 observer_ids、第二套 LOS/共享规则或自由文本脱敏。保留后端允许的本人记忆、精确可见资源、远程联盟消息。

governance-only 是默认提交策略，物理 IDLE 只是模块内部声明/检查，不发送；否则会压住后端 fallback。Mock 不消费脚本，重复调用不代表执行成功，后端继续负责最终合法性。

模拟时间用于治理截止，真实时间用于 Bridge 超时，渲染时间属于前端；20Hz 不等于每 tick 请求模型。现有 headless 每10tick调用策略，本模块不重排调用周期。

[接入说明](<WEEK01.md>) · [契约](<CONTRACTS.md>) · [仍需确认的事项](<DECISIONS_PENDING.md>)
