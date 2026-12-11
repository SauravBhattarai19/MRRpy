'use client';

// 6.4 / hook — How long may an implicit step be? MRRpy's diffusive_implicit on the
// course rivers with the step set by IMPLICIT_CFL_TARGET; every dot is one step.

import React, { useMemo, useState } from 'react';
import { WidgetFrame, Slider, Toggle, LookFor, Stat } from '../flood/ui';
import { COL, Chart, SeriesKey, fx, type Series } from './kit';
import { RIVERS, SCHEME_COL, riverGrid, runRiver, type RiverKey } from './river';
import { runRouting } from '@/lib/routing/route';

const TARGETS = [0.5, 1, 2, 4, 8, 16];
const OUT = 3600;                    // output every hour: the step may grow up to an hour

type Run = { tx: number[]; qy: number[]; steps: number; dtMax: number; peak: number; peakT: number; ms: number };
const cache = new Map<string, Run>();
function run(river: RiverKey, cfl: number): Run {
  const id = `${river}|${cfl}`;
  let r = cache.get(id);
  if (!r) {
    const R = RIVERS[river];
    const g = riverGrid(river);
    const tx: number[] = [], qy: number[] = [];
    let peak = 0, peakT = 0;
    const t0 = performance.now();
    const res = runRouting(g, { scheme: 'diffusive_implicit', hours: R.hours, outInterval: OUT, implicitCfl: cfl, inflow: { cell: 0, t: R.inflow.t, q: R.inflow.q } },
      (s) => {
        const t = (s.t + s.dt - R.spinup) / 3600, q = s.q[g.n - 1];
        tx.push(t); qy.push(q);
        if (q > peak) { peak = q; peakT = t; }
      });
    r = { tx, qy, steps: res.steps, dtMax: Math.max(...res.dts), peak, peakT, ms: performance.now() - t0 };
    cache.set(id, r);
  }
  return r;
}

export default function BigStepWidget() {
  const [river, setRiver] = useState<RiverKey>('steady');
  const [ti, setTi] = useState(2);
  const cfl = TARGETS[ti];
  const r = useMemo(() => run(river, cfl), [river, cfl]);
  const ref = useMemo(() => run(river, 0.5), [river]);
  const kin = runRiver(river, 'kinematic');
  const R = RIVERS[river];
  const kinX = kin.t.map((t) => (t - R.spinup) / 3600);
  const inView = (x: number) => x >= -0.5 && x <= 6;
  const series: Series[] = [
    { x: kinX, y: kin.Q, col: SCHEME_COL.kinematic, label: `Kinematic, ${kin.steps.toLocaleString('en-US')} steps (Δt ≤ 5 s)`, width: 1.5 },
    { x: ref.tx, y: ref.qy, col: COL.soft, label: 'Diffusion wave, short steps (target 0.5)', dash: true, width: 1.5 },
    { x: r.tx, y: r.qy, col: SCHEME_COL.diffusive_implicit, label: `Diffusion wave, target ${cfl}: one dot per step`, width: 2.5 },
  ];
  const dots = r.tx.map((x, i) => ({ x, y: r.qy[i] })).filter((d) => inView(d.x));
  const err = 100 * (r.peak - ref.peak) / ref.peak;

  return (
    <WidgetFrame title="Steps of minutes, not seconds" idea="The same flood on the same river. The kinematic wave needs a step every few seconds. MRRpy's semi-implicit diffusion wave may take steps of many minutes and stays stable.">
      <div className="flex flex-wrap gap-3 items-end">
        <Toggle label="River" value={river} onChange={setRiver} options={(['steady', 'mountain', 'lake'] as RiverKey[]).map((k) => ({ value: k, label: RIVERS[k].label }))} />
      </div>
      <div className="relative">
        <Chart series={series} xLabel="hours since the flood began" yLabel="outlet discharge (m³/s)" xMin={-0.5} xMax={6} yMax={320} height={250}
          ariaLabel={`Outlet discharge. Target Courant number ${cfl}: ${r.steps} steps, peak ${fx(r.peak, 0)} m³/s; kinematic ${kin.steps} steps.`} />
        <svg viewBox="0 0 640 250" className="w-full h-auto absolute inset-0 pointer-events-none" aria-hidden="true">
          {dots.map((d, i) => {
            const W = 640, H = 250, L = 52, Rr = 12, Tp = 10, Bt = 38;
            const x = L + ((d.x + 0.5) / 6.5) * (W - L - Rr), y = H - Bt - (Math.min(d.y, 320) / 320) * (H - Bt - Tp);
            return <circle key={i} cx={x} cy={y} r={3} fill="#fff" stroke={SCHEME_COL.diffusive_implicit} strokeWidth={1.6} />;
          })}
        </svg>
      </div>
      <SeriesKey series={series} />
      <Slider label="IMPLICIT_CFL_TARGET: how many cells the wave may cross in one step" value={ti} min={0} max={TARGETS.length - 1} step={1}
        display={`${cfl}${cfl === 2 ? ' (MRRpy default)' : ''}`} onChange={setTi} hint="the step also grows at most 1.5× at a time, and never past the output interval" />
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 mt-3">
        <Stat label="Steps, 15 h" value={r.steps.toLocaleString('en-US')} tone="green" />
        <Stat label="Longest step" value={`${fx(r.dtMax / 60, 1)} min`} />
        <Stat label="Peak vs short steps" value={`${err >= 0 ? '+' : ''}${fx(err, 1)} %`} tone={Math.abs(err) > 5 ? 'red' : 'slate'} />
        <Stat label="Kinematic steps" value={kin.steps.toLocaleString('en-US')} tone="sky" />
      </div>
      <p className="mt-2 text-[12px] text-slate-500">{R.label}: 40 cells of 250 m. Every run is MRRpy&apos;s router (ported, checked against the package); in your browser the semi-implicit run took {fx(r.ms, 0)} ms.</p>
      <LookFor items={[
        <>At the default target 2, about {Math.round(kin.steps / run(river, 2).steps)} times fewer steps than the kinematic wave, and no blow-up.</>,
        <>Raise the target: the dots spread out to steps of many minutes, and the peak is shaved, as the grid smeared it in Ch 4 §4.6. Stable is not the same as accurate.</>,
        <>Mountain to plain: the count stops falling. When a step&apos;s guesses do not settle (§6.2), MRRpy halves the next one.</>,
      ]} />
    </WidgetFrame>
  );
}
