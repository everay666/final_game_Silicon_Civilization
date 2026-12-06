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

提交仓库时以**此目录内容为仓库根目录**。`.venv` 和缓存不需要上传，接收者按上面的命令安装依赖即可。
