# 骨架授权与后端适配 Week1 的有限覆盖

## 历史授权

C03原始交付只包含目录、类型、Protocol、占位签名、配置与文档，不实现具体周业务。2026-12-05的C04—C08只开放原临时Week1；这些历史授权保留在[台账](<docs/DECISIONS_PENDING.md>)，不当作当前契约。

## 2026-12-06覆盖范围

用户确认C09后端规则优先、C10不兼容替换临时契约、C11最小Week1与governance-only。当前已实现原生局部观察、固定脚本apply/accept/join/vote、预检、薄适配、离线真实后端测试及交接文档。模块登记 backend-week1-v1，项目版本0.2.0。

只修改陈致胜目录；后端所有权、时钟、LOS、授权、治理结算、动物/觅食与PolicyBridge/Service生命周期均复用，不重新认领。本模块不实现W02—W06、自主策略、真实LLM、第二个调度器/API/引擎、统计写盘或前端。on_tick/create_router及后续业务入口继续显式NotImplementedError。

历史压缩包保持不动；不声称旧包包含当前改动。不宣称Python3.11、后端锁定依赖、HTTP/WebSocket、真暂停/GUI或正式实验已验收。当前命令及结果见[测试说明](<docs/TESTING.md>)，使用与边界见[Week1](<docs/WEEK01.md>)及[架构](<docs/ARCHITECTURE.md>)。
