'use client';

// 6.1 — Two tanks evening out. Explicit uses today's difference, implicit the one at the
// end of the step: (1 − r) against 1/(1 + r), with r = Δt/τ.

import React, { useState } from 'react';
import { WidgetFrame, Slider, LookFor } from '../flood/ui';
import { COL, EqCard, Chart, SeriesKey, tc, fx, fxt, type Series } from './kit';
import { SCHEME_COL } from './river';

const TAU = 60;            // s: A / (2K), the time the two tanks need to even out
const D0 = 2.0;            // m: starting difference
const MEAN = 2.0;          // m: mean level
const EXPL = SCHEME_COL.kinematic, IMPL = SCHEME_COL.diffusive_implicit;

function Tanks({ x, label, dz, col }: { x: number; label: string; dz: number; col: string }) {
  const w = 56, gap = 26, top = 34, bot = 164, scale = 22;
  const lv = (z: number) => bot - Math.max(0, Math.min(z, 5.8)) * scale;
  const z1 = MEAN + dz / 2, z2 = MEAN - dz / 2;
  const off = Math.abs(dz) > 2 * MEAN;
  return (
    <g>
      <text x={x + w + gap / 2} y={18} textAnchor="middle" fontSize="12.5" fontWeight="700" fill={col}>{label}</text>
      {[{ z: z1, xx: x }, { z: z2, xx: x + w + gap }].map((t, k) => (
        <g key={k}>
          <rect x={t.xx} y={lv(t.z)} width={w} height={bot - lv(t.z)} fill={COL.waterFill} />
          <line x1={t.xx} x2={t.xx + w} y1={lv(t.z)} y2={lv(t.z)} stroke={COL.water} strokeWidth={2} />
          <path d={`M${t.xx} ${top} L${t.xx} ${bot} L${t.xx + w} ${bot} L${t.xx + w} ${top}`} fill="none" stroke={COL.ink} strokeWidth={2} />
          <text x={t.xx + w / 2} y={bot + 16} textAnchor="middle" fontSize="11" fill={t.z < 0 ? COL.bad : COL.ink}>{fx(t.z, 2)} m</text>
        </g>
      ))}
      <line x1={x + w} x2={x + w + gap} y1={bot - 8} y2={bot - 8} stroke={COL.ink} strokeWidth={5} />
      <text x={x + w + gap / 2} y={bot + 34} textAnchor="middle" fontSize="11.5" fill={off ? COL.bad : COL.soft}>
        difference {fx(dz, 2)} m{off ? ': impossible' : ''}
      </text>
    </g>
  );
}

export default function TwoTankWidget() {
  const [dt, setDt] = useState(40);
  const r = dt / TAU;
  const gE = 1 - r, gI = 1 / (1 + r), gX = Math.exp(-r);
  const steps = 12;
  const ts = Array.from({ length: steps + 1 }, (_, k) => (k * dt) / 60);
  const exact: Series = { x: Array.from({ length: 121 }, (_, k) => (k / 120) * steps * dt / 60), y: [], col: COL.ink, label: 'Exact', dash: true };
  exact.y = exact.x.map((t) => D0 * Math.exp(-(t * 60) / TAU));
  const series: Series[] = [
    exact,
    { x: ts, y: ts.map((_, k) => D0 * gE ** k), col: EXPL, label: 'Explicit: uses the difference now', width: 2.5 },
    { x: ts, y: ts.map((_, k) => D0 * gI ** k), col: IMPL, label: 'Implicit: uses the difference after the step', width: 2.5 },
  ];
  const blown = Math.abs(gE) > 1;
  const yMax = blown ? Math.min(D0 * Math.abs(gE) ** steps, 40) : D0 * 1.05;

  const sym = `\\begin{gathered}
    \\text{explicit: } \\Delta z^{n+1} = \\Delta z^{n} - r\\,${tc(EXPL, '\\Delta z^{n}')} = (1 - r)\\,\\Delta z^{n} \\\\[4pt]
    \\text{implicit: } \\Delta z^{n+1} = \\Delta z^{n} - r\\,${tc(IMPL, '\\Delta z^{n+1}')} \\;\\Rightarrow\\; \\Delta z^{n+1} = \\frac{\\Delta z^{n}}{1 + r}
  \\end{gathered}`;
  const num = `r = \\frac{\\Delta t}{\\tau} = \\frac{${dt}}{${TAU}} = ${fxt(r, 2)}:\\qquad ${tc(EXPL, `1 - r = ${fxt(gE, 2)}`)},\\qquad ${tc(IMPL, `\\tfrac{1}{1 + r} = ${fxt(gI, 2)}`)},\\qquad \\text{exact } e^{-r} = ${fxt(gX, 2)}`;

  return (
    <WidgetFrame title="Look ahead, not back" idea="Two tanks joined by a pipe even out. Each step moves water by the level difference. The only question is which difference: the one now, or the one at the end of the step.">
      <svg viewBox="0 0 640 210" className="w-full h-auto" role="img"
        aria-label={`After one step of ${dt} seconds: exact difference ${fx(D0 * gX, 2)} m, explicit ${fx(D0 * gE, 2)} m, implicit ${fx(D0 * gI, 2)} m.`}>
        <Tanks x={14} label="Exact, after one step" dz={D0 * gX} col={COL.ink} />
        <Tanks x={226} label="Explicit" dz={D0 * gE} col={EXPL} />
        <Tanks x={438} label="Implicit" dz={D0 * gI} col={IMPL} />
      </svg>
      <Slider label="Time step Δt" value={dt} min={5} max={180} step={1} display={`${dt} s  (r = ${fx(r, 2)})`} onChange={setDt}
        hint={`τ = ${TAU} s is the time the tanks need to even out`} />
      <Chart series={series} xLabel="minutes" yLabel="level difference Δz (m)" yMin={blown ? -yMax : -0.3} yMax={yMax} height={200}
        ariaLabel={`Level difference over ${steps} steps. Explicit ${blown ? 'grows without bound' : gE < 0 ? 'flips sign each step' : 'decays'}; implicit decays every step.`} />
      <SeriesKey series={series} />
      {blown && <p className="mt-2 text-[13px] font-semibold" style={{ color: COL.bad }}>Explicit: model unstable. Each step overshoots by more than the last.</p>}
      <EqCard sym={sym} num={num}
        note={<>The water moved in one step is <i>r</i> times a level difference, <i>r</i> = Δ<i>t</i>/τ. Explicit multiplies the difference by 1 − <i>r</i>, which turns negative once <i>r</i> &gt; 1. Implicit divides by 1 + <i>r</i>, which is never more than 1.</>} />
      <LookFor items={[
        <>Below 60 s (<i>r</i> &lt; 1) both are fine and close to the exact curve.</>,
        <>Between 60 and 120 s, explicit overshoots: the tanks swap places every step.</>,
        <>Above 120 s (<i>r</i> &gt; 2), explicit blows up. Implicit just evens out, a little more slowly than the exact answer: the step is stable, though less accurate.</>,
      ]} />
    </WidgetFrame>
  );
}
