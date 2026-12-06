# 硅基文明｜易天瑞负责部分：后端交付与验收

这份交付实现了单一权威世界、实时控制、社会规则的执行和实验数据出口。**不是正式游戏前端、在线 LLM 服务或研究报告。** 二维页面是可直接操作的后端验收工具，展示真实运行数据，不计算仿真结果。

## 验收人：一次验收，不需要调 API

1. 打开 [综合后端验收页](http://127.0.0.1:8765/)。若服务未启动，双击项目根目录的[启动验收.cmd](<../启动验收.cmd>)，保留命令窗口，再打开页面。
2. 点击 **一键验收**。结果应显示 **后端 10/10 项通过**（以页面逐项结果为准）；单条失败会显示原因。默认不改变正在看的运行。可勾选实时附加检查，一次点击同时测试真实网页操作链；它会换成双点场景并在结束后保持待开始状态。
3. 想现场演示：**开始 → 观察资源、坐标和联盟 → 暂停 → 继续 → 投放旱灾 → 结算 → 下载本场记录**。这条演示有人为干预，不能混入正式批量实验。手动旱灾与预设旱灾重叠会被拒绝；需要只演示人工触发时，加载场景前取消「预设旱灾」。

| 自动验收 | 通过证据 |
|---|---|
| 时钟与世界 | 固定 0.05 模拟秒步长；暂停不偷跑，继续不追赶；0.5×/2×、重置 ID 与实体恢复，12 人的局部视野不含别人的库存 |
| 生存与资源 | 实际取水、分享、消耗，食物/水账差绝对值 < 1e−6；旱灾降再生并恢复，拒绝重叠 |
| 动作和生态 | 同一模拟时刻双方动作按同一状态结算，死亡与掉落各记一次；动物由代码推进，有独立测试 |
| 通信与治理 | 局部消息限频且不改物资；结盟、表决、配额实物限制、违规证据与伪造证据拒绝；无、固定、阈值三档的可观察差异 |
| 外部策略与记录 | 有界异步桥不阻塞；暂停只缓存、恢复后重新验证应用，旧局失效；事件和快照可查询、下载与回放 |
| 实验基础 | 同配置/种子跑满默认 600 模拟秒，预设旱灾起止、账本和最终快照可重复 |

## 启动、回归、导出验收报告

从项目根目录运行，推荐 Python 3.11 或更高版本；开发机验证使用 3.13。使用其他版本时，将示例 `py -3.13` 换成对应解释器。依赖已经安装时跳过创建与安装步骤。

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe -B -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8765 --workers 1
```

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s backend/tests -v
.\.venv\Scripts\python.exe -B -m backend.app.verify --output backend/验收报告.json
.\.venv\Scripts\python.exe -B -m backend.app.headless --seed 42 --quota-mode threshold
```

仅绑定本机并使用一个 worker。没有账号与权限系统，也没有多 worker 共享状态，不面向公网。服务启动文档界面见 [OpenAPI](http://127.0.0.1:8765/docs)。原双点快速演示仍可独立运行：`python -m backend.app.demo`（无需第三方包）。

## 交接接口

| 使用者 | 对接点 |
|---|---|
| 林升键 · 二维前端 | `GET /api/runs/current` 和 `WS /ws/runs/current`；HTTP 控制响应带后端确认；坐标为 `[x,y]`。同一服务内按 `seq` 留最新快照，`run_id` 改变时清插值、选中对象及旧事件。`PAUSED` 立即停止插值。可给 Vite 配同源代理 `/api` 与 `/ws`，后者启用 `ws: true`。 |
| 陈致胜 · 策略 / 模型 | `GET /api/runs/{run_id}/agents/{agent_id}/observation` 是局部观察；本机策略通过 `POST .../decisions` 提交。`app.state.policy_bridge.schedule(agent_id, adapter, ttl_ticks=200)` 是测试及未来 LLM 适配入口，应在同一事件循环上调度；适配器是 `async def adapter(observation)`，结果仅是结构化治理动作或 `None`。不能拿全局快照作策略输入，也不能写 World。 |
| 翁琦凯 · 跑批 / 日志 | `run_headless(config, policy=None, on_step=None)` 直接复用引擎。`policy(observation)` 返回 `(channel, payload)` 序列；`on_step(tick_id, events)` 收权威结算事件。实时服务支持事件增量、快照回放与 JSON 下载。 |
| 刘锴桐 · 配置 / QA | 场景配置由请求校验，默认全岛 12 人、4 植物、2 水源、4 草食动物。支持正整数和零种子、四种模式、定时旱灾开关，另可配置 12 个性格标签、是否加入捕食动物。非法配置返回 422。验收测试保护时序、观察隔离与资源账本。 |

### 声明的实时接口

- `GET /api/health`、`GET /api/scenarios`、`POST /api/runs`（返回新一局 `READY` 快照）、`GET /api/runs/{run_id}`、`GET /api/runs/{run_id}/snapshot`。
- `POST /api/runs/{run_id}/control`：`start` / `pause` / `resume` / `set_speed` / `finish`；`POST .../reset` 保留配置但新建运行 ID。命令需 `command_id` 与快照中的 `expected_version`（即 `control_version`）；`set_speed` 另传 `speed: 0.5|1|2`。`control_ack` 表示已应用。相同 ID 和参数可在最近 256 条成功或入队命令的保留窗口内重试；被淘汰前重复请求不会二次应用。状态或版本冲突为 409，旧局新命令为 404。
- `POST .../events`：本机演示注入旱灾；`duration_ticks` 为 20–2400，不能与同类事件重叠，不在暂停时应用。`GET .../events?after=0&limit=120`、`GET .../replay?after=0&limit=120` 可分页查询。`GET .../export` 下载完整 JSON（`config`、`summary`、`frames`、`events`、`dropped_events`）。
- `WS /ws/runs/current` 推送全量 `snapshot`；`?events=true` 另外按批推送本次连接所见运行的已记录事件。可用 `/ws/runs/{run_id}` 固定绑定；运行被替换会关闭。回放是取已记录的帧，不重新调用模型。
- `GET /api/acceptance` 返回 `passed`、`checks` 和 `scope`；运行隔离用例，不改正在展示的世界。

加载与控制示例：

```json
{"scenario":"full","seed":42,"quota_mode":"fixed","drought":true,"predator":false,"reference_groups":true}
```

```json
{"command_id":"ui-001","expected_version":0,"action":"start"}
```

提交策略示例（`expires_tick` 为**绝对**模拟 tick，而非秒，取当前 tick 加有效窗口）：

```json
{"command_id":"policy-001","expected_version":1,"agent_id":"a01","channel":"governance","expires_tick":200,"payload":{"action":"apply","target_id":"a02"}}
```

支持 `governance`（申请/接受/入盟/退盟/提案/表决）、`physical`（受限动作）和 `message`（`scope: local|alliance`、`text`、可选 `target_id`）。默认适配桥只接治理结果，尊重局部视野、议题、期限和权限。模型调用默认没接，不读密钥，不产生网络请求。账户/认证不属于本地实验版。

### 数据和研究边界

- 默认有确定性觅食基线和联调用组盟策略（`reference_groups`）；这不是正式团队策略，也不会假装模型协商。`negotiated` 已能处理真实结构化提案与投票，但默认无自动模型。要检验协商组必须接已标明版本的模型或明确标为替代策略，并确认有实际提案、表决、生效和合规事件。仅有模式标签无效。
- `none` 表示**没有采集配额**，并不取消联盟或其他沙盒规则。正式对照冻结地图、性格配比、其他策略和事件，配对种子，演示运行不混入统计。当前开发默认值可稳定做机制验收；一局存活结果不证明哪种规则更好。
- 记录器在内存保留最近 3 场，每场最多 8 万事件，截断情形报告 `dropped_events`；快照按约 1 模拟秒及关键控制时点保存。服务退出前请下载；长期持久化和正式统计交给实验记录模块。不承诺在线模型复现或跨版本逐位复现。
- 模拟器的阈值基线按联盟议事点调节；水/食物资源比例低于 0.25 选低档、超过 0.60 选高档，否则中档。实验用阈值及其他候选参数仍须在预实验之后冻结并明示。
