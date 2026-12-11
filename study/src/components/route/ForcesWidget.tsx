'use client';

// 5.1 — The forces on a slab of river water, and which of them each scheme listens to.
// The momentum equation is drawn as arrows; dropped terms fade in the picture and the formula.

import React, { useState } from 'react';
import { WidgetFrame, Toggle, LookFor } from '../flood/ui';
import { COL, EqCard, Tex } from './kit';

type Mode = 'kinematic' | 'diffusive';
const GREY = '#C4CAD3';

export default function ForcesWidget() {
  const [mode, setMode] = useState<Mode>('kinematic');
  const keepP = mode === 'diffusive';
  const W = 640, H = 205;
  // a sloping bed, deeper water upstream (left) than downstream
  const bed = (x: number) => 150 + (x - 40) * (40 / 580);
  const wl = (x: number) => 40 + (x - 40) * (100 / 580);
  const mid = (x: number) => (bed(x) + wl(x)) / 2;
  const xa = 200, xb = 440;
  const col = (on: boolean, c: string) => (on ? c : GREY);
  const t = (on: boolean, s: string, c: string) => (on ? `\\textcolor{${c}}{${s}}` : `\\textcolor{${GREY}}{\\cancel{${s}}}`);
  const sym = `${t(false, '\\tfrac{1}{g}\\tfrac{\\partial u}{\\partial t} + \\tfrac{u}{g}\\tfrac{\\partial u}{\\partial x}', COL.ink)} + ${t(keepP, '\\tfrac{\\partial h}{\\partial x}', COL.water)} = ${t(true, 'S_0', COL.bed)} - ${t(true, 'S_f', COL.ink)}`;
  const result = keepP
    ? `S_f = \\textcolor{${COL.bed}}{S_0} - \\textcolor{${COL.water}}{\\tfrac{\\partial h}{\\partial x}} = \\text{slope of the water surface}`
    : `S_f = \\textcolor{${COL.bed}}{S_0} = \\text{slope of the bed}`;

  return (
    <WidgetFrame title="Which forces does each scheme listen to?" idea="Four forces act on the water in a reach. The kinematic wave keeps two. The diffusion wave keeps three.">
      <Toggle label="Scheme" value={mode} onChange={(v) => setMode(v as Mode)}
        options={[{ value: 'kinematic', label: 'Kinematic (Ch 4)' }, { value: 'diffusive', label: 'Diffusion wave (Ch 5–6)' }]} />
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto mt-2" role="img"
        aria-label={`A slab of water on a sloping bed. Gravity pulls it downhill and bed friction holds it back. ${keepP ? 'The pressure of the deeper water upstream pushes it too.' : 'The kinematic wave ignores the push of the deeper water upstream.'} Inertia is ignored by both.`}>
        <defs>
          <marker id="fa" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M0,0 L10,5 L0,10 z" fill="context-stroke" />
          </marker>
        </defs>
        <polygon points={`40,${bed(40)} 620,${bed(620)} 620,${H} 40,${H}`} fill={COL.bedFill} />
        <line x1={40} y1={bed(40)} x2={620} y2={bed(620)} stroke={COL.bed} strokeWidth={3} />
        <polygon points={`40,${wl(40)} 620,${wl(620)} 620,${bed(620)} 40,${bed(40)}`} fill={COL.waterFill} opacity={0.55} />
        <line x1={40} y1={wl(40)} x2={620} y2={wl(620)} stroke={COL.water} strokeWidth={2} />
        {/* the slab */}
        <polygon points={`${xa},${wl(xa)} ${xb},${wl(xb)} ${xb},${bed(xb)} ${xa},${bed(xa)}`} fill={COL.waterFill} stroke={COL.water} strokeWidth={2} />
        <text x={320} y={wl(320) + 18} textAnchor="middle" fontSize="12" fill={COL.water} fontWeight="600">a slab of river water</text>
        {/* gravity, along the bed, through the middle of the slab */}
        <line x1={280} y1={bed(280) - 28} x2={385} y2={bed(385) - 28} stroke={COL.bed} strokeWidth={4} markerEnd="url(#fa)" />
        <text x={330} y={bed(330) - 38} textAnchor="middle" fontSize="12" fontWeight="700" fill={COL.bed}>gravity, S₀</text>
        {/* friction, against the flow, at the bed */}
        <line x1={335} y1={bed(335) - 7} x2={232} y2={bed(232) - 7} stroke={COL.ink} strokeWidth={4} markerEnd="url(#fa)" />
        <text x={232} y={bed(232) + 19} fontSize="12" fontWeight="700" fill={COL.ink}>bed friction, S_f</text>
        {/* pressure: the deeper water upstream pushes harder than the shallower water downstream */}
        <line x1={128} y1={mid(xa)} x2={xa - 5} y2={mid(xa)} stroke={col(keepP, COL.water)} strokeWidth={6} markerEnd="url(#fa)" />
        <line x1={xb + 52} y1={mid(xb)} x2={xb + 5} y2={mid(xb)} stroke={col(keepP, COL.water)} strokeWidth={3} markerEnd="url(#fa)" />
        <text x={56} y={30} fontSize="12" fontWeight="700" fill={col(keepP, COL.water)}>push of the deeper water, ∂h/∂x{keepP ? '' : ' (ignored)'}</text>
        {/* inertia */}
        <line x1={470} y1={wl(470) - 18} x2={565} y2={wl(565) - 18} stroke={GREY} strokeWidth={3} strokeDasharray="6 4" markerEnd="url(#fa)" />
        <text x={624} y={66} textAnchor="end" fontSize="12" fontWeight="700" fill={GREY}>speeding up or slowing down (inertia): ignored by both</text>
      </svg>
      <EqCard label="Momentum, per unit weight" sym={sym} numLabel="What is left" num={result} />
      <p className="mt-2 text-[13px] text-slate-600">
        <Tex tex="S_f" /> is the friction slope: Manning&apos;s equation turned around, <Tex tex={'Q = \\tfrac1n A R^{2/3} S_f^{1/2}'} />.
        The kinematic wave feeds it the bed slope. The diffusion wave feeds it the slope of the water surface, so a deep pool downstream slows the water above it.
      </p>
      <LookFor items={[
        <>Kinematic: two arrows. Water flows as if the bed alone decided, whatever lies downstream.</>,
        <>Diffusion wave: the push of the water itself joins in. That single term brings backwater and spreading.</>,
        <>Inertia matters for fast, sudden waves such as dam breaks. For floods in most rivers it is small.</>,
      ]} />
    </WidgetFrame>
  );
}
