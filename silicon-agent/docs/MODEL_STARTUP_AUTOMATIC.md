# 启动与自动提交指南（简明版）

这篇文档回答三件事：怎么加载模型配置、怎么连接「只支持流式」的 OpenAI 网关、以及怎么（可选地）开启每局自动提交。

**先记住一句话：自动提交默认关闭。** 不设置任何环境变量，就什么都不会自动发生，也不会花钱。

---

## 一、要做什么，分三步

### 第 1 步：准备一份配置文件

复制[配置模板](<../configs/llm.example.toml>)，改成自己的网关信息。关键几项：

- `driver = "openai"`：选 OpenAI 兼容网关。
- `model = "gpt-6.1-sol"`：填网关要求的确切模型名。
- `base_url`：填网关地址。
- `env_key`：这里只填**环境变量名**（比如 `MY_GATEWAY_KEY`），不是密钥本身。真正的密钥放到后端进程的环境变量里。
- `enabled = true`：让这个配置生效。

程序只读你指定的这一个文件，不会去翻其它配置或 .env。

> **更省事的方式**：这份文件现在基本不用手改。启动后在网页的「模型设置」面板里填 driver、model、base_url 和 API Key，保存即可立即生效，并自动写回这个文件（见下方「网页里改模型设置」一节）。

### 第 2 步：设置环境变量

| 环境变量 | 默认值 | 通俗解释 |
| --- | --- | --- |
| `SILICON_LLM_CONFIG` | 不加载 | 上面那份配置文件的路径 |
| `SILICON_LLM_AUTO_SUBMIT` | `0` | 自动提交开关：`1` 开，`0` 关；只能写这两个值 |
| `SILICON_LLM_AUTO_PROFILE` | `default` | 用哪个 profile，一般是 `default` |
| `SILICON_LLM_AUTO_MAX_STEPS` | `3` | 每局最多派发策略决策次数（1–240）；一键脚本设 240 |
| `SILICON_LLM_AUTO_POLL_SECONDS` | `0.5` | 每隔几秒查看一次局面（0.05–60 秒） |
| `SILICON_LLM_AUTO_MAX_WALL_SECONDS` | `300` | 每局策略窗口（1–3600 秒）；一键脚本设 3600 覆盖整局 |
| `SILICON_LLM_AUTO_CONCURRENCY` | `12` | 一轮议事里同时开的居民车道数（1–36）；12 人 = 12 条，全体同步思考 |
| `SILICON_LLM_AUTO_COUNCIL_INTERVAL` | `30` | 议事间隔（模拟秒）：每过这么久全体存活居民同步思考一次（唯一自动调用 MML 的途径） |
| `SILICON_LLM_AUTO_FALLBACK_STORM` | `5` | 连续多少次规则兜底就停止本局自动派发（0–100；`0` 关闭断路器） |
| `SILICON_DELIBERATION_MODE` | `pause` | 议事窗口：有居民在思考时冻结模拟时间（`pause`），或恢复旧行为（`off`）。冻结时间不入账、不补跑 |
| `SILICON_LLM_AUTO_EXCLUDE_AGENTS` | 空 | 逗号分隔的 `agent_id` 名单；名单里的居民不派发模型决策（只用代码策略），用于做「某位居民思考有没有作用」的消融对照 |

注意：

- 只设 `SILICON_LLM_CONFIG`，不会开自动提交；开自动提交必须设 `SILICON_LLM_AUTO_SUBMIT=1`，并且配置里要有对应的 profile。
- 不管开关是开是关，只要写了这些变量就会检查格式；写错会导致启动失败并报出明确的错误。
- **议事节奏 = 唯一自动调用途径**：每 `SILICON_LLM_AUTO_COUNCIL_INTERVAL` 模拟秒一轮，一轮里每位存活居民各一条决策（最多 `max_concurrency` 条同时开）；没有逐人连续自动派发。每局总派发仍以 240 为上限、每居民 20 次。
- 12 条车道是「12 人同时进入议事」，真正打到网关的在飞请求数由 profile 的 `max_concurrency`（默认 6）分批发出；想 12 路直发就把它改成 12。
- **默认开着的议事窗口**：思考时时钟不走。每 30 秒一轮 + 12 人同批后，整局从约 10 分钟变成 **约 13–15 分钟**；想更快就调小 `SILICON_LLM_AUTO_MAX_STEPS`，或设 `SILICON_DELIBERATION_MODE=off` 回到实时推进（代价是决策落地率下降）。

### 第 3 步：启动后端

在原后端根目录执行：

```powershell
$env:SILICON_LLM_CONFIG = 'C:\your-private-config\profiles.toml'
$env:SILICON_LLM_AUTO_SUBMIT = '1'
$env:SILICON_LLM_AUTO_PROFILE = 'default'
$env:SILICON_LLM_AUTO_MAX_STEPS = '3'
$env:SILICON_LLM_AUTO_POLL_SECONDS = '0.5'
$env:SILICON_LLM_AUTO_MAX_WALL_SECONDS = '300'
.\.venv\Scripts\python.exe -B -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8765 --workers 1
```

这只是示例，不表示已经帮你装好依赖或启动服务器。用一键脚本 [start-all.cmd](<../../start-all.cmd>) 启动时**不再询问 Key**：脚本自动准备模型配置并把 `SILICON_LLM_AUTO_SUBMIT` 设为 `1`（想关闭就运行 `start-all.cmd -NoAutoSubmit`）；API Key 等一律在网页「模型设置」里填，填好之前自动提交处于 `not_ready` 状态、不会产生费用。手敲 uvicorn 时默认仍是 `0`，需要自己设 `SILICON_LLM_AUTO_SUBMIT=1`；手动命令（preview / suggest / submit）不受影响。

---

## 二、每个居民都会用 LLM 思考：会做什么、不会做什么

启用后，**每一位存活居民**都拥有自己的模型决策：只看**自己**的真实局部观察（无状态、每次独立决策），按性格注入不同目标提示词（自私者最大化自己的资源、慷慨者互助、公平者守规则、惩罚者报复违规者），并且**四档规则（无规则/固定/阈值/协商）下都运行**——配额提案/投票只在协商模式出现合法候选时进入候选菜单。

**会做的：**

- 从居民自己的合法候选菜单里选一个动作：物理（移动/采集/休息/攻击/抢夺）、治理（申请/表决/提案/配额）、消息（求助/给予）。
- 每居民 **5 模拟秒**冷却、12 人轮转错开，同一时间最多处理一个请求。
- 走原有的 **ModelRuntime → PolicyBridge → Service → 原生治理** 完整链路真实提交；引擎对每个物理动作做合法性校验（距离/体力/规则），非法动作被拒绝。

**不会做的：**

- 不会自动建局、自动开始仿真——局还是你自己建、自己开始。
- 不会把全局快照给模型：每个居民只拿到自己的局部观察，看不到别人的完整库存/位置。
- 不会瞬移、清障碍、改库存来硬凑成功；模型只能从合法候选里选，选不出就等待。
- 不会绕开预算：并发 2、每局最多 **240 次 SDK 尝试**（修改后的预算契约）、每居民每局最多 **20 次派发**、同议题去重都照旧生效。
- 暂停时不发新请求；到时间、结束或关服务时，会取消进行中的自动请求，并且保证取消后不会「复活」再去改世界。

**几个容易误会的数字：**

- 「一次派发」可能包含 0–1 次重试，也就是可能不止一次 API 调用；派发次数 ≠ 成功次数 ≠ 世界应用成功。
- 结果里 `source=llm` 才代表真正模型输出；排队确认、世界应用、治理成效要分开看。
- 计费信息（usage）缺失时记 `null`，不会编造成 0。
- 一键脚本把每局派发上限设为 240、窗口设为 3600 秒（覆盖整局）；手敲 uvicorn 时默认仍是 3 步 / 300 秒，需要自己设 `SILICON_LLM_AUTO_MAX_STEPS` / `SILICON_LLM_AUTO_MAX_WALL_SECONDS`。

---

## 三、关于流式网关

OpenAI 这条路现在**必须支持流式（stream）**。网关不支持就会明确报错，不会偷偷切回非流式。回复检查很严格：只收一条正常结束的回复，最多 12000 字符；超长、截断、格式异常都会拒绝。

受控离线测试只能证明代码行为，不能证明某个真实网关支持所有参数。本次没有调用真实网关、没有用真实密钥、没有产生费用。

---

## 四、怎么看它有没有在跑

- 访问 `GET /api/agent-integration/model-status`，或运行 CLI 的 `status` 命令：会显示 `automatic` 开关、`mode` 和脱敏后的 `automatic_detail`（开没开、当前状态、步数、上限、停止原因等）。
- `automatic_detail` 还带每位居民的观察数据：`thinking_agent_id`（正在思考谁）、`agent_detail`（每人派发次数、最近决策的通道/动作/来源 `llm|fallback`、墙钟耗时、冷却与思考中标记）。这些字段只读、脱敏，不含密钥、提示词全文或回复原文。
- `GET /api/agent-integration/model-records?run_id=…` 返回按请求分组的阶段流水（planned → model_completed → decision_applied/rejected 等），`source=llm` 的行才是真实模型输出。
- 查询状态本身不会调用模型；但自动提交如果已开启，后台会自己运行、自己花钱。
- 记录只保存用量和结果摘要，不保存完整提示词、完整回复或密钥。
- 前端「真实后端观察」页有「**模型决策**」标签页，把以上字段做成实时面板：全局派发状态、每位居民的决策卡片（性格颜色、派发次数、冷却、最近动作、来源徽章、耗时）、「思考中」地图脉冲和决策流水时间线；顶部新增「并发通道 busy/max」与同时在思考的居民徽章列表。
- **并发通道字段**：`automatic_detail` 新增 `thinking_agent_ids`（当前在飞的全部居民）、`lanes_busy`、`max_lanes`、`excluded_agents`；旧的 `thinking_agent_id` 保留为「最近仍在飞的那位」，兼容老调用方。
- **每智能体效应**：`GET /api/agent-integration/model-per-agent?run_id=…` 返回每位居民的派发/完成数、`source_counts{llm,fallback,code}`、`applied`/`rejected`/`discarded`、`diverged_from_fallback`（模型选择是否偏离代码兜底）、最近动作/通道/耗时，以及 `llm_share`、`applied_rate`。分母是 `completed`（三个 source 桶之和 == `completed`；`dispatches ≥ completed`，中途被取消的请求不进任何桶）。前端同一面板里有「每智能体效应」表格。
- **做消融对照**：用 `SILICON_LLM_AUTO_EXCLUDE_AGENTS` 排除某位（或几位）居民，保持同种子同参数再跑一局，比较两局的存活人秒/基尼/事件，就能判断「这位居民的思考」到底改变了什么。注意线上模型结果不承诺逐位复现，消融也需要多种子配对。
- **离线演示**：`silicon-agent/tools/mock_llm_server.py` 是一个本地 OpenAI 兼容流式桩（`--port 9999 --delay 3`），把网页模型设置的 `base_url` 指到 `http://127.0.0.1:9999/v1`、随便填个 Key 就能在不花钱的情况下看到多车道同时思考；它只回显身份字段并固定选第 N 个候选（`MOCK_LLM_CANDIDATE`），不是真实模型。

---

## 五、网页里改模型设置

打开前端（`http://127.0.0.1:5173/`）→ 入口选「真实联机（手动 Mock）」→ 进入真实后端观察页 → 侧栏「**模型设置**」标签页，可以在网页里直接填：

- **driver**：openai / anthropic / google-genai 三选一
- **provider**：可选标签，随便起名
- **model**：网关要求的确切模型名
- **base_url**：网关地址
- **api_key**：密码输入框，**只写不回显**

点「保存设置」后：

- **立即生效**：下一次自动/手动模型调用就用新配置，不用重启后端。
- **自动写回文件**：driver / model / base_url / api_key 保存到本机 `llm.local.toml`（已被 .gitignore 忽略，不会提交），重启后端后仍保留。
- 密钥安全约定：任何查询接口都不会返回密钥值，错误信息也不会回显输入内容；界面输入框保存后自动清空。文件是明文存放的，请确认该文件不会离开本机。

注意：**自动提交的开关（`SILICON_LLM_AUTO_SUBMIT`）仍是启动时的环境变量**，网页设置只改模型连接参数，不改开关。一键脚本 `start-all.cmd` 默认把开关设为 `1`（在网页填好 Key 之前自动提交处于 `not_ready`、不会产生费用）；关闭用 `start-all.cmd -NoAutoSubmit`。

状态接口：`GET /api/agent-integration/model-settings`（只显示 has_key 布尔值）与 `POST /api/agent-integration/model-settings`（本机 8765，不对外）。

---

## 六、改了哪些地方、怎么验证

后端只改了入口的[可选装配](<../../silicon-civilization-backend/backend/app/main.py>)和[启动脚本说明](<../../silicon-civilization-backend/启动验收.cmd>)；模型设置接口与运行时切换在 silicon-agent 内实现，前端新增[模型设置面板](<../../silicon-civilization-frontend/src/backend/ModelSettings.tsx>)并挂在真实后端观察页。引擎、物理规则没有动。

离线测试全部使用合成配置和受控假网关，不联网。关键测试文件：

- [启动装配](<../tests/test_model_startup.py>)
- [自动提交生命周期与竞态](<../tests/test_model_automatic.py>)
- [流式边界](<../tests/test_llm_streaming.py>)
- [三种 SDK 受控协议](<../tests/test_llm_sdk_transports.py>)
- [网页模型设置接口](<../tests/test_model_settings_api.py>)

实际通过数量和已知环境限制见[测试记录](<TESTING.md>)。
