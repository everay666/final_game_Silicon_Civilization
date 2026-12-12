# 原生局部观察与Week1–Week6契约

## 当前Week3–Week6补充

- [Week3意图/反馈契约](<../src/silicon_agent/contracts/week3.py>)、[Week4治理契约](<../src/silicon_agent/contracts/week4.py>)独立增加局部社会/治理候选，不改Week1默认手动wire或权威结算。
- [模型请求契约](<../src/silicon_agent/contracts/model_runtime.py>)只收运行/居民/请求身份、profile、preview/suggest/submit、显式网络确认及固定200tick TTL；extra-forbid，不接受Key、端点、自由命令或执行守卫回调。
- [配置契约](<../src/silicon_agent/contracts/config.py>)与[加载器](<../src/silicon_agent/llm/config.py>)实现三官方SDK profile默认关闭校验，env_key仅为后端环境变量名称；[CLI](<WEEK05_CLI.md>)可见填入/验证/查询并显式调用，不是前端表单。
- 原[15字段调用记录](<../src/silicon_agent/contracts/telemetry.py>)保持；[阶段与原生用量契约](<../src/silicon_agent/contracts/telemetry_v2.py>)独立版本导出。未知时刻/用量为null；accepted仅实际llm原生命令事件，不把ACK/兜底当成功。进程内记录不承诺持久账本。
- Service/Bridge新增的可信同步执行守卫为用户后续批准的两文件接缝，不是HTTP协议扩展；真实执行前重验，默认关闭。规则、授权及最终711/37项回归与限制见[当前交接](<WEEK03_06.md>)。

以下为Week1/2阶段契约原文，继续约束其独立路径；历史“未来声明”不覆盖以上已实施增量。

分发版本仍为 **0.2.0**。`CONTRACT_VERSION = "backend-week1-v1"`只属于Week1模块登记，不添加到后端wire，不改写为涵盖全部未来协议的版本。旧provisional-v0无兼容层，历史压缩包不更新。

## 1. 共同输入：原生授权局部观察

[观察定义](<../src/silicon_agent/contracts/observation.py>)与后端局部观察一致：根字段`run_id, tick_id, sim_time, self, governance, messages, agents, resources, animals, loot`，Python属性`self_state`的wire alias为`self`。坐标是二维数组，不是x/z对象。`ObservationSource`直接指向`AgentObservation`，没有额外候选或授权包装。

- self：id/position/personality/alive/hp/stamina/food/water/alliance_id/action/target_id/action_progress/memory/trust。
- agents：id/position/health_band/alliance_id；没有他人库存、性格、私有记忆。health_band为healthy/hurt/critical。
- resources：id/kind/position/amount/capacity/regen_rate，保留可见资源精确数值。
- governance：本人联盟、应用、证据、cooldown_until；alliance包括成员、配额、会议、当前提案、约束及remaining_quota。
- proposal：允许nullable的deadline/target_id/resource/quota；quota为原生整数，votes_cast是计数，不公开个人选票。
- messages/loot/animals：保留后端授权原生字段；联盟消息可以远程，不二次按距离过滤。动物可观察不等于陈模块拥有动物控制权。

`extra=forbid`、frozen、有限数值、严格bool/int；深复制隔离来源与输出，frozen不是嵌套映射深度不可变或鉴权。本人memory的JSON内容和授权文本不做白名单删改；Week2不据此新增历史资源信息来源。全局snapshot或私有字段混入应报错，不假空成功。

局部观察**不包含**地图障碍物、真实路径、动作manual归属、物理冷却／重试时间等私有字段。Week2不能发明这些字段；距离只能用于候选排序，不能保证可达。动作归属需由自发命令及本人执行反馈关联，而非猜测。

## 2. Week1：固定脚本与治理意图（保持不变）

[MockStep](<../src/silicon_agent/contracts/mock.py>)：`run_id, agent_id, payload`。payload按action判别：

| action | 其余参数 | 局部预检 |
|---|---|---|
| apply | target_id | 自己自由且过冷却，目标可见且3m内，按目标当前无盟／有盟状态检查重复申请 |
| accept | application_id | 目标是本人、自由建盟申请、未批准未过期、申请者附近且自由 |
| join | application_id | 自己的批准申请未过期、本人自由且IDLE/REST，附近存在合法目标／目标联盟成员 |
| vote | proposal_id, vote=yes/no/abstain | 本盟当前提案、合格成员且sim_time严格小于deadline |

`SocialIntent`另带`run_id, agent_id, tick_id`，须与当前观察一致且存活。公开预检重新验证意图与观察，防止model_copy/model_construct类型旁路；输出不是权威接受结果。缺少私有资格／已投票状态不自行推断，由后端重验。

[Week1 ActionIntent](<../src/silicon_agent/contracts/decisions.py>)仍仅内部IDLE形状，不自动提交。`DEAD / GOVERNANCE`是引擎状态，不是策略命令。Week2不扩写这个旧类型、不改变Week1默认治理行为。

[Week1引擎适配](<../src/silicon_agent/integration/engine.py>)和[请求构造](<../src/silicon_agent/integration/api.py>)不拥有排程、重试或版本计数。decisions body仅`command_id, expected_version, agent_id, channel="governance", expires_tick, payload`，run_id在URL。command_id为1—80个字母数字／下划线／短横线，expected_version为非负严格整数，expires_tick是当前tick之后、最大12000的绝对tick。Week2不把physical意图注入这条手动HTTP路径。

## 3. Week2：独立物理意图与Python配置

[contracts/week2.py](<../src/silicon_agent/contracts/week2.py>)定义独立的`PhysicalIntent / PhysicalPayload / OwnFeedback / Week2Config`，只服务显式无界面接入，不更改Week1 wire或版本元数据。

`PhysicalIntent`字段为`run_id / agent_id / tick_id / payload / reason`。上下文必须关联当前居民及观察；`reason`是模块说明，**不发送到后端payload**。

| payload.type | payload其余字段 | 约束 |
|---|---|---|
| MOVE | target | 二维坐标，每个分量0～24，实际路线由后端决定 |
| REST | 无 | 区分低体力锁定休息与可被补给替换的普通休息，由策略状态负责 |
| IDLE | 无 | 仅Week2显式physical路径可提交，不改变Week1不提交物理IDLE原则 |
| CANCEL | 无 | 仅允许失效／卡住且可确认归属为本策略的移动，非通用抢占 |
| HARVEST | target_id, amount, violate_quota | amount大于0且不超过3；violate_quota只能False |
| FETCH_WATER | target_id, amount, violate_quota | amount大于0且不超过4；violate_quota只能False |

数值须有限，额外字段拒绝；局部预检不替代后端距离、LOS、体力、忙碌、配额或目标存续校验。请求量还受库存空余及目标储备缺口限制，真实采集量由结算反馈给出。

`Week2Config()`用Python构造：`rest_below=12.0, rest_until=45.0, idle_rest_until=90.0, selfish_reserve_seconds=95.0, other_reserve_seconds=70.0, exploration_metres=2.0, stuck_seconds=2.0, avoid_seconds=5.0, retry_seconds=0.5`。不新增TOML加载器；改变批准默认行为仍须确认，完整优先级及两项补充规则见[WEEK02](<WEEK02.md>)。

## 4. Week2：本人执行反馈与headless接缝

`OwnFeedback`字段：`run_id / agent_id / tick_id / event_id / kind / action / target_id / reason / amount`；`action / target_id / reason / amount`可为空。kind只允许：

- `action_started`：确认本人命令开始及归属，**不是完成或采集成功**。
- `decision_rejected`：仅physical channel的本人拒绝及原因。
- `action_completed / action_failed`：本人真实完成／失败。
- `resource_harvested`：本人结算所得量，不由ACK或库存猜测。

[integration/week2.py](<../src/silicon_agent/integration/week2.py>)的`Week2Adapter`先按运行及居民归属过滤原`on_step`事件，再投影必要字段交给对应居民策略状态。不转交全局事件、其他人的私有字段、任意扩展字段或伤害来源清单；未知异常明确暴露。策略状态和反馈必须按运行、居民隔离，同tick不重复提交；后端固定headless运行标识下，不得跨场沿用未reset的会话。

`headless_policy`返回原生`("physical", payload)`，每人每次至多一条命令；空返回不制造动作。`run_week2`每场新建策略／适配会话，复用原后端`run_headless`，显式`auto_agents=False`。后端唯一获准扩展是[full_runner.py](<../../silicon-civilization-backend/backend/app/engine/full_runner.py>)的严格bool参数`auto_agents=True`；不改变默认调用，不关闭动物或物理更新。

外部记录器及最终全局快照属于验收／报告，不是策略输入。真实边界验证结果**见[WEEK02验证记录](<WEEK02.md#7-本轮验证记录>)；工程检查通过不包含600秒存活条件**。本人反馈还须与本策略命令的因果tick及可用目标ID关联，过时同类型事件不得清除较新命令所有权；无关联的外部动作错误不认领，已关联未知执行错误明确抛出。

## 5. 保留的未来声明

`WorldReadPort`仍是本模块窄读接口。Week1旧`ExecutionFeedback`不因新增`OwnFeedback`而自动获得接线；IntentSink、LLMProvider、RequestContext及模型／遥测声明仍不是已实现能力。动物策略插槽继续占位且本周复用后端，不要求实现陈模块动物控制。[历史配置模板](<../configs/agent.example.toml>)仍无加载器，不是Week2配置来源。W03—W06、提供方、费用、分享、信任、冲突、惩罚和正式实验语义仍见[台账](<DECISIONS_PENDING.md>)。
