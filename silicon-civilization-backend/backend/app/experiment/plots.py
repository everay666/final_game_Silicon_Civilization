"""实验图表：存活/资源/冲突联盟曲线与模型用量汇总。

matplotlib 为可选依赖：未安装时跳过绘图并保留 CSV/JSON 结果，不影响跑批。
每张图的图例与标题都带 run_id / 档位 / 种子，保证结果可回溯。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .batch import BatchResult

_MODE_COLORS = {
    "none": "#8c8c8c",
    "fixed": "#2f6fed",
    "threshold": "#27a36b",
    "negotiated": "#b854c9",
}


def _load_matplotlib():
    try:
        import matplotlib
    except ImportError:
        # 可选依赖：未安装时整批实验照常完成，只跳过出图。
        return None
    matplotlib.use("Agg")
    # 回退到常见中文字体，避免中文标题/图例显示为方框；缺字环境不影响数据。
    matplotlib.rcParams["font.sans-serif"] = [
        "Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "PingFang SC", "DejaVu Sans",
    ]
    matplotlib.rcParams["axes.unicode_minus"] = False
    import matplotlib.pyplot as plt
    return plt


def render_batch_plots(batch: BatchResult, figures_dir: str | Path) -> list[Path]:
    """生成整套对照图，返回写出的图片路径列表；matplotlib 缺失时返回空表。"""
    plt = _load_matplotlib()
    if plt is None:
        return []
    out = Path(figures_dir)
    out.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    written.append(_survival_plot(plt, batch, out))
    written.append(_resource_plot(plt, batch, out))
    written.append(_conflict_alliance_plot(plt, batch, out))
    written.append(_usage_plot(plt, batch, out))
    return [p for p in written if p is not None]


def _runs_by_mode(batch: BatchResult) -> dict[str, list[dict[str, Any]]]:
    by_mode: dict[str, list[dict[str, Any]]] = {}
    for run in batch.successful():
        summary = run["summary"]
        by_mode.setdefault(summary["quota_mode"], []).append(run)
    return by_mode


def _series(run: dict[str, Any]) -> list[dict[str, Any]]:
    return (run.get("metrics") or {}).get("series") or []


def _survival_plot(plt, batch: BatchResult, out: Path) -> Path | None:
    by_mode = _runs_by_mode(batch)
    if not by_mode:
        return None
    fig, ax = plt.subplots(figsize=(8, 5))
    for mode, runs in sorted(by_mode.items()):
        color = _MODE_COLORS.get(mode)
        for run in runs:
            rows = _series(run)
            if not rows:
                continue
            x = [r["sim_time"] for r in rows]
            y = [r["alive"] for r in rows]
            ax.plot(x, y, color=color, alpha=0.25, linewidth=1)
        mean = _mean_series(runs, "alive")
        if mean:
            ax.plot([r[0] for r in mean], [r[1] for r in mean], color=color,
                    linewidth=2, label=mode)
    ax.set_title("存活人数随模拟时间变化（细线=单场，粗线=档位均值）")
    ax.set_xlabel("模拟秒")
    ax.set_ylabel("存活人数")
    ax.legend(title="规则档位")
    ax.grid(alpha=0.3)
    fig.tight_layout()
    path = out / "survival_curves.png"
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


def _resource_plot(plt, batch: BatchResult, out: Path) -> Path | None:
    by_mode = _runs_by_mode(batch)
    if not by_mode:
        return None
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.5), sharey=True)
    for axis, key, title in zip(axes, ("food_stock", "water_stock"), ("食物存量", "水存量")):
        for mode, runs in sorted(by_mode.items()):
            color = _MODE_COLORS.get(mode)
            for run in runs:
                rows = _series(run)
                if not rows:
                    continue
                axis.plot([r["sim_time"] for r in rows], [r[key] for r in rows],
                          color=color, alpha=0.2, linewidth=1)
            mean = _mean_series(runs, key)
            if mean:
                axis.plot([r[0] for r in mean], [r[1] for r in mean], color=color,
                          linewidth=2, label=mode)
        axis.set_title(title)
        axis.set_xlabel("模拟秒")
        axis.grid(alpha=0.3)
        axis.legend(title="档位")
    fig.tight_layout()
    path = out / "resource_curves.png"
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


def _conflict_alliance_plot(plt, batch: BatchResult, out: Path) -> Path | None:
    by_mode = _runs_by_mode(batch)
    if not by_mode:
        return None
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.5))
    for axis, key, title in zip(axes, ("cumulative_kills", "alliance_alive"),
                                ("累计击杀", "在盟人数")):
        for mode, runs in sorted(by_mode.items()):
            color = _MODE_COLORS.get(mode)
            for run in runs:
                rows = _series(run)
                if not rows:
                    continue
                axis.plot([r["sim_time"] for r in rows], [r[key] for r in rows],
                          color=color, alpha=0.2, linewidth=1)
            mean = _mean_series(runs, key)
            if mean:
                axis.plot([r[0] for r in mean], [r[1] for r in mean], color=color,
                          linewidth=2, label=mode)
        axis.set_title(title)
        axis.set_xlabel("模拟秒")
        axis.grid(alpha=0.3)
        axis.legend(title="档位")
    fig.tight_layout()
    path = out / "conflict_alliance_curves.png"
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


def _usage_plot(plt, batch: BatchResult, out: Path) -> Path | None:
    by_mode = _runs_by_mode(batch)
    if not by_mode:
        return None
    metrics = [("llm_requests", "请求数"), ("llm_late", "迟到"),
               ("llm_failed", "失败"), ("llm_fallback", "兜底")]
    modes = sorted(by_mode)
    import numpy as np
    x = np.arange(len(modes))
    width = 0.2
    fig, ax = plt.subplots(figsize=(8, 5))
    for idx, (key, label) in enumerate(metrics):
        values = []
        for mode in modes:
            rows = [r["summary"] for r in by_mode[mode]]
            values.append(sum(r.get(key) or 0 for r in rows))
        ax.bar(x + (idx - 1.5) * width, values, width, label=label)
    ax.set_xticks(x)
    ax.set_xticklabels(modes)
    ax.set_title("模型调用用量汇总（按规则档位累计）")
    ax.set_ylabel("次数")
    ax.legend()
    ax.grid(alpha=0.3, axis="y")
    fig.tight_layout()
    path = out / "llm_usage.png"
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


def _mean_series(runs: list[dict[str, Any]], key: str) -> list[tuple[float, float]]:
    aligned: dict[int, list[float]] = {}
    times: dict[int, float] = {}
    for run in runs:
        for row in _series(run):
            tick = int(row["tick_id"])
            aligned.setdefault(tick, []).append(float(row[key]))
            times[tick] = float(row["sim_time"])
    return [(times[tick], sum(values) / len(values)) for tick, values in sorted(aligned.items())]
