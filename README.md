# 硅基文明 Silicon Civilization

> 一个可暂停、可复现的公共资源治理仿真沙盒：在食物和水有限、还会闹旱灾的岛上，观察不同治理规则（无规则 / 固定配额 / 阈值调节 / 协商对话）如何影响群体的存续与分配公平。

课程：Building Agentic AI Products with Vibe Coding · Final Group Project Part 2

**在线演示**：[GitHub Pages 项目页](https://everay666.github.io/final_game_Silicon_Civilization/) · [直接进入本地演示](https://everay666.github.io/final_game_Silicon_Civilization/demo/)

> Pages 托管的是浏览器内的确定性本地演示，不需要后端或 API Key。真实后端与 LLM 协商需按第 3、6 节在本机启动；本地演示数据不能当作实验结论。

## 1. 我们在解决什么问题

一群行为各异的居民（自私 / 慷慨 / 公平 / 惩罚者）共用有限的食物、水源与可再生资源。没有规则时，囤积、抢夺和过度采集会让群体更早崩溃；规则太死板时，旱灾一来又会失效。本项目把「规则如何制定、能否被修订」做成一个可交互的实验台，让使用者自己运行、对比并导出记录。

**目标使用者**：对公共资源治理、多智能体仿真和 LLM 协作决策感兴趣的课堂、研究者与教育者。  
**窄路径价值**：不追求「预测真实社会」，而是在明确假设下，提供一个**输入参数 → 运行与控制 → 可检查的结果记录**的完整实验闭环。

> 研究问题是开放的：项目**不预设**「协商一定让群体存活」。哪种规则更好，要看实际运行、对照实验与真实用户试用，不能从一段动画或一次演示推断。

## 2. MVP：输入 → 有用动作 → 可用输出

| 环节 | 用户实际能做什么 | 产物 / 反馈 |
|---|---|---|
| **输入** | 选择本地演示或真实后端联机；设置随机种子、治理模式、居民数（2–36）、四类角色配比、旱灾开关；本地演示还提供模拟时长、资源压力、初始资源、再生倍率与旱灾起止 | 一局按参数创建、可复现的仿真（`READY` 状态，真实后端以服务端确认与快照为准） |
| **动作** | 开始 / 暂停 / 继续 / 0.5×、1×、2× 变速 / 重置；对真实后端投放旱灾；查看居民档案、事件、对话决策与模型设置；在符合条件的协商局里手动提交结构化议事动作（申请 / 接受 / 投票） | 每次操作都得到后端确认或本地状态更新；暂停不推进模拟时间 |
| **输出** | 二维岛屿实时画面、居民位置与库存、事件流、联盟 / 配额状态、模型决策记录；导出真实后端运行记录；无界面运行与批量实验输出 JSON / JSONL / CSV / 可选图表 | 存活人秒、食物 / 水基尼系数、违规与分享 / 抢夺等辅助指标；可检查的原始记录 |

**本地演示**使用确定性演示引擎，界面会明确标注「演示数据，非实验结论」，用于理解玩法与界面交互；**正式结果**必须来自真实后端和实验记录。

## 3. 快速开始（Windows，一键）

### 环境要求

- Windows 10/11 + PowerShell 5.1 或更新版本
- Python **3.11–3.13**（推荐 3.13；3.14 目前可能触发依赖编译失败）
- Node.js **20.19+** 或 **22.12+**，以及可用的 npm
- 首次安装依赖需要网络；运行本地演示不需要 API Key

### 一键启动

1. 双击项目根目录的 **`打开游戏.cmd`**（缺哪个服务会自动补启并打开浏览器）；
   或者双击 **`start-all.cmd`** 启动前后端后，手动访问前端地址。
2. 脚本会检查/创建 `silicon-civilization-backend\.venv`、安装 Python 与前端依赖、生成模型配置并启动服务。
3. 默认地址：
   - 前端（游戏 / 实验台）：<http://127.0.0.1:5173/>（以脚本输出为准；5173 被占用时部分启动脚本会自动改用 5174）
   - 后端（权威仿真 + 验收页）：<http://127.0.0.1:8765/>，接口文档：<http://127.0.0.1:8765/docs>
4. 页面打开后点击 **「进入工作台」**，可选择 **「进入新手教程」** 或 **「直接开始」**。

> **费用提示**：`start-all.cmd` 启动后端时默认开启模型自动提交（`SILICON_LLM_AUTO_SUBMIT=1`）。一旦在「模型设置」里配置了可用的 API Key，运行协商局会真实调用模型并可能产生费用。不调用模型可用 `.\start-all.cmd -NoAutoSubmit` 启动（不影响手动操作和本地演示）。

## 4. Demo Day 演示任务与路线

以下是一条 3–5 分钟内可完成的演示路线，无需修改代码：

**路线 A · 本地演示（无后端依赖、不需要 Key）**

1. 双击 `打开游戏.cmd` → 点击「进入工作台」→ 按需进入新手教程或直接开始。
2. 在参数弹窗中保留「本地演示」，选择治理模式与种子（例如 `无规则` 与 `固定配额` 各演示一次同一参数），点击「按以上参数进入本地演示 →」。
3. 点击开始，观察居民在地图上的采集、消耗与冲突；使用暂停 / 继续 / 变速。
4. 在入口参数里设置旱灾起止，观察资源再生下降后群体状态的变化。
5. 这一步只展示**玩法与机制**，不能当作正式实验结论。

**路线 B · 真实联机（展示权威后端与可导出记录）**

1. 确认后端运行在 `http://127.0.0.1:8765`，前端页面选择「真实联机（可能产生模型费用）」。
2. 设置种子、治理模式（如「固定配额」「阈值调节」「协商对话」）、居民数与角色配比、旱灾开关，点击创建新局。
3. 点击开始；打开「居民」「事件」「对话决策」标签查看权威快照与记录。
4. 需要时投放旱灾，观察资源与事件变化；结束后点击侧栏「导出真实后端运行记录」，得到本局 JSON。
5. 如要展示真实 LLM 协商，见下一节「模型接入」，并只在演示前确认 Key 可用、费用与模型状态。

**备选 · 后端验收页**：打开 <http://127.0.0.1:8765/> 点击「一键验收」，查看各项检查结果（以页面逐项结果为准）。

## 5. 手动安装与启动

所有命令都在本仓库根目录执行；若已经在对应子目录，请自行调整路径。

### 后端

```powershell
cd silicon-civilization-backend
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
# 可选：把 LLM 决策模块装进同一环境（真实 LLM 协商需要）
.\.venv\Scripts\python.exe -m pip install -e "..\silicon-agent[llm]"
.\.venv\Scripts\python.exe -B -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8765 --workers 1
```

### 前端

```powershell
cd silicon-civilization-frontend
npm.cmd install
npm.cmd run dev
```

前端 Vite 代理会把 `/api` 与 `/ws` 转发到 `http://127.0.0.1:8765`。生产构建：`npm.cmd run build`。Windows PowerShell 如遇 `npm.ps1` 执行策略问题，使用 `npm.cmd`。

### 独立验收页（后端）

后端启动后打开 <http://127.0.0.1:8765/>，其页面直接读取真实运行数据并提供「一键验收」，不依赖前端。

## 6. 模型接入（可选的 LLM 协商）

默认没有任何 API Key，因此不会发出真实模型调用；没有 Key 时系统仍可用规则策略运行。只有启动时开启自动提交（或手动触发模型入口）并配置了有效 Key，才会调用模型；模型记录里 `source=llm` 才代表真实模型输出，`fallback` 为规则回退。

1. 用 `start-all.cmd` / `打开游戏.cmd` 启动（它们会设置 `SILICON_LLM_CONFIG` 与自动提交开关）。
2. 在页面进入「真实联机」→ 右侧标签 **「模型设置」**，填写 `driver`、`model`、`base_url` 与 `api_key`，点击「保存设置」。
3. 创建并开始一局「协商对话」；在「对话决策」中查看决策来源与状态。
4. 配置立即生效并保存到本机 `silicon-agent/configs/llm.local.toml`。**API Key 只写不回显**，前端任何查询接口都不会返回密钥；该文件已被 `.gitignore` 忽略。

注意事项：

- 如果没有配置 Key、没有调用成功或到达预算/时限，不会有真实 LLM 决策；不要用「协商对话」标签本身推断模型已生效。
- 模型可能超时、失败或返回无效动作；系统有规则回退与预算限制。不同供应商、模型版本和采样设置会影响结果，**在线模型结果不承诺逐位复现**。
- 自动提交只在后端以 `SILICON_LLM_AUTO_SUBMIT=1` 启动并存在有效配置时进行；不想产生费用请用 `-NoAutoSubmit`。

### 议事节奏与每智能体效应（可选实验能力）

- **议事（council）节奏**：每 `SILICON_LLM_AUTO_COUNCIL_INTERVAL`（默认 **30 模拟秒**）**全体存活居民同步思考一次**，这是自动调用 MML 的**唯一**途径——没有逐人连续自动派发。`SILICON_LLM_AUTO_CONCURRENCY`（默认 12，范围 1–36）就是一轮议事里同时开的车道数（12 人 = 12 条）。
- **上游并发仍可节流**：12 条车道意味着 12 人同时进入议事，但真正打到网关的在飞请求数由 `llm.local.toml` 的 `max_concurrency`（默认 6）分批发出，避免对窄网关一次打 12 个。想 12 路直发就把它改成 12。
- **预算**：每局派发上限 240（= 20 轮 × 12 人）、每居民 20 次；一轮议事各一条、互不插队。策略窗口 3600 秒。
- **断路器**：连续 5 次规则兜底就停自动派发（省额度）；`SILICON_LLM_AUTO_FALLBACK_STORM=0` 关闭。
- **看每人的作用**：前端「模型决策」页显示「并发通道 busy/max」与「每智能体效应」表（派发、llm/fallback 占比、采用、拒绝、与代码兜底不同、最近动作/通道/耗时）；原始数据 `GET /api/agent-integration/model-per-agent?run_id=…`（分母是 `completed`）。
- **模型现在真的能看见稀缺**：决策上下文包含 `quota_mode`、可见资源节点（`amount/capacity/regen_rate`）、动物与掉落物，不再是只有自身数值；提示词描述真实存在的动作与它们的代价（采集 / 进食 / 移动 / 防御 / 休息 / 求助 / 给予 / 提案 / 投票 / 申请 / 加入 / 退出 / 驱逐，以及冲突动作与易货契约，见下文）。
- **合法性复验不再整单丢弃**：过去「菜单指纹变了」就把整条模型决策丢掉（上一局 40 条真实决策丢了 12 条），现在只要选中的动作在新菜单里仍合法就放行，只有它确实不再合法才丢弃（`candidate_changed`）；指纹漂移会记一条 `topic_drift` 证据行，不再计入丢弃。
- **消融对照**：`SILICON_LLM_AUTO_EXCLUDE_AGENTS=a05,a07` 让名单里的居民只用代码策略；同种子同参数各跑一局，比较存活人秒/基尼/事件，才能说某位居民的思考「起了什么作用」。线上模型不承诺逐位复现，消融也要多种子配对。
- **不花钱先看效果**：`python -m tools.mock_llm_server --port 9999 --delay 3`（在 `silicon-agent` 目录用后端 venv 运行）是本地 OpenAI 兼容流式桩；把网页模型设置的 `base_url` 指到 `http://127.0.0.1:9999/v1`、Key 随便填，就能看到整轮议事同时思考。它只回显身份字段并固定选第 N 个候选（`MOCK_LLM_CANDIDATE`），不是真实模型。

### 议事窗口（居民思考时冻结模拟时间）

- **语义**：只要还有一条决策在飞，权威时钟就不推进（`status` 仍是 `RUNNING`，不是 `PAUSED`）；最后一条落地后立刻从原处继续。冻结的墙上时间**不入账、不补跑**，恢复时不会暴冲。
- **为什么需要它**：真实网关一条决策 3.7–8.0 秒（中位 4.6 秒），而世界按 20 tick/秒 前进。改动前（连续派发）实测 11 条真决策里有 7 条（64%）在落地时被判 `candidate_changed` 丢掉——模型想对了也没用，目标早走开了。
- **议事 + 冻结的实测（同一网关、真实 Key）**：68 条决策 **63 条落地、0 条丢弃**；`llm_share` 从 75% 升到 ~97%，回退 3 条。
- **代价（必须知道）**：思考期间时钟不走。连续派发下整局约 6 倍时长；改成每 30 秒一轮议事 + 12 人同批后，每轮只冻结约一轮决策的时长（6 并发 ≈ 9–10 秒），整局从 10 分钟变成 **约 13–15 分钟**，落地质量不变。想更快就调小 `SILICON_LLM_AUTO_MAX_STEPS`。
- **开关**：`SILICON_DELIBERATION_MODE=pause`（默认，`start-all` 已写入）/ `off`（恢复实时推进，便于和旧结果对照）。`off` 时行为与之前完全一致。
- **可观测**：快照与导出里多出 `deliberation = {enabled, frozen, stalls, stalled_wall_seconds}`；界面左下角时间卡下方显示“议事中 · 模拟时间冻结”，议事浮标也会标注“（时间冻结）”。
- **边界**：不接管用户 `PAUSED`（用户暂停仍优先、仍生效）；失效或抛错的 hint 不会卡住时钟（`backend/tests/test_deliberation_window.py` 覆盖）；`FINISHED` 会自动清除冻结标记。

### 规则主权（模型可以真正改动规则）

- **可修规则注册表**：联盟除了配额，还能投票改四类规则（`Alliance.rules`）：`food_quota` / `water_quota`（配额，落库到 `alliance.quotas`）、`meeting_period`（议事周期 30/60/120 模拟秒）、`vote_rule`（`majority` 简单多数 / `two_thirds` 三分之二）。
- **模型才有的主动权**：`meeting_period` 与 `vote_rule` 的提案只由 **LLM** 提出（`kind="rule"`，payload 只含 `rule`/`value`，无易变字段）；代码兜底策略从不主动改这两条，所以「改规则」这个杠杆属于模型。
- **真的生效**：`meeting_period` 直接决定下次开会的间隔；`vote_rule=two_thirds` 让 2/3 票不再够（3 人中 2 票被否，需全票）；配额类规则通过 `_rule_change` 同步写 `quotas` 并发 `alliance_quota_changed` 与 `alliance_rule_changed` 两类事件。
- **可观测与可回放**：快照/观察里联盟带 `rules`，提案带 `rule`/`value`，事件流带 `alliance_rule_changed`；改规过程像配额一样进入事件与回放记录。
- **测试**：后端 `test_governance.py` 新增 4 项规则用例（改规生效、配额同义词、非法值拒绝、三分之二门槛）；agent `test_week4_policy.py` 校验模型菜单里多出规则提案。

### 冲突动作（补全引擎已有的四种动作）

- 引擎一直支持 `ROB` / `ATTACK` / `HUNT` / `PICKUP`，但居民契约里没有对应 payload，模型永远拿不到这些候选。现已补进 `PhysicalPayload` 并接入菜单。
- 候选按「有理由的目标」生成：`HUNT` 对 1.5 米内动物、`PICKUP` 对 1.5 米内掉落物**无条件**；`ROB` / `ATTACK` 只对「近期伤害过我 / 驱逐提案目标 / 我资源见底且对方在联盟外」的人生成。
- 引擎参数：`ROB` 抢 ≤3 单位（60% 成功率、对方受伤）、`ATTACK` 造成 20 伤（对方防御时 10）、`HUNT` 造成 20 伤、`PICKUP` 拿 ≤4 单位。
- 联盟内成员永不互为目标（联盟章程即和平条约）。

### 结构化承诺（有约束力的易货）

- 消息通道新增 `offer` / `accept` / `reject`：报价是引擎**原子结算**的契约，接受瞬间双向资源转移，任何一方都无法反悔；付不起则引擎拒绝并标 `offer_failed`。
- 每方 ≤2 单位、有效期 60 秒、需 6 米内报价；`MessageView` 带 `offer` 字段（普通消息传输格式逐字节不变）。

### 人格行为硬化

- 四种人格的行为差异收敛到 `PERSONALITY_PROFILE`（`silicon-agent/src/silicon_agent/policies/personalities.py`）：`rob` / `attack` / `offer_margin` / `accept_margin` / `cooperate` 单一真源。
- **暴力门控**：自私者只在真正短缺时抢；惩罚者只打有证据的违规者；慷慨者与公平者永远看不到 `ROB` / `ATTACK`。
- **报价偏置**（按「生存秒」等价，非数量等价）：自私者只报净赚价（1.5 倍）、公平者等价、慷慨者可略亏；接受侧自私者只接受净赚、公平者只接受等价、惩罚者拒绝违规者报价。
- **联盟合作**：自私者只在安全（HP≥70）且库存充足（食物水≥5）时申请结盟，惩罚者拒绝与违规者结盟，慷慨 / 公平者乐于合作。

### 动物生态

- 提示词（`strategy-choice-v5`）明确三件事：herbivore 会啃居民同样采集的植物（食物竞争者）；猎杀 herbivore 掉 6 食物、predator 掉 8 食物；只有 predator 会攻击居民，herbivore 无害。

## 7. 测试与验证

### 前端

```powershell
cd silicon-civilization-frontend
npm.cmd test          # Node 测试：本地演示引擎 + 前端联机协议
npm.cmd run build     # TypeScript 检查 + Vite 生产构建
npm.cmd run build:pages  # 生成 docs/demo 静态 Pages 构建
```

### 后端

```powershell
cd silicon-civilization-backend
.\.venv\Scripts\python.exe -B -m unittest discover -s backend\tests -v
.\.venv\Scripts\python.exe -B -m backend.app.verify --output backend\验收报告.json
.\.venv\Scripts\python.exe -B -m backend.app.headless --seed 42 --quota-mode threshold
```

在中文 Windows 控制台若出现 `UnicodeEncodeError`（GBK 无法编码 `−` 等字符），先设置 `$env:PYTHONUTF8="1"` 再运行。

### 无界面运行与批量实验

```powershell
cd silicon-civilization-backend
.\.venv\Scripts\python.exe -B -m backend.app.experiment single --mode fixed --seed 42 --out runs\single
.\.venv\Scripts\python.exe -B -m backend.app.experiment compare --modes none fixed threshold --seeds 10 --out runs\batch --plot
.\.venv\Scripts\python.exe -B -m backend.app.experiment ledger --mode threshold --seed 42
.\.venv\Scripts\python.exe -B tools\analyze_rules_baseline.py runs\rules   # 规则基线报告（4 档 × 10 配对种子）
```

单场输出 `config.json` / `events.jsonl` / `metrics.json` / `summary.json`；批量另输出 `summary.csv`、`failure_summary.json`、`comparison.json`，`--plot` 生成图表（需要 matplotlib，未安装时跳过出图，CSV/JSON 不受影响）。正式对照必须固定地图、人口、角色配比与其他策略，只改变治理模式并使用配对种子；演示运行不要混入统计。

### LLM 决策模块（可选）

在 `silicon-agent` 目录可运行其自身回归（需先安装 pytest 到同一解释器）：

```powershell
cd silicon-agent
..\silicon-civilization-backend\.venv\Scripts\python.exe -m pip install pytest
..\silicon-civilization-backend\.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider -q
```

### 当前实测状态（2026-12-23 更新：冲突动作 / 易货 / 人格硬化 / 动物生态后）

- 前端 `npm.cmd test`：**31/31 通过**；`npm.cmd run build`（含 `tsc -b` 类型检查）通过。
- `silicon-agent` 回归（`pytest -q`）：**877 通过 / 14 失败**；14 项均为改动前就存在的旧断言（`test_week2_policy.py` 13 项 + `test_week34_composition.py` 1 项，源于 `policies/survival.py` 的 wander 分支与旧期望不同步），与本次改动无关。新增用例（议事断路器、冲突动作、易货、人格门控、联盟合作、动物生态提示词）全部通过。
- 后端综合验收 `backend.app.verify`：**7/10 项通过**；未通过项为「消息投递、隔离与限频」「无配额、固定与阈值的真实差异」「异步决策隔离、回放与导出记录」。
- 后端 `unittest`：运行 68 项，当前 **4 项失败、1 项错误**（均用 `git stash` 复验为既有问题，非本次引入）。新增的议事窗口、规则主权、联盟形成窗口与结构化承诺用例全部通过。
- **真实 LLM 实测（`deepseek-v4-flash`，网关 `ailab.gbu.edu.cn`）**：每 30 模拟秒一轮、12 车道，21 条决策全落地、0 丢弃、0 回退；`failed_rounds=0`。联盟可从无到有成立（申请窗口 30→90 秒修复了「一个议事周期内永远来不及批准」的根因）；易货契约真实成交（引擎原子结算双向转移）。`gpt-*` 系通道在网关侧持续 400，当前可用模型为 `deepseek-v4-flash` / `deepseek-v4.1-flash` / `kimi-k2.6-se`。
- 仓库里的 `silicon-civilization-backend\backend\验收报告.json` 是**历史运行记录**，不代表上述当前结果；重新运行上述命令可生成新报告。
- **纯代码基线（无 LLM，4 档 × 10 配对种子）**：存活人秒 `none 7157.2 / fixed 7152.4 / threshold 7189.8 / negotiated 7152.4`（上限 7200）；`negotiated` 与 `fixed` 在 **10/10 个种子上全部指标完全相同**（修规 0 次、投票 0 次），`threshold` 是唯一真在改规则的档。同一批里 `quota_violations / robbery_attempts / shared_amount` 全为 0——**无 LLM 的纯代码策略下规则几乎没有可发挥的空间**。完整报告用 `tools\analyze_rules_baseline.py` 生成（`runs/` 为运行产物、不入库），按人格分层的补充视图用 `tools\analyze_personality.py` 生成。
- 以上是已知未收尾问题，修复后请同步更新本节；不要把它们当作已经通过的声明。

## 8. 项目结构

```text
silicon-civilization-backend/   # 权威仿真引擎、HTTP/WebSocket 接口、验收页、无界面与批量实验
silicon-civilization-frontend/  # React + TypeScript + Vite 前端：本地演示、真实联机视图、教程
silicon-agent/                  # LLM 决策模块：提供方适配、治理策略、自动提交、预算与记录
docs/                           # GitHub Pages 项目页、演示说明与构建后的静态演示
start-all.ps1 / start-all.cmd   # 一键启动：环境检查 → 后端 8765 → 前端 5173
打开游戏.cmd / open-game.ps1    # 一键打开：缺服务自动补启并打开浏览器
```

更细的交接说明：

- [后端工程 README](<silicon-civilization-backend/README.md>)：接口、验收、实验记录与统计。
- [后端接口与边界](<silicon-civilization-backend/backend/README.md>)：实时接口、数据与研究边界。
- [LLM 模块 README](<silicon-agent/README.md>)：模块范围、验证与历史结果。
- [真实模型启动与自动提交](<silicon-agent/docs/MODEL_STARTUP_AUTOMATIC.md>)、[模型 CLI 说明](<silicon-agent/docs/WEEK05_CLI.md>)：配置项与手动能力。

## 9. 关键指标

- **存活人秒**：存活人数对模拟时间的积分，是存续的主指标。
- **食物 / 水基尼系数**：分配公平的主指标，必须**同时报告存活人数**，避免「穷人死光因此更公平」的误读。
- 辅助指标：违规、分享、抢夺 / 冲突、联盟覆盖率与存续、制度修改次数、投票参与率、动物数量、模型请求数 / token / 迟到 / 失败 / 回退等。
- 资源账本：初始 + 再生 + 猎物转化 = 当前自然存量 + 个人库存 + 遗留物 + 消耗 + 动物摄食 + 显式损耗；超容差会在批量结果中标出。

## 10. 已知限制与边界

- **不是公网产品**：服务仅绑定本机、单 worker、无账号 / 权限 / 多用户，也没有公网部署计划；这是本地教学与研究实验台。
- **结论边界**：仿真基于明确假设与参数，不证明真实社会中哪种制度更好；预编程行为不等于模型或居民的自主涌现。一次存活或崩溃都不能替代多种子对照。
- **本地演示 ≠ 实验数据**：本地演示的确定性数据只用于交互验证，导出快照不能当作实验报告。
- **参数边界**：本地演示允许的部分参数只保证可操作，未经实验校准；真实后端只接受其支持的字段，原「演示专属」参数不会发送。角色配比在尚未具备相应完整策略时可能只影响身份/展示，不应据此宣称可信的性格效应。
- **模型依赖与成本**：真实 LLM 协商需要用户自带 Key，调用可能产生费用；失败、超时、限流与预算耗尽会产生回退或空动作；在线结果不可逐位复现。
- **记录持久化**：实时服务在内存中保留最近 3 场、每场最多 8 万条事件，服务退出后丢失；长期保存请自行导出或运行实验模块。回放只重放已记录帧，不重新调用模型。
- **平台**：一键脚本面向 Windows PowerShell；Python 3.14 与旧 Node 版本未验证。手工命令理论上可在其他平台运行，但未测试。
- **可访问性与浏览器兼容**：尚未系统验证键盘 / 读屏操作，也未系统验证非 Chrome / Edge 浏览器。
- **当前回归未全绿**：见第 7 节「当前实测状态」；这是当前仓库内容的事实，修复前请如实告知验收者。
- **用户证据不在本 README 中**：真实用户试用、团队分工、AI 使用披露、学习总结与视频证据属于最终报告 / 视频，由团队按课程要求单独提交并保持真实，本文件不代替也不虚构。

## 11. 团队、来源与许可

### 团队分工

本项目由课程小组共同完成。以下分工依据仓库内文档与代码归属整理：

| 成员 | 主要工作 |
|---|---|
| 林升键 | 前端（React + TypeScript + Vite）：界面与本地演示、二维岛屿可视化、参数与治理控制、教程、真实联机与模型设置面板，以及 Pages 演示发布。 |
| 易天瑞 | 后端：权威仿真、资源生态与治理、HTTP / WebSocket 接口、验收。 |
| 陈致胜 | LLM 决策模块：策略、模型接入、预算、记录与 CLI。 |
| 翁琦凯 | 实验记录、批量运行、统计与成本估计。 |
| 刘锴桐 | 配置校验、QA 与集成测试。 |

### 第三方依赖

- **前端**：React、React DOM、Three.js、@react-three/fiber、@react-three/drei、Vite（MIT）；TypeScript（Apache-2.0）；Lucide（ISC）。依赖通过 npm 安装，本仓库未复制其源码。
- **后端**：FastAPI、Pydantic（MIT）；Uvicorn、Starlette、httpx、websockets（BSD-3-Clause）。依赖通过 pip 安装，本仓库未复制其源码。
- **可选模型 SDK**：OpenAI / Anthropic / Google GenAI SDK 由用户按需安装，并受各自许可证约束。

### 概念参考与素材

- **GovSim** 仅作为研究问题的概念参考：G. Piatti, Z. Jin, M. Kleiman-Weiner, B. Schölkopf, M. Sachan, R. Mihalcea, “Cooperate or Collapse: Emergence of Sustainable Cooperation in a Society of LLM Agents,” NeurIPS 2024（[arXiv:2404.16698](https://arxiv.org/abs/2404.16698)）。本仓库不包含 GovSim 的代码、数据或素材。
- 仓库跟踪的文件中没有第三方图片、音频或视频素材；界面图标来自 `lucide-react`。
- 本地 LLM 配置与 API Key 不属于可发布内容；`llm.local.toml`、`.env*` 已被忽略，不得提交。

### 许可与再分发

本仓库目前**没有添加项目级开源许可证**。代码与文档公开可见不等同于授权复制、再发布或商业使用；除第三方依赖各自保留的许可证外，请先取得团队许可。若团队决定采用统一许可证，应另行添加许可证文件并同步更新本节。

## 12. 提交前检查（对应 Final Project Part 2）

- 提交源目录中保留本 `README.md`、源代码、必要资源、`requirements.txt`、前端 `package.json` 与锁文件；确保按本 README 能复现启动与演示路线。
- **不要提交**：`.git/`、`.venv/`、`node_modules/`、构建与缓存（如 `dist/`、`__pycache__/`、`*.tsbuildinfo`）、`runs/` 等运行产物，以及包含密钥的 `silicon-agent/configs/llm.local.toml` 或任何 `.env`。
- API Key 只保存在本机、只通过页面「模型设置」写入；若曾经提交过密钥，应撤销并更换，而不是只删除文件。
- 按课程要求将源目录整理为 `final_project_mvp/`，并另行提交 `Final_Group_Project_Assignment_Part_2_<GroupID>.md`（或同 stem PDF）与 `Final_Group_Project_Assignment_Part_2_<GroupName>_pitch.mp4`；项目名称在报告、视频与 README 中保持一致。
- 提交前用一份干净副本按 README 启动一次，完成第 4 节的演示路线，并打开报告、视频检查链接、播放、时长、声音与每位成员出镜发言。
