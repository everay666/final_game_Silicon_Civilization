# 前端—权威后端—陈模块：手动 Week1 接入

## 已批准范围

本轮明确授权见 [C12—C14](<DECISIONS_PENDING.md#5-端到端手动接入确认2026-12-07用户明确授权>)。后端只在 [main.py](<../../silicon-civilization-backend/backend/app/main.py>) 增加可选装配；没有第二套服务、仿真时钟或权威治理实现。前端独立演示与真实联机分开，原 [simulation.ts](<../../silicon-civilization-frontend/src/simulation.ts>) 保持不变。

这是 **Week1 固定脚本 Mock 接入**，不是 LLM、自主结盟、自动提案或正式实验。用户显式指定居民、动作和真实对象标识，每次点击最多提交一个固定步骤。不自动选人或推进后续步骤；无适用步骤、后端拒绝、预算门控和错误不是成功。

## 安装与原启动命令

在后端现有 Python 环境安装本模块。以下从 [后端目录](<../../silicon-civilization-backend/README.md>) 执行；不要求更换原启动入口：

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe -m pip install -e ..\silicon-agent
.\.venv\Scripts\python.exe -B -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8765 --workers 1
```

同一个后端解释器必须可导入本模块；不要在入口硬编码相邻目录或修改 `sys.path`。仅当顶层包没有安装时保持原后端行为。若已安装却缺文件、缺依赖或初始化失败，启动会明确报错，不伪装成“未安装”。原验收页和既有 API 保留。前端开发代理指向原端口 8765，启动前端仍沿用其现有开发命令；依赖安装使用原锁文件，不需新增网络客户端库。

本轮验证使用本模块专用隔离环境，不改旧的个人环境、后端原虚拟环境或全局 Python。实测沿用后端原模块/入口，但使用本模块专用解释器；后端原环境仍需按上方命令安装本模块。环境、权限诊断及恢复材料见[本机记录](<LOCAL_VERIFICATION_ENVIRONMENT.md>)。

## 页面操作

1. 显式选择后端接入，不要将独立演示当成真实数据。连接失败不会静默退回演示。
2. 联机固定12人、默认600模拟秒和后端生态规则；只开放种子、治理模式、总计12人的性格配比与预设旱灾开关。不支持的资源倍率、自定义时长和旱灾时段不能假装生效。
3. Mock 验收使用 `scenario=full`、`quota_mode=negotiated`、`reference_groups=false`、`predator=false`。其他治理模式也可观察真实仿真，但不满足 Mock 门控。关闭基线自动组盟仅用于此次手动验收，不应混入正式组间比较。
4. 开始后，选择一个居民并读取其局部观察。申请目标、申请ID和议题ID必须使用真实观察中可用的值；不从全局观看快照拼出策略输入。
5. 选择 apply / accept / join / vote 中一个步骤后显式触发。accept/join 使用实际申请ID；vote 使用实际议题ID，Week1 不生成新提案。
6. 暂停、继续、倍速、重置和结束依以后端确认与权威状态为准。离开页面/断线不等于后端已暂停；全员死亡也不能由前端自行宣布暂停。

默认自然实时场景可能因距离、遮挡、忙碌或截止条件没有合法动作。不可瞬移居民、改库存、清障碍或停止物理基线来制造 live 成功。测试夹具中的人工置位只证明接缝，不证明默认场景必定组盟。

## 附加路由与信息边界

这些路由由 [backend_runtime.py](<../src/silicon_agent/integration/backend_runtime.py>) 挂载到同一个 FastAPI 应用，不替换已有权威接口：

- `GET /api/agent-integration/status`：模块模式、当前运行、是否满足门控、禁用原因、预算配置、最近有界结果。没有模块时该附加路由为404，原后端依然可用。
- `POST /api/agent-integration/steps`：`run_id`、`agent_id`、`request_id`、原生治理 `payload` 和可选 `ttl_ticks`（默认200，1—1200）。每次构造一个 MockStep，再经 MockPolicy → EngineAdapter → 既有 PolicyBridge。TTL 不超剩余运行tick。
- 局部观察仍复用 `GET /api/runs/{run_id}/agents/{agent_id}/observation`；快照、控制、事件、导出与 WS 仍复用原接口。

同局、同请求ID与相同请求体复用已有在途或完成结果；请求ID复用但内容不同会冲突。缓存有界256条，最近结果32条；桥仍采用原并发2、每局100、超时15秒，未改预算。不得对门控/失败自动换ID无限重试。新局使旧步骤失效并取消本模块拥有的在途任务；不触碰其他调用者的桥任务。

暂停时不发新步骤，已发步骤依原桥/服务的排队和恢复重验机制处理，排队不代表已经生效。应用、拒绝、过期等权威结果应结合原事件流确认。安装/装配错误直接暴露；运行期步骤错误和观察器故障明确显示，不能假成功或静默退为“未安装”，也不因本模块故障自动杀死原仿真服务。

## 验证与变更边界

当前实测结果以 [TESTING.md](<TESTING.md>) 的最新章节为准，历史数字不代表本次。运行现有后端回归、陈模块测试、前端演示测试、新增协议测试、类型构建与可行的现场链路验证后再报告。

[check_change_scope.py](<../tools/check_change_scope.py>) 对未被 Git 跟踪的前端也保存逐文件摘要：首次修改前 capture，完成后校验。允许改变的已有前后端文件只有获批的四个；新增前端文件限接入子目录。依赖目录、构建产物和缓存不作为源码变化；不改依赖锁文件、不提交或暂存。现场验收不等于多种子完整实验、LLM或未来周能力验收。
