# 本轮本机验收环境与权限记录（2026-12-07）

本文件记录本机验证的实际副作用，不是部署要求，也不是模型/实验验收。

## 隔离环境

- 在本模块新建了专用 `.venv`，Python **3.13.16**；没有修改旧个人虚拟环境、后端原虚拟环境或全局 Python。
- 依照原后端 requirements 安装 FastAPI **0.115.12**、Pydantic **2.11.4**、Uvicorn **0.34.2**、httpx **0.28.1**、websockets **15.0.1**，另安装 pytest **9.2.0** 和本模块 editable **0.2.0**。
- 实测运行的是后端原 `backend.app.main:app` 入口，但解释器来自本模块专用环境；不能据此声称原后端虚拟环境已经安装本模块。正式使用时按[接入说明](<LIVE_INTEGRATION.md#安装与原启动命令>)安装到启动后端的那个解释器。
- Node **24.21.0**；npm **10.9.4** 与 Playwright Core **1.57.0** 仅在[隔离工具声明](<../tools/node-tooling/package.json>)中，不是新增前端运行依赖。浏览器使用本机 Microsoft Edge，没有下载新浏览器。
- 本模块环境、node_modules、构建输出和[本机验收产物](<../.artifacts/change-scope-result.json>)均未作为源码暂存或提交。前端原依赖声明和锁文件未改；没有升级 npm/pnpm 或修改全局包管理配置。

## 遇到的限制与处理

1. pip 最初的临时构建目录被拒绝；经单条命令授权后又遇到 Windows 长路径。缩短 TEMP/TMP 至会话工作区后，隔离环境安装成功。失败尝试留下的安装临时目录未盲目删除；没有改系统级 TEMP/TMP。
2. 前端依赖安装和构建写盘曾被拒绝。按已加载的 Windows ACL 技能执行一次有界诊断/修复，结果为 **GRANTED=2、FIXED=0、REFUSED=0、RESTORED=0**；随后原受限操作仍被拒绝，因此不能称沙箱问题已解决。
3. 测试默认子进程管道也受到限制。前端 Node 测试改用官方 `--test-isolation=none`，不创建测试 worker 管道，测试实际通过；这没有改变测试断言或业务实现。
4. 原前端安装、生产构建、Vite preview 及 Playwright 启动 Edge 的必要操作，均在受限操作被拒后请求单条原命令授权；没有切换整段会话权限。预览使用现有 Vite、同源 `/api`/`/ws` 代理和原后端，不另造应用服务。
5. 隔离工具最初通过间接依赖导入 Playwright Core 失败，随后将 Core 改为本工具显式依赖；未为此修改前端依赖或运行时。第一次浏览器断言误用 `fieldset.isDisabled()`；修正为检查原生 `disabled` 属性和实际动作控件禁用状态，没有修改生产门控来迎合测试。
6. 一次只收集后端测试的命令从错误工作目录执行，报 `ModuleNotFoundError: backend`；后来从后端根目录独立执行原全部测试，37 项实际通过。完整联合回归此前也已通过，不把收集错误算作通过。

## ACL 变更与恢复材料（仅本机）

诊断脚本仅为当前 Windows 用户在项目根目录、前端根目录各补一条 FullControl allow ACE；保留原 owner、deny ACE 和 SACL。它没有证明沙箱管道/文件边界已经解除，后续没有人工改 owner、删除 deny 或叠加自制权限命令。

- [原始诊断与完整 rollbackCommands](<../.artifacts/permission-recovery/acl-report-515ac0aaf7d945feba6bc4468c627ed3.jsonl>)。
- [项目根 ACL 备份](<../.artifacts/permission-recovery/acl-backup-612f6ff7ea7c42348fc8094f75dca25e.json>)。
- [前端根 ACL 备份](<../.artifacts/permission-recovery/acl-backup-396d63f9df8e42d5b3e619804a1ce9f8.json>)。

恢复时应使用原报告 `rollbackCommands` 的完整参数及顺序，先项目根、后前端根；本轮没有执行恢复。备份和脚本在忽略的本机验收目录，不应将上述链接当作克隆后也存在的部署文件。源码 SHA256 边界检查不涵盖 ACL，所以在此单独披露。
