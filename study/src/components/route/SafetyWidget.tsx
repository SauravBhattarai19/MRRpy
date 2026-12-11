'use client';

// 4.7 — MRRpy's two rules that keep the explicit step safe: one clock for every cell,
// set by the fastest wave (adaptive Δt), and a bucket never gives more than it holds
// (the flux limiter).

import React, { useMemo, useState } from 'react';
import { WidgetFrame, Slider, LookFor, Toggle } from '../flood/ui';
import { COL, EqCard, Btn, tc, fx, fxt } from './kit';
import { RIVERS, runRiver, riverGrid, floodHours } from './river';
import { manningDischarge } from '@/lib/routing/route';

export default function SafetyWidget() {
  const [part, setPart] = useState<'clock' | 'cap'>('clock');
  return (
    <WidgetFrame title="Two rules that keep each step safe" idea="One clock for all cells, set by the fastest wave. And no bucket may give more water than it holds.">
      <Toggle label="Rule" value={part} onChange={(v) => setPart(v as 'clock' | 'cap')}
        options={[{ value: 'clock', label: '1 · One clock for every cell' }, { value: 'cap', label: '2 · Never more than it holds' }]} />
      <div className="mt-3">{part === 'clock' ? <Clock /> : <Cap />}</div>
    </WidgetFrame>
  );
}

function Clock() {
  const river = 'mountain' as const;
  const R = RIVERS[river];
  const g = riverGrid(river);
  const run = runRiver(river, 'kinematic');
  const [hour, setHour] = useState(1.2);
  const [cap, setCap] = useState(true);
  const k = Math.min(run.frames.length - 1, Math.max(0, Math.round((R.spinup + hour * 3600) / R.outInterval) - 1));
  const depth = run.frames[k].depth;
  // the router's celerity: c = 5/3 · Q/A from each cell's own depth
  const c = depth.map((h, i) => {
    const r = manningDischarge(h, g.slope[i], g.nMan[i], g.width[i], true, g.dx);
    return h > 1e-6 ? (5 / 3) * r.Q / Math.max(r.A, 1e-12) : 0;
  });
  const cMax = Math.max(...c);
  const iMax = c.indexOf(cMax);
  const dtCfl = 0.85 * g.dx / Math.max(cMax, 1e-12);
  const dt = cap ? Math.min(dtCfl, 5) : dtCfl;
  const Cs = c.map((ci) => ci * dt / g.dx);

  const W = 640, H = 190, L = 40, Rr = 10, T = 14, B = 34;
  const bw = (W - L - Rr) / g.n;
  const py = (v: number) => H - B - (Math.min(v, 1) / 1) * (H - B - T);
  const sym = `\\Delta t = \\min\\!\\Big(\\frac{0.85\\,\\Delta x}{\\max_i ${tc(COL.c, 'c_i')}},\\ \\Delta t_\\text{max}\\Big),\\qquad ${tc(COL.grid, 'C_i')} = \\frac{${tc(COL.c, 'c_i')}\\,\\Delta t}{\\Delta x}`;
  const num = `${fxt(dt, 1)}\\ \\text{s} = \\min\\!\\Big(\\frac{0.85\\times ${fxt(g.dx, 0)}}{${tc(COL.c, fxt(cMax, 2))}},\\ ${cap ? '5' : '\\infty'}\\Big)`;
  return (
    <div>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto" role="img"
        aria-label={`Courant number of each of ${g.n} cells. The fastest cell, number ${iMax + 1}, has wave speed ${fx(cMax, 2)} m/s; the step is ${fx(dt, 1)} s.`}>
        {[0.25, 0.5, 0.85, 1].map((v) => (
          <g key={v}>
            <line x1={L} x2={W - Rr} y1={py(v)} y2={py(v)} stroke={v === 0.85 ? COL.c : '#E2E8F0'} strokeDasharray={v === 0.85 ? '5 3' : undefined} />
            <text x={L - 5} y={py(v) + 4} textAnchor="end" fontSize="10" fill={COL.soft}>{v}</text>
          </g>
        ))}
        {Cs.map((Ci, i) => (
          <rect key={i} x={L + i * bw + 1} y={py(Ci)} width={bw - 2} height={H - B - py(Ci)}
            fill={i === iMax ? COL.c : g.slope[i] > 0.002 ? '#8FA3BF' : COL.waterFill} />
        ))}
        <text x={L + (iMax + 0.5) * bw} y={Math.max(T + 10, py(Cs[iMax]) - 4)} textAnchor="middle" fontSize="11" fontWeight="700" fill={COL.c}>fastest</text>
        <text x={W - Rr} y={py(0.85) - 4} textAnchor="end" fontSize="10.5" fill={COL.c}>target 0.85</text>
        <text x={L + 8 * bw} y={H - B + 16} textAnchor="middle" fontSize="11" fill={COL.soft}>steep mountain cells</text>
        <text x={L + 28 * bw} y={H - B + 16} textAnchor="middle" fontSize="11" fill={COL.soft}>plain cells</text>
        <text x={14} y={(H - B) / 2} textAnchor="middle" fontSize="11" fill={COL.ink} transform={`rotate(-90 14 ${(H - B) / 2})`}>Courant C</text>
      </svg>
      <div className="grid sm:grid-cols-[1fr_auto] gap-4 items-end">
        <Slider label="Moment in the flood (Mountain to plain river)" value={hour} min={-0.5} max={5} step={R.outInterval / 3600}
          display={`${fx(floodHours(river, run.frames[k].t), 1)} h`} onChange={setHour} />
        <Btn onClick={() => setCap((x) => !x)}>{cap ? 'Lift the 5 s cap' : 'Restore the 5 s cap'}</Btn>
      </div>
      <EqCard sym={sym} num={num} />
      <LookFor items={[
        <>One cell sets the step for all {g.n}. Every other cell runs at a smaller C, so it smears more (§4.6).</>,
        <>{cap ? 'With the 5 s cap (CFL_DT_MAX) even the fastest cell stays far below 0.85.' : 'Without the cap the fastest cell sits exactly on 0.85.'}</>,
        <>MRRpy picks Δt anew every step (ADAPTIVE_TIMESTEP), and lets it grow by at most ×1.5 per step.</>,
      ]} />
    </div>
  );
}

function Cap() {
  // one bucket draining by Manning, explicit steps, with and without the cap
  const [dt, setDt] = useState(300);
  const B = 30, dx = 250, S = 0.001, n = 0.035, V0 = 7500 * 2;
  const store = B * dx;
  const sim = useMemo(() => {
    const out: { free: number[]; capped: number[] } = { free: [V0], capped: [V0] };
    let a = V0, b = V0;
    for (let k = 0; k < 14; k++) {
      const qa = manningDischarge(Math.max(a, 0) / store, S, n, B, true, dx).Q;
      a = a - qa * dt;
      const qb = Math.min(manningDischarge(b / store, S, n, B, true, dx).Q, Math.max(b, 0) / dt);
      b = Math.max(b - qb * dt, 0);
      out.free.push(a); out.capped.push(b);
    }
    return out;
  }, [dt, store]);
  const W = 640, H = 200, L = 52, Rr = 12, T = 12, Bm = 30;
  const vMin = Math.max(-2 * V0, Math.min(0, ...sim.free)), vMax = V0 * 1.05;
  const px = (k: number) => L + (k / 14) * (W - L - Rr);
  const py = (v: number) => T + ((vMax - Math.max(vMin, v)) / (vMax - vMin)) * (H - T - Bm);
  const q0 = manningDischarge(V0 / store, S, n, B, true, dx).Q;
  const sym = `${tc(COL.outflow, 'Q_\\text{out}')} \\le \\frac{${tc(COL.water, 'V')}}{\\Delta t}`;
  const num = `\\text{first step: } ${tc(COL.outflow, fxt(q0, 1))}\\times ${fxt(dt, 0)} = ${fxt(q0 * dt, 0)}\\ \\text{m}^3\\ ${q0 * dt > V0 ? '>' : '\\le'}\\ ${tc(COL.water, fxt(V0, 0))}\\ \\text{m}^3\\ \\text{in the bucket}`;
  return (
    <div>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto" role="img"
        aria-label="Water in one draining bucket, step by step, with and without the cap.">
        <line x1={L} x2={W - Rr} y1={py(0)} y2={py(0)} stroke={COL.ink} />
        <text x={L - 6} y={py(0) + 4} textAnchor="end" fontSize="10.5" fill={COL.soft}>empty</text>
        <text x={L - 6} y={py(V0) + 4} textAnchor="end" fontSize="10.5" fill={COL.soft}>full</text>
        {vMin < 0 && <rect x={L} y={py(0)} width={W - L - Rr} height={py(vMin) - py(0)} fill={COL.bad} opacity={0.07} />}
        {vMin < 0 && <text x={W - Rr - 4} y={py(vMin) - 6} textAnchor="end" fontSize="11" fill={COL.bad}>negative water: impossible</text>}
        <polyline fill="none" stroke={COL.bad} strokeWidth={2} strokeDasharray="6 4" points={sim.free.map((v, k) => `${px(k)},${py(v)}`).join(' ')} />
        <polyline fill="none" stroke={COL.water} strokeWidth={2.5} points={sim.capped.map((v, k) => `${px(k)},${py(v)}`).join(' ')} />
        {sim.capped.map((v, k) => <circle key={k} cx={px(k)} cy={py(v)} r={3} fill={COL.water} />)}
        <text x={(L + W) / 2} y={H - 8} textAnchor="middle" fontSize="11" fill={COL.ink}>steps of {dt} s →</text>
      </svg>
      <div className="flex flex-wrap gap-x-5 text-[12px] text-slate-600">
        <span><b style={{ color: COL.water }}>solid</b>: with the cap (MRRpy)</span>
        <span><b style={{ color: COL.bad }}>dashed</b>: without it</span>
      </div>
      <Slider label="Time step Δt" value={dt} min={30} max={900} step={10} display={`${dt} s`} onChange={setDt} />
      <EqCard sym={sym} num={num} note={<>The cap only moves water that exists, so the water balance still closes exactly. When it acts often, the step is too long: it is a safety net, not a method.</>} />
    </div>
  );
}
