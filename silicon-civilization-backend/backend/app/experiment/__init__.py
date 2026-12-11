"""记录、实验基础设施与统计（翁琦凯负责）。

本包对接权威引擎的无界面入口：复用同一套 ``step`` 推进，不另造世界、
不在记录层结算伤害或资源。对外主要入口：

- :class:`RunRecorder`：逐 tick 接收权威结算事件，采样时序曲线，结束刷盘。
- :func:`run_single`：单场运行，输出 config / events / metrics / summary。
- :func:`run_batch`：多配置多种子跑批，汇总分布并生成对照结果。
- :func:`compare_modes`：命令行对照入口，按规则档位聚合主指标。
"""

from .schema import SimulationEvent, RunMetrics
from .recorder import RunRecorder
from .batch import ExperimentSpec, run_single, run_batch, compare_modes, baseline_specs

__all__ = [
    "SimulationEvent",
    "RunMetrics",
    "RunRecorder",
    "ExperimentSpec",
    "run_single",
    "run_batch",
    "compare_modes",
    "baseline_specs",
]
