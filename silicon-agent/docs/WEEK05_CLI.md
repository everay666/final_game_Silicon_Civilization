# Week05 — 可见配置与单次模型 CLI

本入口落实已确认的 **配置模板＋校验/调用命令**，不是网页表单。CLI不改前端或直接写World，也不在线修改后端文件；配套运行时使用本轮已获批的Service/PolicyBridge最小同步执行守卫，授权和边界见[本轮交接](<WEEK03_06.md>)。运行入口：

```powershell
.venv\Scripts\python.exe -B -m silicon_agent --help
```

前提：在 `silicon-agent` 项目虚拟环境中，包已由项目维护者安装/装配为可导入。CLI 不安装依赖、不安装 SDK、不切换驱动、不读取 DSH/插件 Key。HTTP 命令使用环境中已有的 `httpx`；缺失时返回 `http_dependency_missing`。本文件的示例没有执行真实付费调用。

## 1. 本地 TOML：默认关闭、校验不联网

从[配置模板](<../configs/llm.example.toml>)复制一份自己的本地配置，按 `[profiles.NAME]` 填写：

```toml
[profiles.default]
enabled = false
driver = "openai" # openai / anthropic / google-genai
provider = "your-provider-label"
model = "your-model-name"
env_key = "SILICON_LLM_API_KEY" # 环境变量名称，不是 Key 值
# base_url = "https://your-provider.example/v1"
```

- `driver` 是固定的官方 SDK 驱动枚举，不是任意包名；三个驱动的原生协议不同。端点/参数兼容性不因配置通过而得到保证。
- `provider` 和 `model` 是用户选择的名称；不要在这些标签里填凭据。
- `enabled` 缺省为 `false`。明确启用并配置环境变量后，真正调用仍需 HTTP 命令的显式确认。
- Key 仅在后端运行进程的指定环境变量内设置；不要写入 TOML、CLI 参数、Prompt 或日志。CLI 没有 `--api-key`、`--env-key` 或 HTTP 临时端点覆盖参数。
- profile 名称只允许 1–64 个英文字母、数字、下划线、连字符。

```powershell
.venv\Scripts\python.exe -B -m silicon_agent config validate --config .\configs\llm.example.toml
.venv\Scripts\python.exe -B -m silicon_agent config status --config .\configs\llm.local.toml
.venv\Scripts\python.exe -B -m silicon_agent config status --config .\configs\llm.local.toml --profile default
```

以上两个子命令都只在本地加载 TOML、验证 profile 和查询就绪状态。它们输出结构化 JSON：`valid`、`ready`，以及每个选中 profile 的 **provider、driver、model、off、ready、reasons**。不构造 SDK 或 HTTP 客户端。`--profile` 不填时显示全部 profile。

`config_valid`/退出码 0 只表示配置结构有效；关闭或未就绪不等于配置结构错误。例如模板默认 `off=true`、`ready=false`，并显示 `disabled`、`missing_provider`、`missing_model`、`missing_credentials` 等原因。缺 SDK 可显示 `missing_dependency`。未知协议/非法参数等结构错误统一显示 `config_invalid`，不回显可能带敏感输入的验证详情；没有读取权限/文件不存在显示 `config_unreadable`。不输出环境变量名称/值、base_url、配置文件路径或原始 TOML。

## 2. 后端必须在受信任启动阶段加载 profile

**新增原入口装配：** 现在可以通过 `SILICON_LLM_CONFIG` 在原启动入口加载 TOML，不必另写装配入口。默认仍不自动调用；明确开启 `SILICON_LLM_AUTO_SUBMIT=1` 后才由后端自动 submit。六个环境变量、RUNNING 门控、预算/生命周期及 OpenAI 流式规则见[最新说明](<MODEL_STARTUP_AUTOMATIC.md>)。下面保留的 Python `install` 示例是可选编程装配，不再是唯一办法；自动开启时不需要逐次 CLI 确认，但所有手动 suggest/submit 仍必须 `--confirm-network`。

**CLI 的 `--config` 只用于本地校验，不会把文件发送、安装或配置到已运行的后端。** 开启新模型路径需要后端装配者在服务器开始 lifespan 之前执行下列组合；本 CLI 不修改后端文件：

```python
from backend.app.main import create_app
from silicon_agent.integration.backend_runtime import install
from silicon_agent.llm.config import load_profiles

app = create_app()
install(app, profiles=load_profiles(r"<trusted-local-config-path>"))
```

这是启动装配示例，不是 HTTP 正文。应用原有安装钩子已注册路由时，`install` 仍允许在启动前注入受信任 profiles，不能在启动后替换配置。请由后端负责人用项目既有启动方式运行此装配好的 `app`，绑定回环地址；要求使用本轮配套、已含获批同步执行守卫的Service/PolicyBridge，不兼容擅自换回旧的无守卫版本。CLI不会在线修改这些文件，也不能把配置热加载接口暴露为 HTTP。

所有已装配 profile 共用当前持续后端实例的预算；多个 CLI 连接同一实例也累计。进程重启/不同实例不是持久总账。`status` 只报告安装状态和可引用的 profile ID，不会上传本地 profile，也不包含端点/Key。模型未装配时，**仍允许 preview**，不要求事先配置 `default` 或任何真实模型。

## 3. 回环 HTTP 命令

`--url` 放在具体 HTTP 子命令后，默认 `http://127.0.0.1:8000`。只接受 HTTP 的 `127.0.0.1`、`[::1]`、`localhost` **origin**，可带有效端口和末尾 `/`，不能带路由路径、userinfo、密码、query、fragment、转义主机或其他地址。`localhost` 被规范化为 `127.0.0.1`，所以仅监听 IPv6 的服务请使用 `[::1]`。禁用环境代理与重定向；不支持 HTTPS、远程服务器或认证参数。

### 状态：无模型调用

```powershell
.venv\Scripts\python.exe -B -m silicon_agent status --url http://127.0.0.1:8000
```

只 GET `/api/agent-integration/model-status`。这是独立模型状态，不是原 Week1 `/status` 的手动 Mock 状态。

### 预览：默认模式，无上游网络/费用/提交

```powershell
.venv\Scripts\python.exe -B -m silicon_agent step --run-id RUN_ID --agent-id AGENT_ID --request-id preview_001 --profile default
```

默认 `--mode preview`，POST `/api/agent-integration/model-steps`，`confirm_network=false`。只向本地后端请求授权观察下的规则候选/预览结果；没有上游模型调用，不需要 Key，也不需要配置该 profile。后端仍检查当前 run、存活居民和适用条件：full、RUNNING、negotiated、`reference_groups=false`。CLI 不会创建/启动/修改 run 来制造成功。

preview 禁止同时加 `--confirm-network`，以免把无费用预览和调用确认混淆。

### 建议：显式确认，可付费，不提交世界

用户自行选择并确认费用后才运行：

```powershell
.venv\Scripts\python.exe -B -m silicon_agent step --run-id RUN_ID --agent-id AGENT_ID --request-id suggest_001 --profile default --mode suggest --confirm-network
```

suggest 可调用可信启动 profile，返回受限建议；不经 Bridge 提交物理/治理命令。若条件不满足、预算/冷却受限或无合法候选，后端可能保守无动作或按规则兜底；不保证每次都实际触发 SDK。

### 提交：显式确认，通过现有 Bridge → Service

用户自行选择并确认费用与单次世界提交后才运行：

```powershell
.venv\Scripts\python.exe -B -m silicon_agent step --run-id RUN_ID --agent-id AGENT_ID --request-id submit_001 --profile default --mode submit --confirm-network
```

submit 使用与 preview/suggest **同一现有 `model-steps` 路由**，正文 `mode=submit`、`confirm_network=true`。后端经当前 PolicyBridge 调度、Service 重验/队列和权威决策，不直接写 World。CLI 本身不导入或启动后端、不绕过规则、不实施实时物理或后台自动调度。**缺少 `--confirm-network` 的 suggest/submit 在发送任何 HTTP 之前失败。**

HTTP 请求正文只有 `run_id`、`agent_id`、`request_id`、`profile`、`mode`、`confirm_network` 和固定 `ttl_ticks=200`；不能携带配置路径、临时 API URL、Key、环境变量选择或自由载荷。三个身份 ID 允许 1–80 个英文字母、数字、下划线、连字符。

## 4. 幂等、超时与只读记录

每次 CLI 至多一次逻辑 HTTP 请求，不做客户端重试。后端的 `request_id` 对同一正文幂等；相同 ID 不同内容会冲突。preview → suggest → submit 必须使用不同 request ID。重复请求仍受后端缓存/run 生命周期规则限制。

每次 HTTP 请求超时为 20 墙钟秒；后端持有 PAUSED 结果时可能持续更久。客户端断连/超时**不证明上游已停止计费或后端已取消提交**。不要换新 ID 自动重发；先查看状态/记录，必要时在同一 run 用相同正文和 ID 查询既有幂等请求。CLI 本身没有自动重发功能。

```powershell
.venv\Scripts\python.exe -B -m silicon_agent records --url http://127.0.0.1:8000 --run-id RUN_ID --request-id submit_001
```

只 GET `/api/agent-integration/model-records`，可省略 run/request 过滤；不重新调用模型。保留调用 `records`、阶段 `stages` 和原生 usage `native_usage` 的必要结构化字段，未知 usage/接受时刻保留 `null` 而非虚构 0。CLI 做白名单投影，不原样打印任意成功响应或错误正文。

阶段必须分清：建议 ≠ 提交 ≠ Service 接受 ≠ 动作完成 ≠ 提案通过/规则实际生效。ACK 或 `decision_queued` 不是完成。`accepted_at_sim_time` 只代表有证据的模型命令 Service 接受；不是 fallback 接受、SDK 成功或治理成效。规则、真实 LLM、fallback 的 `source` 保留区分。记录仅来自后端内存，无正式持久化/成本聚合承诺，回放不得再调模型。

## 5. 退出码、脱敏与边界

输出为单个 JSON 对象：成功写 stdout；失败写 stderr，只有规范原因码，无异常文本/traceback、ValidationError 输入、HTTP error body、header、Key 或 raw config。

| 退出码 | 含义 |
| --- | --- |
| 0 | 本地校验有效或 HTTP 2xx 被安全投影；不表示 ready/世界接受/效果成功 |
| 2 | 参数、配置、ID、URL 或显式确认错误 |
| 3 | HTTP 依赖缺失、HTTP 非 2xx、传输/解码失败或内部不可预期失败 |
| 130 | 用户中断；不代表后端/上游被取消 |

HTTP 非 2xx（包括重定向）统一为 `backend_http_error`；传输/超时/JSON 解码统一为 `backend_request_failed`。CLI 不打印服务端原因正文，以免 SDK 异常或验证输入包含秘密。未知成功字段和原始 prompt/reply/error/message/config 等字段不输出；标签与结构化记录不是任意日志通道。

## 6. 此次验证

测试文件：[test_model_cli.py](<../tests/test_model_cli.py>)。指定命令：

```powershell
.venv\Scripts\python.exe -B -m pytest -s -p no:cacheprovider tests/test_model_cli.py
```

实际环境 Python 3.13.16 / pytest 9.2.0，**69 passed**。覆盖内存 TOML 真加载、三个驱动名称、默认关闭、可见 provider/driver/model、缺凭据/依赖、配置与参数秘密不回显、默认预览不加载配置、调用确认、profile-only 正文、loopback URL 边界、状态/记录路由、嵌套投影、HTTP 错误/超时/重定向和模块入口。所有 HTTP 用 `httpx.MockTransport`/注入 client；不使用临时目录、不启动服务器、不联网、不安装依赖、不调用 SDK/付费模型。

另已用项目虚拟环境直接执行 `python -B -m silicon_agent --help` 和 `python -B -m silicon_agent config validate --config configs\llm.example.toml`，均退出成功；后者返回模板有效、默认关闭且未就绪，没有模型调用。

这些测试是 CLI 工程验证，不是 Python 3.11 实机验收，不是三家 API/网关兼容或实际 LLM 治理效果验收，也不替代后端自身 Bridge/Service 集成、全量回归或正式实验冻结。
