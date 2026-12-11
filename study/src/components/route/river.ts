// The three small rivers of the routing chapters and a cached runner. The rivers and
// the flood are the ones scripts/export_ch4.py ran through MRRpy; route.ts is checked
// against those runs (npm run check-route).

import riversJson from '@/data/ch4/rivers.json';
import { stripGrid, runRouting, type Grid, type RouteConfig, type RouteResult, type Scheme } from '@/lib/routing/route';

export type RiverKey = 'steady' | 'mountain' | 'lake';
export type River = {
  label: string; dx: number; B: number; n: number; z: number[];
  segments: [number, number][];
  inflow: { t: number[]; q: number[] };
  hours: number; outInterval: number; spinup: number;
};
export const RIVERS = riversJson as unknown as Record<RiverKey, River>;
export const RIVER_KEYS: RiverKey[] = ['steady', 'mountain', 'lake'];

export const SCHEME_LABEL: Record<Scheme, string> = {
  kinematic: 'Kinematic',
  muskingum: 'Muskingum–Cunge',
  diffusive_implicit: 'Diffusion wave',
};
// Okabe–Ito: blue, vermillion-free (vermillion means outflow), reddish purple.
export const SCHEME_COL: Record<Scheme, string> = {
  kinematic: '#0072B2',
  muskingum: '#E69F00',
  diffusive_implicit: '#009E73',
};

const grids = new Map<RiverKey, Grid>();
export function riverGrid(key: RiverKey): Grid {
  let g = grids.get(key);
  if (!g) {
    const r = RIVERS[key];
    g = stripGrid(r.z, r.dx, r.B, r.n);
    grids.set(key, g);
  }
  return g;
}

export function riverConfig(key: RiverKey, scheme: Scheme, extra: Partial<RouteConfig> = {}): RouteConfig {
  const r = RIVERS[key];
  return {
    scheme, hours: r.hours, outInterval: r.outInterval,
    inflow: { cell: 0, t: r.inflow.t, q: r.inflow.q }, ...extra,
  };
}

const cache = new Map<string, RouteResult>();
/** MRRpy's router on one of the rivers (memoised). */
export function runRiver(key: RiverKey, scheme: Scheme, extra: Partial<RouteConfig> = {}): RouteResult {
  const id = `${key}|${scheme}|${JSON.stringify(extra)}`;
  let res = cache.get(id);
  if (!res) {
    res = runRouting(riverGrid(key), riverConfig(key, scheme, extra));
    cache.set(id, res);
    if (cache.size > 40) cache.delete(cache.keys().next().value as string);
  }
  return res;
}

/** Hours since the flood started entering the river. */
export const floodHours = (key: RiverKey, tSeconds: number) => (tSeconds - RIVERS[key].spinup) / 3600;

/** The inflow hydrograph sampled for a chart, in flood hours. */
export function inflowSeries(key: RiverKey, h0: number, h1: number) {
  const r = RIVERS[key];
  const x: number[] = [], y: number[] = [];
  for (let k = 0; k <= 200; k++) {
    const h = h0 + (k / 200) * (h1 - h0);
    const t = r.spinup + h * 3600;
    let q = r.inflow.q[r.inflow.q.length - 1];
    for (let j = 1; j < r.inflow.t.length; j++) {
      if (t <= r.inflow.t[j]) {
        const f = (t - r.inflow.t[j - 1]) / (r.inflow.t[j] - r.inflow.t[j - 1]);
        q = r.inflow.q[j - 1] + f * (r.inflow.q[j] - r.inflow.q[j - 1]);
        break;
      }
    }
    x.push(h); y.push(q);
  }
  return { x, y };
}

export function peakOf(x: number[], y: number[], from = -Infinity) {
  let k = -1;
  for (let i = 0; i < y.length; i++) if (x[i] >= from && (k < 0 || y[i] > y[k])) k = i;
  return k < 0 ? { x: NaN, y: NaN } : { x: x[k], y: y[k] };
}
