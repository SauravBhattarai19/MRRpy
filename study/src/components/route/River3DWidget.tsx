'use client';

// The hook of the routing chapters: the River Lab's flood, drawn in 3-D on a valley.
// Drag to rotate. The water comes from MRRpy's router (kinematic, default settings).

import React, { useEffect, useRef, useState } from 'react';
import { WidgetFrame, Slider, Toggle } from '../flood/ui';
import { Btn, fx, useTicker } from './kit';
import { RIVERS, RIVER_KEYS, runRiver, riverGrid, type RiverKey } from './river';

const ACROSS = 9;                  // valley columns across the river (channel in the middle)

export default function River3DWidget() {
  const [river, setRiver] = useState<RiverKey>('mountain');
  const [hour, setHour] = useState(0.6);
  const [playing, setPlaying] = useState(true);
  const [az, setAz] = useState(-38);
  const [tilt, setTilt] = useState(52);
  const [exag, setExag] = useState(1);
  const ref = useRef<HTMLCanvasElement>(null);
  const drag = useRef<{ x: number; y: number } | null>(null);

  const R = RIVERS[river];
  const g = riverGrid(river);
  const run = runRiver(river, 'kinematic');
  const h1 = 6;
  useTicker(playing, (s) => setHour((x) => (x + s * 0.6 > h1 ? -0.5 : x + s * 0.6)));
  const k = Math.min(run.frames.length - 1, Math.max(0, Math.round((R.spinup + hour * 3600) / R.outInterval) - 1));
  const depth = run.frames[k].depth;
  const q = run.frames[k].q;

  useEffect(() => {
    const cv = ref.current;
    if (!cv) return;
    const ctx = cv.getContext('2d');
    if (!ctx) return;
    const W = cv.width, H = cv.height;
    ctx.clearRect(0, 0, W, H);
    const N = g.n, M = ACROSS;
    const zMin = Math.min(...g.dem);
    const span = Math.max(...g.dem) - zMin;
    const hScale = (exag * 10) / Math.max(span + 6, 10);              // relief → world units
    const phi = (az * Math.PI) / 180, th = (tilt * Math.PI) / 180;
    // orthographic projection (study/claude.md), then fitted to the canvas
    const proj = (wxi: number, wy: number, wzj: number) => {
      const wx = wxi - N / 2, wz = (wzj - (M - 1) / 2) * 1.5;
      return {
        x: wx * Math.cos(phi) - wz * Math.sin(phi),
        y: wx * Math.sin(phi) * Math.sin(th) - wy * Math.cos(th) + wz * Math.cos(phi) * Math.sin(th),
        d: wx * Math.sin(phi) + wz * Math.cos(phi),
      };
    };
    let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
    for (const i of [0, N]) for (const j of [0, M - 1]) for (const zz of [0, (span + 12) * hScale]) {
      const p = proj(i, zz, j);
      x0 = Math.min(x0, p.x); x1 = Math.max(x1, p.x); y0 = Math.min(y0, p.y); y1 = Math.max(y1, p.y);
    }
    const scale = 0.9 * Math.min(W / (x1 - x0), H / (y1 - y0));
    const P = (wxi: number, wy: number, wzj: number) => {
      const p = proj(wxi, wy, wzj);
      return { x: (p.x - (x0 + x1) / 2) * scale + W / 2, y: (p.y - (y0 + y1) / 2) * scale + H / 2, d: p.d };
    };
    // ground height of node (i, j): the river bed plus banks that rise away from the channel
    const ground = (i: number, j: number) => {
      const off = Math.abs(j - (M - 1) / 2);
      const zi = g.dem[Math.min(N - 1, Math.max(0, i))];
      return (zi - zMin) + (off <= 1 ? 0 : 0.9 * (off - 1) ** 1.2 + 4.5);
    };
    const water = (i: number) => {
      const ii = Math.min(N - 1, Math.max(0, i));
      return g.dem[ii] - zMin + depth[ii] * 1.0;
    };
    type Quad = { pts: { x: number; y: number }[]; d: number; fill: string };
    const quads: Quad[] = [];
    const sun = (dzx: number, dzy: number) => {
      const nx = -dzx, ny = -dzy, nz = 1;
      const len = Math.hypot(nx, ny, nz);
      return Math.max(0, (nx * -0.6 + ny * -0.5 + nz * 0.62) / len);
    };
    for (let i = 0; i < N; i++) {
      for (let j = 0; j < M - 1; j++) {
        const zs = [ground(i, j), ground(i + 1, j), ground(i + 1, j + 1), ground(i, j + 1)];
        const pts = [P(i, zs[0] * hScale, j), P(i + 1, zs[1] * hScale, j), P(i + 1, zs[2] * hScale, j + 1), P(i, zs[3] * hScale, j + 1)];
        const shade = 0.78 + 0.28 * sun((zs[1] - zs[0]) * hScale, (zs[3] - zs[0]) * hScale);
        const isBed = Math.abs(j + 0.5 - (M - 1) / 2) <= 1;
        const base = isBed ? [176, 146, 108] : [196, 208, 168];
        quads.push({ pts, d: (pts[0].d + pts[2].d) / 2, fill: `rgb(${base.map((c) => Math.round(c * shade)).join(',')})` });
      }
      // water over the channel strip (between the two channel walls), at the water level
      const wl0 = water(i), wl1 = water(i + 1);
      if (depth[i] > 0.01) {
        const j0 = (M - 1) / 2 - 1, j1 = (M - 1) / 2 + 1;
        const pts = [P(i, wl0 * hScale, j0), P(i + 1, wl1 * hScale, j0), P(i + 1, wl1 * hScale, j1), P(i, wl0 * hScale, j1)];
        const deep = Math.min(1, depth[i] / 4);
        quads.push({ pts, d: (pts[0].d + pts[2].d) / 2 + 0.01, fill: `rgba(${Math.round(120 - 100 * deep)},${Math.round(175 - 95 * deep)},${Math.round(225 - 60 * deep)},0.92)` });
      }
    }
    quads.sort((a, b) => a.d - b.d);
    for (const qd of quads) {
      ctx.beginPath();
      qd.pts.forEach((p, n) => (n ? ctx.lineTo(p.x, p.y) : ctx.moveTo(p.x, p.y)));
      ctx.closePath();
      ctx.fillStyle = qd.fill;
      ctx.fill();
      ctx.strokeStyle = 'rgba(0,0,0,0.06)';
      ctx.stroke();
    }
    ctx.fillStyle = '#1F2430';
    ctx.font = '600 22px system-ui, sans-serif';
    const top = P(0, ground(0, (M - 1) / 2) * hScale + 3, (M - 1) / 2);
    const bot = P(N, ground(N - 1, (M - 1) / 2) * hScale + 3, (M - 1) / 2);
    ctx.fillText('flood enters', top.x - 60, top.y - 10);
    ctx.fillText('outlet', bot.x - 30, bot.y - 10);
  }, [g, depth, az, tilt, exag]);

  const onDown = (e: React.PointerEvent) => { drag.current = { x: e.clientX, y: e.clientY }; (e.target as Element).setPointerCapture(e.pointerId); };
  const onMove = (e: React.PointerEvent) => {
    if (!drag.current) return;
    setAz((a) => a + (e.clientX - drag.current!.x) * 0.4);
    setTilt((t) => Math.min(85, Math.max(15, t - (e.clientY - drag.current!.y) * 0.3)));
    drag.current = { x: e.clientX, y: e.clientY };
  };
  const peakCell = q.indexOf(Math.max(...q));

  return (
    <WidgetFrame title="A flood rolling down a river" idea="The water comes from MRRpy's router. Drag the picture to turn it. The rest of the chapter takes this apart, one rule at a time.">
      <div className="flex flex-wrap gap-3 items-center justify-between">
        <Toggle label="River" value={river} onChange={(v) => setRiver(v as RiverKey)}
          options={RIVER_KEYS.map((key) => ({ value: key, label: RIVERS[key].label }))} />
        <div className="flex gap-2">
          <Btn primary onClick={() => setPlaying((p) => !p)}>{playing ? 'Pause' : 'Play'}</Btn>
          <Btn onClick={() => { setAz(-38); setTilt(52); }}>Reset view</Btn>
        </div>
      </div>
      <canvas ref={ref} width={1280} height={560} role="img"
        aria-label={`3-D view of the ${R.label} river, ${fx(hour, 1)} hours into the flood. The largest flow, ${fx(q[peakCell], 0)} cubic metres per second, is at ${fx((peakCell + 0.5) * g.dx / 1000, 1)} km.`}
        className="w-full h-auto mt-2 rounded-lg bg-gradient-to-b from-sky-50 to-white touch-none cursor-grab"
        onPointerDown={onDown} onPointerMove={onMove} onPointerUp={() => (drag.current = null)} />
      <div className="grid sm:grid-cols-3 gap-4 mt-2">
        <Slider label="Time since the flood began" value={hour} min={-0.5} max={h1} step={R.outInterval / 3600}
          display={`${fx(hour, 1)} h`} onChange={(v) => { setPlaying(false); setHour(v); }} />
        <Slider label="Height exaggeration" value={exag} min={0.4} max={2.5} step={0.1} display={`× ${exag.toFixed(1)}`} onChange={setExag} />
        <Slider label="Turn" value={az} min={-180} max={180} step={1} display={`${Math.round(az)}°`} onChange={setAz} />
      </div>
      <p className="text-[12px] text-slate-500 mt-2">
        Largest flow right now: {fx(q[peakCell], 0)} m³/s at {fx((peakCell + 0.5) * g.dx / 1000, 1)} km. Darker blue = deeper water. Valley sides drawn for the eye; MRRpy routes the channel only.
      </p>
    </WidgetFrame>
  );
}
