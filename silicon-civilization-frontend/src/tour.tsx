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
      target: '[data-tour-id="heading"]',
      body: (
        <>
          <p>这是一座「公共资源治理仿真沙盒」。目标只有一个：在食物和水有限、还会闹旱灾的岛上，测出<b>「规则」</b>（采集配额制度）究竟让群体<b>多活多久、分得多公平</b>。</p>
          <p>你不是玩家，而是「上帝」——其它条件全部固定，只拉动「规则」这一个变量，看结果怎么变。</p>
        </>
      ),
    },
    {
      id: 'world',
      title: '世界视图（二维俯视）',
      target: '[data-tour-id="world-view"]',
      body: (
        <>
          <p>中央是与实时联机演示<b>同一种二维俯视地图</b>，约 24×24 米。</p>
          <p>绿色圆点是<b>植物（食物来源）</b>，蓝色圆点是<b>水源</b>，彩色小球是<b>居民</b>。他们会自己走动、采集、取水、休息。</p>
        </>
      ),
    },
    {
      id: 'agents',
      title: '每一位居民',
      target: '[data-tour-id="agent-1"]',
      body: (
        <>
          <p>每个彩色小球就是一位居民，<b>颜色代表性格</b>：红＝自私、绿＝慷慨、蓝＝公平、紫＝惩罚者。</p>
          <p>点击任意小球，右侧会显示它的生命、体力、库存与当前行动。</p>
        </>
      ),
    },
    {
      id: 'resources',
      title: '资源从哪来',
      target: ['[data-tour-id="node-p0"]', '[data-tour-id="node-w0"]'],
      body: (
        <>
          <p><b>植物</b>与<b>水源</b>会按速率再生，但存量有上限。</p>
          <p>第 180 秒起会有一场持续 120 秒的<b>旱灾</b>，再生大幅下降——资源不够分时，规则就开始起作用。</p>
        </>
      ),
    },
    {
      id: 'rules',
      title: '唯一的实验变量：规则',
      target: '[data-tour-id="mode-list"]',
      body: (
        <>
          <p>左侧是「规则」的四个水平：</p>
          <p><b>无规则</b>、<b>固定配额</b>、<b>阈值调节</b>都容易因物资枯竭而崩溃；<b>协商投票</b>（可接 LLM）通过周期性投票压低配额、形成有效治理而存活。</p>
          <p>地图、人数、性格、旱灾全部固定，只动这一个变量，才能比出「规则值多少」。</p>
        </>
      ),
    },
    {
      id: 'controls',
      title: '开始 / 暂停 / 变速',
      target: '[data-tour-id="controls"]',
      body: (
        <>
          <p>「开始 / 暂停」运行，下方可切 0.5× / 1× / 2× / 4× / 8× 速度。</p>
          <p>暂停时一切冻结，可逐个查看居民。真实 LLM 议事在「切换真实联机」中启用。</p>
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
          <p>存活人数、可用食物、可用水源、平均生命——一眼看出群体处境。</p>
          <p>正式研究还要看「存活人秒」与「基尼系数」，这里只做演示概览。</p>
        </>
      ),
    },
    {
      id: 'inspector',
      title: '居民档案（右侧）',
      target: '[data-tour-id="inspector"]',
      body: (
        <>
          <p>选中居民后，这里显示生命 / 体力 / 随身库存 / 联盟和当前行动。</p>
          <p>演示只用颜色区分身份，真实策略由后端接入。</p>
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
          <p>四类性格共享能力与信息边界，只影响「选择」，不影响战斗力：</p>
          {traitRow('自私', '优先自身库存与安全，获利时可能抢夺或违规；不预设更强能力。')}
          {traitRow('慷慨', '有安全储备后帮助已知缺乏者，但不赠送到自己立即短缺。')}
          {traitRow('公平', '倾向遵守配额、支持均衡分配，但不知道所有人的真实库存。')}
          {traitRow('惩罚者', '愿意为举报/制裁违规付出成本，但无证据不全图执法。')}
          <p>信任范围 [−100,100] 随事件更新，仅影响策略、不改变战斗力。</p>
        </>
      ),
    },
    {
      id: 'record',
      title: '回看、导出与边界',
      target: '[data-tour-id="sidebar-links"]',
      body: (
        <>
          <p>可打开「独立回看窗口」拖动回看，或「导出演示快照」保存本局数据。</p>
          <p>研究结论可由多种子批量对照与资源账本进一步验证。</p>
        </>
      ),
    },
    {
      id: 'start',
      title: '从这里开始',
      target: '[data-tour-id="start-button"]',
      body: (
        <>
          <p>现在轮到你：在左侧选一种治理机制，点「开始」，观察居民如何在有限资源与旱灾下求生。</p>
          <p>祝实验顺利！</p>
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
  const w = Math.min(400, vw - 24);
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
