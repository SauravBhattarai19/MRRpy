'use client';

// Shared pieces for the routing chapters (4–6): one colour per quantity, equations that
// carry the same colours as the picture, "equation cards" that show the rule and the
// same rule with the numbers on screen, a small line chart, play controls.

import React, { useEffect, useMemo, useRef, useState } from 'react';
import katex from 'katex';

// One colour per quantity, the same in every routing widget, always with a text label
// (Okabe–Ito, colour-blind safe).
export const COL = {
  water: '#0072B2',      // stored water V, depth h, flow area A
  waterFill: '#A9CDEB',
  inflow: '#CC79A7',     // water arriving from upstream, Q_in, I
  outflow: '#D55E00',    // water leaving downstream, Q_out, O
  lateral: '#009E73',    // rain and side inflow q, Q_L
  u: '#E69F00',          // water speed u
  c: '#1F2430',          // wave speed c
  grid: '#64748B',       // Δx, Δt, Courant number
  bed: '#8B6B4A',        // bed, bed slope S₀
  bedFill: '#E9DFC8',
  bad: '#C0392B',
  good: '#2E8B57',
  ink: '#1F2430',
  soft: '#5A6270',
};

/** TeX with a colour: tc(COL.inflow, 'Q_\\text{in}'). */
export const tc = (col: string, body: string) => `\\textcolor{${col}}{${body}}`;

/** Number for display: fixed decimals, thin-space thousands. */
export function fx(v: number, d = 2): string {
  if (!Number.isFinite(v)) return '—';
  const s = Math.abs(v) >= 1000 ? v.toFixed(0) : v.toFixed(d);
  const [a, b] = s.split('.');
  const neg = a.startsWith('-');
  const digits = neg ? a.slice(1) : a;
  const grouped = digits.length > 4 ? digits.replace(/\B(?=(\d{3})+(?!\d))/g, ' ') : digits;
  return (neg ? '−' : '') + grouped + (b ? '.' + b : '');
}
/** Number for TeX (same as fx, with TeX-safe spaces). */
export const fxt = (v: number, d = 2) => fx(v, d).replace(/ /g, '\\,').replace('−', '-');

export function Tex({ tex, display = false, className }: { tex: string; display?: boolean; className?: string }) {
  const html = useMemo(
    () => katex.renderToString(tex, { displayMode: display, throwOnError: false, output: 'htmlAndMathml' }),
    [tex, display],
  );
  return <span className={className} dangerouslySetInnerHTML={{ __html: html }} />;
}

/**
 * The rule, then the rule with the numbers on screen. Each term has the colour of the
 * thing it stands for in the picture above it.
 */
export function EqCard({ sym, num, label = 'The rule', numLabel = 'With the numbers on screen', note }: {
  sym: string; num?: string; label?: string; numLabel?: string; note?: React.ReactNode;
}) {
  return (
    <div className="mt-4 rounded-xl border border-slate-200 bg-slate-50/70 px-4 py-3">
      <div className="grid gap-x-4 gap-y-1 sm:grid-cols-[9rem_1fr] items-center">
        <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">{label}</div>
        <div className="overflow-x-auto"><Tex tex={sym} display /></div>
        {num && <>
          <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">{numLabel}</div>
          <div className="overflow-x-auto"><Tex tex={num} display /></div>
        </>}
      </div>
      {note && <div className="mt-1 text-[13px] text-slate-600 leading-snug">{note}</div>}
    </div>
  );
}

/** A labelled colour key: the symbol, what it is, its colour. Never colour alone. */
export function Key({ items }: { items: { col: string; sym: string; text: string; dash?: boolean }[] }) {
  return (
    <div className="flex flex-wrap gap-x-4 gap-y-1 text-[12px] text-slate-600">
      {items.map((it) => (
        <span key={it.sym + it.text} className="inline-flex items-center gap-1.5">
          <svg width="22" height="10" aria-hidden="true">
            <line x1="1" y1="5" x2="21" y2="5" stroke={it.col} strokeWidth="3" strokeDasharray={it.dash ? '4 3' : undefined} />
          </svg>
          <Tex tex={tc(it.col, it.sym)} />
          <span>{it.text}</span>
        </span>
      ))}
    </div>
  );
}

export function Btn({ onClick, children, primary, disabled, label }: {
  onClick: () => void; children: React.ReactNode; primary?: boolean; disabled?: boolean; label?: string;
}) {
  return (
    <button type="button" onClick={onClick} disabled={disabled} aria-label={label}
      className={`rounded-lg px-3 py-1.5 text-xs font-semibold border transition-colors disabled:opacity-40 ${primary
        ? 'bg-sky-700 border-sky-700 text-white hover:bg-sky-800'
        : 'bg-white border-slate-300 text-slate-700 hover:bg-sky-50'}`}>
      {children}
    </button>
  );
}

/** Animation clock: calls tick(dtSeconds) while running. */
export function useTicker(running: boolean, tick: (dt: number) => void) {
  const ref = useRef(tick);
  ref.current = tick;
  useEffect(() => {
    if (!running) return;
    let raf = 0, last = performance.now();
    const loop = (now: number) => {
      ref.current(Math.min((now - last) / 1000, 0.1));
      last = now;
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, [running]);
}

/** Round axis ticks. */
export function niceTicks(lo: number, hi: number, n = 5): number[] {
  if (!(hi > lo)) return [lo];
  const raw = (hi - lo) / n;
  const p = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * p).find((s) => s >= raw) ?? raw;
  const out: number[] = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9 * step; v += step) out.push(+v.toFixed(10));
  return out;
}

export type Series = { x: number[]; y: number[]; col: string; label: string; dash?: boolean; width?: number };

/** A plain line chart with axes, a text legend and an optional time marker. */
export function Chart({ series, xLabel, yLabel, xMin, xMax, yMin = 0, yMax, marker, height = 220, ariaLabel, onScrub, bands }: {
  series: Series[]; xLabel: string; yLabel: string; xMin?: number; xMax?: number; yMin?: number; yMax?: number;
  marker?: number; height?: number; ariaLabel: string; onScrub?: (x: number) => void;
  bands?: { x0: number; x1: number; col: string; label: string }[];
}) {
  const W = 640, H = height, L = 52, R = 12, Tp = 10, B = 38;
  const xs = series.flatMap((s) => s.x), ys = series.flatMap((s) => s.y).filter(Number.isFinite);
  const x0 = xMin ?? Math.min(...xs), x1 = xMax ?? Math.max(...xs);
  const y1 = yMax ?? Math.max(1e-9, ...ys) * 1.08;
  const sx = (x: number) => L + ((x - x0) / (x1 - x0 || 1)) * (W - L - R);
  const sy = (y: number) => H - B - ((y - yMin) / (y1 - yMin || 1)) * (H - B - Tp);
  const scrub = (e: React.PointerEvent<SVGSVGElement>) => {
    if (!onScrub || (e.type === 'pointermove' && e.buttons !== 1)) return;
    const r = (e.currentTarget as SVGSVGElement).getBoundingClientRect();
    const px = ((e.clientX - r.left) / r.width) * W;
    onScrub(Math.min(x1, Math.max(x0, x0 + ((px - L) / (W - L - R)) * (x1 - x0))));
  };
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto select-none" role="img" aria-label={ariaLabel}
      onPointerDown={scrub} onPointerMove={scrub} style={{ cursor: onScrub ? 'ew-resize' : undefined, touchAction: onScrub ? 'none' : undefined }}>
      {bands?.map((b) => (
        <g key={b.label}>
          <rect x={sx(b.x0)} y={Tp} width={Math.max(0, sx(b.x1) - sx(b.x0))} height={H - B - Tp} fill={b.col} opacity={0.12} />
          <text x={(sx(b.x0) + sx(b.x1)) / 2} y={Tp + 12} textAnchor="middle" fontSize="10" fill={COL.soft}>{b.label}</text>
        </g>
      ))}
      {niceTicks(yMin, y1).map((v) => (
        <g key={'y' + v}>
          <line x1={L} x2={W - R} y1={sy(v)} y2={sy(v)} stroke="#E2E8F0" />
          <text x={L - 6} y={sy(v) + 3.5} textAnchor="end" fontSize="10.5" fill={COL.soft}>{fx(v, v % 1 ? 1 : 0)}</text>
        </g>
      ))}
      {niceTicks(x0, x1, 6).map((v) => (
        <g key={'x' + v}>
          <line x1={sx(v)} x2={sx(v)} y1={H - B} y2={H - B + 4} stroke={COL.soft} />
          <text x={sx(v)} y={H - B + 15} textAnchor="middle" fontSize="10.5" fill={COL.soft}>{fx(v, v % 1 ? 1 : 0)}</text>
        </g>
      ))}
      <line x1={L} x2={W - R} y1={H - B} y2={H - B} stroke={COL.soft} />
      <line x1={L} x2={L} y1={Tp} y2={H - B} stroke={COL.soft} />
      <text x={(L + W - R) / 2} y={H - 6} textAnchor="middle" fontSize="11" fill={COL.ink}>{xLabel}</text>
      <text x={12} y={(Tp + H - B) / 2} textAnchor="middle" fontSize="11" fill={COL.ink} transform={`rotate(-90 12 ${(Tp + H - B) / 2})`}>{yLabel}</text>
      {series.map((s) => (
        <polyline key={s.label} fill="none" stroke={s.col} strokeWidth={s.width ?? 2.2} strokeDasharray={s.dash ? '6 4' : undefined}
          strokeLinejoin="round"
          points={s.x.map((x, i) => (Number.isFinite(s.y[i]) && x >= x0 && x <= x1 ? `${sx(x).toFixed(1)},${sy(Math.min(Math.max(s.y[i], yMin), y1)).toFixed(1)}` : '')).filter(Boolean).join(' ')} />
      ))}
      {marker !== undefined && marker >= x0 && marker <= x1 && (
        <line x1={sx(marker)} x2={sx(marker)} y1={Tp} y2={H - B} stroke={COL.ink} strokeDasharray="3 3" />
      )}
    </svg>
  );
}

export function SeriesKey({ series }: { series: Series[] }) {
  return (
    <div className="flex flex-wrap gap-x-4 gap-y-1 text-[12px] text-slate-600">
      {series.map((s) => (
        <span key={s.label} className="inline-flex items-center gap-1.5">
          <svg width="24" height="10" aria-hidden="true">
            <line x1="1" y1="5" x2="23" y2="5" stroke={s.col} strokeWidth="3" strokeDasharray={s.dash ? '5 3' : undefined} />
          </svg>
          {s.label}
        </span>
      ))}
    </div>
  );
}

/** Arrow in SVG; width ∝ the flow it carries. */
export function FlowArrow({ x1, y1, x2, y2, col, w = 4, label, labelPos = 'above' }: {
  x1: number; y1: number; x2: number; y2: number; col: string; w?: number; label?: string; labelPos?: 'above' | 'below';
}) {
  const ang = Math.atan2(y2 - y1, x2 - x1);
  const head = Math.max(8, w * 2.2);
  const bx = x2 - head * Math.cos(ang), by = y2 - head * Math.sin(ang);
  const px = Math.sin(ang) * head * 0.6, py = -Math.cos(ang) * head * 0.6;
  return (
    <g>
      {w > 0.3 && <line x1={x1} y1={y1} x2={bx} y2={by} stroke={col} strokeWidth={w} strokeLinecap="round" />}
      <polygon points={`${x2},${y2} ${bx + px},${by + py} ${bx - px},${by - py}`} fill={col} opacity={w > 0.3 ? 1 : 0.35} />
      {label && (
        <text x={(x1 + x2) / 2} y={(y1 + y2) / 2 + (labelPos === 'above' ? -w / 2 - 6 : w / 2 + 14)} textAnchor="middle"
          fontSize="12" fontWeight="600" fill={col}>{label}</text>
      )}
    </g>
  );
}

export function useToggle(init = false) {
  const [v, set] = useState(init);
  return [v, () => set((x) => !x), set] as const;
}
