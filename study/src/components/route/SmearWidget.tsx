'use client';

// 4.6 — The grid smears the wave. The modified equation as a picture: repeated blending
// spreads a wave like diffusion would. Evidence from MRRpy's own router on the steady river.

import React, { useMemo, useState } from 'react';
import { WidgetFrame, Toggle, LookFor, Stat } from '../flood/ui';
import { COL, EqCard, Chart, SeriesKey, tc, fx, fxt, type Series } from './kit';
import { RIVERS, floodHours, inflowSeries, peakOf } from './river';
import { stripGrid, runRouting } from '@/lib/routing/route';

type DtMode = '1' | '5' | 'cfl';
const DT_LABEL: Record<DtMode, string> = { '1': 'Δt ≤ 1 s', '5': 'Δt ≤ 5 s (MRRpy default)', cfl: 'Δt for C = 0.85' };
const DT_COL: Record<DtMode, string> = { '1': '#999933', '5': '#0072B2', cfl: '#CC79A7' };

export default function SmearWidget() {
  const [dx, setDx] = useState<'250' | '125' | '62.5'>('250');
  const r = RIVERS.steady;
  const L = r.z.length * r.dx;
  const runs = useMemo(() => {
    const d = Number(dx);
    const N = Math.round(L / d);
    const S = r.segments[0][1];
    const z = Array.from({ length: N }, (_, i) => +(100 + (N - 1 - i) * S * d).toFixed(6));
    const g = stripGrid(z, d, r.B, r.n);
    const base = { scheme: 'kinematic' as const, hours: r.hours, outInterval: r.outInterval, inflow: { cell: 0, t: r.inflow.t, q: r.inflow.q } };
    return {
      '1': runRouting(g, { ...base, cflDtMax: 1 }),
      '5': runRouting(g, { ...base }),
      cfl: runRouting(g, { ...base, cflDtMax: null }),
    } as Record<DtMode, ReturnType<typeof runRouting>>;
  }, [dx, L, r]);

  const h0 = 0, h1 = 6;
  const inflow = inflowSeries('steady', h0, h1);
  const series: Series[] = [{ ...inflow, col: COL.inflow, label: 'Flood entering (peak 300)', dash: true }];
  const peaks: Record<string, number> = {};
  (Object.keys(DT_LABEL) as DtMode[]).forEach((m) => {
    const x = runs[m].t.map((t) => floodHours('steady', t));
    series.push({ x, y: runs[m].Q, col: DT_COL[m], label: `Outlet, ${DT_LABEL[m]}` });
    peaks[m] = peakOf(x, runs[m].Q, 0).y;
  });
  const meanDt = (m: DtMode) => runs[m].dts.reduce((a, b) => a + b, 0) / runs[m].dts.length;

  // the smear coefficient for a typical flood wave speed on this river
  const c = 3.0, d = Number(dx);
  const Cof = (dt: number) => Math.min(1, (c * dt) / d);
  const Dnum = (dt: number) => (c * d / 2) * (1 - Cof(dt));
  const sym = `\\frac{\\partial Q}{\\partial t} + ${tc(COL.c, 'c')}\\,\\frac{\\partial Q}{\\partial x} = ${tc(COL.bad, 'D_\\text{grid}')}\\,\\frac{\\partial^2 Q}{\\partial x^2},\\qquad ${tc(COL.bad, 'D_\\text{grid}')} = \\frac{${tc(COL.c, 'c')}\\,\\Delta x}{2}\\,(1-${tc(COL.grid, 'C')})`;
  const num = `${tc(COL.bad, fxt(Dnum(5), 0))}\\ \\text{m}^2/\\text{s} = \\frac{${tc(COL.c, '3')}\\times ${fxt(d, 1)}}{2}\\,(1-${tc(COL.grid, fxt(Cof(5), 2))})\\quad\\text{at }\\Delta t = 5\\text{ s}`;

  return (
    <WidgetFrame title="The grid smears the wave" idea="A true kinematic wave keeps its peak. Each blend shaves a little off. These are runs of MRRpy's own router on the steady river.">
      <Toggle label="Cell size" value={dx} onChange={(v) => setDx(v as typeof dx)}
        options={[{ value: '250', label: '250 m cells' }, { value: '125', label: '125 m' }, { value: '62.5', label: '62.5 m' }]} />
      <div className="mt-2">
        <Chart series={series} xLabel="hours since the flood began" yLabel="discharge Q (m³/s)" xMin={h0} xMax={h1} yMax={320}
          ariaLabel="Outlet hydrographs of the kinematic router with three time-step limits." />
        <SeriesKey series={series} />
      </div>
      <div className="grid grid-cols-3 gap-2 mt-3">
        {(Object.keys(DT_LABEL) as DtMode[]).map((m) => (
          <Stat key={m} label={`${DT_LABEL[m]} · mean ${fx(meanDt(m), 1)} s`} value={`peak ${fx(peaks[m], 0)} · −${fx(100 * (1 - peaks[m] / 300), 0)} %`} />
        ))}
      </div>
      <EqCard label="What the grid really solves" sym={sym} num={num}
        note={<>Taylor-expand the blend of §4.5 and the leftover error is a diffusion term. It is <b>numerical</b>, not physics: it vanishes at <i>C</i> = 1 and is largest for tiny steps.</>} />
      <LookFor items={[
        <>Smaller steps do <b>not</b> help: 1 s and 5 s smear the same. Only C near one does.</>,
        <>Halve the cells and the smear halves: D<sub>grid</sub> grows with Δx.</>,
        <>Real rivers do flatten floods, but for physical reasons the kinematic wave leaves out. Chapter 5 puts that physics back.</>,
      ]} />
    </WidgetFrame>
  );
}
