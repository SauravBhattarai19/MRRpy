'use client';

// 4.2 — How fast does a bucket drain? Manning's equation, factor by factor, with
// "double it" experiments that reveal each exponent.

import React, { useState } from 'react';
import { WidgetFrame, Slider, LookFor } from '../flood/ui';
import { COL, EqCard, tc, fx, fxt, Tex } from './kit';
import { manningDischarge } from '@/lib/routing/route';

const Qof = (h: number, B: number, n: number, S: number) => manningDischarge(h, S, n, B, true, 250).Q;

export default function ManningWidget() {
  const [h, setH] = useState(2.0);
  const [B, setB] = useState(30);
  const [n, setN] = useState(0.035);
  const [lgS, setLgS] = useState(-3);       // log10 of the bed slope
  const S = 10 ** lgS;

  const A = B * h, P = B + 2 * h, R = A / P;
  const Q = Qof(h, B, n, S);

  // cross-section picture (depths stretched so a 30 m wide, 2 m deep river is readable)
  const W = 330, H = 220;
  const cw = 70 + 1.9 * B, x0 = (W - cw) / 2 - 6, yb = 176, hpx = 130 / 6.5;
  const wallTop = yb - 6.4 * hpx;
  const yw = yb - h * hpx;
  const bumps = Math.round(4 + n * 200);
  const amp = Math.min(6, n * 90);
  let bed = `M${x0} ${yb}`;
  for (let k = 1; k <= bumps; k++) bed += ` L${x0 + (k - 0.5) * cw / bumps} ${yb + amp} L${x0 + k * cw / bumps} ${yb}`;

  // rating curve
  const RW = 300, RH = 220, L = 44, Bm = 34, T = 12;
  const hMax = 6;
  const QMax = Qof(hMax, B, n, S) * 1.05;
  const px = (q: number) => L + (q / QMax) * (RW - L - 10);
  const py = (hh: number) => RH - Bm - (hh / hMax) * (RH - Bm - T);
  const curve = Array.from({ length: 61 }, (_, k) => {
    const hh = (k / 60) * hMax;
    return `${px(Qof(hh, B, n, S)).toFixed(1)},${py(hh).toFixed(1)}`;
  }).join(' ');
  const dragH = (e: React.PointerEvent<SVGSVGElement>) => {
    if (e.type === 'pointermove' && e.buttons !== 1) return;
    const r = e.currentTarget.getBoundingClientRect();
    const y = ((e.clientY - r.top) / r.height) * RH;
    setH(Math.round(Math.min(hMax, Math.max(0.1, ((RH - Bm - y) / (RH - Bm - T)) * hMax)) * 20) / 20);
  };

  const times = (f: (x: { h: number; B: number; n: number; S: number }) => number) =>
    f({ h, B, n, S }) / Q;
  const tests = [
    { what: 'Double the depth h', k: times((p) => Qof(2 * p.h, p.B, p.n, p.S)), wide: 2 ** (5 / 3), why: '2^{5/3}' },
    { what: 'Double the slope S₀', k: times((p) => Qof(p.h, p.B, p.n, 2 * p.S)), wide: Math.SQRT2, why: '2^{1/2}' },
    { what: 'Double the roughness n', k: times((p) => Qof(p.h, p.B, 2 * p.n, p.S)), wide: 0.5, why: '2^{-1}' },
    { what: 'Double the width B', k: times((p) => Qof(p.h, 2 * p.B, p.n, p.S)), wide: 2, why: '2^{1}' },
  ];

  const sym = `${tc(COL.outflow, 'Q')} = \\frac{1}{n}\\;${tc(COL.water, 'A')}\\;${tc(COL.water, 'R')}^{2/3}\\;${tc(COL.bed, 'S_0')}^{1/2},\\qquad ${tc(COL.water, 'R')} = \\frac{${tc(COL.water, 'A')}}{P}`;
  const num = `${tc(COL.outflow, fxt(Q, 1))} = \\frac{1}{${fxt(n, 3)}}\\times ${tc(COL.water, fxt(A, 1))}\\times ${tc(COL.water, fxt(R, 2))}^{2/3}\\times ${tc(COL.bed, fxt(S, 4))}^{1/2}\\ \\ \\text{m}^3/\\text{s}`;

  return (
    <WidgetFrame title="How fast does the water leave? Manning's equation"
      idea="More water, a steeper bed or a smoother channel lets more of it leave each second. Drag the water level on the curve.">
      <div className="grid md:grid-cols-2 gap-4 items-start">
        <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto" role="img"
          aria-label={`Channel cross-section: width ${B} m, water depth ${h} m, flow area ${fx(A, 1)} square metres, wetted perimeter ${fx(P, 1)} m.`}>
          <text x={W / 2} y={14} textAnchor="middle" fontSize="11" fill={COL.soft}>looking downstream (depths stretched)</text>
          <rect x={x0} y={yw} width={cw} height={yb - yw} fill={COL.waterFill} />
          <line x1={x0} x2={x0 + cw} y1={yw} y2={yw} stroke={COL.water} strokeWidth={2} />
          <text x={W / 2 - 10} y={Math.max(yw + 15, (yw + yb) / 2 + 4)} textAnchor="middle" fontSize="13" fontWeight="700" fill={COL.water}>A = {fx(A, 1)} m²</text>
          {/* wetted perimeter */}
          <path d={`M${x0} ${yw} L${x0} ${yb} L${x0 + cw} ${yb} L${x0 + cw} ${yw}`} fill="none" stroke={COL.ink} strokeWidth={5} strokeOpacity={0.25} />
          <path d={`M${x0} ${wallTop} L${x0} ${yb} M${x0 + cw} ${yb} L${x0 + cw} ${wallTop}`} stroke={COL.bed} strokeWidth={3} />
          <path d={bed} fill="none" stroke={COL.bed} strokeWidth={2.5} />
          <line x1={x0 + cw - 14} x2={x0 + cw - 14} y1={yw} y2={yb} stroke={COL.ink} />
          <text x={x0 + cw - 18} y={yw - 5} textAnchor="end" fontSize="11" fill={COL.ink}>h = {fx(h, 2)} m</text>
          <text x={W / 2} y={yb + 22} textAnchor="middle" fontSize="11" fill={COL.ink}>B = {B} m · wetted wall P = B + 2h = {fx(P, 1)} m (grey)</text>
          <text x={x0 + 4} y={wallTop - 4} fontSize="11" fill={COL.soft}>bumps: roughness n = {n.toFixed(3)}</text>
        </svg>

        <svg viewBox={`0 0 ${RW} ${RH}`} className="w-full h-auto select-none" role="img"
          aria-label={`Rating curve: discharge against depth. At ${h} m the channel carries ${fx(Q, 1)} cubic metres per second.`}
          onPointerDown={dragH} onPointerMove={dragH} style={{ cursor: 'ns-resize', touchAction: 'none' }}>
          <line x1={L} x2={RW - 10} y1={RH - Bm} y2={RH - Bm} stroke={COL.soft} />
          <line x1={L} x2={L} y1={T} y2={RH - Bm} stroke={COL.soft} />
          {[0, 2, 4, 6].map((v) => (
            <text key={v} x={L - 6} y={py(v) + 4} textAnchor="end" fontSize="10.5" fill={COL.soft}>{v}</text>
          ))}
          <text x={12} y={(RH - Bm) / 2} fontSize="11" fill={COL.ink} transform={`rotate(-90 12 ${(RH - Bm) / 2})`} textAnchor="middle">depth h (m)</text>
          <text x={(L + RW) / 2} y={RH - 8} textAnchor="middle" fontSize="11" fill={COL.ink}>discharge Q (m³/s) — drag the dot</text>
          <polyline points={curve} fill="none" stroke={COL.outflow} strokeWidth={2.5} />
          <line x1={L} x2={px(Q)} y1={py(h)} y2={py(h)} stroke={COL.water} strokeDasharray="3 3" />
          <line x1={px(Q)} x2={px(Q)} y1={py(h)} y2={RH - Bm} stroke={COL.outflow} strokeDasharray="3 3" />
          <circle cx={px(Q)} cy={py(h)} r={7} fill="#fff" stroke={COL.outflow} strokeWidth={3} />
          <text x={px(Q) + (px(Q) > RW - 90 ? -10 : 10)} y={py(h) + (px(Q) > RW - 90 ? -10 : 22)} textAnchor={px(Q) > RW - 90 ? 'end' : 'start'} fontSize="12" fontWeight="700" fill={COL.outflow}>Q = {fx(Q, 1)}</text>
        </svg>
      </div>

      <div className="grid sm:grid-cols-4 gap-4 mt-3">
        <Slider label="Depth h" value={h} min={0.1} max={6} step={0.05} display={`${h.toFixed(2)} m`} onChange={setH} />
        <Slider label="Width B" value={B} min={5} max={100} step={1} display={`${B} m`} onChange={setB} />
        <Slider label="Roughness n" value={n} min={0.02} max={0.1} step={0.001} display={n.toFixed(3)} onChange={setN}
          hint="0.03 clean channel, 0.1 brush" />
        <Slider label="Bed slope S₀" value={lgS} min={-4} max={-1.3} step={0.05} display={S.toFixed(4)} onChange={setLgS}
          hint={`a drop of ${fx(S * 1000, 2)} m per km`} />
      </div>

      <EqCard sym={sym} num={num} />

      <div className="mt-4 overflow-x-auto">
        <table className="w-full text-[13px] border-collapse">
          <caption className="text-left text-[12px] font-semibold text-slate-600 pb-1">Find the exponents by experiment: double one thing, keep the rest</caption>
          <thead><tr className="bg-slate-100 text-slate-600">
            <th className="text-left px-2 py-1">Change</th><th className="text-right px-2 py-1">Q is multiplied by</th>
            <th className="text-right px-2 py-1">Very wide channel (R ≈ h)</th>
          </tr></thead>
          <tbody>
            {tests.map((t) => (
              <tr key={t.what} className="border-t border-slate-200">
                <td className="px-2 py-1">{t.what}</td>
                <td className="px-2 py-1 text-right font-mono font-semibold">× {t.k.toFixed(2)}</td>
                <td className="px-2 py-1 text-right"><Tex tex={`${t.why} = ${t.wide.toFixed(2)}`} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <LookFor items={[
        <>Depth matters most: twice the water leaves more than three times as fast.</>,
        <>Narrow channel: the walls add friction (R &lt; h), so doubling the depth gives less than ×3.17.</>,
        <>This curve is the whole kinematic model: a cell&apos;s outflow depends only on its own depth.</>,
      ]} />
    </WidgetFrame>
  );
}
