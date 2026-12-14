import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';

// 分步讲解（带「光圈」高亮）的数据结构与覆盖层组件。
export type TourStep = {
  id: string;
  title: string;
  body: ReactNode;
  /** CSS 选择器；也可以是多个，用于同时圈出多个元素（如四类性格居民）。 */
  target: string | string[];
  /** 金色光圈，用于强调「人物性格」等特殊步骤。 */
  gold?: boolean;
};

type Rect = { left: number; top: number; width: number; height: number };

const traitColors = { 自私: '#ef8a74', 慷慨: '#7bc7a4', 公平: '#78aefa', 惩罚者: '#d7a6ed' } as const;

function traitRow(name: string, desc: string) {
  return (
    <div className="trait-row" key={name}>
      <span className="dot" style={{ background: traitColors[name as keyof typeof traitColors] }} />
      <div>
        <b>{name}型</b>
        <p>{desc}</p>
      </div>
    </div>
  );
}

// 依据当前居民，生成完整的分步教程。步骤 10 会圈出每种性格的一名代表。
export function buildTourSteps(agents: { id: number; personality: string }[]): TourStep[] {
  const pick = (p: string) => agents.find(a => a.personality === p)?.id;
  const traitTargets = ['自私', '慷慨', '公平', '惩罚者']
    .map(p => pick(p))
    .filter((id): id is number => id !== undefined)
    .map(id => `[data-tour-id="agent-${id}"]`);

  return [
    {
      id: 'goal',
      title: '这个实验台在做什么？',
      target: '[data-tour-id="heading"] > div:first-child',
      body: (
        <>
          <p>在资源有限、遭遇旱灾的岛上，只改变<b>治理规则</b>，观察居民能否活得更久、分得更公平。</p>
        </>
      ),
    },
    {
      id: 'world',
      title: '世界视图（二维俯视）',
      target: '[data-tour-id="world-view"]',
      body: (
        <>
          <p>绿色植物提供食物，蓝色水源提供饮水；彩色小球是会自主移动、采集与休息的居民。</p>
        </>
      ),
    },
    {
      id: 'agents',
      title: '每一位居民',
      target: '[data-tour-id="agent-1"]',
      body: (
        <>
          <p>点击居民可在右侧查看生命、体力、库存与当前行动。颜色代表性格：红色自私、绿色慷慨、蓝色公平、紫色惩罚者。</p>
        </>
      ),
    },
    {
      id: 'resources',
      title: '资源从哪来',
      target: ['[data-tour-id="node-p0"]', '[data-tour-id="node-w0"]'],
      body: (
        <>
          <p>植物与水源会再生，但容量有限。第 180 秒起的旱灾会降低再生速度，考验资源分配。</p>
        </>
      ),
    },
    {
      id: 'rules',
      title: '唯一的实验变量：规则',
      target: '[data-tour-id="mode-list"]',
      body: (
        <>
          <p>左侧可选无规则、固定配额、阈值调节或协商投票。保持种子等条件一致，切换规则比较生存与公平。</p>
        </>
      ),
    },
    {
      id: 'controls',
      title: '开始 / 暂停 / 变速',
      target: '[data-tour-id="controls"]',
      body: (
        <>
          <p>用「开始 / 暂停」控制仿真，并可切换 0.5× 至 8× 速度；暂停后可查看居民。</p>
        </>
      ),
    },
    {
      id: 'time',
      title: '模拟时间与进度',
      target: '[data-tour-id="time-card"]',
      body: (
        <p>显示当前模拟时间与总时长，进度条示意进度，默认 600 模拟秒。</p>
      ),
    },
    {
      id: 'stats',
      title: '群体处境一眼看',
      target: '[data-tour-id="stats"]',
      body: (
        <>
          <p>这里汇总存活人数、可用食物与水源、平均生命。对照不同规则时还可关注存活人秒和基尼系数。</p>
        </>
      ),
    },
    {
      id: 'inspector',
      title: '居民档案（右侧）',
      target: '[data-tour-id="inspector"]',
      body: (
        <>
          <p>选中居民后，可查看生命、体力、随身库存、社会关系与当前行动。</p>
        </>
      ),
    },
    {
      id: 'personality',
      title: '人物性格特点与行为',
      target: traitTargets.length ? traitTargets : '[data-tour-id="world-view"]',
      gold: true,
      body: (
        <>
          <p>性格影响选择，不改变基本能力：</p>
          {traitRow('自私', '优先自身储备，可能违规或抢夺。')}
          {traitRow('慷慨', '有余力时帮助缺乏者。')}
          {traitRow('公平', '倾向遵守配额与均衡分配。')}
          {traitRow('惩罚者', '有证据时愿意制裁违规。')}
        </>
      ),
    },
    {
      id: 'record',
      title: '回看、导出与边界',
      target: '[data-tour-id="sidebar-links"]',
      body: (
        <>
          <p>可在独立窗口回看本局，也可导出演示快照。</p>
        </>
      ),
    },
    {
      id: 'start',
      title: '从这里开始',
      target: '[data-tour-id="start-button"]',
      body: (
        <>
          <p>选择治理机制，点击「开始」，观察居民如何应对资源短缺与旱灾。</p>
        </>
      ),
    },
  ];
}

function measure(selector: string, scroll: boolean): Rect | null {
  const el = document.querySelector<HTMLElement | SVGElement>(selector);
  if (!el) return null;
  if (scroll) { try { el.scrollIntoView({ block: 'nearest', inline: 'nearest' }); } catch { /* ignore */ } }
  const r = el.getBoundingClientRect();
  if (r.width <= 0 && r.height <= 0) return null;
  return { left: r.left, top: r.top, width: r.width, height: r.height };
}

export function TourOverlay({ steps, index, onIndex, onClose }: {
  steps: TourStep[];
  index: number;
  onIndex: (i: number) => void;
  onClose: () => void;
}) {
  const step = steps[index];
  const [rects, setRects] = useState<Rect[]>([]);
  const [viewport, setViewport] = useState({ w: window.innerWidth, h: window.innerHeight });
  const tipRef = useRef<HTMLDivElement>(null);
  const [tipH, setTipH] = useState(300);

  useEffect(() => {
    if (!step) return;
    let raf = 0;
    const measureAll = (withScroll: boolean) => {
      setViewport({ w: window.innerWidth, h: window.innerHeight });
      const targets = Array.isArray(step.target) ? step.target : [step.target];
      const found: Rect[] = [];
      for (const t of targets) {
        const r = measure(t, withScroll);
        if (r) found.push(r);
      }
      setRects(found);
    };
    raf = requestAnimationFrame(() => requestAnimationFrame(() => measureAll(true)));
    const onResize = () => measureAll(false);
    window.addEventListener('resize', onResize);
    return () => { cancelAnimationFrame(raf); window.removeEventListener('resize', onResize); };
  }, [step]);

  // 测量讲解卡片实际高度，保证定位时不会把按钮顶出屏幕。
  useLayoutEffect(() => {
    const el = tipRef.current;
    if (!el) return;
    const update = () => setTipH(el.offsetHeight);
    update();
    const ro = new ResizeObserver(update);
    ro.observe(el);
    return () => ro.disconnect();
  }, [step?.id]);

  if (!step) return null;

  // 依据目标与卡片高度计算一个“永远在屏幕内”的位置：优先放目标下方，其次上方，都放不下则贴屏幕底部。
  const first = rects[0];
  const vw = viewport.w, vh = viewport.h;
  const w = Math.min(420, vw - 28);
  const margin = 10, gap = 12;
  let left = margin, top = margin, above = false;
  if (first) {
    left = Math.max(margin, Math.min(first.left + first.width / 2 - w / 2, vw - w - margin));
    const belowTop = first.top + first.height + gap;
    const aboveTop = first.top - gap;
    if (belowTop + tipH <= vh - margin) {
      top = belowTop;
    } else if (aboveTop - tipH >= margin) {
      top = aboveTop; above = true;
    } else {
      top = vh - margin; above = true;
    }
  }

  const ringPad = 9;
  const last = index === steps.length - 1;

  return (
    <div className="tour-overlay" role="dialog" aria-modal="true" aria-label={`新手教程：${step.title}`}>
      <svg className="tour-mask" viewBox={`0 0 ${viewport.w} ${viewport.h}`} preserveAspectRatio="none" aria-hidden="true">
        <defs>
          <mask id="tour-mask-holes">
            <rect x="0" y="0" width={viewport.w} height={viewport.h} fill="#fff" />
            {rects.map((r, i) => <rect key={i} x={r.left} y={r.top} width={r.width} height={r.height} rx="10" fill="#000" />)}
          </mask>
        </defs>
        <rect x="0" y="0" width={viewport.w} height={viewport.h} fill="rgba(3,9,16,.74)" mask="url(#tour-mask-holes)" />
      </svg>
      {rects.map((r, i) => (
        <div
          key={`ring-${i}`}
          className={`tour-ring ${step.gold ? 'gold' : ''}`}
          style={{ left: r.left - ringPad, top: r.top - ringPad, width: r.width + ringPad * 2, height: r.height + ringPad * 2 }}
        />
      ))}
      <div
        ref={tipRef}
        className="tour-tooltip"
        style={{ left, top, width: w, transform: above ? 'translateY(-100%)' : undefined }}
      >
        <div className="tour-kicker">新手教程 · 第 {index + 1} / {steps.length} 步</div>
        <h3>{step.title}</h3>
        <div className="tour-body">{step.body}</div>
        <div className="tour-nav">
          <button className="tour-skip" onClick={onClose}>跳过教程</button>
          <div className="tour-nav-group">
            <button disabled={index === 0} onClick={() => onIndex(index - 1)}>上一步</button>
            <button className="tour-next" onClick={() => { if (last) onClose(); else onIndex(index + 1); }}>{last ? '完成' : '下一步'}</button>
          </div>
        </div>
        <div className="tour-progress">{steps.map((s, i) => <i key={s.id} className={i <= index ? 'on' : ''} />)}</div>
      </div>
    </div>
  );
}
