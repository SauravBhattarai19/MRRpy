'use client';

// 6.2 — One cell, one implicit step, solved the way MRRpy's solver does it:
// lag the conductance K = C(h)/(Δx·√S_f), solve the straight-line problem, repeat (Picard),
// with under-relaxation IMPLICIT_RELAX = 0.7.

import React, { useState } from 'react';
import { WidgetFrame, Slider, Toggle, LookFor } from '../flood/ui';
import { COL, EqCard, Btn, tc, fx, fxt } from './kit';
import { faceConveyance } from '@/lib/routing/route';

const DX = 250, B = 30, N = 0.035, AREA = B * DX;          // storage footprint 7500 m²
const ZB = 0.25, ZBD = 0.0, ZD = 1.2;                       // bed here, bed downstream, level downstream
const Z0 = 1.6, QIN = 200;                                  // level at the start of the step, inflow
const FLOOR = 1e-8, TOL = 1e-4, MAXIT = 8;

const conv = (z: number) => faceConveyance(Math.max(Math.max(z, ZD) - Math.max(ZB, ZBD), 1e-6), B, true, N, DX);
const Qcurve = (z: number) => Math.sign(z - ZD) * conv(z) * Math.sqrt(Math.abs(z - ZD) / DX);
const Kof = (z: number) => conv(z) / (DX * Math.sqrt(Math.max(Math.abs(z - ZD) / DX, FLOOR)));

function picard(dt: number, relax: number) {
  const a = AREA / dt;
  const its: { z: number; K: number; zNext: number; res: number }[] = [];
  let z = Z0, K = 0;
  for (let k = 0; k < MAXIT; k++) {
    const Kn = Kof(z);
    K = k === 0 || relax >= 1 ? Kn : relax * Kn + (1 - relax) * K;
    const zNext = (a * Z0 + QIN + K * ZD) / (a + K);
    const res = Math.abs(zNext - z);
    its.push({ z, K, zNext, res });
    z = zNext;
    if (res < TOL) break;
  }
  // the true answer, by bisection on the nonlinear balance
  let lo = ZD, hi = 40;
  for (let k = 0; k < 80; k++) {
    const m = (lo + hi) / 2;
    if (a * (m - Z0) - QIN + Qcurve(m) > 0) hi = m; else lo = m;
  }
  return { its, exact: (lo + hi) / 2, zExplicit: Z0 + (QIN - Qcurve(Z0)) / a };
}

export default function PicardWidget() {
  const [logDt, setLogDt] = useState(Math.log10(600));
  const [relaxOn, setRelaxOn] = useState<'yes' | 'no'>('yes');
  const [shown, setShown] = useState(1);
  const [showExp, setShowExp] = useState<'yes' | 'no'>('no');
  const dt = Math.round(10 ** logDt);
  const relax = relaxOn === 'yes' ? 0.7 : 1.0;
  const { its, exact, zExplicit } = picard(dt, relax);
  const k = Math.min(shown, its.length);
  const cur = its[k - 1];
  const a = AREA / dt;

  // plot: level z on x, discharge on y
  const W = 640, H = 300, L = 54, R = 16, T = 16, Bm = 40;
  const z0 = ZD - 0.1, z1 = Math.max(3.2, exact + 0.6);
  const q1 = 420;
  const sx = (z: number) => L + ((z - z0) / (z1 - z0)) * (W - L - R);
  const sy = (q: number) => H - Bm - (q / q1) * (H - Bm - T);
  const clipY = (q: number) => Math.max(T - 4, Math.min(H - Bm + 4, sy(q)));
  const zs = Array.from({ length: 200 }, (_, j) => ZD + (j / 199) * (z1 - ZD));
  const curve = zs.map((z, j) => `${j ? 'L' : 'M'}${sx(z).toFixed(1)} ${sy(Qcurve(z)).toFixed(1)}`).join(' ');
  const need = (z: number) => QIN - a * (z - Z0);
  const zN0 = Math.max(z0, Z0 - (q1 - QIN) / a), zN1 = Math.min(z1, Z0 + QIN / a);

  const sym = `\\begin{gathered}
    \\underbrace{${tc(COL.water, '\\frac{A}{\\Delta t}\\,(z - z^{n})')}}_{\\text{water kept}} = ${tc(COL.inflow, 'q')} - ${tc(COL.outflow, 'Q(z)')} \\\\[6pt]
    ${tc(COL.outflow, 'Q(z)')} = \\tfrac1n A R^{2/3}\\sqrt{\\tfrac{z - z_d}{\\Delta x}} \\;\\approx\\; ${tc(COL.c, 'K_k')}\\,(z - z_d),\\qquad ${tc(COL.c, 'K_k')} = \\frac{\\tfrac1n A R^{2/3}}{\\Delta x\\,\\sqrt{S_k}}\\ \\text{(at the guess } z_k\\text{)}
  \\end{gathered}`;
  const num = `z_{${k}} = \\frac{\\tfrac{A}{\\Delta t} z^{n} + q + K_{${k - 1}}\\,z_d}{\\tfrac{A}{\\Delta t} + K_{${k - 1}}} = \\frac{${fxt(a, 1)}\\times ${Z0} + ${QIN} + ${tc(COL.c, fxt(cur.K, 1))}\\times ${ZD}}{${fxt(a, 1)} + ${tc(COL.c, fxt(cur.K, 1))}} = ${fxt(cur.zNext, 3)}\\ \\text{m}`;

  return (
    <WidgetFrame title="Straighten the curve, then iterate" idea="The implicit step needs the new level z where the water kept in the cell balances inflow minus outflow. The outflow curve is bent, so MRRpy replaces it by a straight line through the current guess, solves, and repeats.">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto" role="img"
        aria-label={`Iteration ${k} of ${its.length}: guess ${fx(cur.z, 3)} m, next ${fx(cur.zNext, 3)} m; the answer is ${fx(exact, 3)} m.`}>
        {[0, 100, 200, 300, 400].map((q) => (
          <g key={q}>
            <line x1={L} x2={W - R} y1={sy(q)} y2={sy(q)} stroke="#E2E8F0" />
            <text x={L - 6} y={sy(q) + 4} textAnchor="end" fontSize="10.5" fill={COL.soft}>{q}</text>
          </g>
        ))}
        {Array.from({ length: Math.floor(z1 * 2) + 1 }, (_, j) => j / 2).filter((z) => z >= z0).map((z) => (
          <text key={z} x={sx(z)} y={H - Bm + 15} textAnchor="middle" fontSize="10.5" fill={COL.soft}>{z} m</text>
        ))}
        <line x1={L} x2={W - R} y1={H - Bm} y2={H - Bm} stroke={COL.soft} />
        <line x1={L} x2={L} y1={T} y2={H - Bm} stroke={COL.soft} />
        <text x={(L + W - R) / 2} y={H - 6} textAnchor="middle" fontSize="11" fill={COL.ink}>new water level in the cell, z</text>
        <text x={12} y={(T + H - Bm) / 2} transform={`rotate(-90 12 ${(T + H - Bm) / 2})`} textAnchor="middle" fontSize="11" fill={COL.ink}>discharge (m³/s)</text>
        {/* downstream level and start level */}
        <line x1={sx(ZD)} x2={sx(ZD)} y1={T} y2={H - Bm} stroke={COL.soft} strokeDasharray="2 3" />
        <text x={sx(ZD) + 4} y={T + 10} fontSize="10.5" fill={COL.soft}>z_d (downstream)</text>
        <line x1={sx(Z0)} x2={sx(Z0)} y1={T + 20} y2={H - Bm} stroke={COL.soft} strokeDasharray="2 3" />
        <text x={sx(Z0) + 4} y={T + 30} fontSize="10.5" fill={COL.soft}>zⁿ (start of step)</text>
        {/* outflow curve and the balance line */}
        <path d={curve} fill="none" stroke={COL.outflow} strokeWidth={3} />
        <text x={sx(z1) - 4} y={clipY(Qcurve(z1)) + 16} textAnchor="end" fontSize="12" fontWeight="700" fill={COL.outflow}>outflow Q(z), Manning</text>
        <line x1={sx(zN0)} y1={sy(need(zN0))} x2={sx(zN1)} y2={sy(need(zN1))} stroke={COL.water} strokeWidth={3} />
        <text x={sx(zN0) + 6} y={sy(need(zN0)) - 8} fontSize="12" fontWeight="700" fill={COL.water}>inflow minus water kept</text>
        {/* Picard lines */}
        {its.slice(0, k).map((it, j) => {
          const zEnd = z1;
          const op = j === k - 1 ? 1 : 0.35;
          return (
            <g key={j} opacity={op}>
              <line x1={sx(ZD)} y1={sy(0)} x2={sx(zEnd)} y2={clipY(it.K * (zEnd - ZD))} stroke={COL.c} strokeWidth={2} strokeDasharray="6 4" />
              <circle cx={sx(it.z)} cy={H - Bm} r={4} fill={COL.c} />
              <line x1={sx(it.zNext)} x2={sx(it.zNext)} y1={sy(it.K * (it.zNext - ZD))} y2={H - Bm} stroke={COL.c} strokeWidth={1} />
              <circle cx={sx(it.zNext)} cy={sy(it.K * (it.zNext - ZD))} r={4.5} fill="#fff" stroke={COL.c} strokeWidth={2} />
            </g>
          );
        })}
        <text x={sx(cur.zNext) + 6} y={sy(cur.K * (cur.zNext - ZD)) + 18} fontSize="11.5" fontWeight="700" fill={COL.c}>z{k} = {fx(cur.zNext, 3)}</text>
        {/* the answer */}
        <circle cx={sx(exact)} cy={sy(Qcurve(exact))} r={6} fill="none" stroke={COL.good} strokeWidth={2.5} />
        <text x={sx(exact) - 8} y={sy(Qcurve(exact)) - 10} textAnchor="end" fontSize="11.5" fontWeight="700" fill={COL.good}>answer {fx(exact, 3)} m</text>
        {/* explicit */}
        {showExp === 'yes' && (
          <g>
            <line x1={sx(Z0)} x2={sx(Math.min(zExplicit, z1))} y1={sy(Qcurve(Z0))} y2={sy(Qcurve(Z0))} stroke={COL.bad} strokeWidth={2} strokeDasharray="3 3" />
            <circle cx={sx(Math.min(zExplicit, z1)) - (zExplicit > z1 ? 6 : 0)} cy={sy(Qcurve(Z0))} r={5} fill={COL.bad} />
            <text x={sx(Math.min(zExplicit, z1)) - 10} y={sy(Qcurve(Z0)) - 8} textAnchor="end" fontSize="11.5" fontWeight="700" fill={COL.bad}>
              explicit: {fx(zExplicit, 2)} m{zExplicit > z1 ? ' (off the chart)' : ''}
            </text>
          </g>
        )}
      </svg>
      <div className="flex flex-wrap items-center gap-2">
        <Btn primary onClick={() => setShown((s) => Math.min(s + 1, its.length))} disabled={k >= its.length}>Next iteration</Btn>
        <Btn onClick={() => setShown(its.length)}>Run to the end</Btn>
        <Btn onClick={() => setShown(1)}>Reset</Btn>
        <span className="text-[12.5px] text-slate-600">
          iteration {k} of {its.length} · the guess moved {cur.res >= 0.01 ? `${fx(cur.res, 3)} m` : `${fx(cur.res * 1000, 3)} mm`}{cur.res < TOL ? ' (under 0.1 mm: done)' : ''}
        </span>
      </div>
      <div className="grid sm:grid-cols-3 gap-4 mt-2 items-end">
        <Slider label="Time step Δt" value={logDt} min={1} max={Math.log10(3600)} step={0.01} display={`${dt} s`} onChange={(v) => { setLogDt(v); setShown(1); }} />
        <Toggle label="Under-relaxation (0.7)" value={relaxOn} onChange={(v) => { setRelaxOn(v); setShown(1); }} options={[{ value: 'yes', label: 'On (MRRpy)' }, { value: 'no', label: 'Off' }]} />
        <Toggle label="Compare" value={showExp} onChange={setShowExp} options={[{ value: 'no', label: 'Implicit only' }, { value: 'yes', label: 'Show the explicit step' }]} />
      </div>
      <EqCard sym={sym} num={num}
        note={<>Each dashed line runs from the downstream level through the bent curve at the current guess. Where it crosses the blue line is the next guess. MRRpy stops when the guess moves less than IMPLICIT_TOL = 0.1 mm, or after IMPLICIT_MAX_ITERS = 8 tries.</>} />
      <LookFor items={[
        <>The answer is where the orange curve meets the blue line. Every guess is found with a straight line, so it is one simple division.</>,
        <>Longer steps flatten the blue line: the answer moves toward &quot;outflow = inflow&quot;, and the guesses still close in.</>,
        <>Show the explicit step at Δt = 600 s: it uses today&apos;s small outflow for the whole step and lands metres too high.</>,
      ]} />
    </WidgetFrame>
  );
}
