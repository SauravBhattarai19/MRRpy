// Checks the browser routing code (src/lib/routing/route.ts) against MRRpy itself.
//
//   node scripts/check_route_lib.ts          (Node ≥ 23: runs TypeScript directly)
//
// The expected numbers come from scripts/export_ch4.py: MRRpy's own initialise_grid +
// run_time_loop on the same small rivers. Exits non-zero on any mismatch.
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';
import { stripGrid, runRouting, type RouteConfig } from '../src/lib/routing/route.ts';

const here = dirname(fileURLToPath(import.meta.url));
const rivers = JSON.parse(readFileSync(join(here, '../src/data/ch4/rivers.json'), 'utf8'));
const exp = JSON.parse(readFileSync(join(here, 'fixtures/ch4_expected.json'), 'utf8'));
const STRIDE: number = exp.field_stride ?? 1;

let fails = 0;
function check(name: string, ok: boolean, detail = '') {
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? '  ' + detail : ''}`);
  if (!ok) fails++;
}
const relDiff = (a: number[], b: number[]) => {
  let m = 0, s = 0;
  for (let i = 0; i < b.length; i++) { m = Math.max(m, Math.abs(a[i] - b[i])); s = Math.max(s, Math.abs(b[i])); }
  return a.length === b.length ? m / Math.max(s, 1e-30) : Infinity;
};

// 1. the grid MRRpy builds for each river
for (const [key, r] of Object.entries<any>(rivers)) {
  const g = stripGrid(r.z, r.dx, r.B, r.n);
  const e = exp.grids[key];
  check(`${key}: bed`, relDiff(g.dem, e.dem_1d) === 0);
  check(`${key}: bed slope`, relDiff(g.slope, e.slope_1d) < 1e-15);
  check(`${key}: flow length`, relDiff(g.dist, e.dist_1d) === 0);
  check(`${key}: downstream map`, g.ds.every((d, i) => d === e.ds_idx[i]));
  check(`${key}: channel width`, relDiff(g.width, e.width_1d) === 0);
  check(`${key}: storage footprint`, relDiff(g.store, e.store_area_1d) === 0);
  check(`${key}: Manning's n`, relDiff(g.nMan, e.n_1d) === 0);
  check(`${key}: channel cells`, g.chan.every((c, i) => Number(c) === e.chan_mask_1d[i]));
}

// 2. the routed river, every scheme
const KEYS: Record<string, keyof RouteConfig> = {
  CFL_DT_MAX: 'cflDtMax', ADAPTIVE_TIMESTEP: 'adaptive', TIME_STEP_SECONDS: 'timeStep',
  IMPLICIT_THETA: 'implicitTheta', IMPLICIT_RELAX: 'implicitRelax',
  OUTPUT_INTERVAL_SECONDS: 'outInterval', IMPLICIT_CFL_TARGET: 'implicitCfl',
};
for (const run of exp.runs) {
  const r = rivers[run.river];
  const g = stripGrid(r.z, r.dx, r.B, r.n);
  const cfg: RouteConfig = {
    scheme: run.scheme, hours: r.hours, outInterval: exp.out_interval,
    inflow: { cell: 0, t: r.inflow.t, q: r.inflow.q },
  };
  for (const [k, v] of Object.entries<any>(run.extra)) (cfg as any)[KEYS[k]] = v;
  const res = runRouting(g, cfg);
  const tag = `${run.river} ${run.scheme}${Object.keys(run.extra).length ? ' ' + JSON.stringify(run.extra) : ''}`;
  check(`${tag}: steps`, res.steps === run.steps, `${res.steps} vs ${run.steps}`);
  check(`${tag}: output times`, relDiff(res.t, run.t) < 1e-12);
  const dQ = relDiff(res.Q, run.Q);
  check(`${tag}: outlet hydrograph`, dQ < 1e-9, `max rel diff ${dQ.toExponential(2)}`);
  // fields are float32 in MRRpy's archive
  let dV = 0, dq = 0;
  run.volume.forEach((row: number[], k: number) => { dV = Math.max(dV, relDiff(res.frames[k * STRIDE].volume, row)); });
  run.discharge.forEach((row: number[], k: number) => { dq = Math.max(dq, relDiff(res.frames[k * STRIDE].q, row)); });
  check(`${tag}: stored water, every cell and time`, dV < 1e-6, dV.toExponential(2));
  check(`${tag}: outflow, every cell and time`, dq < 1e-6, dq.toExponential(2));
  // MRRpy prints its closure error as a percentage of the input
  const m = /Closure error\s*:.*?\(([-+\d.e]+) %/.exec(run.log_tail);
  const mrr = m ? Number(m[1]) / 100 : NaN;
  check(`${tag}: mass balance as MRRpy reports it`, Math.abs(res.closure - mrr) < Math.max(1e-9, 0.01 * Math.abs(mrr)),   // printed to 3 digits
    `${res.closure.toExponential(2)} vs ${mrr.toExponential(2)}`);
}

console.log(fails ? `\n${fails} check(s) FAILED` : '\nall checks passed');
process.exit(fails ? 1 : 0);
