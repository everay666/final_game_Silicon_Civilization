# 硅基文明 · 后端工程

易天瑞负责的后端最终交付。包含固定步长二维仿真、资源生态、联盟治理、异步策略接入边界、实时接口、无界面入口及验收页。默认完整场景有 12 名智能体。这里不包含团队正式前端、在线模型或研究结论。

## 第一次运行（Windows / PowerShell）

在**本仓库根目录**执行。需要 Python 3.11 或更高版本；示例使用 3.13，若安装的是 3.11/3.12，把下方版本号换成已安装版本。

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe -B -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8765 --workers 1
```

打开 [本机二维验收页](http://127.0.0.1:8765/)，点击 **一键验收**。以后可以双击[启动验收.cmd](<启动验收.cmd>)。如果同机已运行原项目，占用 8765，先关闭旧服务，或把命令里的 `--port 8765` 换成闲置端口，并打开对应地址。

## 测试与批量运行

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s backend/tests -v
.\.venv\Scripts\python.exe -B -m backend.app.verify
.\.venv\Scripts\python.exe -B -m backend.app.headless --seed 42 --quota-mode threshold
```

- [后端交接说明](<backend/README.md>)：接口契约、验收办法、模块边界与运行限制。
- [本次实测验收报告](<backend/验收报告.json>)：当前交付的 10 项综合结果；可用上述命令重新实测。

### 实验记录、跑批与统计（翁琦凯负责）

`backend/app/experiment/` 对接权威引擎的无界面入口，复用同一套 `step` 推进，不在记录层结算伤害或资源。单场运行输出 `config.json` / `events.jsonl` / `metrics.json` / `summary.json`；跑批额外汇总 `summary.csv`、`failure_summary.json`、`comparison.json`，图表写入 `figures/`。

```powershell
# 单场记录
.\.venv\Scripts\python.exe -B -m backend.app.experiment single --mode fixed --seed 42 --out runs/single

# 三档基线 × 多种子对照（只改变规则，其余背景固定），--plot 生成曲线图
.\.venv\Scripts\python.exe -B -m backend.app.experiment compare --modes none fixed threshold `
    --seeds 10 --out runs/batch --plot

# 只核对资源账本
.\.venv\Scripts\python.exe -B -m backend.app.experiment ledger --mode threshold --seed 42
```

- **主指标**：存活人秒、食物/水基尼系数（并列报告存活人数，避免“穷人死光显得公平”）。
- **辅助指标**：联盟覆盖率/持续/退出开除、制度修改次数、投票参与率、合规率、分享量、抢夺尝试/成功、伤害/击杀、短缺与动物死亡、模型请求数/token/迟到/失败/兜底。
- **账本核对**：初始 + 再生 + 猎物转化 = 当前自然存量 + 个人库存 + 遗留物 + 消耗 + 动物摄食 + 显式损耗；账差超容差的运行在 `failure_summary.json` 中标出。
- **模型用量**：记录器通过 `record_llm(record)` 接入策略侧的 `LLMCallRecord`；真实 Provider 接入属于策略模块 W05 边界，未接入时用量记 0，未知 token 保留 `null` 不记 0。成本按每千 token 单价估算，单价由 `--input-price` / `--output-price` 传入（默认 0，不臆造计费），汇总列为 `llm_estimated_cost`。
- 绘图为可选依赖（matplotlib）；未安装时跳过出图，CSV/JSON 结果不受影响。

提交仓库时以**此目录内容为仓库根目录**。`.venv`、`runs/` 和缓存不需要上传，接收者按上面的命令安装依赖即可。
