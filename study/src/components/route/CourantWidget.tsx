'use client';

// 4.5 — How long may a step be? The Courant number as "cells crossed per step", the
// upwind update as a blend of two neighbours, and what happens when the blend overshoots.

import React, { useMemo, useState } from 'react';
import { WidgetFrame, Slider, LookFor, Unstable } from '../flood/ui';
import { COL, EqCard, Btn, tc, fx, fxt, useTicker } from './kit';

const C_WAVE = 3.0, DX = 250, NC = 40;
const init = () => Array.from({ length: NC }, (_, i) => (i >= 3 && i < 9 ? 100 : 20));

export default function CourantWidget() {
  const [dt, setDt] = useState(50);
  const C = (C_WAVE * dt) / DX;
  const [Q, setQ] = useState<number[]>(init);
  const [steps, setSteps] = useState(0);
  const [running, setRunning] = useState(false);
  const [acc, setAcc] = useState(0);

  const blown = Q.some((v) => !Number.isFinite(v) || Math.abs(v) > 1e5);
  const step = () => {
    setQ((q) => q.map((v, i) => (i === 0 ? 20 : C * q[i - 1] + (1 - C) * v)));
    setSteps((s) => s + 1);
  };
  useTicker(running && !blown, (s) => {
    const a = acc + s;
    if (a > 0.12) { step(); setAcc(0); } else setAcc(a);
  });
  const reset = () => { setQ(init()); setSteps(0); setRunning(false); };

  // A: the ruler
  const W = 640, rx = 30, cw = (W - 60) / 8;
  const front = rx + 2 * cw;
  const moved = Math.min(C * cw, W - 20 - front);

  // B: the blend, with the numbers of cells 8 and 9 of the row below (or a fixed pair)
  const up = 100, here = 20;
  const blend = C * up + (1 - C) * here;
  const bx0 = 120, bx1 = 520;
  const pos = (v: number) => bx0 + ((v - here) / (up - here)) * (bx1 - bx0);
  const over = C > 1;

  // C: the row
  const exactShift = (steps * C_WAVE * dt) / DX;          // cells moved by the true wave
  const exact = useMemo(() => Array.from({ length: NC }, (_, i) => (i - exactShift >= 3 && i - exactShift < 9 ? 100 : 20)), [exactShift]);
  const RH = 170, rL = 40, rR = 10, rT = 10, rB = 26;
  const yMax = 130, yMin = -20;
  const px = (i: number) => rL + ((i + 0.5) / NC) * (W - rL - rR);
  const py = (v: number) => rT + ((yMax - Math.max(yMin, Math.min(yMax, v))) / (yMax - yMin)) * (RH - rT - rB);
  const peak = Math.max(...Q.slice(1));

  const sym = `${tc(COL.outflow, 'Q_i^{\\,n+1}')} = ${tc(COL.grid, 'C')}\\,${tc(COL.inflow, 'Q_{i-1}^{\\,n}')} + (1-${tc(COL.grid, 'C')})\\,${tc(COL.outflow, 'Q_i^{\\,n}')},\\qquad ${tc(COL.grid, 'C')} = \\frac{${tc(COL.c, 'c')}\\,\\Delta t}{\\Delta x}`;
  const num = `${tc(COL.outflow, fxt(blend, 1))} = ${tc(COL.grid, fxt(C, 2))}\\times ${tc(COL.inflow, '100')} + (${fxt(1 - C, 2)})\\times ${tc(COL.outflow, '20')},\\qquad ${tc(COL.grid, fxt(C, 2))} = \\frac{${tc(COL.c, '3')}\\times ${fxt(dt, 0)}}{250}`;

  return (
    <WidgetFrame title="How long may one step be?" idea="In one step the wave moves c·Δt. The Courant number C says how many cells that is. Keep it at or below one.">
      <svg viewBox={`0 0 ${W} 92`} className="w-full h-auto" role="img"
        aria-label={`Ruler of cells ${DX} m long. In one step of ${dt} s the wave moves ${fx(C_WAVE * dt, 0)} m, which is ${fx(C, 2)} cells.`}>
        {Array.from({ length: 8 }, (_, k) => (
          <g key={k}>
            <rect x={rx + k * cw} y={40} width={cw} height={22} fill={k === 2 ? '#EEF6FC' : '#fff'} stroke={COL.grid} />
            <text x={rx + (k + 0.5) * cw} y={78} textAnchor="middle" fontSize="10" fill={COL.soft}>{k === 2 ? 'cell i−1' : k === 3 ? 'cell i' : ''}</text>
          </g>
        ))}
        <text x={rx + 4} y={34} fontSize="11" fill={COL.grid}>Δx = {DX} m per cell</text>
        <line x1={front} x2={front} y1={30} y2={66} stroke={COL.c} strokeWidth={2} />
        <line x1={front} x2={front + moved} y1={51} y2={51} stroke={over ? COL.bad : COL.c} strokeWidth={4} />
        <polygon points={`${front + moved},51 ${front + moved - 9},45 ${front + moved - 9},57`} fill={over ? COL.bad : COL.c} />
        <text x={front + moved / 2} y={22} textAnchor="middle" fontSize="12" fontWeight="700" fill={over ? COL.bad : COL.c}>
          c·Δt = {fx(C_WAVE * dt, 0)} m = {fx(C, 2)} cells {over ? '— it jumps past cell i' : ''}
        </text>
      </svg>

      <svg viewBox={`0 0 ${W} 96`} className="w-full h-auto mt-1" role="img"
        aria-label={`The new value of cell i is a blend: ${fx(C, 2)} of the upstream value 100 and ${fx(1 - C, 2)} of its own value 20, giving ${fx(blend, 1)}.`}>
        <line x1={40} x2={W - 30} y1={50} y2={50} stroke="#CBD5E1" strokeWidth={2} />
        <line x1={bx0} x2={bx1} y1={50} y2={50} stroke={COL.grid} strokeWidth={6} strokeLinecap="round" opacity={0.35} />
        <circle cx={bx0} cy={50} r={7} fill={COL.outflow} />
        <text x={bx0} y={78} textAnchor="middle" fontSize="11.5" fill={COL.outflow}>here now: 20</text>
        <circle cx={bx1} cy={50} r={7} fill={COL.inflow} />
        <text x={bx1} y={78} textAnchor="middle" fontSize="11.5" fill={COL.inflow}>upstream now: 100</text>
        <text x={(bx0 + bx1) / 2} y={20} textAnchor="middle" fontSize="11" fill={COL.soft}>a blend can only land on the grey bar…</text>
        <circle cx={Math.min(W - 34, pos(blend))} cy={50} r={9} fill="#fff" stroke={over ? COL.bad : COL.ink} strokeWidth={3} />
        <text x={Math.min(W - 40, pos(blend))} y={36} textAnchor="middle" fontSize="12" fontWeight="700" fill={over ? COL.bad : COL.ink}>
          new: {fx(blend, 1)}{over ? ' — overshoot' : ''}
        </text>
      </svg>

      <Slider label="Time step Δt (wave speed c = 3 m/s)" value={dt} min={5} max={150} step={1} display={`${dt} s  →  C = ${C.toFixed(2)}`}
        onChange={(v) => { setDt(v); reset(); }} />

      <svg viewBox={`0 0 ${W} ${RH}`} className="w-full h-auto mt-3" role="img"
        aria-label={`${NC} cells after ${steps} steps. Highest value ${fx(peak, 0)}; the exact wave keeps 100.`}>
        <line x1={rL} x2={W - rR} y1={py(0)} y2={py(0)} stroke="#E2E8F0" />
        {[0, 50, 100].map((v) => <text key={v} x={rL - 6} y={py(v) + 4} textAnchor="end" fontSize="10" fill={COL.soft}>{v}</text>)}
        <polyline fill="none" stroke={COL.c} strokeWidth={2} strokeDasharray="6 4" points={exact.map((v, i) => `${px(i)},${py(v)}`).join(' ')} />
        <polyline fill="none" stroke={COL.outflow} strokeWidth={2.5} points={Q.map((v, i) => `${px(i)},${py(v)}`).join(' ')} />
        {Q.map((v, i) => <circle key={i} cx={px(i)} cy={py(v)} r={2.2} fill={COL.outflow} />)}
        <text x={W - rR} y={RH - 6} textAnchor="end" fontSize="11" fill={COL.soft}>40 cells → downstream</text>
        <text x={rL + 4} y={RH - 6} fontSize="11" fill={COL.ink}>step {steps} · highest value {fx(peak, 0)} (the exact wave keeps 100)</text>
      </svg>
      <div className="flex flex-wrap gap-2 mt-1 items-center">
        <Btn primary onClick={() => setRunning((r) => !r)} disabled={blown}>{running ? 'Pause' : 'Run the row'}</Btn>
        <Btn onClick={step} disabled={blown}>One step</Btn>
        <Btn onClick={reset}>Reset</Btn>
        <span className="text-[12px] text-slate-500">dashed: the exact wave, which just slides · solid: the update rule</span>
      </div>
      {blown && <div className="mt-2"><Unstable msg={`with C = ${C.toFixed(2)} every step multiplies a zigzag by 1 − 2C = ${(1 - 2 * C).toFixed(2)}, so it flips sign and grows.`} /></div>}

      <EqCard sym={sym} num={num} />
      <LookFor items={[
        <>C ≤ 1: the new value is a weighted average of two neighbours, so it can never leave the range between them. That is why the scheme is stable.</>,
        <>C &gt; 1: the weight 1 − C turns negative and the point lands outside the bar. Run the row: a zigzag appears and grows.</>,
        <>C = 1 copies the upstream value exactly: the wave slides with no change. Below one it smears (§4.6).</>,
      ]} />
    </WidgetFrame>
  );
}
