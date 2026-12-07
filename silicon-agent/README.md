# 硅基文明：陈致胜模块 · Week1 手动接入

> 当前版本 **0.2.0 / backend-week1-v1**。本轮获批最小后端装配、前端联机和手动固定步骤；不兼容 provisional-v0，不提供第二套权威引擎或 API 服务。W02—W06 仍为显式占位。

## 位置与边界

本模块位于团队仓库的 `silicon-agent/`，与 `silicon-civilization-backend/` 同级，Python 包名仍是 `silicon_agent`。原个人目录中的环境、缓存和历史产物保留原位，不是另一份开发源码。本轮使用本模块专用隔离验证环境，不修改旧环境或全局 Python，不提交或推送。

后端沿用原启动命令，仅在 [main.py](<../silicon-civilization-backend/backend/app/main.py>) 可选装配已安装的本模块。未安装时保持原后端；已安装却导入/初始化失败时明确报错。安装后也不会自动执行策略。获批范围和限制见 [C12—C14](<docs/DECISIONS_PENDING.md>)。

## 本轮端到端手动接入

安装、原启动命令、附加接口、操作与信息权限见 **[接入说明](<docs/LIVE_INTEGRATION.md>)**。本轮 **199项联合Python回归、22项前端测试、生产构建与8项真实Edge链路检查通过**，16项未来周占位仍跳过；完整结果与局限见 **[测试记录](<docs/TESTING.md>)**。本次自然现场只验证申请创建，不代表已经结盟。隔离环境及ACL变动另见[本机记录](<docs/LOCAL_VERIFICATION_ENVIRONMENT.md>)，历史测试数字不能代替本轮验收。

- 前端显式区分独立演示与真实后端；断线不退回演示，控制依权威确认。
- 联机固定12人、默认600秒和后端生态规则，只开放后端支持的参数；Mock验收关闭基线自动组盟，标为非正式实验。
- 用户指定居民、对象和 apply / accept / join / vote，显式触发一次固定步骤。
- 附加路由挂在原服务内，复用 MockPolicy → EngineAdapter → 既有 PolicyBridge；没有新仿真循环或权威接口替代。
- 输入只来自该居民真实局部观察，返回真实无动作、拒绝、排队、应用或错误；不猜申请/议题ID，不强行制造成功。
- 不自动选盟友、不自动推进、不新增提案策略，不实现 LLM、自主决策、正式统计或未来周业务。

## Week1 核心能力

- 解析原生局部观察，绑定 run/self，复制隔离嵌套数据。
- 后端决定 **6m + 障碍物 LOS**；保留精确可见资源、本人记忆/信任及授权治理与联盟消息，不重新定义权限。
- 固定脚本 Mock 无状态，每次匹配首个合法步骤；它本身不记成功游标、不算票、不把输出当执行成功。
- 默认仅治理，无适用脚本返回空/None，不提交物理 IDLE，保留后端觅食行为。
- headless、既有 Service/Bridge 和纯请求构造接缝保留；本轮附加手动 HTTP 接入不会实现 W05 自动策略生命周期。

## 开发验证

本目录不随源码交付虚拟环境。使用已安装后端锁定依赖、陈模块及 pytest 的解释器：

```powershell
python -B -m pytest -p no:cacheprovider -q
python -B tools/check_change_scope.py
```

摘要基线只在首次改动前由实施者捕获，不应在完成后重新 capture 覆盖。前端有部分未跟踪源码，检查不只依赖 Git diff。

## 交接资料

- [Week1 用法](<docs/WEEK01.md>)、[数据契约](<docs/CONTRACTS.md>)、[架构](<docs/ARCHITECTURE.md>)、[决策台账](<docs/DECISIONS_PENDING.md>)。
- [后续计划](<docs/WEEKLY_PLAN.md>) 和 [框架约定](<FRAMEWORK_SPEC.md>) 仍约束未来范围；后端已有动物、觅食、时钟和治理执行不得重复接管。
- [配置模板](<configs/agent.example.toml>) 仍是部分模板，无加载器，不含凭据。
- 历史压缩包未重建；历史环境和验收记录保留于测试文档，不冒充当前端到端结果。

新的权限、实验语义、模型费用、规则歧义或跨成员分工，仍先询问用户。
