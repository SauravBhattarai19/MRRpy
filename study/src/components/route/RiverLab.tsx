'use client';

// The River Lab: MRRpy's router (ported, checked against the package) on three small
// rivers. One flood enters at the top; watch the water surface and the hydrographs.

import React, { useMemo, useState } from 'react';
import { WidgetFrame, Toggle, LookFor, Stat, Unstable } from '../flood/ui';
import { COL, Chart, SeriesKey, Btn, fx, useTicker, type Series } from './kit';
import { RIVERS, RIVER_KEYS, SCHEME_COL, SCHEME_LABEL, runRiver, riverGrid, floodHours, inflowSeries, peakOf, type RiverKey } from './river';
import { manningDischarge, type Scheme } from '@/lib/routing/route';

const SHORT: Record<Scheme, string> = { kinematic: 'Kinematic', muskingum: 'M–Cunge', diffusive_implicit: 'Diffusion' };

export default function RiverLab({ schemes, scheme: scheme0, river: river0 = 'steady', rivers = RIVER_KEYS, title, idea, look, compare = false, startHour = 1 }: {
  schemes: Scheme[]; scheme?: Scheme; river?: RiverKey; rivers?: RiverKey[];
  title: string; idea: string; look: React.ReactNode[]; compare?: boolean; startHour?: number;
}) {
  const [river, setRiver] = useState<RiverKey>(river0);
  const [scheme, setScheme] = useState<Scheme>(scheme0 ?? schemes[0]);
  const [hour, setHour] = useState(startHour);
  const [playing, setPlaying] = useState(false);
  const [pick, setPick] = useState<number | null>(null);

  const R = RIVERS[river];
  const g = riverGrid(river);
  const shown = compare ? schemes : [scheme];
  const runs = useMemo(() => Object.fromEntries(shown.map((s) => [s, runRiver(river, s)])) as Record<Scheme, ReturnType<typeof runRiver>>,
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [river, shown.join()]);
  const run = runs[scheme] ?? runRiver(river, scheme);
  const h0 = -1, h1 = (R.hours * 3600 - R.spinup) / 3600;
  const frameAt = (res: ReturnType<typeof runRiver>, hr: number) => {
    const t = R.spinup + hr * 3600;
    let k = Math.round(t / R.outInterval) - 1;
    k = Math.min(res.frames.length - 1, Math.max(0, k));
    return res.frames[k];
  };
  const fr = frameAt(run, hour);

  useTicker(playing, (s) => setHour((x) => {
    const nx = x + s * 0.5;                    // half an hour of flood per second
    if (nx >= h1) { setPlaying(false); return h1; }
    return nx;
  }));

  // ── long profile ──
  const N = g.n, dx = g.dx;
  const W = 640, H = 230, L = 46, Rr = 92, T = 14, Bm = 30;
  const tops = shown.map((s) => frameAt(runs[s], hour).depth.map((d, i) => g.dem[i] + d));
  const zMin = Math.min(...g.dem) - 1;
  const zMax = Math.max(...g.dem, ...runs[scheme].frames.flatMap((f) => f.depth.map((d, i) => g.dem[i] + d))) + 0.5;
  const sx = (km: number) => L + (km / (N * dx / 1000)) * (W - L - Rr);
  const sy = (z: number) => H - Bm - ((z - zMin) / (zMax - zMin)) * (H - Bm - T);
  const xc = (i: number) => sx(((i + 0.5) * dx) / 1000);
  const bedPts = g.dem.map((z, i) => `${xc(i).toFixed(1)},${sy(z).toFixed(1)}`);
  const ownTop = fr.depth.map((d, i) => g.dem[i] + d);
  const waterPoly = [...ownTop.map((z, i) => `${xc(i).toFixed(1)},${sy(z).toFixed(1)}`), ...bedPts.slice().reverse()].join(' ');
  // labels at the outlet end of each water surface, pushed apart so they never overlap
  const endLabels = shown.map((s, k) => ({ s, y: sy(tops[k][N - 1]) })).sort((a, b) => a.y - b.y);
  for (let j = 1; j < endLabels.length; j++) endLabels[j].y = Math.max(endLabels[j].y, endLabels[j - 1].y + 13);
  const onPickProfile = (e: React.PointerEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const x = ((e.clientX - r.left) / r.width) * W;
    const i = Math.floor(((x - L) / (W - L - Rr)) * N);
    if (i >= 0 && i < N) setPick(i);
  };

  // ── hydrographs ──
  const inflow = inflowSeries(river, h0, h1);
  const series: Series[] = [{ ...inflow, col: COL.inflow, label: 'Flood entering at the top', dash: true }];
  for (const s of shown) {
    const res = runs[s];
    series.push({ x: res.t.map((t) => floodHours(river, t)), y: res.Q, col: SCHEME_COL[s], label: `Leaving at the outlet: ${SCHEME_LABEL[s]}` });
  }
  const pin = peakOf(inflow.x, inflow.y);
  const pout = peakOf(run.t.map((t) => floodHours(river, t)), run.Q, 0);

  const pi = pick ?? Math.floor(N * 0.6);
  const hi = fr.depth[pi], Qi = fr.q[pi];
  const Ai = g.width[pi] * hi;
  const ui = Ai > 1e-6 ? Qi / Ai : 0;
  const dh = Math.max(hi * 1e-4, 1e-6);
  const ci = hi > 1e-3 ? (manningDischarge(hi + dh, g.slope[pi], g.nMan[pi], g.width[pi], true, dx).Q
    - manningDischarge(Math.max(hi - dh, 0), g.slope[pi], g.nMan[pi], g.width[pi], true, dx).Q) / (g.width[pi] * (Math.min(hi, dh) + dh)) : 0;
  const Sw = pi < N - 1 ? (g.dem[pi] + hi - g.dem[pi + 1] - fr.depth[pi + 1]) / dx : NaN;

  return (
    <WidgetFrame title={title} idea={idea}>
      <div className="flex flex-wrap gap-3 items-center justify-between">
        <Toggle label="River" value={river} onChange={(v) => { setRiver(v as RiverKey); setPick(null); }}
          options={rivers.map((k) => ({ value: k, label: RIVERS[k].label }))} />
        {schemes.length > 1 && (
          <Toggle label="Scheme drawn in the river" value={scheme} onChange={(v) => setScheme(v as Scheme)}
            options={schemes.map((s) => ({ value: s, label: SCHEME_LABEL[s] }))} />
        )}
      </div>

      {run.unstable && <div className="mt-3"><Unstable msg="the run produced NaN/Infinity." /></div>}

      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto mt-3 select-none" role="img" onPointerDown={onPickProfile}
        aria-label={`Long profile of the river ${fx(hour, 1)} hours after the flood started. Click a cell to read its numbers.`}
        style={{ cursor: 'pointer' }}>
        <polygon points={[...bedPts, `${xc(N - 1)},${H - Bm}`, `${xc(0)},${H - Bm}`].join(' ')} fill={COL.bedFill} />
        <polygon points={waterPoly} fill={COL.waterFill} opacity={0.9} />
        <polyline points={bedPts.join(' ')} fill="none" stroke={COL.bed} strokeWidth={2} />
        {shown.map((s, k) => (
          <polyline key={s} fill="none" stroke={SCHEME_COL[s]} strokeWidth={s === scheme ? 2.5 : 2}
            strokeDasharray={s === scheme ? undefined : '6 3'}
            points={tops[k].map((z, i) => `${xc(i).toFixed(1)},${sy(z).toFixed(1)}`).join(' ')} />
        ))}
        {shown.length > 1 && endLabels.map((e) => (
          <text key={e.s} x={W - Rr + 6} y={e.y + 4} fontSize="10.5" fontWeight="600" fill={SCHEME_COL[e.s]}>{SHORT[e.s]}</text>
        ))}
        {Array.from({ length: N + 1 }, (_, i) => (
          <line key={i} x1={sx((i * dx) / 1000)} x2={sx((i * dx) / 1000)} y1={H - Bm} y2={H - Bm + 4} stroke={COL.soft} />
        ))}
        <rect x={sx((pi * dx) / 1000)} y={T} width={sx(dx / 1000) - sx(0)} height={H - Bm - T} fill="none" stroke={COL.ink} strokeDasharray="3 2" />
        <line x1={L} x2={W - Rr} y1={H - Bm} y2={H - Bm} stroke={COL.soft} />
        {[0, 2, 4, 6, 8, 10].filter((k) => k <= (N * dx) / 1000).map((k) => (
          <text key={k} x={sx(k)} y={H - Bm + 16} textAnchor="middle" fontSize="10.5" fill={COL.soft}>{k} km</text>
        ))}
        <text x={L - 6} y={sy(zMax) + 10} textAnchor="end" fontSize="10.5" fill={COL.soft}>{fx(zMax, 0)} m</text>
        <text x={L - 6} y={sy(zMin) - 2} textAnchor="end" fontSize="10.5" fill={COL.soft}>{fx(zMin, 0)} m</text>
        <text x={L + 4} y={T + 2} fontSize="11" fill={COL.inflow} fontWeight="600">flood enters ↓</text>
        <text x={W - Rr} y={H - 4} textAnchor="end" fontSize="11" fill={COL.outflow} fontWeight="600">outlet →</text>
        <text x={(L + W - Rr) / 2} y={T + 2} textAnchor="middle" fontSize="11" fill={COL.ink}>
          {fx(hour, 1)} h after the flood began · heights exaggerated
        </text>
      </svg>

      <div className="flex flex-wrap items-center gap-3 mt-1">
        <Btn primary onClick={() => { if (hour >= h1 - 1e-6) setHour(h0); setPlaying((p) => !p); }}>{playing ? 'Pause' : 'Play the flood'}</Btn>
        <label className="flex-1 min-w-[12rem] flex items-center gap-2 text-xs text-slate-600">
          <span className="font-semibold">Time</span>
          <input type="range" min={h0} max={h1} step={R.outInterval / 3600} value={hour}
            onChange={(e) => { setPlaying(false); setHour(Number(e.target.value)); }}
            className="flex-1 accent-sky-600" aria-label="Hours since the flood began" />
          <span className="font-mono w-14 text-right">{fx(hour, 1)} h</span>
        </label>
      </div>

      <div className="grid lg:grid-cols-[1fr_15rem] gap-4 mt-2">
        <div>
          <Chart series={series} xLabel="hours since the flood began" yLabel="discharge Q (m³/s)" xMin={h0} xMax={h1}
            marker={hour} ariaLabel="Hydrographs: the flood entering at the top and leaving at the outlet." onScrub={(x) => { setPlaying(false); setHour(x); }} />
          <SeriesKey series={series} />
        </div>
        <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-[12.5px] leading-relaxed">
          <div className="font-semibold text-slate-700 mb-1">Cell {pi + 1} of {N} ({fx((pi + 0.5) * dx / 1000, 2)} km) <span className="font-normal text-slate-500">· click the river</span></div>
          <div className="grid grid-cols-[auto_1fr] gap-x-3">
            <span className="text-slate-500">bed slope S₀</span><span className="font-mono">{g.slope[pi].toFixed(4)}</span>
            <span className="text-slate-500">water-surface slope</span><span className="font-mono">{Number.isFinite(Sw) ? Sw.toFixed(4) : '—'}</span>
            <span style={{ color: COL.water }}>depth h</span><span className="font-mono">{fx(hi, 2)} m</span>
            <span style={{ color: COL.outflow }}>outflow Q</span><span className="font-mono">{fx(Qi, 1)} m³/s</span>
            <span style={{ color: COL.u }}>water speed u</span><span className="font-mono">{fx(ui, 2)} m/s</span>
            {scheme === 'kinematic' && <><span style={{ color: COL.c }}>wave speed c</span><span className="font-mono">{fx(ci, 2)} m/s</span></>}
          </div>
          {scheme === 'muskingum' && <p className="mt-1 text-slate-500">Muskingum–Cunge keeps flows, not water levels; the depth drawn is the normal depth of its flow.</p>}
        </div>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 mt-3">
        <Stat label="Peak in" value={`${fx(pin.y, 0)} m³/s`} />
        <Stat label="Peak out" value={`${fx(pout.y, 0)} m³/s`} tone="sky" />
        <Stat label="Peak lowered by" value={`${fx(100 * (1 - pout.y / pin.y), 0)} %`} />
        <Stat label="Peak took" value={`${fx((pout.x - pin.x) * 60, 0)} min`} />
      </div>
      <p className="text-[11.5px] text-slate-500 mt-2">
        {SCHEME_LABEL[scheme]}: {run.steps.toLocaleString('en')} time steps for {fx(R.hours, 0)} h ({fx(R.spinup / 3600, 0)} h of base flow first fills the dry river); water balance closes to {Math.abs(run.closure) < 1e-12 ? '< 10⁻¹²' : run.closure.toExponential(1)}.
        {' '}{R.label}: {N} cells of {dx} m, channel {R.B} m wide, n = {R.n}. MRRpy&apos;s default settings.
      </p>
      <LookFor items={look} />
    </WidgetFrame>
  );
}
