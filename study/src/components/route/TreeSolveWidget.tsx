'use client';

// 6.3 — All cells at once: the tree system M z = b solved by MRRpy's two sweeps
// (implicit._sweep_solve): fold every cell into its downstream cell, then
// back-substitute from the outlet. Five cells, one confluence, real arithmetic.

import React, { useState } from 'react';
import { WidgetFrame, LookFor } from '../flood/ui';
import { COL, EqCard, Btn, tc, fx, fxt } from './kit';
import { sweepSolve } from '@/lib/routing/route';

// cells in upstream-first order; parent = downstream cell (−1: the outlet)
const NAMES = ['A', 'B', 'C', 'D', 'E'];
const PARENT = [2, 2, 3, 4, -1];
const POS = [{ x: 50, y: 48 }, { x: 50, y: 204 }, { x: 170, y: 130 }, { x: 280, y: 130 }, { x: 390, y: 130 }];
const AODT = [2, 2, 3, 3, 4];          // A/Δt [m²/s] (scaled)
const K = [1, 2, 3, 2];                // face conductance to the parent
const KB = 1.5, BED_OUT = 0;           // outlet: free outflow to its own bed
const Z0 = [5, 4.5, 3.5, 2.5, 1.0];    // levels at the start of the step
const Q = [1, 0.5, 0, 0, 0];           // inflow during the step

function build() {
  const n = 5;
  const M = Array.from({ length: n }, () => new Array(n).fill(0));
  const b = new Array(n).fill(0);
  for (let i = 0; i < n; i++) { M[i][i] += AODT[i]; b[i] = AODT[i] * Z0[i] + Q[i]; }
  for (let i = 0; i < n; i++) {
    const p = PARENT[i];
    if (p >= 0) { M[i][i] += K[i]; M[p][p] += K[i]; M[i][p] -= K[i]; M[p][i] -= K[i]; }
  }
  M[4][4] += KB; b[4] += KB * BED_OUT;
  return { M, b };
}

type Stage = { M: number[][]; b: number[]; z: (number | null)[]; done: boolean[]; active: number; kind: 'start' | 'fold' | 'solve' | 'back'; tex: string; text: string };

function stages(): Stage[] {
  const { M, b } = build();
  const n = 5;
  const S: Stage[] = [];
  const cp = () => ({ M: M.map((r) => r.slice()), b: b.slice() });
  const done = new Array(n).fill(false);
  const z: (number | null)[] = new Array(n).fill(null);
  S.push({ ...cp(), z: z.slice(), done: done.slice(), active: -1, kind: 'start', tex: 'M\\,z = b', text: 'Each row: one cell. Diagonal: its own storage plus every face it shares. Off-diagonal: −K between a cell and its downstream cell, and nothing else.' });
  for (let i = 0; i < n - 1; i++) {
    const p = PARENT[i];
    const mip = M[i][p], mii = M[i][i];
    const newD = M[p][p] - (mip * mip) / mii, newB = b[p] - (mip * b[i]) / mii;
    const tex = `M_{${NAMES[p]}${NAMES[p]}} \\leftarrow ${fxt(M[p][p], 2)} - \\frac{(${fxt(mip, 2)})^2}{${fxt(mii, 2)}} = ${tc(COL.water, fxt(newD, 3))},\\qquad b_{${NAMES[p]}} \\leftarrow ${fxt(b[p], 2)} - \\frac{${fxt(mip, 2)}\\times ${fxt(b[i], 2)}}{${fxt(mii, 2)}} = ${tc(COL.water, fxt(newB, 3))}`;
    M[p][p] = newD; b[p] = newB; M[p][i] = 0;
    done[i] = true;
    S.push({ ...cp(), z: z.slice(), done: done.slice(), active: i, kind: 'fold', tex, text: `Fold ${NAMES[i]} into ${NAMES[p]}, its downstream cell. Only row ${NAMES[p]} changes, so no new non-zero appears.` });
  }
  z[4] = b[4] / M[4][4];
  S.push({ ...cp(), z: z.slice(), done: done.slice(), active: 4, kind: 'solve', tex: `z_E = \\frac{b_E}{M_{EE}} = \\frac{${fxt(b[4], 3)}}{${fxt(M[4][4], 3)}} = ${tc(COL.good, fxt(z[4]!, 3))}\\ \\text{m}`, text: 'The outlet is left alone in its row: one division gives its new level.' });
  for (let i = n - 2; i >= 0; i--) {
    const p = PARENT[i];
    z[i] = (b[i] - M[i][p] * (z[p] as number)) / M[i][i];
    S.push({ ...cp(), z: z.slice(), done: done.slice(), active: i, kind: 'back', tex: `z_${NAMES[i]} = \\frac{b_${NAMES[i]} - M_{${NAMES[i]}${NAMES[p]}}\\,z_${NAMES[p]}}{M_{${NAMES[i]}${NAMES[i]}}} = \\frac{${fxt(b[i], 2)} - (${fxt(M[i][p], 2)})\\times ${fxt(z[p]!, 3)}}{${fxt(M[i][i], 2)}} = ${tc(COL.good, fxt(z[i]!, 3))}\\ \\text{m}`, text: `Back-substitute: ${NAMES[i]} needs only its downstream cell ${NAMES[p]}, already known.` });
  }
  return S;
}
const ALL = stages();
// check against the library's own solver
const CHECK = (() => {
  const { M, b } = build();
  return sweepSolve(M.map((r, i) => r[i]), PARENT.map((p, i) => (p >= 0 ? M[i][p] : 0)), PARENT, PARENT.map((p) => p < 0), b);
})();

export default function TreeSolveWidget() {
  const [k, setK] = useState(0);
  const st = ALL[k];
  const cellW = 62, cellH = 30, mx = 14, my = 30;
  return (
    <WidgetFrame title="All cells at once, in two sweeps" idea="Each new level depends on its neighbours' new levels, so all of them are found together. On a D8 tree that takes one walk down the river and one walk back up.">
      <div className="grid md:grid-cols-[1fr_1fr] gap-4 items-start">
        <svg viewBox="0 0 450 260" className="w-full h-auto" role="img" aria-label={`Tree of five cells. ${st.text}`}>
          {PARENT.map((p, i) => p >= 0 && (
            <line key={i} x1={POS[i].x} y1={POS[i].y} x2={POS[p].x} y2={POS[p].y} stroke={st.done[i] && st.kind === 'fold' ? '#CBD5E1' : COL.water} strokeWidth={3 + K[i] * 1.5} />
          ))}
          <line x1={POS[4].x} y1={POS[4].y} x2={446} y2={POS[4].y} stroke={COL.outflow} strokeWidth={4} />
          <text x={446} y={POS[4].y + 22} textAnchor="end" fontSize="14" fill={COL.outflow}>out</text>
          {PARENT.map((p, i) => p >= 0 && (
            <text key={'k' + i} x={(POS[i].x + POS[p].x) / 2 + (i < 2 ? 12 : 0)} y={(POS[i].y + POS[p].y) / 2 + (i === 0 ? -6 : i === 1 ? 18 : -12)}
              textAnchor={i < 2 ? 'start' : 'middle'} fontSize="13" fill={COL.soft}>K = {K[i]}</text>
          ))}
          {POS.map((q, i) => {
            const act = st.active === i;
            const grey = st.done[i] && (st.kind === 'fold' || st.kind === 'solve') && !act;
            return (
              <g key={i}>
                <circle cx={q.x} cy={q.y} r={act ? 34 : 31} fill={grey ? '#F1F5F9' : '#fff'} stroke={act ? COL.ink : COL.water} strokeWidth={act ? 3.5 : 2} />
                <text x={q.x} y={q.y - 4} textAnchor="middle" fontSize="17" fontWeight="700" fill={grey ? '#94A3B8' : COL.ink}>{NAMES[i]}</text>
                <text x={q.x} y={q.y + 14} textAnchor="middle" fontSize="11.5" fill={st.z[i] !== null ? COL.good : COL.soft}>
                  {st.z[i] !== null ? `${fx(st.z[i]!, 2)} m` : `was ${Z0[i]}`}
                </text>
              </g>
            );
          })}
          <text x={8} y={254} fontSize="13" fill={COL.soft}>order: A, B, C, D, E (upstream first, Interlude §3b.4)</text>
        </svg>
        <svg viewBox={`0 0 ${mx + 5 * cellW + 90} ${my + 5 * cellH + 10}`} className="w-full h-auto" role="img" aria-label="The matrix M and right-hand side b at this stage.">
          {NAMES.map((nm, j) => (
            <text key={'h' + j} x={mx + 22 + j * cellW + cellW / 2} y={my - 10} textAnchor="middle" fontSize="12" fontWeight="700" fill={COL.soft}>{nm}</text>
          ))}
          <text x={mx + 22 + 5 * cellW + 40} y={my - 10} textAnchor="middle" fontSize="12" fontWeight="700" fill={COL.soft}>b</text>
          {st.M.map((row, i) => (
            <g key={i}>
              <text x={mx + 8} y={my + i * cellH + 20} textAnchor="middle" fontSize="12" fontWeight="700" fill={COL.soft}>{NAMES[i]}</text>
              {row.map((v, j) => {
                const nz = Math.abs(v) > 1e-12;
                const hot = st.kind === 'fold' && PARENT[st.active] === i && i === j;
                const grey = st.done[i] && st.kind === 'fold' && i !== PARENT[st.active];
                return (
                  <g key={j}>
                    <rect x={mx + 22 + j * cellW} y={my + i * cellH} width={cellW - 2} height={cellH - 2} rx={3}
                      fill={hot ? '#DBEAFE' : nz ? (i === j ? '#F1F5F9' : '#FEF3C7') : '#fff'} stroke={hot ? COL.water : '#E2E8F0'} strokeWidth={hot ? 2 : 1} opacity={grey ? 0.45 : 1} />
                    <text x={mx + 22 + j * cellW + cellW / 2} y={my + i * cellH + 19} textAnchor="middle" fontSize="11.5" fill={nz ? COL.ink : '#CBD5E1'}>{nz ? fx(v, 2) : '0'}</text>
                  </g>
                );
              })}
              <rect x={mx + 22 + 5 * cellW + 10} y={my + i * cellH} width={62} height={cellH - 2} rx={3}
                fill={st.kind === 'fold' && PARENT[st.active] === i ? '#DBEAFE' : '#F8FAFC'} stroke="#E2E8F0" />
              <text x={mx + 22 + 5 * cellW + 41} y={my + i * cellH + 19} textAnchor="middle" fontSize="11.5" fill={COL.ink}>{fx(st.b[i], 2)}</text>
            </g>
          ))}
        </svg>
      </div>
      <div className="flex flex-wrap items-center gap-2 mt-1">
        <Btn primary onClick={() => setK((x) => Math.min(x + 1, ALL.length - 1))} disabled={k >= ALL.length - 1}>
          {k === 0 ? 'Start the first sweep' : k < 4 ? 'Fold the next cell' : k < ALL.length - 1 ? 'Next cell' : 'Done'}
        </Btn>
        <Btn onClick={() => setK(0)}>Reset</Btn>
        <span className="text-[12.5px] text-slate-600">
          {st.kind === 'start' ? 'Ready' : st.kind === 'fold' ? `Sweep 1, down the river: step ${k} of 4` : `Sweep 2, back up: step ${k - 4} of 5`}
        </span>
      </div>
      <p className="mt-2 text-[13.5px] text-slate-700">{st.text}</p>
      <EqCard sym={st.tex} label={st.kind === 'fold' ? 'Fold' : st.kind === 'start' ? 'The system' : 'Solve'}
        note={k === ALL.length - 1 ? <>Same answer as MRRpy&apos;s solver: {CHECK.map((v, i) => `${NAMES[i]} ${fx(v, 3)}`).join(', ')} m. Two walks, each touching every cell once: the cost grows only in step with the number of cells.</> : undefined} />
      <LookFor items={[
        <>Folding A and B both land in row C: a confluence only adds a second fold into the same row.</>,
        <>Yellow cells (the −K links) never multiply. A tree has no loops, so folding creates no new links.</>,
        <>The new levels pull together: water moves from high to low within the step, whatever its length.</>,
      ]} />
    </WidgetFrame>
  );
}
