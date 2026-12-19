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
```

单场输出 `config.json` / `events.jsonl` / `metrics.json` / `summary.json`；批量另输出 `summary.csv`、`failure_summary.json`、`comparison.json`，`--plot` 生成图表（需要 matplotlib，未安装时跳过出图，CSV/JSON 不受影响）。正式对照必须固定地图、人口、角色配比与其他策略，只改变治理模式并使用配对种子；演示运行不要混入统计。

### LLM 决策模块（可选）

在 `silicon-agent` 目录可运行其自身回归（需先安装 pytest 到同一解释器）：

```powershell
cd silicon-agent
..\silicon-civilization-backend\.venv\Scripts\python.exe -m pip install pytest
..\silicon-civilization-backend\.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider -q
```

### 当前实测状态（2026-12-19 前端复核；后端沿用 2026-12-16 记录）

- 前端 `npm.cmd test`：**24/24 通过**；`npm.cmd run build` 与 Pages 构建 `npm.cmd run build:pages` 通过（2026-12-19 发布前复核）。
- 后端综合验收 `backend.app.verify`：**7/10 项通过**；未通过项为「消息投递、隔离与限频」「无配额、固定与阈值的真实差异」「异步决策隔离、回放与导出记录」。
- 后端 `unittest`：运行 59 项，当前 **4 项失败、1 项错误**；失败集中在旧参数假设（如固定 12 人性格数组）与最新行为（可见性、异步决策、配置校验）不同步。
- 仓库里的 `silicon-civilization-backend\backend\验收报告.json` 是**历史运行记录**，不代表上述当前结果；重新运行上述命令可生成新报告。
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
