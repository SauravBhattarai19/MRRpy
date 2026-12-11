'use client';

// 5.4 — Muskingum–Cunge (MRRpy's `muskingum` scheme): next outflow = a blend of three known flows.
// Top: the space–time box with Cunge's weights (hydraulics.muskingum_cunge_sweep).
// Bottom: MRRpy's router (ported) on a 10 km river at three bed slopes.

import React, { useMemo, useState } from 'react';
import { WidgetFrame, Slider, Toggle, LookFor, Stat } from '../flood/ui';
import { COL, EqCard, Chart, SeriesKey, tc, fx, fxt, type Series } from './kit';
import { SCHEME_COL } from './river';
import { mcCoefficients, normalDepth, stripGrid, runRouting, type Scheme } from '@/lib/routing/route';

const DX = 250, B = 30, N = 0.035, QREF = 150;
const I1 = 100, I2 = 160, O1 = 80;                      // a rising flood, m³/s
type SlopeKey = 'steep' | 'moderate' | 'flat';
const SLOPES: Record<SlopeKey, { S: number; label: string }> = {
  steep: { S: 0.008, label: 'Steep' },
  moderate: { S: 0.001, label: 'Moderate' },
  flat: { S: 0.0003, label: 'Flat' },
};
const SP = 8 * 3600, HOURS = 24, OUT = 300;
const INFLOW = { cell: 0, t: [0, SP, SP + 3600, SP + 3 * 3600, 1e9], q: [20, 20, 300, 20, 20] };
const FLOOD = 0.5 * 280 * 3 * 3600;                     // flood water above the base flow [m³]
const SCHEMES: Scheme[] = ['kinematic', 'muskingum', 'diffusive_implicit'];
const LABEL: Record<Scheme, string> = { kinematic: 'Kinematic', muskingum: 'Muskingum–Cunge', diffusive_implicit: 'Diffusion wave (Ch 6 solver)' };

const runs = new Map<string, { t: number[]; Q: number[]; delivered: number; peak: number }>();
function runChain(key: SlopeKey, scheme: Scheme) {
  const id = key + scheme;
  let r = runs.get(id);
  if (!r) {
    const S = SLOPES[key].S;
    const z = Array.from({ length: 40 }, (_, i) => 100 + S * DX * (39 - i));
    const res = runRouting(stripGrid(z, DX, B, N), { scheme, hours: HOURS, outInterval: OUT, inflow: INFLOW });
    const k0 = res.t.findIndex((t) => t >= SP);
    let v = 0;
    for (let k = k0 + 1; k < res.t.length; k++) v += (res.Q[k] - res.Q[k0]) * OUT;
    r = { t: res.t.map((t) => (t - SP) / 3600), Q: res.Q, delivered: v / FLOOD, peak: Math.max(...res.Q) };
    runs.set(id, r);
  }
  return r;
}

export default function MuskingumWidget() {
  const [slope, setSlope] = useState<SlopeKey>('moderate');
  const [dt, setDt] = useState(60);
  const S = SLOPES[slope].S;
  const nd = normalDepth(QREF, S, N, B, true);
  const c = (5 / 3) * QREF / nd.A;
  const k = mcCoefficients(c, nd.A, B, S, DX, dt);
  const O2 = k.C0 * I2 + k.C1 * I1 + k.C2 * O1;
  const X = (1 - k.Dg) / 2;
  const dtCfl = 0.85 * DX / c;

  // ── space–time box ──
  const W = 740, H = 250;
  const bx0 = 140, bx1 = 390, by0 = 205, by1 = 55;          // x: upstream→outlet end; y: t_n (bottom) → t_n+1 (top)
  const corners = [
    { key: 'I2', x: bx0, y: by1, v: I2, w: k.C0, col: COL.inflow, cn: 'C₀' },
    { key: 'I1', x: bx0, y: by0, v: I1, w: k.C1, col: COL.inflow, cn: 'C₁' },
    { key: 'O1', x: bx1, y: by0, v: O1, w: k.C2, col: COL.outflow, cn: 'C₂' },
  ];
  const arrow = (cx: number, cy: number, w: number, col: string, kk: string) => {
    const neg = w < 0;
    const ang = Math.atan2(by1 - cy, bx1 - cx);
    const ex = bx1 - 16 * Math.cos(ang), ey = by1 - 16 * Math.sin(ang);
    const sx = cx + 16 * Math.cos(ang), sy = cy + 16 * Math.sin(ang);
    const sw = 1.5 + Math.min(Math.abs(w), 1.2) * 9;
    return (
      <g key={kk}>
        <line x1={sx} y1={sy} x2={ex} y2={ey} stroke={neg ? COL.bad : col} strokeWidth={sw} strokeDasharray={neg ? '7 5' : undefined} strokeLinecap="round" opacity={0.85} markerEnd={`url(#mc-${neg ? 'n' : 'p'})`} />
      </g>
    );
  };

  const sym = `\\begin{gathered}
    ${tc(COL.outflow, 'O_2')} = ${tc(COL.water, 'C_0')}\\,${tc(COL.inflow, 'I_2')} + ${tc(COL.water, 'C_1')}\\,${tc(COL.inflow, 'I_1')} + ${tc(COL.water, 'C_2')}\\,${tc(COL.outflow, 'O_1')}\\ (+\\,C_3\\,q) \\\\[4pt]
    ${tc(COL.water, 'C_0')} = \\tfrac{-1 + C_r + D_g}{1 + C_r + D_g},\\quad ${tc(COL.water, 'C_1')} = \\tfrac{1 + C_r - D_g}{1 + C_r + D_g},\\quad ${tc(COL.water, 'C_2')} = \\tfrac{1 - C_r + D_g}{1 + C_r + D_g} \\\\[4pt]
    C_r = \\frac{c\\,\\Delta t}{\\Delta x}\\ \\text{(Courant number, Ch 4)} \\\\[4pt]
    D_g = \\frac{Q}{B\\,${tc(COL.bed, 'S_0')}\\,c\\,\\Delta x}\\ \\text{(how much to spread)}
  \\end{gathered}`;
  const wt = (v: number) => (v < 0 ? `(${fxt(v, 3)})` : fxt(v, 3));
  const num = `\\begin{gathered}${tc(COL.outflow, fxt(O2, 1))} = ${wt(k.C0)}\\times ${tc(COL.inflow, String(I2))} + ${wt(k.C1)}\\times ${tc(COL.inflow, String(I1))} + ${wt(k.C2)}\\times ${tc(COL.outflow, String(O1))} \\\\ C_r = ${fxt(k.Cr, 2)},\\quad D_g = ${fxt(k.Dg, 2)}\\end{gathered}`;

  // ── the river runs ──
  const chain = useMemo(() => Object.fromEntries(SCHEMES.map((s) => [s, runChain(slope, s)])) as Record<Scheme, ReturnType<typeof runChain>>, [slope]);
  const inflowX: number[] = [], inflowY: number[] = [];
  for (let j = 0; j <= 120; j++) {
    const h = -1 + (j / 120) * (HOURS - SP / 3600 + 1);
    const t = SP + h * 3600;
    inflowX.push(h);
    inflowY.push(t < SP ? 20 : t < SP + 3600 ? 20 + 280 * (t - SP) / 3600 : t < SP + 3 * 3600 ? 300 - 280 * (t - SP - 3600) / 7200 : 20);
  }
  const series: Series[] = [
    { x: inflowX, y: inflowY, col: COL.inflow, label: 'Flood entering at the top', dash: true },
    ...SCHEMES.map((s) => ({ x: chain[s].t, y: chain[s].Q, col: SCHEME_COL[s], label: LABEL[s], width: s === 'muskingum' ? 3 : 2 })),
  ];

  return (
    <WidgetFrame title="Muskingum–Cunge: a blend tuned to spread" idea="Each step, the next outflow is a weighted blend of three flows the cell already knows. Cunge (1969) chose the weights so the blend spreads a flood about as much as the diffusion wave does.">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto" role="img"
        aria-label={`Space–time box of one cell. Weights: C0 ${fx(k.C0, 2)} on this step's inflow, C1 ${fx(k.C1, 2)} on last step's inflow, C2 ${fx(k.C2, 2)} on last step's outflow. New outflow ${fx(O2, 1)} m³/s.`}>
        <defs>
          {(['p', 'n'] as const).map((m) => (
            <marker key={m} id={`mc-${m}`} viewBox="0 0 10 10" refX="7" refY="5" markerWidth="4" markerHeight="4" orient="auto">
              <path d="M0,0 L10,5 L0,10 z" fill={m === 'n' ? COL.bad : COL.ink} />
            </marker>
          ))}
        </defs>
        <rect x={bx0} y={by1} width={bx1 - bx0} height={by0 - by1} fill="#F1F5F9" stroke={COL.grid} />
        <text x={(bx0 + bx1) / 2} y={by0 + 30} textAnchor="middle" fontSize="12" fill={COL.soft}>one cell, Δx = {DX} m  →  downstream</text>
        <text x={bx0 - 92} y={by0 + 4} textAnchor="middle" fontSize="12" fill={COL.soft}>now, tₙ</text>
        <text x={bx0 - 92} y={by1 + 4} textAnchor="middle" fontSize="12" fill={COL.soft}>next, tₙ + Δt</text>
        <line x1={bx0 - 92} x2={bx0 - 92} y1={by0 - 14} y2={by1 + 14} stroke={COL.soft} markerEnd="url(#mc-p)" />
        {corners.map((p) => arrow(p.x, p.y, p.w, COL.ink, p.key))}
        {corners.map((p) => (
          <g key={p.key + 'd'}>
            <circle cx={p.x} cy={p.y} r={14} fill="#fff" stroke={p.col} strokeWidth={2.5} />
            <text x={p.x} y={p.y + 4} textAnchor="middle" fontSize="11" fontWeight="700" fill={p.col}>{p.key}</text>
            <text x={p.x + (p.x === bx0 ? -20 : 20)} y={p.y + (p.y === by0 ? 18 : -10)} textAnchor={p.x === bx0 ? 'end' : 'start'} fontSize="12" fill={p.col}>{p.v} m³/s</text>
          </g>
        ))}
        {corners.map((p) => {
          const mx = p.x + 0.5 * (bx1 - p.x), my = p.y + 0.5 * (by1 - p.y);
          const neg = p.w < 0;
          return (
            <text key={p.key + 'w'} x={mx + (p.key === 'O1' ? 14 : p.key === 'I2' ? 0 : -14)} y={my + (p.key === 'I2' ? -14 : p.key === 'O1' ? 4 : -10)} textAnchor={p.key === 'O1' ? 'start' : p.key === 'I1' ? 'end' : 'middle'}
              fontSize="13" fontWeight="700" fill={neg ? COL.bad : COL.water}>{p.cn} = {fx(p.w, 2)}{neg ? ' (negative)' : ''}</text>
          );
        })}
        <circle cx={bx1} cy={by1} r={16} fill={COL.outflow} />
        <text x={bx1} y={by1 + 4} textAnchor="middle" fontSize="11" fontWeight="700" fill="#fff">O2</text>
        <text x={bx1 + 24} y={by1 + 5} fontSize="14" fontWeight="700" fill={COL.outflow}>= {fx(O2, 1)} m³/s ?</text>
        <text x={bx1 + 24} y={by1 + 24} fontSize="11" fill={COL.soft}>the one unknown</text>
        <text x={bx1 + 108} y={by0 - 70} fontSize="11.5" fill={COL.ink}>C₀ + C₁ + C₂ = {fx(k.C0 + k.C1 + k.C2, 3)}</text>
        <text x={bx1 + 108} y={by0 - 50} fontSize="11.5" fill={COL.ink}>Cr = {fx(k.Cr, 2)},  D_g = {fx(k.Dg, 2)}</text>
        <text x={bx1 + 108} y={by0 - 30} fontSize="11.5" fill={COL.ink}>Muskingum X = (1 − D_g)/2 = {fx(X, 2)}</text>
        <text x={bx1 + 108} y={by0 - 12} fontSize="11" fill={X < 0 ? COL.bad : COL.soft}>{X < 0 ? 'X < 0: outside the usual 0 … 0.5' : 'inside the usual 0 … 0.5'}</text>
      </svg>
      <div className="grid sm:grid-cols-2 gap-4 items-end">
        <Toggle label={`Bed slope: ${fx(S * 1000, 1)} m per km`} value={slope} onChange={setSlope} options={(Object.keys(SLOPES) as SlopeKey[]).map((s) => ({ value: s, label: SLOPES[s].label }))} />
        <Slider label="Time step Δt" value={dt} min={1} max={300} step={1} display={`${dt} s → Cr = ${fx(k.Cr, 2)}`} onChange={setDt}
          hint={`MRRpy: Δt ≤ 5 s by default; Cr = 0.85 at ${fx(dtCfl, 0)} s`} />
      </div>
      <EqCard sym={sym} num={num}
        note={<>The weights add up to 1, so a steady flow passes unchanged. Here <i>Q</i> = {QREF} m³/s, depth {fx(nd.h, 2)} m, wave speed <i>c</i> = {fx(c, 2)} m/s.</>} />

      <div className="mt-5 text-[13px] font-semibold text-slate-700">MRRpy&apos;s router on a 10 km river (40 cells of 250 m) at this bed slope</div>
      <Chart series={series} xLabel="hours since the flood began" yLabel="discharge Q (m³/s)" xMin={-1} xMax={12} yMax={320}
        ariaLabel={`Outlet hydrographs on the ${slope} river: kinematic peak ${fx(chain.kinematic.peak, 0)}, Muskingum–Cunge ${fx(chain.muskingum.peak, 0)}, diffusion wave ${fx(chain.diffusive_implicit.peak, 0)} m³/s.`} />
      <SeriesKey series={series} />
      <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 mt-3">
        {SCHEMES.map((s) => (
          <Stat key={s} label={`${LABEL[s]}`} tone={s === 'muskingum' && chain[s].delivered < 0.95 ? 'red' : 'slate'}
            value={<span className="text-[15px]">peak {fx(chain[s].peak, 0)} m³/s · {fx(100 * Math.min(chain[s].delivered, 1.0), 0)} % of the flood out</span>} />
        ))}
      </div>
      <LookFor items={[
        <>Steep: <i>D</i><sub>g</sub> is small, the blend barely spreads, and Muskingum–Cunge follows the kinematic wave.</>,
        <>Moderate: it spreads the flood almost exactly as the diffusion wave does, at a fraction of the work. This is what it was built for.</>,
        <>Flat: <i>D</i><sub>g</sub> &gt; 1, so <i>X</i> &lt; 0 and one weight turns negative. The peak sinks far below the diffusion wave&apos;s, and part of the flood never leaves. MRRpy&apos;s water ledger keeps it as storage, so the mass balance still passes.</>,
      ]} />
    </WidgetFrame>
  );
}
