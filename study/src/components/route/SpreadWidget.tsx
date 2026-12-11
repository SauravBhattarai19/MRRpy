'use client';

// 5.3 — The diffusion wave spreads: ∂Q/∂t + c ∂Q/∂x = D ∂²Q/∂x², D = Q/(2 B S0).
// A flood pulse slides at c (kinematic) and, with the extra term, spreads. The curvature
// arrows show where the term moves water: down at the crest, up on the flanks.

import React, { useState } from 'react';
import { WidgetFrame, Slider, Toggle, LookFor } from '../flood/ui';
import { COL, EqCard, Btn, tc, fx, fxt, useTicker } from './kit';
import { SCHEME_COL } from './river';

const B = 30, C = 2.0, QB = 20, QP = 200, SIG0 = 6000;     // width, wave speed, base, peak, start width [m]
const L = 120000, X0 = 20000;                               // river shown, start of the crest [m]

export default function SpreadWidget() {
  const [logS, setLogS] = useState(-3);                     // bed slope 10^logS
  const [t, setT] = useState(0);                            // seconds
  const [playing, setPlaying] = useState(false);
  const [arrows, setArrows] = useState<'on' | 'off'>('on');
  const S0 = 10 ** logS;
  const Qm = (QB + QP) / 2;
  const D = Qm / (2 * B * S0);                              // m²/s
  const T = (L - X0 - 15000) / C;                                 // full run
  useTicker(playing, (s) => setT((x) => {
    const nx = x + s * T / 8;
    if (nx >= T) { setPlaying(false); return T; }
    return nx;
  }));

  const sig = Math.sqrt(SIG0 * SIG0 + 2 * D * t);
  const x0 = X0 + C * t;
  const kin = (x: number) => QB + QP * Math.exp(-((x - x0) ** 2) / (2 * SIG0 * SIG0));
  const dif = (x: number) => QB + QP * (SIG0 / sig) * Math.exp(-((x - x0) ** 2) / (2 * sig * sig));
  const curv = (x: number) => { const s2 = sig * sig, a = QP * (SIG0 / sig); const u = x - x0; return a * Math.exp(-u * u / (2 * s2)) * (u * u / s2 - 1) / s2; };

  const W = 640, H = 250, Lp = 46, Rp = 14, Tp = 16, Bp = 34;
  const sx = (x: number) => Lp + (x / L) * (W - Lp - Rp);
  const sy = (q: number) => H - Bp - (q / (QB + QP + 30)) * (H - Bp - Tp);
  const xs = Array.from({ length: 321 }, (_, k) => (k / 320) * L);
  const path = (f: (x: number) => number) => xs.map((x, k) => `${k ? 'L' : 'M'}${sx(x).toFixed(1)} ${sy(f(x)).toFixed(1)}`).join(' ');
  const peakD = QB + QP * (SIG0 / sig);
  const arrowXs = Array.from({ length: 23 }, (_, k) => x0 + (k - 11) * sig * 0.33).filter((x) => x > 0 && x < L);

  const sym = `\\frac{\\partial Q}{\\partial t} + ${tc(COL.c, 'c')}\\,\\frac{\\partial Q}{\\partial x} = ${tc(SCHEME_COL.diffusive_implicit, 'D')}\\,${tc(COL.outflow, '\\frac{\\partial^2 Q}{\\partial x^2}')},\\qquad ${tc(SCHEME_COL.diffusive_implicit, 'D')} = \\frac{Q}{2\\,B\\,${tc(COL.bed, 'S_0')}}`;
  const num = `${tc(SCHEME_COL.diffusive_implicit, fxt(D, 0))}\\ \\text{m}^2/\\text{s} = \\frac{${fxt(Qm, 0)}}{2\\times ${B}\\times ${tc(COL.bed, fxt(S0, S0 < 1e-3 ? 5 : 4))}}`;

  return (
    <WidgetFrame title="The diffusion wave spreads the flood" idea="The kinematic wave slides the flood without changing its shape. Add the push of the water surface and the flood also spreads out, more on flatter beds.">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto" role="img"
        aria-label={`A flood pulse after ${fx(t / 3600, 1)} hours. Kinematic peak ${QB + QP} m³/s, diffusion-wave peak ${fx(peakD, 0)} m³/s on a bed slope of ${fx(S0, 5)}.`}>
        {[0, 100, 200].map((q) => (
          <g key={q}>
            <line x1={Lp} x2={W - Rp} y1={sy(q)} y2={sy(q)} stroke="#E2E8F0" />
            <text x={Lp - 6} y={sy(q) + 4} textAnchor="end" fontSize="11" fill={COL.soft}>{q}</text>
          </g>
        ))}
        {[0, 20, 40, 60, 80, 100, 120].map((km) => (
          <text key={km} x={sx(km * 1000)} y={H - Bp + 16} textAnchor={km === 120 ? 'end' : km === 0 ? 'start' : 'middle'} fontSize="11" fill={COL.soft}>{km} km</text>
        ))}
        <text x={14} y={(H - Bp + Tp) / 2} transform={`rotate(-90 14 ${(H - Bp + Tp) / 2})`} textAnchor="middle" fontSize="11" fill={COL.soft}>discharge Q (m³/s)</text>
        <path d={path(kin)} fill="none" stroke={SCHEME_COL.kinematic} strokeWidth={2} strokeDasharray="6 4" />
        <path d={path(dif)} fill="none" stroke={SCHEME_COL.diffusive_implicit} strokeWidth={3} />
        {arrows === 'on' && arrowXs.map((x, k) => {
          const a = curv(x) * D * 3600;              // ΔQ in one hour from the D·∂²Q/∂x² term
          const len = Math.max(-60, Math.min(60, a * (H - Bp - Tp) / (QB + QP + 30)));
          if (Math.abs(len) < 2) return null;
          const y = sy(dif(x));
          return <line key={k} x1={sx(x)} x2={sx(x)} y1={y} y2={y - len} stroke={COL.outflow} strokeWidth={2} markerEnd="url(#sp)" />;
        })}
        <defs>
          <marker id="sp" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
            <path d="M0,0 L10,5 L0,10 z" fill={COL.outflow} />
          </marker>
        </defs>
        <text x={W - Rp} y={Tp + 14} textAnchor="end" fontSize="12.5" fill={SCHEME_COL.kinematic} fontWeight="700">kinematic peak: {QB + QP} m³/s</text>
        <text x={W - Rp} y={Tp + 32} textAnchor="end" fontSize="12.5" fill={SCHEME_COL.diffusive_implicit} fontWeight="700">diffusion-wave peak: {fx(peakD, 0)} m³/s</text>
        <text x={W - Rp} y={Tp + 50} textAnchor="end" fontSize="11.5" fill={COL.soft}>after {fx(t / 3600, 1)} h · D = {fx(D, 0)} m²/s</text>
      </svg>
      <div className="flex flex-wrap items-center gap-3">
        <Btn primary onClick={() => { if (t >= T) setT(0); setPlaying((p) => !p); }}>{playing ? 'Pause' : 'Play'}</Btn>
        <Btn onClick={() => { setPlaying(false); setT(0); }}>Restart</Btn>
        <Toggle label="Arrows" value={arrows} onChange={setArrows} options={[{ value: 'on', label: 'Show the spreading term' }, { value: 'off', label: 'Hide' }]} />
      </div>
      <div className="grid sm:grid-cols-2 gap-4 mt-2">
        <Slider label="Time" value={t} min={0} max={T} step={60} display={`${fx(t / 3600, 1)} h`} onChange={(v) => { setPlaying(false); setT(v); }} />
        <Slider label="Bed slope S₀" value={logS} min={-4} max={-2} step={0.05} display={`${fx(S0, S0 < 1e-3 ? 5 : 4)} (${fx(S0 * 1000, 2)} m per km)`} onChange={setLogS} hint="left: flat plain · right: steep mountain river" />
      </div>
      <EqCard sym={sym} num={num}
        note={<>Orange arrows: the change the right-hand term makes in one hour. It lowers the crest, where the curve bends down, and lifts the flanks, where it bends up. No water is made or lost; it only moves sideways.</>} />
      <LookFor items={[
        <>Steep bed: <i>D</i> is small and the two curves stay together. The kinematic wave was good enough.</>,
        <>Flat bed: <i>D</i> grows and the peak sinks as the flood stretches. That is how a plain or a lake damps a flood.</>,
        <>The width grows as √(2<i>Dt</i>): spreading is fast at first and slows down.</>,
      ]} />
    </WidgetFrame>
  );
}
