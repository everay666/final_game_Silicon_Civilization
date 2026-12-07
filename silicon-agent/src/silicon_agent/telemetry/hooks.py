"""W01定义/W05接入/W06冻结：决策和模型用量事件的输出边界。"""
from ..contracts.telemetry import DecisionRecord, LLMCallRecord


class DecisionTelemetry:
    def record(self, record: DecisionRecord | LLMCallRecord) -> None:
        """TODO[W05] 将脱敏记录交给TelemetryPort，不实现磁盘写入/统计。"""
        raise NotImplementedError("TODO[W05]: 遥测交接尚未实现")
