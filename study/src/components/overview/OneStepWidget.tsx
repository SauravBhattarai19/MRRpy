'use client';

// Start here — one time step of MRRpy, in small: a 5 × 5 basin, rain, a toy soil,
// Manning outflow, the hand-over along the D8 arrows, the bucket balance, the outlet record.
// Routing uses MRRpy's own overland Manning rule and flux cap (lib/routing/route.ts).
// The soil is a deliberately small stand-in for Chapter 3's soil model, and says so.

import React, { useMemo, useRef, useState } from 'react';
import { WidgetFrame, Slider, Toggle } from '../flood/ui';
import { COL, Chart, SeriesKey, Btn, Tex, useTicker, fx, fxt, tc, type Series } from '../route/kit';
import { manningDischarge } from '@/lib/routing/route';

const NR = 5, NC = 5, DX = 100, AREA = DX * DX, N_MAN = 0.05, DT = 10;
const RAIN_MIN = 30, RUN_MIN = 120, F_CAP = 20;          // rain lasts 30 min; soil drinks ≤ 20 mm/h
const z = Array.from({ length: NR * NC }, (_, k) => {
  const r = Math.floor(k / NC), c = k % NC;
  return 20 + 1.6 * Math.abs(c - 2) + 1.0 * (NR - 1 - r) + 0.15 * ((r * 7 + c * 3) % 3);
});
// D8: steepest drop; the bottom-middle cell is the outlet
const OUTLET = (NR - 1) * NC + 2;
const ds = z.map((zi, k) => {
  if (k === OUTLET) return -1;
  const r = Math.floor(k / NC), c = k % NC;
  let best = -1, bestS = 0;
  for (let dr = -1; dr <= 1; dr++) for (let dc = -1; dc <= 1; dc++) {
    if (!dr && !dc) continue;
    const rr = r + dr, cc = c + dc;
    if (rr < 0 || rr >= NR || cc < 0 || cc >= NC) continue;
    const j = rr * NC + cc, s = (zi - z[j]) / (DX * Math.hypot(dr, dc));
    if (s > bestS) { bestS = s; best = j; }
  }
  return best;
});
const slope = z.map((zi, k) => (ds[k] < 0 ? 0.01 : Math.max((zi - z[ds[k]]) / (DX * Math.hypot(Math.floor(k / NC) - Math.floor(ds[k] / NC), (k % NC) - (ds[k] % NC))), 1e-4)));
// upstream-first order (by flow accumulation)
const acc = z.map(() => 1);
[...z.keys()].sort((a, b) => z[b] - z[a]).forEach((k) => { if (ds[k] >= 0) acc[ds[k]] += acc[k]; });
const ORDER = [...z.keys()].sort((a, b) => acc[a] - acc[b] || z[b] - z[a]);

type State = { t: number; V: number[]; room: number[]; hist: { t: number; q: number; p: number }[] };
type StepParts = { P: number; inf: number[]; q: number[]; h: number[]; Q: number[]; Qwant: number[]; inVol: number[]; Vnew: number[]; roomNew: number[]; Qout: number };

function initState(wet: boolean): State {
  const room = z.map((_, k) => (k % NC === 2 ? (wet ? 0.5 : 3) : wet ? 4 : 15));   // valley cells start wetter
  return { t: 0, V: z.map(() => 0), room, hist: [{ t: 0, q: 0, p: 0 }] };
}

/** Start a little into the storm, so the first picture already has water moving. */
function warmState(wet: boolean, rainMmHr: number, minutes: number): State {
  let s = initState(wet);
  while (s.t < minutes * 60) {
    const p = computeStep(s, rainMmHr), t = s.t + DT;
    const hist = s.hist.slice();
    if (t % 60 === 0) hist.push({ t: t / 60, q: p.Qout, p: (p.P / 1000 / 3600) * AREA * NR * NC });
    s = { t, V: p.Vnew, room: p.roomNew, hist };
  }
  return s;
}

function computeStep(s: State, rainMmHr: number): StepParts {
  const P = s.t < RAIN_MIN * 60 ? rainMmHr : 0;                              // mm/h
  const inf = s.room.map((r) => Math.min(P, F_CAP, (r / DT) * 3600));        // mm/h soaked in
  const q = inf.map((f) => ((P - f) / 1000 / 3600) * AREA);                  // m³/s runoff
  const h = s.V.map((v) => Math.max(v / AREA, 0));
  const Qwant = h.map((hi, k) => (hi > 1e-6 ? manningDischarge(hi, slope[k], N_MAN, DX, false, DX).Q : 0));
  const Q = Qwant.map((qq, k) => Math.min(qq, Math.max(s.V[k], 0) / DT));     // never more than it holds
  const inVol = z.map(() => 0);
  for (const k of ORDER) if (ds[k] >= 0) inVol[ds[k]] += Q[k] * DT;
  const Vnew = s.V.map((v, k) => v + inVol[k] + q[k] * DT - Q[k] * DT);
  const roomNew = s.room.map((r, k) => Math.max(r - (inf[k] * DT) / 3600, 0));
  return { P, inf, q, h, Q, Qwant, inVol, Vnew, roomNew, Qout: Q[OUTLET] };
}

const STAGES = [
  { key: 'rain', title: 'Rain', col: '#56B4E9' },
  { key: 'runoff', title: 'Runoff', col: COL.lateral },
  { key: 'outflow', title: 'Outflow', col: COL.outflow },
  { key: 'move', title: 'Move', col: COL.inflow },
  { key: 'keep', title: 'Keep', col: COL.water },
  { key: 'record', title: 'Record', col: COL.ink },
];

export default function OneStepWidget() {
  const [rain, setRain] = useState(40);
  const [wet, setWet] = useState<'dry' | 'wet'>('dry');
  const st = useRef<State>(warmState(false, 40, 15));
  const [, setTick] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [stage, setStage] = useState(-1);          // −1: no slow-motion step in progress
  const [pick, setPick] = useState(OUTLET - NC);
  const parts = useMemo(() => computeStep(st.current, rain),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [st.current.t, rain, wet]);

  const advance = () => {
    const s = st.current, p = computeStep(s, rain);
    const t = s.t + DT;
    const hist = s.hist.slice();
    if (t % 60 === 0) hist.push({ t: t / 60, q: p.Qout, p: (p.P / 1000 / 3600) * AREA * NR * NC });
    st.current = { t, V: p.Vnew, room: p.roomNew, hist };
  };
  const reset = (w = wet) => { st.current = initState(w === 'wet'); setStage(-1); setPlaying(false); setTick((x) => x + 1); };

  useTicker(playing, () => {
    for (let k = 0; k < 3; k++) if (st.current.t < RUN_MIN * 60) advance();
    if (st.current.t >= RUN_MIN * 60) setPlaying(false);
    setTick((x) => x + 1);
  });
  const nextStage = () => {
    setPlaying(false);
    if (stage < STAGES.length - 1) setStage(stage + 1);
    else { advance(); setStage(-1); setTick((x) => x + 1); }
  };

  const s = st.current;
  const show = (k: number) => stage < 0 || stage >= k;
  const V = stage >= 4 ? parts.Vnew : s.V;
  const hMax = 0.02;

  // ── basin picture ──
  const S = 64, PAD = 30, W = NC * S + 2 * PAD, H = NR * S + 2 * PAD + 28;
  const cx = (k: number) => PAD + (k % NC) * S + S / 2, cy = (k: number) => PAD + Math.floor(k / NC) * S + S / 2;
  const blue = (h: number) => { const f = Math.min(h / hMax, 1); return `rgb(${Math.round(255 - 170 * f)},${Math.round(255 - 110 * f)},${Math.round(255 - 40 * f)})`; };
  const qMaxDraw = Math.max(...parts.Q, 0.05);

  const pk = pick;
  const stageTex = [
    `P = ${tc('#56B4E9', fxt(parts.P, 0))}\\ \\text{mm/h}\\ \\text{on every cell}`,
    `${tc(COL.lateral, 'q')} = (P - f)\\,A = (${fxt(parts.P, 0)} - ${fxt(parts.inf[pk], 1)})\\ \\text{mm/h} \\times ${AREA.toLocaleString('en-US')}\\ \\text{m}^2 = ${tc(COL.lateral, fxt(parts.q[pk], 4))}\\ \\text{m}^3/\\text{s}`,
    `${tc(COL.outflow, 'Q')} = \\min\\!\\Big(\\tfrac1n h^{5/3} S^{1/2}\\,\\Delta x,\\ \\tfrac{V}{\\Delta t}\\Big) = \\min(${fxt(parts.Qwant[pk], 4)},\\ ${fxt(s.V[pk] / DT, 4)}) = ${tc(COL.outflow, fxt(parts.Q[pk], 4))}\\ \\text{m}^3/\\text{s}`,
    ds[pk] >= 0 ? `${tc(COL.inflow, fxt(parts.Q[pk] * DT, 2))}\\ \\text{m}^3 \\to \\text{the cell its arrow points to}` : `${tc(COL.inflow, fxt(parts.Q[pk] * DT, 2))}\\ \\text{m}^3\\ \\text{leave the basin}`,
    `${tc(COL.water, 'V')} \\leftarrow ${fxt(s.V[pk], 2)} + ${fxt(parts.inVol[pk], 2)} + ${fxt(parts.q[pk] * DT, 2)} - ${fxt(parts.Q[pk] * DT, 2)} = ${tc(COL.water, fxt(parts.Vnew[pk], 2))}\\ \\text{m}^3`,
    `Q_\\text{outlet} = ${tc(COL.ink, fxt(parts.Qout, 3))}\\ \\text{m}^3/\\text{s}\\ \\text{at}\\ t = ${fx((s.t + DT) / 60, 2)}\\ \\text{min}`,
  ];
  const stageWords = [
    'Rain falls on every cell.',
    'The soil soaks up what it can (up to 20 mm/h, until it is full); the rest is runoff.',
    'Each cell lets water go by Manning, from its own depth and slope, but never more than it holds.',
    'That water is handed to the downstream cell, the one its arrow points to.',
    'Each bucket keeps the balance: what came in plus runoff minus what left.',
    'The outlet flow goes into the hydrograph. Then the next step starts.',
  ];

  const hist = s.hist;
  const series: Series[] = [
    { x: hist.map((p) => p.t), y: hist.map((p) => p.p), col: '#56B4E9', label: 'Rain on the basin (m³/s)', dash: true },
    { x: hist.map((p) => p.t), y: hist.map((p) => p.q), col: COL.ink, label: 'Flow at the outlet (m³/s)', width: 2.5 },
  ];

  return (
    <WidgetFrame title="One time step, in small" idea="A basin of 25 cells, each 100 m across. Step through one time step stage by stage, or play the whole storm. Click a cell to follow its numbers.">
      <div className="grid md:grid-cols-[1fr_1.15fr] gap-5 items-start">
        <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto select-none" role="img"
          aria-label={`Basin after ${fx(s.t / 60, 1)} minutes. Outlet flow ${fx(parts.Qout, 3)} cubic metres per second.`}>
          <defs>
            <marker id="os-a" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill={COL.grid} /></marker>
            <marker id="os-q" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="4" markerHeight="4" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill={stage === 3 ? COL.inflow : COL.outflow} /></marker>
          </defs>
          {z.map((_, k) => (
            <g key={k} onClick={() => setPick(k)} style={{ cursor: 'pointer' }}>
              <rect x={cx(k) - S / 2} y={cy(k) - S / 2} width={S} height={S} fill={blue(Math.max(V[k], 0) / AREA)} stroke="#CBD5E1" strokeWidth={1} />
              {/* soil room bar: brown = room left in the soil */}
              <rect x={cx(k) - S / 2 + 4} y={cy(k) + S / 2 - 9} width={(S - 8) * Math.min((stage >= 1 ? parts.roomNew[k] : s.room[k]) / 15, 1)} height={5} fill={COL.bed} opacity={0.75} />
            </g>
          ))}
          <rect x={cx(pk) - S / 2} y={cy(pk) - S / 2} width={S} height={S} fill="none" stroke={COL.ink} strokeWidth={3} pointerEvents="none" />
          {/* D8 arrows, or the outflow they carry */}
          {z.map((_, k) => {
            const d = ds[k];
            const x2 = d >= 0 ? cx(d) : cx(k), y2 = d >= 0 ? cy(d) : cy(k) + S * 0.85;
            const x1 = cx(k), y1 = cy(k);
            const fx1 = x1 + (x2 - x1) * 0.2, fy1 = y1 + (y2 - y1) * 0.2, fx2 = x1 + (x2 - x1) * 0.72, fy2 = y1 + (y2 - y1) * 0.72;
            const flowing = (stage < 0 || stage >= 2) && parts.Q[k] > 1e-5;
            return (
              <line key={'a' + k} x1={fx1} y1={fy1} x2={fx2} y2={fy2}
                stroke={flowing ? (stage === 3 ? COL.inflow : COL.outflow) : COL.grid} strokeWidth={flowing ? 1.5 + 5 * Math.min(parts.Q[k] / qMaxDraw, 1) : 1.2}
                markerEnd={flowing ? 'url(#os-q)' : 'url(#os-a)'} opacity={flowing ? 0.9 : 0.7} />
            );
          })}
          {/* rain */}
          {show(0) && parts.P > 0 && z.map((_, k) => (
            <line key={'r' + k} x1={cx(k) - 18} y1={cy(k) - 24} x2={cx(k) - 22} y2={cy(k) - 14} stroke="#56B4E9" strokeWidth={2} strokeLinecap="round" opacity={stage === 0 ? 1 : 0.5} />
          ))}
          <text x={cx(OUTLET)} y={H - 8} textAnchor="middle" fontSize="12" fontWeight="700" fill={COL.ink}>outlet ↓ {fx(parts.Qout, 3)} m³/s</text>
          <text x={PAD} y={18} fontSize="12" fill={COL.soft}>t = {fx(s.t / 60, 1)} min{parts.P > 0 ? ` · raining ${fx(parts.P, 0)} mm/h` : ' · rain has stopped'}</text>
        </svg>

        <div>
          <ol className="space-y-1.5">
            {STAGES.map((g, k) => (
              <li key={g.key} className={`rounded-lg border px-3 py-1.5 text-[12.5px] transition-colors ${stage === k ? 'border-sky-500 bg-sky-50' : 'border-slate-200 bg-white'}`}>
                <div className="flex items-center gap-2">
                  <span className="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-[11px] font-bold text-white" style={{ background: g.col }}>{'abcdef'[k]}</span>
                  <span className="font-semibold text-slate-900">{g.title}</span>
                  <span className="text-slate-600">{stageWords[k]}</span>
                </div>
                {(stage === k || stage < 0) && k !== 0 && (
                  <div className="mt-1 overflow-x-auto pl-7 text-[13px]"><Tex tex={stageTex[k]} /></div>
                )}
              </li>
            ))}
          </ol>
          <p className="mt-2 text-[11.5px] text-slate-500">
            Numbers for the outlined cell (row {Math.floor(pk / NC) + 1}, column {(pk % NC) + 1}), Δt = {DT} s. The soil here is a small stand-in
            (a store that fills, and a top that drinks at most {F_CAP} mm/h); Chapter 3 has MRRpy&apos;s real soil model. Brown bar: room left in the soil.
          </p>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2 mt-3">
        <Btn primary onClick={nextStage}>{stage < 0 ? 'One step, slowly: start' : stage < STAGES.length - 1 ? `Next: ${STAGES[stage + 1].title}` : 'Finish the step'}</Btn>
        <Btn onClick={() => { setStage(-1); if (st.current.t >= RUN_MIN * 60) reset(); setPlaying((p) => !p); }}>{playing ? 'Pause' : 'Play the storm'}</Btn>
        <Btn onClick={() => reset()}>Reset</Btn>
      </div>
      <div className="grid sm:grid-cols-2 gap-4 mt-2 items-end">
        <Slider label="Rain for the first 30 minutes" value={rain} min={0} max={80} step={1} display={`${rain} mm/h`} onChange={setRain} />
        <Toggle label="Soil before the storm" value={wet} onChange={(v) => { setWet(v); reset(v); }}
          options={[{ value: 'dry', label: 'Dry' }, { value: 'wet', label: 'Wet (after earlier rain)' }]} />
      </div>
      <div className="mt-3">
        <Chart series={series} xLabel="minutes" yLabel="m³/s" xMin={0} xMax={RUN_MIN} yMax={Math.max(0.5, (rain / 1000 / 3600) * AREA * NR * NC * 1.1)} height={190}
          ariaLabel={`Rain and outlet flow over ${RUN_MIN} minutes.`} />
        <SeriesKey series={series} />
      </div>
    </WidgetFrame>
  );
}
