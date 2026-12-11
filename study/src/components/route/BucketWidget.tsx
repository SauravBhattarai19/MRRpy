'use client';

// 4.1 — Every cell is a bucket: what comes in, minus what goes out, is what it keeps.

import React, { useState } from 'react';
import { WidgetFrame, Slider, LookFor } from '../flood/ui';
import { COL, EqCard, FlowArrow, Btn, tc, fx, fxt, useTicker } from './kit';

const AREA = 30 * 250;          // footprint of the river in one cell: B·Δx [m²]
const V_MAX = 30000;            // the bucket's rim in the picture [m³] (4 m deep)

export default function BucketWidget() {
  const [qin, setQin] = useState(40);
  const [q, setQ] = useState(5);
  const [qout, setQout] = useState(30);
  const [dt, setDt] = useState(60);
  const [V, setV] = useState(6000);
  const [running, setRunning] = useState(false);
  const [acc, setAcc] = useState(0);

  const outWanted = qout * dt;
  const outGiven = Math.min(outWanted, V);      // MRRpy's cap: no more than the bucket holds now
  const capped = outGiven < outWanted - 1e-9;

  const Vnext = V + (qin + q) * dt - outGiven;
  const step = () => setV((v) => v + (qin + q) * dt - Math.min(qout * dt, v));
  useTicker(running, (s) => {
    const a = acc + s;
    if (a > 0.45) { step(); setAcc(0); } else setAcc(a);
  });

  const h = V / AREA;
  // picture
  const W = 640, H = 222, bx = 250, bw = 140, by = 40, bh = 150;
  const lvl = by + bh - (Math.min(V, V_MAX) / V_MAX) * bh;
  const wIn = 1 + qin / 6, wOut = 1 + (outGiven / dt) / 6;
  const sym = `${tc(COL.water, 'V^{\\,n+1}')} = ${tc(COL.water, 'V^{\\,n}')} + \\big(${tc(COL.inflow, 'Q_\\text{in}')} + ${tc(COL.lateral, 'q')} - ${tc(COL.outflow, 'Q_\\text{out}')}\\big)\\,\\Delta t`;
  const num = `${tc(COL.water, fxt(Vnext, 0))} = ${tc(COL.water, fxt(V, 0))} + \\big(${tc(COL.inflow, fxt(qin, 0))} + ${tc(COL.lateral, fxt(q, 0))} - ${tc(COL.outflow, fxt(outGiven / dt, 1))}\\big)\\times ${fxt(dt, 0)}\\ \\text{s}`;

  return (
    <WidgetFrame title="One cell, one bucket" idea="Each step, a cell keeps what came in and lost what went out. Nothing else changes its water.">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto" role="img"
        aria-label={`Bucket holding ${fx(V, 0)} cubic metres; ${qin} m³/s in from upstream, ${q} m³/s of rain and side inflow, ${fx(outGiven / dt, 1)} m³/s out downstream.`}>
        {/* ground */}
        <path d={`M0 150 L${bx} ${by + bh} L${bx + bw} ${by + bh} L${W} 214 L${W} ${H} L0 ${H} Z`} fill={COL.bedFill} />
        {/* upstream and downstream cells */}
        <rect x={10} y={95} width={110} height={36} rx={4} fill="#fff" stroke={COL.grid} strokeDasharray="4 3" />
        <text x={65} y={117} textAnchor="middle" fontSize="12" fill={COL.soft}>cell upstream</text>
        <rect x={520} y={165} width={110} height={36} rx={4} fill="#fff" stroke={COL.grid} strokeDasharray="4 3" />
        <text x={575} y={187} textAnchor="middle" fontSize="12" fill={COL.soft}>cell downstream</text>
        {/* bucket */}
        <rect x={bx} y={lvl} width={bw} height={by + bh - lvl} fill={COL.waterFill} />
        <line x1={bx} x2={bx + bw} y1={lvl} y2={lvl} stroke={COL.water} strokeWidth={2} />
        <path d={`M${bx} ${by} L${bx} ${by + bh} L${bx + bw} ${by + bh} L${bx + bw} ${by}`} fill="none" stroke={COL.ink} strokeWidth={2.5} />
        <text x={bx + bw / 2} y={Math.min(by + bh - 8, Math.max(lvl + 18, by + 34))} textAnchor="middle" fontSize="13" fontWeight="700" fill={COL.water}>
          V = {fx(V, 0)} m³
        </text>
        <text x={bx + bw / 2} y={by + 14} textAnchor="middle" fontSize="11" fill={COL.soft}>
          {V > V_MAX ? 'overflowing the picture' : `this cell · depth ${fx(h, 2)} m`}
        </text>
        {/* rain */}
        {q > 0 && [0, 1, 2, 3].map((k) => (
          <line key={k} x1={bx + 22 + k * 32} x2={bx + 17 + k * 32} y1={6} y2={24} stroke={COL.lateral} strokeWidth={Math.min(1 + q / 4, 4)} strokeLinecap="round" />
        ))}
        <text x={bx + bw + 10} y={20} fontSize="12" fontWeight="600" fill={COL.lateral}>q = {q} m³/s (rain, side inflow)</text>
        {/* flows */}
        <FlowArrow x1={124} y1={113} x2={bx - 4} y2={113} col={COL.inflow} w={wIn} />
        <text x={(124 + bx) / 2} y={113 - wIn / 2 - 8} textAnchor="middle" fontSize="12" fontWeight="600" fill={COL.inflow}>Q_in = {qin} m³/s</text>
        <FlowArrow x1={bx + bw + 4} y1={183} x2={516} y2={183} col={COL.outflow} w={wOut} />
        <text x={(bx + bw + 516) / 2} y={183 - wOut / 2 - 8} textAnchor="middle" fontSize="12" fontWeight="600" fill={COL.outflow}>Q_out = {fx(outGiven / dt, 1)} m³/s</text>
        {capped && (
          <text x={bx + bw / 2} y={H - 4} textAnchor="middle" fontSize="12" fontWeight="700" fill={COL.bad}>
            Asked for {fx(outWanted, 0)} m³, but the bucket holds only {fx(V, 0)} m³: it gives all of it
          </text>
        )}
      </svg>

      <div className="grid sm:grid-cols-4 gap-4 mt-2">
        <Slider label="Q_in from upstream" value={qin} min={0} max={80} step={1} display={`${qin} m³/s`} onChange={setQin} />
        <Slider label="q: rain and side inflow" value={q} min={0} max={20} step={1} display={`${q} m³/s`} onChange={setQ} />
        <Slider label="Q_out to downstream" value={qout} min={0} max={80} step={1} display={`${qout} m³/s`} onChange={setQout} />
        <Slider label="Time step Δt" value={dt} min={10} max={300} step={10} display={`${dt} s`} onChange={setDt} />
      </div>
      <div className="flex flex-wrap gap-2 mt-3">
        <Btn primary onClick={step}>Take one step</Btn>
        <Btn onClick={() => setRunning((r) => !r)}>{running ? 'Pause' : 'Keep stepping'}</Btn>
        <Btn onClick={() => { setV(6000); setRunning(false); }}>Reset</Btn>
      </div>

      <EqCard sym={sym} num={num} numLabel="Your next step" />
      <LookFor items={[
        <>In = out: the level stays put, however much water flows through.</>,
        <>Units check: m³/s × s = m³. The rule only moves volume, so water is never created or lost.</>,
        <>Ask for more than the bucket holds and it empties. MRRpy caps Q<sub>out</sub> the same way (§4.7).</>,
      ]} />
    </WidgetFrame>
  );
}
