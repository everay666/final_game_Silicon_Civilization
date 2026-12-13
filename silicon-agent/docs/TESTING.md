# 验证记录：启动装配、流式、自动提交、网页设置与每居民策略，以及历史验收

## 当前：每居民 LLM 策略（2026-12-13）

应要求按「方案 A+C」实现**每个居民一个 LLM 策略决策**：单网关模型 + 四套性格提示词（selfish/generous/fair/punisher）+ 每居民轮转派发器；每位居民只看自己的真实局部观察做无状态决策，从合法候选菜单（物理移动/采集/休息/攻击/抢夺、治理申请/表决/提案/配额、消息求助/给予）中选一个；**四档规则全部运行**（配额/提案只在协商模式有合法候选时出现）。节奏：每居民 5 模拟秒冷却；预算契约放宽为每局最多 240 次 SDK 尝试（并发仍 2）、每居民每局最多 20 次派发。全部仍走原 ModelRuntime→PolicyBridge→Service 执行守卫与撤销链；后端只改适配层 [policy_bridge.py](<../../silicon-civilization-backend/backend/app/policy_bridge.py>)（显式通道 + 全模式门控），引擎/物理规则未动。

| 实际执行 | 结果与限制 |
| --- | --- |
| 本模块全量 `pytest tests -q -p no:cacheprovider --capture=sys` | **846 passed / 0 failed / 0 skipped / 1 warning**，30.60s，退出0（完全权限下按默认临时目录运行；较上轮 +5 项策略测试） |
| [每居民策略](<../tests/test_agent_strategy.py>) | **5 passed**：四套性格提示词共守严格输出契约；候选菜单合法且治理候选优先、同 tick 幂等；派发使用该居民自己的性格提示词；5 秒冷却轮转（冻结时钟验证轮换到另一居民）；每居民 2 次上限用尽后继续服务其他居民（不提前停局）。已包含在846项中 |
| [自动调度器](<../tests/test_model_automatic.py>) | **50 passed**（原49 + 1新增：四档资格下物理候选确实被提供并完成派发）；既有墙钟/暂停队列撤销/启动前取消等竞态全部保持 |
| 预算契约 | `SharedBudget`/`LLMLimits`/`LLMProfile.max_requests_per_run` 与 `AutomaticModelConfig.max_steps_per_run` 上限 100→240；`admit/start_attempt` 冷却改为参数（策略路径 5 模拟秒，治理路径仍 30）；严格边界测试同步更新（101→241 等） |
| 原后端独立 `pytest backend/tests` | **50 passed / 9 failed / 7 subtests passed / 1 warning**；9 项仍是 `ExperimentTest` 的系统临时目录环境失败（`No usable temporary directory found`），与策略改动无关；把 TEMP 指到工作区后临时目录创建成功但实验运行仍产出 metrics=None（更深的环境问题，未进一步追查），基线失败名单与本轮改动前一致 |
| 差异检查 | `git diff --check` 退出0；仅 Git 的 LF/CRLF 转换提示 |

### 设计要点与边界

- 候选菜单每次决策用全新策略实例构建：引擎可能在同一 tick 内合法改变观察（决策应用会改行动状态），无状态构建保证菜单幂等且不会触发跨调用会话守卫。
- 选项用「语义键」重验（治理=全量相等；物理/消息=通道+动作+目标+资源）：世界在模型调用期间继续推进时，金额类字段变化不会让合法决策被误杀；引擎本身仍做最终合法性校验。
- 去重只作用于治理议题（投票/提案一次性）；物理/消息动作靠 5 秒冷却与引擎校验防滥用，不会出现「同一节点只能采一次」的错误去重。
- 一键脚本现在把 `SILICON_LLM_AUTO_MAX_STEPS=240`、`SILICON_LLM_AUTO_MAX_WALL_SECONDS=3600`，生成的配置 `max_requests_per_run=240`；本机 `llm.local.toml` 的默认 profile 已同步为 240。
- 所有测试仍为受控离线 provider；**没有**用真实密钥调用真实网关或产生费用。性格差异目前来自提示词，不是可证明的行为测量；真实网关行为与费用需首次真实运行才能确认。

## 历史：网页模型设置（2026-12-13）

应要求新增**网页模型设置**：真实后端观察页新增「模型设置」标签页，可填写 driver / model / base_url / api_key；保存后对运行中的后端立即生效，并写回本机 `llm.local.toml`（已被 .gitignore 忽略）。API Key 只写不回显：所有查询接口只给 `has_key` 布尔值，错误信息不回显输入，界面保存后清空输入框。改动只涉及 silicon-agent 内的运行时重构与设置接口、前端新增[面板](<../../silicon-civilization-frontend/src/backend/ModelSettings.tsx>)与一个标签页；原后端引擎未动，`backend/app/main.py` 未改。

| 实际执行 | 结果与限制 |
| --- | --- |
| 本模块全量 `pytest tests -q -p no:cacheprovider --capture=sys` | **841 passed / 0 failed / 0 skipped / 1 warning**，20.91s，退出0；较上轮 +9 项（7 项设置接口 + 2 项 api_key 契约） |
| [网页模型设置接口](<../tests/test_model_settings_api.py>) | **7 passed**；GET 不回显密钥、POST 立即生效并持久化、部分更新保留既有 Key、非法 base_url/控制字符 Key 拒绝且不回显、未配置 profile 返回 404、未安装集成无路由；已包含在841项中 |
| 契约扩展 | `LLMProfile` 新增可选 `api_key` 字段（最多512字符、拒绝控制字符）；provider 优先用显式 `api_key`，否则回落 `env_key` 环境变量；CLI 投影不含 api_key，含密钥的配置可通过 `config validate/status` 且密钥不出现在输出 |
| 前端构建 `npm run build` | **tsc -b + vite build 退出0**，2154 模块；1.3MB 主 chunk 提示是既有重型可视化依赖，非本轮引入 |
| Python最低版本静态检查 | 本轮10个源码/测试文件通过 Python3.11 `ast.parse(feature_version=(3,11))`；实际运行3.13.16 |
| 原后端根目录独立 `pytest backend/tests` | **50 passed / 9 failed / 7 subtests passed / 1 warning**，4.75s；9项仍是 `ExperimentTest.setUp` 的 `tempfile.TemporaryDirectory()` 在系统临时目录失败（`No usable temporary directory found`），未进入业务断言；与本次网页设置改动无关，也未修改这些后端测试 |
| 差异检查 | `git diff --check` 退出0；仅 Git 的 LF/CRLF 转换提示 |

### 权限过程记录

本轮曾短暂处于 workspace-write 权限，pytest 的 `tmp_path`/`tempfile` 在系统临时目录与部分工作区目录上再次出现 `WinError 5` 拒绝访问；**没有**改 ACL、换测试临时目录或放宽测试。切换到完全权限后按默认方式全量运行通过（841项），原后端9项临时目录失败仍独立存在、如实保留。

## 历史：启动装配、OpenAI 流式与 RUNNING 自动提交（2026-12-12）

实现与启动说明见[本轮指南](<MODEL_STARTUP_AUTOMATIC.md>)。以下均在本模块 Python3.13.16 环境离线执行；没有读取私人配置/真实 Key、请求真实网关、产生模型费用、启动浏览器验收或修改原引擎。自动 submit 默认关闭，测试中的合法候选及成功来自受控夹具，不代表自然场景成效。

| 实际执行 | 最终结果与限制 |
| --- | --- |
| 本模块全量 `pytest tests -q -p no:cacheprovider --capture=sys` | **832 passed / 0 failed / 0 skipped / 1 warning**，22.91s，退出0；既有 Starlette/AnyIO 弃用警告 |
| [自动生命周期与竞态](<../tests/test_model_automatic.py>) | **49 passed**，1.85s；已包含在832项中，不重复相加 |
| [OpenAI 流式](<../tests/test_llm_streaming.py>)与[三 SDK 受控协议](<../tests/test_llm_sdk_transports.py>) | 28+24项，已包含在832项中；MockTransport/受控流，不证明真实网关参数兼容性 |
| [启动配置](<../tests/test_model_startup.py>) | 43项，已包含在832项中；合成临时 TOML、缺包/损坏装配边界，不扫描私人文件 |
| 原后端根目录独立 `pytest backend/tests -q -p no:cacheprovider --capture=sys` | **50 passed / 9 failed / 7 subtests passed / 1 warning**，5.17s；9项全部在 `ExperimentTest.setUp` 的 `tempfile.TemporaryDirectory()` 失败：`No usable temporary directory found`，尚未进入各测试业务断言。不能称为原后端全绿 |
| Python最低版本静态检查 | 本轮15个源码/测试文件均通过 Python3.11 `ast.parse(feature_version=(3,11))`；实际执行仍为3.13.16，不冒充3.11运行验收 |
| 最终差异检查 | `git diff --check` 退出0；Git 的 LF/CRLF 转换提示不代表空白错误 |

### 最终竞态修复与覆盖

- 自动请求绑定绝对 monotonic deadline 与可撤销执行许可；模型调用前后及原 Service 的最终执行 guard 同步检查。`poll=60 / wall=1` 时实际 loop 等待最多剩余1秒；没有第二次 tick 的模型晚归或 Service 晚执行也不能越过截止写入。
- `decision_queued → wall_limit/close → resume` 不应用世界决策；关闭分支在截止前、取消调用的同一个同步栈检查 guard 已失效，避免 deadline 或协程 finally 掩盖同步撤销缺失。
- 连续3次底层协程首次运行前取消，确认零 SDK/预算尝试、居民占用释放；后续 preview/submit 可用。按 run + Task identity 清理，旧回调不能释放新 owner。
- 保留原 TTL/恢复重验、手动幂等与共享预算；模型 `source=llm`，未知 usage 仍是 `null`。派发步骤、SDK 尝试、世界应用与治理成效不可混为一谈。
- 最终独立只读复核确认上述 permit/deadline 及 owner 清理问题闭合；没有修改原 Service/Bridge/引擎来绕过守卫。

### 过程与未覆盖项

此前826项全量通过后，独立复核发现两项墙钟/暂停队列竞态及启动前取消占用泄漏，补修并新增6项后重新全量得到832项；旧墙钟用例仅同步模型/自动模块的假时钟，既有断言保留。旧入口 mock 的2处 use-site 与范围审计的2个新增模块白名单均精确更新，没有放宽其他文件审计。

此前只读模式下的报告写盘/临时夹具阻塞，在切换完全权限后的模块全量运行已解除；**原后端独立9项临时目录失败仍存在**。先前权限诊断报告为无修复、`nextAction=stop`，未手动改权限、未改临时目录路径、未修改这些后端测试来伪造通过。原后端业务断言应在系统临时目录恢复可用后重跑。最初联合命令因工作目录不对出现7项 `backend` 导入收集错误，已改为分别从各自根目录执行，不计作通过。

未验证真实网关/付费流、自然场景自动治理成功、正式实验、前端新开关或 Python3.11 实际运行。本轮原后端改动只限可选装配入口与原启动脚本的环境继承说明。

## 历史：Week3–Week6

实际Python3.13.16环境：陈模块全量 **711 passed / 0 failed / 0 skipped / 1 warning**（41.22秒），原后端独立 **37 passed / 0 failed / 0 skipped / 1 warning**（6.33秒）。既有Starlette/AnyIO弃用警告；官方SDK受控协议24项、CLI与Week5验收73项及执行守卫/生命周期重点39项均包含于711项，不重复相加。

30场工程运行（24场新组合、6场冻结Week2）不变量通过，但全部6400tick/320模拟秒全灭，绝非600秒生存成功。未调用真实付费模型、未改前端、未做正式实验。完整日志、环境、失败历史及范围冻结见[本轮交接](<WEEK03_06.md>)；以下内容为历史原文，不覆盖本轮结果。

## 历史：前端—原后端—陈模块手动接入（2026-12-07）

本节取代下文历史记录中的“未安装 pin 环境 / 未验 HTTP、WS、GUI / 默认入口未装配”等当前状态描述；保留历史原文仅供追溯。本轮批准边界见[接入说明](<LIVE_INTEGRATION.md>)，不包括 W02—W06、自主策略、LLM 或正式实验。

| 实际执行 | 结果与限制 |
|---|---|
| 陈模块 + 原后端联合 Python 回归 | **199 passed / 16 skipped / 1 warning / 7 subtests passed**，6.73s，退出0。16项仍是未来周占位，不计通过；warning 为 Starlette 对 anyio BlockingPortal 别名的依赖弃用提示 |
| 从原后端根目录独立执行全部原测试 | **37 passed / 1 warning / 7 subtests passed**，4.74s，退出0。这37项已包含在199项联合结果中，不能再相加 |
| 原独立演示 + 新增联机协议前端测试 | **22 passed / 0 failed / 0 skipped**，退出0；包含旧进程迟到创建响应、重启低seq新run及正常WS先到的窄回归 |
| TypeScript / 正式前端构建 | 原 `npm run build`（`tsc -b && vite build`）退出0；2153模块。仍有原重型可视化包造成约1.328MB主JS chunk超500kB提示，未越界拆包或改依赖 |
| 真浏览器现场 | **本机 Edge + 最终生产产物 + 原 Uvicorn 入口**，8项链路检查通过，无页面脚本错误；[原始报告](<../.artifacts/browser/live-browser-result.json>)、[现场截图](<../.artifacts/browser/live-paused.png>)、[真实导出](<../.artifacts/browser/natural-run-export.json>)。这些是本机忽略产物，不随克隆保证存在 |
| SHA256 改动边界 | **4个获批已有文件变化 / 9个前端接入新增 / 41个已有文件未变 / violations=[]**；[报告](<../.artifacts/change-scope-result.json>)。未重捕获或覆盖实施前基线 |
| Python最低版本静态检查 | **64**个源码/测试/工具文件通过3.11语法解析；实际运行环境为3.13.16，不冒充Python3.11运行验收 |

### HTTP/运行期与页面实测覆盖

- 安装缺失保留原健康、current、原验收页及WS，附加路由404；已安装的损坏模块或依赖缺失必须启动失败，不能吞掉错误。
- 同局同ID同请求体复用在途/完成结果；不同请求体409；缓存查找早于新请求门控，暂停/结束后可查已完成结果。
- 暂停禁止新请求但不取消在途步骤；原服务先排队，恢复时依原桥重验。新局/结束/关闭只取消本模块拥有的任务；运行期错误和生命周期观察器故障明确暴露。
- UI实际创建 `full / 12 / negotiated / reference_groups=false / predator=false`，起始READY且不自动开始；开始/暂停确认后读取实际tick，在等待窗口保持不变；继续后才启用手动动作。
- 明确选择 a01、明确选择 apply、明确选择其局部观察中实际可见的 a02，再经 MockPolicy → 原PolicyBridge。**没有位置调整、清障碍、停止居民或模拟网络响应**。
- 本次自然现场返回原 `control_ack`，且 `decision_result={application_id:'application-1',expires_at:32}`；真实事件出现 `decision_applied` 与 `alliance_application`。这证明**申请创建**，不是accept/join完成或已经结盟。原始结果完整保留在上述报告中。
- 暂停后用同ID/同请求体再次读取，响应与首次结果完全相等；实际关闭WS后自动重连并HTTP重采样，没有切回演示；独立snapshot/events消息、事件去重展示、原后端下载导出、未接入回看明确禁用。
- UI结束原局、创建新局、身份/居民选择清空；返回入口进入原独立演示不创建或替换真实后端局。临时8765/5173验收服务已停止，端口释放已核实。
- 后端测试夹具仍有人工置位的apply→accept→join/投票覆盖，不能把那些夹具结果冒充自然现场。自然现场没有执行accept/join/vote；对应可用性取决于后端授权观察中存在实际申请/议题。

### 本机复现命令

从本模块根目录，在本模块专用环境运行：

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
& '.\.venv\Scripts\python.exe' -B -m pytest -p no:cacheprovider -q tests '..\silicon-civilization-backend\backend\tests'
& '.\.venv\Scripts\python.exe' -B tools/check_change_scope.py
```

从前端根目录，使用可用的Node：

```powershell
node --experimental-strip-types --test --test-isolation=none src/simulation.test.mjs src/backend/backend.test.mjs
npm run build
```

[浏览器脚本](<../tools/verify_live_browser.cjs>)需先启动原后端8765和已构建前端的Vite preview5173；它会创建、控制并替换局，**不是只读检查**，不要对正在进行的实验运行。仅本机使用的Playwright Core依赖在[独立工具声明](<../tools/node-tooling/package.json>)，不是新增前端依赖。

### 修复与未覆盖项

- 首轮联合结果198通过/1失败/16跳过，唯一失败是骨架AST审计未单独列出本轮批准的手动接入模块；以显式单文件集合补充放行，其他文件与未来周入口仍受原审计，随后199通过。
- 只读审查发现旧进程创建响应迟到可能凭高seq覆盖重启后低seq新局；现已增加发起run/响应run归属守卫和组合单测，并经二次只读复核。**没有实际杀服务来跑完整HTTP/WS重启竞态矩阵**；该修复仅针对创建响应，不能声称所有跨进程GET/WS都具备代际隔离。
- 未验证Python3.11实际运行、完整12000tick多种子、全组两球、真实模型/费用、正式统计或所有故障组合。W02—W06未实现，16项skip保留。
- [环境与权限记录](<LOCAL_VERIFICATION_ENVIRONMENT.md>)披露隔离环境、受限写盘/调试管道失败、必要单条授权与ACL诊断产生的两条allow ACE、恢复备份。摘要检查只保证源码内容边界，不涵盖ACL。

---

## 历史：仓库内迁移复测（2026-12-06）

经用户确认，仅将陈致胜模块的73个有效文件迁入仓库内 `silicon-agent/`；与既有 `silicon-civilization-backend/` 同级。未创建仓库级公共骨架、修改其他成员文件、安装依赖、暂存、提交或推送。Python包名 `silicon_agent`、项目名及版本不变。

迁移前核验了每个源文件和目标的绝对路径；迁移完成、内容修正之前，73个文件均逐文件SHA256一致。随后只修正本模块的1处真实后端测试路径与3份文档，未改变业务实现。原目录保留的2821个环境/缓存等文件，其清单与SHA256未变；仓库已有58个文件（含后端、根README和Git元数据）清单与SHA256未变。没有把虚拟环境或字节码迁入Git仓库。

在 `silicon-agent/` 目录，暂时复用原目录的本机Python环境运行；以下路径只是本机迁移复测方法，不是克隆仓库后的统一环境方案：

```powershell
$python = (Resolve-Path -LiteralPath "..\..\czs's part\.venv\Scripts\python.exe").Path
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = "1"
& $python -B -m pytest -p no:cacheprovider -q -s
```

**本次全量：124 passed / 0 failed / 16 skipped，0.98s，退出码0，无pytest警告。** 16个skip仍只属于W02—W06占位；另核对真实后端集成模块的7个测试全部实际执行并通过，未因路径迁移被跳过。60个源码/测试文件通过Python3.11语法静态解析，42个Markdown本地链接检查通过。测试前后，模块、其他仓库文件及原环境/缓存的清单与SHA256均一致，没有测试写盘。

迁移后测试路径从测试文件上溯到仓库根目录，再定位 `silicon-civilization-backend/`，不再重复拼接仓库目录名。后端默认入口仍未自动调用本模块；统一运行环境、正式前端、HTTP/WebSocket、真实LLM及完整实验不在本次迁移验收范围内。以下保留迁移前的记录与原命令，不能把其中的模块内 `.venv` 路径当作迁移后的目录结构。

## 迁移前：后端适配验证（2026-12-06）

在陈模块目录运行，不启动HTTP/Uvicorn/WebSocket，不联网、不调用模型：

```powershell
.\.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider -q
```

**最终全量：124 passed / 0 failed / 16 skipped，0.97s，退出码0，无pytest警告。**

60个源码/测试文件通过Python3.11语法静态解析（不是3.11运行验证）。文档headless示例实际运行至40tick；三个Python示例均通过语法解析，Service/请求构造片段的前置对象由调用方提供。

首次执行为104 passed、2 failed、16 skipped；两项失败是新增集成测试误用返回字段（headless直接返回snapshot，服务ack类型是control_ack），不是修改后端规则来让测试通过。

环境：Python3.12.14、Pydantic2.14.4、FastAPI0.165.2、Uvicorn0.55.0、pytest9.2.0。未运行Python3.11；本机组合不同于后端pin（FastAPI0.115.12/Uvicorn0.34.2/Pydantic2.11.4/httpx0.28.1），httpx缺失，未装包，未验证锁定环境/HTTP TestClient。

## 覆盖与边界

- 原生alias/wire roundtrip、严格形状/有限数值/二维坐标、身份绑定、嵌套双向复制、保留本人记忆/信任/授权文本。
- 固定脚本apply/accept/join/vote、3m预检、申请角色/批准/过期/冷却、当前运行/tick、严格投票截止、无状态首个有效脚本。
- 公开预检/请求构造重新验证model_copy/model_construct旁路；目标从自由状态进入联盟后准确判重。
- 真实后端内存World的LOS/6m、精确资源、apply→accept→join等待10tick、真实投票及配额生效、none模式空配额、默认不提交IDLE并保持fallback。
- 真实既有SimulationService/PolicyBridge接收治理；纯decisions请求体适配，无第二套服务或生命周期实现。
- 骨架AST审计保留后续周显式NotImplementedError；W02—W06共16条skip，不算通过。

真实后端测试导入前设置sys.dont_write_bytecode，并且命令使用-B、禁用pytest缓存；只在内存设置World夹具，不写后端。缺少相邻后端时集成模块显式skip，应在结果中披露，不伪装通过。后端完整目录的29个文件（含存在的隐藏/缓存文件，如有）清单与SHA256均与测试前基线一致，无新增/删除/内容变更；基线是在源码适配之后、首次测试之前采集，不是任务开始前快照。本次起始基线和最终盘点均无陈模块根目录ZIP，因此不声称做过ZIP哈希比对，也未生成/删除/重建历史归档。

未验证：HTTP/WebSocket/GUI、完整暂停/重置故障矩阵、真实模型/费用、全组两球、完整12000tick多种子实验、Python3.11及后端pin环境。

## 后续验收

W02—W06按[计划](<WEEKLY_PLAN.md>)和[台账](<DECISIONS_PENDING.md>)逐项获批后启用，不能删skip冒充通过。历史压缩包未重建，下面历史数字不能作为当前结果。

## 历史：2026-12-05临时契约Week1（非当前结果）

| 检查 | 实际结果 |
|---|---|
| 解释器 | 工作区 `.venv` 的 Python **3.12.14**，目标 3.11 未运行 |
| Week1 定向测试（下方第1条） | **150 passed / 0 failed / 0 skipped / 1 warning**，0.58s，退出码 **0** |
| 全量 pytest（下方第2条） | **187 passed / 0 failed / 16 skipped / 1 warning**，1.23s，退出码 **0** |
| compileall（下方第3条） | 退出码 **0** |
| 3.11 语法静态解析 | `ast.parse(..., feature_version=(3,11))` 检查 **59** 个源码/测试文件，退出码 **0**；不是 3.11 运行验证 |
| 文档示例 | 首页最小观察+Mock示例在 3.12.14 执行，输出 IDLE，社会意图 None |
| Week1 独立源码包 | `silicon-agent-week01.zip`（历史记录），打包校验结果见下段 |

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_contracts_week1.py tests/test_observation_week1.py tests/test_mock_week1.py tests/acceptance/test_week01.py -q
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m compileall -q src tests
```

两次 pytest 各有一个相同类别的 `PytestCacheWarning`：可选 `.pytest_cache` 写入遭 WinError 5 拒绝访问。测试本身退出码为0；没有扩大权限或规避缓存权限。W02—W06 的 **16 条 skip** 按原计划保留，不表示通过。

打包校验：独立源码包共 **72 个文件**，ZIP CRC 完整性与逐文件字节比对均通过；对比历史骨架包为 **21 个更新、7 个新增、0 个删除**，未改动W02—W06业务占位实现。包不包含虚拟环境、缓存、字节码、构建元数据及旧历史压缩包；历史包链接仅用于原工作区追溯，不属于新源码包内容。未运行真实引擎、全组两球、真暂停或 Python 3.11 验收。

### 历史记录：纯骨架阶段（2026-12-05，非当前结果）

以下保留可追溯性，不能冒充 Week1 实测：

- Python **3.12.14**，工作区独立虚拟环境；未验证目标 3.11。
- 当时版本：Pydantic **2.14.4**、FastAPI **0.165.2**、Uvicorn **0.55.0**、pytest **9.2.0**，不是锁文件。
- `.\.venv\Scripts\python.exe -m pytest -q` 的原始记录为 **40 passed / 19 skipped / 1 warning**，退出码 **0**；19 条全是当时六周占位，不表示任何周业务通过。
- 警告为沙箱阻止可选 pytest 缓存产生的 `PytestCacheWarning`，当时未扩大权限。
- `.\.venv\Scripts\python.exe -m compileall -q src tests` 退出码 **0**。
- 当时没有服务、仿真、模型 SDK、真实凭据或付费调用；只证明旧骨架可导入及显式未实现。

`silicon-agent-scaffold.zip`（历史记录） 是该阶段的历史产物，未更新为 Week1，当时交付另见 `silicon-agent-week01.zip`（历史记录），历史包不收入新包。

