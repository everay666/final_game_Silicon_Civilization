# Week1 原生局部观察与治理契约

版本标记 `CONTRACT_VERSION = "backend-week1-v1"` 只属于模块登记，不添加到后端 wire。旧 provisional-v0 无兼容层；历史压缩包不更新。

## 观察

[观察定义](<../src/silicon_agent/contracts/observation.py>) 与后端局部观察一致：根字段 `run_id, tick_id, sim_time, self, governance, messages, agents, resources, animals, loot`，Python 属性 `self_state` 的 wire alias 是 `self`。坐标是二维数组，不是 x/z 对象。`ObservationSource` 直接指向 `AgentObservation`，没有候选或授权包装。

- self：id/position/personality/alive/hp/stamina/food/water/alliance_id/action/target_id/action_progress/memory/trust。
- agents：id/position/health_band/alliance_id；没有他人库存、性格、私有记忆。health_band 为 healthy/hurt/critical。
- resources：id/kind/position/amount/capacity/regen_rate，保留可见资源精确数值。
- governance：本人联盟、应用、证据、cooldown_until；alliance 包括成员、配额、会议、当前提案、约束及 remaining_quota。
- proposal：允许 nullable 的 deadline/target_id/resource/quota；quota 为原生整数，votes_cast 是计数，不公开个人选票。
- messages/loot/animals：保留后端授权的原生字段；联盟消息可以远程，不二次按距离过滤。

`extra=forbid`、frozen、有限数值、严格 bool/int；深复制隔离来源与输出，frozen 不是嵌套映射深度不可变或鉴权。本人 memory 的 JSON 内容和授权文本不做白名单删改。全局 snapshot 或私有字段混入应报错，不假空成功。

## 脚本与意图

[MockStep](<../src/silicon_agent/contracts/mock.py>)：`run_id, agent_id, payload`。payload 按 action 判别：

| action | 其余参数 | 局部预检 |
|---|---|---|
| apply | target_id | 自己自由且过冷却，目标可见且3m内，按目标当前无盟/有盟状态检查重复申请 |
| accept | application_id | 目标是本人、自由建盟申请、未批准未过期、申请者附近且自由 |
| join | application_id | 自己的批准申请未过期、本人自由且 IDLE/REST，附近存在合法目标/目标联盟成员 |
| vote | proposal_id, vote=yes/no/abstain | 本盟当前提案、合格成员且 sim_time 严格小于 deadline |

SocialIntent 另带 `run_id, agent_id, tick_id`，须与当前观察一致且存活。公开预检会重新验证意图与观察，防止 model_copy/model_construct 类型旁路；输出不是权威接受结果。缺少私有资格/已投票状态不自行推断，由后端重验。

ActionIntent 本周仅内部 IDLE 形状，不自动提交。DEAD/GOVERNANCE 是引擎状态，不是策略命令。

## 薄接口与未来声明

[引擎适配](<../src/silicon_agent/integration/engine.py>) 和[请求构造](<../src/silicon_agent/integration/api.py>) 不拥有排程、重试或版本计数。decisions body 仅 `command_id, expected_version, agent_id, channel="governance", expires_tick, payload`，run_id 在 URL。command_id 为1—80个字母数字/下划线/短横线，expected_version 为非负严格整数，expires_tick 是当前 tick 之后、最大12000的绝对 tick。

`WorldReadPort` 是本模块窄读接口；IntentSink、LLMProvider、RequestContext、ExecutionFeedback、动物观察与配置/遥测声明仍是未来占位，不代表已实现。配置模板没有加载器，未决参数不自动填默认。模型提供方、费用/重试和未来实验语义见[台账](<DECISIONS_PENDING.md>)。
