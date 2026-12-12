# 验证记录：当前Week3–Week6及历史Week1

## 当前：Week3–Week6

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

