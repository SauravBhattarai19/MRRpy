'use client';

// 4.3 — Water speed u is the slope of the line from the origin (Q/A); wave speed c is the
// slope of the curve itself (dQ/dA). The animation below shows the wave leaving the water behind.

import React, { useState } from 'react';
import { WidgetFrame, Slider, LookFor } from '../flood/ui';
import { COL, EqCard, tc, fx, fxt, Btn, useTicker } from './kit';
import { manningDischarge } from '@/lib/routing/route';

const S0 = 0.001, N = 0.035;

export default function CelerityWidget() {
  const [B, setB] = useState(30);
  const [h, setH] = useState(2);
  const [t, setT] = useState(0);
  const [running, setRunning] = useState(true);

  const QA = (hh: number) => manningDischarge(hh, S0, N, B, true, 250);
  const { Q, A } = QA(h);
  const u = Q / A;
  const dh = 1e-4;
  const c = (QA(h + dh).Q - QA(h - dh).Q) / (QA(h + dh).A - QA(h - dh).A);

  // Q–A plot
  const W = 640, H = 250, L = 52, Bm = 36, T = 12, R = 16;
  const hMax = 5;
  const AMax = B * hMax, QMax = QA(hMax).Q * 1.05;
  const px = (a: number) => L + (a / AMax) * (W - L - R);
  const py = (q: number) => H - Bm - (q / QMax) * (H - Bm - T);
  const curve = Array.from({ length: 81 }, (_, k) => {
    const r = QA((k / 80) * hMax);
    return `${px(r.A).toFixed(1)},${py(r.Q).toFixed(1)}`;
  }).join(' ');
  const tanA0 = Math.max(0, A - 0.35 * AMax), tanA1 = Math.min(AMax, A + 0.35 * AMax);

  // animation: a small hump riding on the river, and a leaf on the water
  const span = 4000;                                     // metres shown
  const lap = span / c;                                  // seconds for the wave to cross
  const speedUp = lap / 7;                               // the wave crosses in 7 s of screen time
  useTicker(running, (s) => setT((x) => (x + s * speedUp) % (lap * 1.08)));
  const xWave = 300 + c * t, xLeaf = 300 + u * t;
  const AW = 640, AH = 120, aL = 20, aR = 20, yBed = 92, depthPx = 34;
  const ax = (m: number) => aL + (m / (span + 600)) * (AW - aL - aR);
  const surf = Array.from({ length: 161 }, (_, k) => {
    const m = (k / 160) * (span + 600);
    const bump = 12 * Math.exp(-(((m - xWave) / 260) ** 2));
    return `${ax(m).toFixed(1)},${(yBed - depthPx - bump).toFixed(1)}`;
  }).join(' ');

  const sym = `${tc(COL.u, 'u')} = \\frac{${tc(COL.outflow, 'Q')}}{${tc(COL.water, 'A')}}\\ \\ (\\text{line from }0),\\qquad ${tc(COL.c, 'c')} = \\frac{d${tc(COL.outflow, 'Q')}}{d${tc(COL.water, 'A')}}\\ \\ (\\text{the curve itself})\\ \\xrightarrow{\\ \\text{wide channel}\\ }\\ \\tfrac53\\,${tc(COL.u, 'u')}`;
  const num = `${tc(COL.u, fxt(u, 2))} = \\frac{${tc(COL.outflow, fxt(Q, 1))}}{${tc(COL.water, fxt(A, 1))}}\\ \\text{m/s},\\qquad ${tc(COL.c, fxt(c, 2))}\\ \\text{m/s} = ${fxt(c / u, 2)}\\times ${tc(COL.u, 'u')}`;

  return (
    <WidgetFrame title="Two speeds: the water and the wave" idea="A flood wave is not the water itself. Its speed is the steepness of the curve, and that is faster than the water.">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto" role="img"
        aria-label={`Discharge against flow area. Water speed ${fx(u, 2)} m/s is the slope of the line from the origin; wave speed ${fx(c, 2)} m/s is the slope of the curve.`}>
        <line x1={L} x2={W - R} y1={H - Bm} y2={H - Bm} stroke={COL.soft} />
        <line x1={L} x2={L} y1={T} y2={H - Bm} stroke={COL.soft} />
        <text x={(L + W) / 2} y={H - 8} textAnchor="middle" fontSize="11" fill={COL.ink}>water in the channel: flow area A (m²)</text>
        <text x={14} y={(H - Bm) / 2} textAnchor="middle" fontSize="11" fill={COL.ink} transform={`rotate(-90 14 ${(H - Bm) / 2})`}>discharge Q (m³/s)</text>
        <polyline points={curve} fill="none" stroke={COL.outflow} strokeWidth={2.5} />
        {/* secant: u */}
        <line x1={px(0)} y1={py(0)} x2={px(A)} y2={py(Q)} stroke={COL.u} strokeWidth={3} />
        <text x={px(A * 0.5) - 6} y={py(Q * 0.5) - 10} textAnchor="end" fontSize="12.5" fontWeight="700" fill={COL.u}>u = Q/A = {fx(u, 2)} m/s</text>
        {/* tangent: c */}
        <line x1={px(tanA0)} y1={py(Q + c * (tanA0 - A))} x2={px(tanA1)} y2={py(Q + c * (tanA1 - A))} stroke={COL.c} strokeWidth={2.5} strokeDasharray="7 4" />
        <text x={px(tanA1) - 4} y={Math.max(T + 12, py(Q + c * (tanA1 - A)) - 6)} textAnchor="end" fontSize="12.5" fontWeight="700" fill={COL.c}>c = dQ/dA = {fx(c, 2)} m/s</text>
        <circle cx={px(A)} cy={py(Q)} r={6} fill="#fff" stroke={COL.outflow} strokeWidth={3} />
      </svg>

      <svg viewBox={`0 0 ${AW} ${AH}`} className="w-full h-auto mt-1" role="img"
        aria-label={`Animation: after ${fx(t / 60, 0)} minutes the wave has gone ${fx(c * t / 1000, 2)} km and a leaf on the water ${fx(u * t / 1000, 2)} km.`}>
        <rect x={aL} y={yBed} width={AW - aL - aR} height={8} fill={COL.bedFill} />
        <line x1={aL} x2={AW - aR} y1={yBed} y2={yBed} stroke={COL.bed} strokeWidth={2} />
        <polygon points={`${ax(0)},${yBed} ${surf} ${ax(span + 600)},${yBed}`} fill={COL.waterFill} />
        <polyline points={surf} fill="none" stroke={COL.water} strokeWidth={2} />
        <line x1={ax(300)} x2={ax(300)} y1={30} y2={yBed + 8} stroke={COL.soft} strokeDasharray="3 3" />
        <text x={ax(300) - 4} y={yBed + 20} textAnchor="end" fontSize="10.5" fill={COL.soft}>start</text>
        <g transform={`translate(${ax(xLeaf)}, ${yBed - depthPx - 12 * Math.exp(-(((xLeaf - xWave) / 260) ** 2)) - 3})`}>
          <ellipse rx={7} ry={3.5} fill={COL.u} stroke="#8a5a00" />
        </g>
        <text x={Math.max(ax(xLeaf), 110)} y={yBed + 22} textAnchor="middle" fontSize="11.5" fontWeight="700" fill={COL.u}>leaf (water): {fx(u * t / 1000, 2)} km</text>
        <text x={Math.max(ax(xWave), 110)} y={yBed - depthPx - 20} textAnchor="middle" fontSize="11.5" fontWeight="700" fill={COL.c}>wave crest: {fx(c * t / 1000, 2)} km</text>
      </svg>

      <div className="grid sm:grid-cols-3 gap-4 mt-2 items-end">
        <Slider label="Depth h (how much water)" value={h} min={0.2} max={5} step={0.05} display={`${h.toFixed(2)} m`} onChange={setH} />
        <Slider label="Channel width B" value={B} min={4} max={200} step={1} display={`${B} m`} onChange={setB}
          hint="wide (B ≫ h): c → 5/3 u" />
        <div className="flex gap-2">
          <Btn onClick={() => setRunning((r) => !r)}>{running ? 'Pause' : 'Play'}</Btn>
          <Btn onClick={() => setT(0)}>Restart</Btn>
        </div>
      </div>

      <EqCard sym={sym} num={num}
        note={<>Why the curve? Pour in a thin extra layer of water, Δ<i>A</i>. The flow grows by Δ<i>Q</i>, and that extra flow is what travels down the river, at Δ<i>Q</i>/Δ<i>A</i>.</>} />
      <LookFor items={[
        <>The dashed tangent is steeper than the solid line: the wave always outruns the water.</>,
        <>Make the channel very wide: c/u climbs to 5/3 = 1.67. Narrow channels sit lower.</>,
        <>Both speeds grow with depth, so a big flood travels faster than a small one.</>,
      ]} />
    </WidgetFrame>
  );
}
