"""W05 插槽：暂停/继续/重置对决策任务的影响；未选择暂停回复策略。"""


class RunLifecycle:
    def on_pause(self, run_id: str) -> None:
        """TODO[W05] 不更改模拟状态；暂停返回如何处理需确认。"""
        raise NotImplementedError("TODO[W05]: 暂停钩子尚未实现")

    def on_resume(self, run_id: str) -> None:
        """TODO[W05] 恢复时重新验证未处理结果。"""
        raise NotImplementedError("TODO[W05]: 恢复钩子尚未实现")

    def on_reset(self, old_run_id: str, new_run_id: str) -> None:
        """TODO[W05] 清理/隔离旧任务和预算，不污染新世界。"""
        raise NotImplementedError("TODO[W05]: 重置隔离尚未实现")
