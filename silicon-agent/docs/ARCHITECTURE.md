# 架构与职责边界：Week1–Week6

## 当前增量：Week3–Week6

完整规则和实际验收见[本轮交接](<WEEK03_06.md>)与[用户确认](<WEEK03_06_CONFIRMED_HANDOFF.md>)。下方Week1/2章节保留其阶段语义；其中“本次/未来/未实现”不覆盖此增量。

- 显式headless：原`run_headless(auto_agents=False)` → [Week34Adapter](<../src/silicon_agent/integration/week34.py>) → [事务式Week34Policy](<../src/silicon_agent/policies/week34.py>) → 原physical/governance通道。每人每0.5模拟秒最多一条选中命令；未选中的Week2预览不留下状态。社会状态仅用本人授权局部观察/必要反馈。
- 单次模型：CLI/显式附加模型HTTP → [ModelRuntime](<../src/silicon_agent/integration/model_runtime.py>) → 共享预算的[LLMFacade](<../src/silicon_agent/llm/facade.py>) → 官方异步SDK → 严格身份/候选解析 → 原PolicyBridge → 原Service。preview无网络；suggest/submit需显式确认，无自动模型或治理调度器。
- 原生执行守卫：用户追加批准Service/Bridge两文件可信进程内同步钩子，默认关闭，在真正执行及暂停恢复时重验；不接收HTTP回调，不在钩子内运行SDK/网络/await，不更改物理/治理结算。原headless开关为另一既有后端例外；其他跨成员改动仍需询问。
- 生命周期、稳定议题付费去重、固定200tick TTL与15字段/独立版本化脱敏记录由陈模块实现；持久化/成本汇总归翁，前端归林，权威引擎仍归易。未做真实付费API、正式实验或前端展示。

## Week1/2阶段架构（历史路径，继续保留）

分发版本仍为 **0.2.0**。Week1路径保留，Week2以独立契约与适配显式启用；不是把自主策略挂到现有实时页面。当前实现与验收状态应分开：**本轮结果见[WEEK02验证记录](<WEEK02.md#7-本轮验证记录>)；工程回归通过不等于600秒存活，六场均320模拟秒全灭提前结束。**

## 1. Week1：保持原有手动治理路径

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

Week1的[ActionIntent](<../src/silicon_agent/contracts/decisions.py>)仍仅内部IDLE声明；默认仅治理、不发物理IDLE，否则会压住后端fallback。Mock不消费脚本，重复调用不代表执行成功。手动HTTP入口不自动选居民、触发求生或推进脚本。

## 2. Week2：独立、仅headless的物理路径

```text
Lead的verify_week2验证入口 / 显式run_week2
    → 原后端 run_headless（auto_agents=False，仅关闭居民自动觅食）
       ├─ 每10tick提供本人授权局部观察
       │    → parse_observation → SurvivalPolicy
       │       ├─ PersonalityPolicy：储备95/70秒
       │       └─ TargetSelector：当前可见目标、短程探索
       │    → PhysicalIntent（独立于Week1 ActionIntent）
       │    → Week2Adapter.headless_policy → 原physical channel
       │    → 后端重验、路线、结算
       └─ 原on_step事件 → Week2Adapter过滤/投影
            → OwnFeedback → 对应运行和居民的策略状态

外部记录器 / 最终snapshot → 本地验收报告（禁止回流为策略输入）
```

物理契约见[contracts/week2.py](<../src/silicon_agent/contracts/week2.py>)，适配见[integration/week2.py](<../src/silicon_agent/integration/week2.py>)。后端只新增[full_runner.py](<../../silicon-civilization-backend/backend/app/engine/full_runner.py>)中`run_headless(..., auto_agents: bool = True)`参数，默认保留原行为。Week2必须显式关闭居民兜底，避免把后端觅食计作陈模块效果；动物与物理仍运行。其他后端变动、前端变动、实时自动挂接须另批。

## 3. 所有权

- **后端引擎**：20Hz时钟（0.05s）、headless runner、LOS、路线、资源／伤害／死亡、动物、居民觅食兜底、联盟治理、配额结算与消息授权。
- **后端PolicyBridge/Service**：并发、超时、每场限制、运行隔离、控制版本、command_id去重、暂停返回延迟接收、reset/finish失效；不认领为陈模块本周实现。
- **陈模块Week1**：typed observation、固定脚本治理Mock、局部可证明预检、原薄适配与手动接入。
- **陈模块Week2**：需求排序、储备偏好、当前可见目标、低体力／普通休息、短程探索、自有移动失效／卡住取消、失败退避、本人反馈关联和独立headless适配。
- **动物归属**：复用后端，[动物策略插槽](<../src/silicon_agent/animals/policy.py>)继续占位，Week2及后续路线均不自动要求实现第二套动物状态机。
- **仍不在本次范围**：W03—W06社会策略与正式实验业务、真实模型、分享、信任更新、惩罚、Prompt/解析、模型重试／费用、实时自主页面与新的权威服务。

## 4. 信息、动作与状态边界

策略只收后端已授权的局部观察及本人必要反馈，不接收World、全局snapshot、可写引擎引用或前端全局视野。测试／记录器可以接触验收数据，但不得把它们接到策略输入。

几何与授权在权威后端决定一次。本模块不自建第二套LOS／共享规则或自由文本脱敏；保留原授权本人记忆、可见精确资源及远程联盟消息。Week2不增加历史资源位置／库存记忆，不读取全局障碍表；公开0～24m边界、自身历史位置和自己的命令记录不是隐藏资源先验。欧氏距离只用于排序，不证明路线可达。

目标仍有效时保持有限动作，不因近处新节点而反复切换。仅能确认本策略发起的MOVE可因目标不可见／耗尽或连续2模拟秒无位置进展而取消；不取消采集、外部动作或治理动作，不新增饥渴紧急抢占。每人每次至多一条命令，取消后下一次再选，未知错误明确报出。

低体力休息采用12/45迟滞，**锁到45**；普通休息目标90，但**可被新出现的可执行补给替换**。最紧迫需求无目标时，先尝试次紧迫且可执行的补给，之后才探索。完整规则及`Week2Config`默认值见[WEEK02](<WEEK02.md>)，只用Python构造，不新增TOML加载器。

`action_started`确认归属不等于完成，接受不等于采集成功。适配层只投影本人启动、拒绝、完成、失败与采集必要字段，不把完整全局事件、消息或他人秘密送进策略。状态按运行和居民隔离，同tick重复调用不重发。原headless运行标识固定，因此每场新建策略会话；显式复用适配器时必须reset。

## 5. 时序与验证边界

模拟时间用于需求、休息、暂避、重评及治理截止；真实时间只用于原Bridge超时，渲染时间属于前端。20Hz不等于每tick重新决策，现有headless每10tick即0.5模拟秒调用，不新建调度器。

默认验证入口由Lead提供，在[模块目录](<../>)运行：

```powershell
.venv/Scripts/python.exe -B tools/verify_week2.py
```

[验证工具](<../tools/verify_week2.py>)默认跑种子0/1/2正常／旱灾各600模拟秒上限，共6场，配额none、无自动组盟、无捕食者、保留后端草食动物；输出[本地报告](<../.artifacts/week2-report.json>)。这是工程回归，不是正式实验，不以全员存活代替策略正确性。本轮六场均320模拟秒全灭由原后端提前结束；工程检查通过但生存效果差。联合回归与实际场次、限制见[WEEK02验证记录](<WEEK02.md#7-本轮验证记录>)，不重写历史日志为新结果。

[Week1说明](<WEEK01.md>) · [Week2规则与验证](<WEEK02.md>) · [契约](<CONTRACTS.md>) · [决策台账](<DECISIONS_PENDING.md>) · [剩余周计划](<WEEKLY_PLAN.md>)
