'use client';

// 5.2 — Backwater: raise the water downstream and watch the two schemes' outflow.
// Kinematic: Manning on the bed slope, own depth. Diffusion wave (MRRpy's semi-implicit
// face flux): Manning on the water-surface slope, depth over the higher bed; it may reverse.

import React, { useState } from 'react';
import { WidgetFrame, Slider, LookFor } from '../flood/ui';
import { COL, EqCard, tc, fx, fxt } from './kit';
import { SCHEME_COL } from './river';
import { manningDischarge, faceConveyance } from '@/lib/routing/route';

const DX = 250, B = 30, N = 0.035, S0 = 0.0006;

export default function BackwaterWidget() {
  const [hi, setHi] = useState(2.0);
  const [hd, setHd] = useState(2.0);
  const zi = S0 * DX, zd = 0;                       // beds
  const wi = zi + hi, wd = zd + hd;                 // water surfaces
  const Sw = (wi - wd) / DX;
  const Qk = manningDischarge(hi, S0, N, B, true, DX).Q;
  const hFlow = Math.max(Math.max(wi, wd) - Math.max(zi, zd), 1e-6);
  const Cv = faceConveyance(hFlow, B, true, N, DX);
  const Qd = Math.sign(Sw) * Cv * Math.sqrt(Math.abs(Sw));

  // picture: two cells, heights stretched
  const W = 640, H = 230, xL = 60, xM = 320, xR = 580;
  const yz = (z: number) => 196 - z * 30;
  const qMax = 160;
  const bar = (q: number) => (Math.min(Math.abs(q), qMax) / qMax) * 210;

  const symK = `${tc(SCHEME_COL.kinematic, 'Q_\\text{kin}')} = \\tfrac1n A R^{2/3}\\,${tc(COL.bed, 'S_0')}^{1/2}`;
  const symD = `${tc(SCHEME_COL.diffusive_implicit, 'Q_\\text{diff}')} = \\tfrac1n A R^{2/3}\\,${tc(COL.water, 'S_w')}^{1/2},\\qquad ${tc(COL.water, 'S_w')} = \\frac{(z_i + h_i) - (z_d + h_d)}{\\Delta x}`;
  const num = `${tc(SCHEME_COL.kinematic, fxt(Qk, 1))}\\ \\text{(bed: } ${tc(COL.bed, fxt(S0, 4))}\\text{)},\\qquad ${tc(SCHEME_COL.diffusive_implicit, fxt(Qd, 1))}\\ \\text{m}^3/\\text{s}\\ \\text{(water surface: } ${tc(COL.water, fxt(Sw, 5))}\\text{)}`;

  return (
    <WidgetFrame title="Backwater: the river feels what lies downstream" idea="Raise the water in the lower cell, as a lake or a slow main river would. Only the diffusion wave notices.">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto" role="img"
        aria-label={`Upper cell water depth ${hi} m, lower cell ${hd} m. Kinematic outflow ${fx(Qk, 1)} m³/s; diffusion-wave outflow ${fx(Qd, 1)} m³/s.`}>
        {/* beds */}
        <polygon points={`${xL},${yz(zi)} ${xM},${yz(zi)} ${xM},${yz(zd)} ${xR},${yz(zd)} ${xR},${H} ${xL},${H}`} fill={COL.bedFill} />
        <polyline points={`${xL},${yz(zi)} ${xM},${yz(zi)} ${xM},${yz(zd)} ${xR},${yz(zd)}`} fill="none" stroke={COL.bed} strokeWidth={3} />
        {/* water */}
        <rect x={xL} y={yz(wi)} width={xM - xL} height={yz(zi) - yz(wi)} fill={COL.waterFill} />
        <rect x={xM} y={yz(wd)} width={xR - xM} height={yz(zd) - yz(wd)} fill={COL.waterFill} />
        <line x1={xL} x2={xM} y1={yz(wi)} y2={yz(wi)} stroke={COL.water} strokeWidth={2.5} />
        <line x1={xM} x2={xR} y1={yz(wd)} y2={yz(wd)} stroke={COL.water} strokeWidth={2.5} />
        {/* slopes between cell centres */}
        <line x1={(xL + xM) / 2} y1={yz(zi)} x2={(xM + xR) / 2} y2={yz(zd)} stroke={COL.bed} strokeWidth={2} strokeDasharray="5 3" />
        <line x1={(xL + xM) / 2} y1={yz(wi)} x2={(xM + xR) / 2} y2={yz(wd)} stroke={COL.water} strokeWidth={2} strokeDasharray="5 3" />
        <circle cx={(xL + xM) / 2} cy={yz(wi)} r={4} fill={COL.water} />
        <circle cx={(xM + xR) / 2} cy={yz(wd)} r={4} fill={COL.water} />
        <text x={(xL + xM) / 2} y={yz(wi) - 10} textAnchor="middle" fontSize="12" fill={COL.water} fontWeight="600">cell i: h = {fx(hi, 2)} m</text>
        <text x={(xM + xR) / 2} y={yz(wd) - 10} textAnchor="middle" fontSize="12" fill={COL.water} fontWeight="600">cell d: h = {fx(hd, 2)} m</text>
        <text x={xR - 4} y={yz(zd) + 18} textAnchor="end" fontSize="11" fill={COL.bed}>bed drops {fx(zi * 100, 0)} cm over {DX} m</text>
        {/* outflow bars */}
        {[{ q: Qk, c: SCHEME_COL.kinematic, lab: 'kinematic', y: 18 }, { q: Qd, c: SCHEME_COL.diffusive_implicit, lab: 'diffusion wave', y: 40 }].map((b) => (
          <g key={b.lab}>
            <text x={xM - 8} y={b.y + 11} textAnchor="end" fontSize="12" fill={b.c} fontWeight="700">{b.lab}: {fx(b.q, 1)} m³/s</text>
            <rect x={b.q >= 0 ? xM : xM - bar(b.q)} y={b.y} width={bar(b.q)} height={14} fill={b.c} opacity={0.85} />
            {b.q < -0.05 && <text x={xM - bar(b.q) - 4} y={b.y + 11} textAnchor="end" fontSize="11" fill={COL.bad} fontWeight="700">← flows back</text>}
          </g>
        ))}
        <line x1={xM} x2={xM} y1={14} y2={60} stroke={COL.ink} />
      </svg>
      <div className="grid sm:grid-cols-2 gap-4">
        <Slider label="Depth in the upper cell, h_i" value={hi} min={0.2} max={4} step={0.01} display={`${hi.toFixed(2)} m`} onChange={setHi} />
        <Slider label="Depth in the lower cell, h_d (raise it: a lake)" value={hd} min={0} max={4.5} step={0.01} display={`${hd.toFixed(2)} m`} onChange={setHd} />
      </div>
      <EqCard sym={`${symK}\\qquad ${symD}`} num={num}
        note={<>For the diffusion wave MRRpy uses the depth over the higher of the two beds for <i>A</i> and <i>R</i>, and lets <i>Q</i> change sign: water can flow back up a D8 link.</>} />
      <LookFor items={[
        <>Equal depths: both schemes agree, because then the water surface is parallel to the bed.</>,
        <>Raise h<sub>d</sub>: the kinematic outflow does not move. It never looks downstream.</>,
        <>Raise h<sub>d</sub> above h<sub>i</sub> + {fx(zi * 100, 0)} cm: the water surface tilts back and the diffusion wave sends water upstream.</>,
      ]} />
    </WidgetFrame>
  );
}
