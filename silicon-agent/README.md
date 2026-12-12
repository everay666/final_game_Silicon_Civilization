# 硅基文明：陈致胜模块 · Week1–Week6

> 当前分发版本仍为 **0.2.0**，Week1登记契约仍为 **backend-week1-v1**。Week3–Week6已实现局部社会/治理策略、四模式headless组合、三SDK默认关闭配置与CLI、原生世界单次模型提交和离线验证。完整入口、实测与限制见 **[Week3–Week6交接](<docs/WEEK03_06.md>)**、[CLI说明](<docs/WEEK05_CLI.md>)。没有前端改动、自动模型调度器或付费调用。[动物策略插槽](<src/silicon_agent/animals/policy.py>)仍保留并复用后端动物。**本轮30场工程运行均在320模拟秒全灭提前结束；不是600秒生存成功，也不是正式实验。**

## 位置与边界

本模块位于团队仓库的[silicon-agent](<./>)，与[原后端](<../silicon-civilization-backend/>)同级，Python包名仍是`silicon_agent`。原个人目录中的环境、缓存和历史产物保留原位，不是另一份开发源码。使用本模块专用隔离验证环境，不修改旧环境或全局Python，不提交或推送。

Week1后端沿用原启动命令，在[main.py](<../silicon-civilization-backend/backend/app/main.py>)可选装配本模块；未安装时保持原后端，已安装却导入／初始化失败时明确报错，安装不等于自动执行策略。其获批范围见[决策台账C12—C14](<docs/DECISIONS_PENDING.md>)。

Week2获准的后端修改是[full_runner.py](<../silicon-civilization-backend/backend/app/engine/full_runner.py>)的`run_headless(..., auto_agents: bool = True)`开关；默认保持原行为，Week2/3/4显式headless关闭居民自动觅食以免混跑。本次用户另明确批准[service.py](<../silicon-civilization-backend/backend/app/service.py>)与[policy_bridge.py](<../silicon-civilization-backend/backend/app/policy_bridge.py>)最小同步执行守卫，保证暂停队列恢复时仍重验当前合法性；默认无守卫的原路径不变。动物、时钟、路径、资源和治理结算仍由后端负责，**不改前端、不接实时自主页面**。其他后端改动仍先申请。

## Week3–Week6：使用与结果

- [交接说明](<docs/WEEK03_06.md>)：社会/治理优先级、四模式调用、实际测试/运行结果、依赖及授权冻结。
- [CLI与可信装配](<docs/WEEK05_CLI.md>)：可见提供方/SDK/模型填写入口、默认preview、显式suggest/submit、状态及记录查询。
- [三驱动默认关闭模板](<configs/llm.example.toml>)：`provider / driver / model / env_key / base_url`；Key仅留在后端进程环境，不上传配置或自由命令。
- [已确认规则](<docs/WEEK03_06_CONFIRMED_HANDOFF.md>)为实施依据；真实付费API/模型质量、正式实验及前端展示均未代做。

## Week2：已批准的无界面求生

完整规则、接口、配置与实测验收记录见 **[WEEK02](<docs/WEEK02.md>)**。

- 按食物／水剩余秒数排序，相同先水；最紧迫需求无目标时，先尝试次紧迫且可执行的补给，再考虑探索。
- 低体力休息阈值`12/45`，普通休息目标`90`；普通REST可被新补给打断，低体力休息锁定至45。
- 自私储备`95秒`，慷慨／公平／惩罚者共用`70秒`；共用能力和视野，不臆造四种社会算法。
- 只选当前可见资源，保持有效未完成动作；允许有归属依据的自有移动失效／卡住取消、短程探索和失败退避。
- 单段探索最多`2m`，卡住判定`2模拟秒`，候选暂避`5模拟秒`，失败后最低重评等待`0.5模拟秒`。
- 只读取局部观察与本人必要执行反馈；不新增历史资源记忆、不主动违约、不发送自主治理命令，不调用LLM，不做正式实验。
- 使用[Week2Config](<src/silicon_agent/contracts/week2.py>)的Python构造，不新增TOML加载器。新`PhysicalIntent`独立于Week1 `ActionIntent`；[Week2适配](<src/silicon_agent/integration/week2.py>)仅显式headless启用。

### Week2验证入口

在本目录执行[验证工具](<tools/verify_week2.py>)：

```powershell
.venv/Scripts/python.exe -B tools/verify_week2.py
```

默认6场：种子`0/1/2`正常／旱灾各600模拟秒上限，12人、配额`none`、无自动组盟、无捕食者，保留后端草食动物，关闭后端居民兜底。输出[本地报告](<.artifacts/week2-report.json>)。这是工程回归，不是正式实验；不要求全员存活，不把命令接受当作动作完成。**联合回归356通过、13个未来周跳过；六场均320模拟秒全灭提前结束，生存效果差。** 完整实测、死亡原因及不能据此宣称的结果见[WEEK02验证记录](<docs/WEEK02.md#7-本轮验证记录>)。

## Week1：保留的手动治理接入

安装、原启动命令、附加接口、操作与信息权限见 **[接入说明](<docs/LIVE_INTEGRATION.md>)**。既有验收是Week1历史记录，保留在[测试记录](<docs/TESTING.md>)，不能作为本轮Week2结果。隔离环境与ACL历史变动见[本机记录](<docs/LOCAL_VERIFICATION_ENVIRONMENT.md>)。

- 前端显式区分独立演示与真实后端；断线不退回演示，控制依权威确认。
- 联机固定12人、默认600秒和后端生态规则，只开放后端支持的参数；Mock验收关闭自动组盟，标为非正式实验。
- 用户指定居民、对象和`apply / accept / join / vote`，显式触发一次固定步骤；不自动选盟友、推进脚本或增加提案策略。
- 复用MockPolicy → EngineAdapter → 既有PolicyBridge；不新增仿真循环或替代权威接口。
- 输入只来自本人局部观察，返回真实无动作、拒绝、排队、应用或错误，不猜申请／议题ID或强行制造成功。
- 原生观察沿用后端`6m + LOS`、精确可见资源及授权记忆／信任／治理／消息。Week1默认仅治理，无适用脚本返回空，不提交物理IDLE、不压住原后端觅食。
- Week2/3/4显式headless路径不接入Week1手动HTTP入口；Week5/6使用独立显式单次模型入口，不改变Week1默认行为，不自动循环调用。

## 开发验证

本目录不随源码交付虚拟环境。使用已安装后端锁定依赖、陈模块及pytest的解释器：

```powershell
python -B -m pytest -p no:cacheprovider -q
python -B tools/freeze_week36.py
```

摘要基线只在首次改动前由实施者捕获，不应在完成后重新capture覆盖。本轮[冻结工具](<tools/freeze_week36.py>)使用Week3–Week6开工保护快照；[历史范围检查工具](<tools/check_change_scope.py>)仍保留Week1基线，会报告后端README的开工前存量差异，详见[交接记录](<docs/WEEK03_06.md#3-验证与冻结结果>)。范围检查不替代人工边界确认，历史前端存量改动不回退，检查不只依赖Git diff。

## 交接资料

- [Week1用法](<docs/WEEK01.md>)、[Week2规则与验证](<docs/WEEK02.md>)、[数据契约](<docs/CONTRACTS.md>)、[架构](<docs/ARCHITECTURE.md>)、[决策台账](<docs/DECISIONS_PENDING.md>)。
- [后续计划](<docs/WEEKLY_PLAN.md>)与[框架约定](<FRAMEWORK_SPEC.md>)约束未来范围；后端已有动物、时钟、治理和执行不得重复接管。
- [历史配置模板](<configs/agent.example.toml>)仍是部分模板，无加载器，不含凭据；不是Week2的隐式配置来源。
- 历史压缩包和历史测试记录不重写为新结果。新的权限、实验语义、模型费用、规则歧义或跨成员分工仍先询问用户。
