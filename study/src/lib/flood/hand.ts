// ─────────────────────────────────────────────────────────────────────────────
// HAND flood mapping in the browser — a line-by-line port of MRRpy's
// core/inundation/network.py, rating.py and mapping.py (Level / FloodModel).
//
// Checked against MRRpy itself: scripts/check_flood_lib.ts compares every
// array below with scripts/fixtures/ch7_expected.json (made by
// scripts/export_ch7.py with the package's own functions).
//
// Grids are flat (row-major, i = r·nx + c). Networks are described as in the
// package:  ds[i] = downstream cell (-1 where water leaves),  order = cells
// downstream-first (every cell comes after the cell it drains to).
//
// No relative imports and only erasable TypeScript, so Node runs this file
// directly (type stripping) for the check script.
// ─────────────────────────────────────────────────────────────────────────────

// ── D8 codes (pysheds / pyflwdir) ────────────────────────────────────────────
//   N=64 NE=128 E=1 SE=2 S=4 SW=8 W=16 NW=32, 0 = outlet
export const DR = [-1, -1, 0, 1, 1, 1, 0, -1]; // N NE E SE S SW W NW
export const DC = [0, 1, 1, 1, 0, -1, -1, -1];
export const CODE = [64, 128, 1, 2, 4, 8, 16, 32]; // code of direction k
const TOWARD = [4, 8, 16, 32, 64, 128, 1, 2]; // code from the neighbour back
export const MOVE: Record<number, [number, number]> = {
  64: [-1, 0], 128: [-1, 1], 1: [0, 1], 2: [1, 1], 4: [1, 0], 8: [1, -1], 16: [0, -1], 32: [-1, -1],
};

// ── data helpers ─────────────────────────────────────────────────────────────
export function b64ToBytes(s: string): Uint8Array {
  const bin = atob(s);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

/** Elevations stored as int32 centimetres above zmin → metres. */
export function decodeZ(b64: string, zmin: number): Float64Array {
  const bytes = b64ToBytes(b64);
  const ints = new Int32Array(bytes.buffer, bytes.byteOffset, bytes.byteLength / 4);
  const z = new Float64Array(ints.length);
  // (zmin*100 + cm)/100 reproduces numpy's round(z*100)/100 exactly
  const z100 = Math.round(zmin * 100);
  for (let i = 0; i < ints.length; i++) z[i] = (z100 + ints[i]) / 100;
  return z;
}

// ── a min-heap on (key, insertion order), like Python's heapq of tuples ──────
class Heap {
  key: number[] = [];
  seq: number[] = [];
  val: number[] = [];
  get size() { return this.key.length; }
  private less(a: number, b: number) {
    return this.key[a] < this.key[b] || (this.key[a] === this.key[b] && this.seq[a] < this.seq[b]);
  }
  private swap(a: number, b: number) {
    const k = this.key[a]; this.key[a] = this.key[b]; this.key[b] = k;
    const s = this.seq[a]; this.seq[a] = this.seq[b]; this.seq[b] = s;
    const v = this.val[a]; this.val[a] = this.val[b]; this.val[b] = v;
  }
  push(key: number, seq: number, val: number) {
    this.key.push(key); this.seq.push(seq); this.val.push(val);
    let i = this.key.length - 1;
    while (i > 0) {
      const p = (i - 1) >> 1;
      if (!this.less(i, p)) break;
      this.swap(i, p); i = p;
    }
  }
  pop(): [number, number] {
    const k = this.key[0], v = this.val[0];
    const last = this.key.length - 1;
    this.swap(0, last);
    this.key.pop(); this.seq.pop(); this.val.pop();
    let i = 0;
    const n = this.key.length;
    for (;;) {
      const l = 2 * i + 1, r = l + 1;
      let m = i;
      if (l < n && this.less(l, m)) m = l;
      if (r < n && this.less(r, m)) m = r;
      if (m === i) break;
      this.swap(i, m); i = m;
    }
    return [k, v];
  }
}

function edgeCells(valid: Uint8Array, ny: number, nx: number): Uint8Array {
  const edge = new Uint8Array(ny * nx);
  for (let i = 0; i < ny * nx; i++) {
    if (!valid[i]) continue;
    const r = Math.floor(i / nx), c = i % nx;
    let e = r === 0 || c === 0 || r === ny - 1 || c === nx - 1;
    if (!e) for (let k = 0; k < 8; k++) if (!valid[(r + DR[k]) * nx + c + DC[k]]) { e = true; break; }
    edge[i] = e ? 1 : 0;
  }
  return edge;
}

export interface SearchStep {
  cell: number; // cell taken from the queue
  reached: number[]; // neighbours it reached (they drain to it)
}

/**
 * D8 directions by least-cost search (network.least_cost_d8): from the edge,
 * cells are reached lowest first and drain to the cell they were reached from.
 * With `fill`, the same search also raises every reached cell to at least the
 * level of the cell it came from (priority-flood filling, Barnes et al. 2014):
 * the conditioned DEM most tools map on. `steps` (optional) records the search.
 */
export function leastCostD8(
  z: Float64Array, ny: number, nx: number,
  opts: { valid?: Uint8Array; noOutlet?: Uint8Array; fill?: boolean; steps?: SearchStep[] } = {},
): { d8: Uint8Array; zFilled: Float64Array; reachOrder: Int32Array } {
  const n = ny * nx;
  const valid = opts.valid ?? new Uint8Array(n).fill(1);
  const edge = edgeCells(valid, ny, nx);
  let block = opts.noOutlet ? Uint8Array.from(opts.noOutlet, (b, i) => (b && valid[i] ? 1 : 0)) : new Uint8Array(n);
  let anyFree = false;
  for (let i = 0; i < n; i++) if (edge[i] && !block[i]) { anyFree = true; break; }
  if (!anyFree) block = new Uint8Array(n); // every edge blocked: all may drain
  const d8 = new Uint8Array(n);
  const done = new Uint8Array(n);
  const zf = Float64Array.from(z, (v, i) => (valid[i] ? v : Infinity));
  const reachOrder = new Int32Array(n).fill(-1);
  const heap = new Heap();
  let seq = 0, popped = 0;
  for (let i = 0; i < n; i++) {
    if (!valid[i] || block[i] || !edge[i]) continue;
    done[i] = 1;
    heap.push(zf[i], seq++, i);
  }
  while (heap.size) {
    const [, i] = heap.pop();
    reachOrder[i] = popped++;
    const r = Math.floor(i / nx), c = i % nx;
    const reached: number[] = [];
    for (let k = 0; k < 8; k++) {
      const rn = r + DR[k], cn = c + DC[k];
      if (rn < 0 || rn >= ny || cn < 0 || cn >= nx) continue;
      const j = rn * nx + cn;
      if (valid[j] && !done[j]) {
        done[j] = 1;
        d8[j] = TOWARD[k];
        if (opts.fill && zf[j] < zf[i]) zf[j] = zf[i];
        heap.push(zf[j], seq++, j);
        reached.push(j);
      }
    }
    if (opts.steps) opts.steps.push({ cell: i, reached });
  }
  return { d8, zFilled: zf, reachOrder };
}

/** Steepest-descent D8 on a DEM (ties: first direction N, NE, E, …). Flats → 0. */
export function steepestD8(z: Float64Array, ny: number, nx: number, dx: number): Uint8Array {
  const d8 = new Uint8Array(ny * nx);
  for (let r = 0; r < ny; r++) for (let c = 0; c < nx; c++) {
    const i = r * nx + c;
    let best = 0, code = 0;
    for (let k = 0; k < 8; k++) {
      const rn = r + DR[k], cn = c + DC[k];
      if (rn < 0 || rn >= ny || cn < 0 || cn >= nx) continue;
      const s = (z[i] - z[rn * nx + cn]) / (dx * (DR[k] && DC[k] ? Math.SQRT2 : 1));
      if (s > best) { best = s; code = CODE[k]; }
    }
    d8[i] = code;
  }
  return d8;
}

/** Flat downstream index and flow length (network.downstream_from_d8). */
export function downstreamFromD8(d8: Uint8Array, ny: number, nx: number, dx: number, valid?: Uint8Array) {
  const n = ny * nx;
  const ds = new Int32Array(n).fill(-1);
  const dist = new Float64Array(n).fill(dx);
  for (let i = 0; i < n; i++) {
    const m = MOVE[d8[i]];
    if (!m) continue;
    const rn = Math.floor(i / nx) + m[0], cn = (i % nx) + m[1];
    if (rn < 0 || rn >= ny || cn < 0 || cn >= nx) continue;
    const j = rn * nx + cn;
    if (valid && (!valid[i] || !valid[j])) continue;
    ds[i] = j;
    dist[i] = m[0] && m[1] ? dx * Math.SQRT2 : dx;
  }
  return { ds, dist };
}

/** Cells downstream-first, breadth-first from the cells whose water leaves. */
export function downstreamFirstOrder(ds: Int32Array): Int32Array {
  const n = ds.length;
  const nUp = new Int32Array(n + 1);
  for (let i = 0; i < n; i++) if (ds[i] >= 0) nUp[ds[i] + 1]++;
  for (let i = 0; i < n; i++) nUp[i + 1] += nUp[i];
  const up = new Int32Array(nUp[n]);
  const fill = nUp.slice(0, n);
  for (let i = 0; i < n; i++) { const d = ds[i]; if (d >= 0) up[fill[d]++] = i; }
  const order = new Int32Array(n);
  let head = 0;
  for (let i = 0; i < n; i++) if (ds[i] < 0) order[head++] = i;
  for (let k = 0; k < head; k++) {
    const i = order[k];
    for (let j = nUp[i]; j < nUp[i + 1]; j++) order[head++] = up[j];
  }
  return order.slice(0, head);
}

/** Drainage area [km²] (own cell + everything upstream, + extra entering). */
export function upstreamArea(order: Int32Array, ds: Int32Array, cellKm2: number, extra?: Float64Array) {
  const acc = new Float64Array(ds.length).fill(cellKm2);
  if (extra) for (let i = 0; i < acc.length; i++) acc[i] += extra[i];
  for (let k = order.length - 1; k >= 0; k--) {
    const i = order[k], d = ds[i];
    if (d >= 0) acc[d] += acc[i];
  }
  return acc;
}

/** First river (drain) cell down the flow path of every cell; -1 = none. */
export function nearestDrain(order: Int32Array, ds: Int32Array, isDrain: Uint8Array): Int32Array {
  const out = new Int32Array(ds.length).fill(-1);
  for (let k = 0; k < order.length; k++) {
    const i = order[k];
    if (isDrain[i]) out[i] = i;
    else if (ds[i] >= 0) out[i] = out[ds[i]];
  }
  return out;
}

/** Carve-only bed: river cells lowered (never raised) until no rise downstream. */
export function riverBedProfile(order: Int32Array, ds: Int32Array, isDrain: Uint8Array, z: Float64Array) {
  const bed = Float64Array.from(z);
  for (let k = order.length - 1; k >= 0; k--) {
    const i = order[k];
    if (!isDrain[i]) continue;
    const d = ds[i];
    if (d >= 0 && isDrain[d] && bed[i] < bed[d]) bed[d] = bed[i];
  }
  return bed;
}

/** Graded bed (2D): the carve-only bed with steps turned into ramps. */
export function gradedRiverBed(
  order: Int32Array, ds: Int32Array, dist: Float64Array, isDrain: Uint8Array, z: Float64Array,
  slopeReach: Float64Array, factor = 1.5, sFloor = 5e-5,
) {
  const out = riverBedProfile(order, ds, isDrain, z);
  for (let k = 0; k < order.length; k++) {
    const i = order[k], d = ds[i];
    if (d >= 0 && isDrain[i] && isDrain[d]) {
      const cap = out[d] + Math.max(factor * slopeReach[i], sFloor) * dist[i];
      if (out[i] > cap) out[i] = cap;
    }
  }
  return out;
}

/** Links (source/confluence → confluence) cut into ceil(L/maxLen) equal pieces. */
export function segmentReaches(order: Int32Array, ds: Int32Array, isDrain: Uint8Array, dist: Float64Array, maxLen: number) {
  const n = ds.length;
  const nDon = new Int32Array(n), donor = new Int32Array(n).fill(-1);
  for (let i = 0; i < n; i++) {
    if (!isDrain[i]) continue;
    const d = ds[i];
    if (d >= 0 && isDrain[d]) { nDon[d]++; donor[d] = i; }
  }
  const link = new Int32Array(n).fill(-1);
  const start = new Float64Array(n);
  const linkLen: number[] = [];
  for (let k = order.length - 1; k >= 0; k--) {
    const i = order[k];
    if (!isDrain[i]) continue;
    if (nDon[i] === 1) {
      const j = donor[i];
      link[i] = link[j];
      start[i] = start[j] + dist[j];
    } else {
      link[i] = linkLen.length;
      linkLen.push(0);
    }
    const end = start[i] + dist[i];
    if (end > linkLen[link[i]]) linkLen[link[i]] = end;
  }
  const nLink = linkLen.length;
  const nPiece = new Int32Array(nLink).fill(1), offset = new Int32Array(nLink);
  let tot = 0;
  for (let l = 0; l < nLink; l++) {
    if (maxLen > 0) nPiece[l] = Math.max(1, Math.ceil(linkLen[l] / maxLen - 1e-9));
    offset[l] = tot;
    tot += nPiece[l];
  }
  const reachOf = new Int32Array(n).fill(-1);
  const length = new Float64Array(tot);
  const outlet = new Int32Array(tot).fill(-1);
  const outPos = new Float64Array(tot).fill(-1);
  for (let i = 0; i < n; i++) {
    if (!isDrain[i]) continue;
    const l = link[i];
    const pieceLen = linkLen[l] / nPiece[l];
    let p = pieceLen > 0 ? Math.floor((start[i] + 0.5 * dist[i]) / pieceLen) : 0;
    if (p > nPiece[l] - 1) p = nPiece[l] - 1;
    const r = offset[l] + p;
    reachOf[i] = r;
    length[r] += dist[i];
    if (start[i] > outPos[r]) { outPos[r] = start[i]; outlet[r] = i; }
  }
  return { reachOf, length, outlet, link, nLink };
}

/** Drainage thresholds [km²] of the HAND levels (network.level_thresholds). */
export function levelThresholds(aChannel: number, aMax: number): number[] {
  const out = [aChannel];
  let a = aChannel * 10;
  while (a < 0.5 * aMax) { out.push(a); a *= 10; }
  return out;
}

/** Bed slope over ~reachM downstream (routing/surface.py::reach_slope). */
export function reachSlope(ds: Int32Array, z: Float64Array, dist: Float64Array, cellSize: number,
  faccum: Float64Array, slope1d: Float64Array, reachM: number, minSlope: number): Float64Array {
  const n = z.length;
  const k = Math.max(1, Math.ceil(reachM / cellSize));
  const idx = Int32Array.from({ length: n }, (_, i) => i);
  const L = new Float64Array(n);
  for (let s = 0; s < k; s++) for (let i = 0; i < n; i++) {
    const nx = ds[idx[i]];
    if (nx >= 0) { L[i] += dist[idx[i]]; idx[i] = nx; }
  }
  const S = new Float64Array(n);
  for (let i = 0; i < n; i++) S[i] = L[i] > 0 ? (z[i] - z[idx[i]]) / Math.max(L[i], 1e-9) : 0;
  // outlet / edge cells: reach slope of their largest upstream donor
  const mainDonor = new Int32Array(n).fill(-1);
  for (let i = 0; i < n; i++) {
    const d = ds[i];
    if (d < 0) continue;
    const m = mainDonor[d];
    // numpy lexsort((fa, ds)) keeps the last of equal fa → the larger index wins ties
    if (m < 0 || faccum[i] > faccum[m] || (faccum[i] === faccum[m] && i > m)) mainDonor[d] = i;
  }
  const out = new Float64Array(n);
  for (let i = 0; i < n; i++) {
    let s = S[i];
    if (L[i] <= 0) s = mainDonor[i] >= 0 ? S[mainDonor[i]] : slope1d[i];
    out[i] = Math.max(s, minSlope);
  }
  return out;
}

// ── rating curves (rating.py) ────────────────────────────────────────────────
export const DY_FINE = 0.05, Y_FINE_MAX = 10, DY_COARSE = 0.2, Y_CAP = 100;

export function stageGrid(yMax: number): Float64Array {
  const y: number[] = [];
  const top = Math.min(yMax, Y_FINE_MAX);
  for (let k = 0; k * DY_FINE <= top + 1e-9; k++) y.push(k * DY_FINE);
  if (yMax > Y_FINE_MAX + 1e-9)
    for (let k = 1; Y_FINE_MAX + k * DY_COARSE <= yMax + 1e-9; k++) y.push(Y_FINE_MAX + k * DY_COARSE);
  return Float64Array.from(y);
}

/** Plan area of each cell left for floodplain flow (rating.floodplain_area). */
export function floodplainArea(cellReach: Int32Array, hand: Float64Array, isDrain: Uint8Array,
  wCell: Float64Array, dist: Float64Array, cellArea: number, cellSize: number, nReach: number): Float64Array {
  const m = cellReach.length;
  const srt = Array.from({ length: m }, (_, i) => i);
  const hk = (i: number) => (Number.isNaN(hand[i]) ? Infinity : hand[i]);
  srt.sort((a, b) => cellReach[a] - cellReach[b] || hk(a) - hk(b) || a - b);
  const a = new Float64Array(m).fill(cellArea);
  const left = new Float64Array(nReach);
  for (const i of srt) {
    if (isDrain[i] && cellReach[i] >= 0) {
      a[i] = cellArea - Math.min(wCell[i] * dist[i], cellArea);
      const extra = (wCell[i] - cellSize) * dist[i];
      if (extra > 0) left[cellReach[i]] += extra;
    }
  }
  for (const i of srt) {
    const r = cellReach[i];
    if (r < 0 || isDrain[i] || left[r] <= 0) continue;
    const take = Math.min(a[i], left[r]);
    a[i] -= take;
    left[r] -= take;
  }
  return a;
}

/** Conveyance of the river strip: width W, roughness n, slot D below the DEM, stage y. */
export function slotConveyance(W: number, D: number, n: number, y: number): number {
  const h = Math.max(D + y, 0);
  const A = W * h;
  const R = A / Math.max(W + 2 * Math.min(h, D), 1e-12);
  return (1 / n) * A * Math.pow(R, 2 / 3);
}

export interface Rating { y: Float64Array; Q: Float64Array[]; A: Float64Array[] }

/** Synthetic rating curves Q_r(y) and flooded area A_r(y) (rating.rating_curves). */
export function ratingCurves(cellReach: Int32Array, hand: Float64Array, aFp: Float64Array, nFp: Float64Array,
  cellArea: number, L: ArrayLike<number>, S: ArrayLike<number>, W: ArrayLike<number>, D: ArrayLike<number>,
  nCh: ArrayLike<number>, y: Float64Array): Rating {
  const R = L.length, K = y.length;
  const F = Array.from({ length: R }, () => new Float64Array(K));
  const A = Array.from({ length: R }, () => new Float64Array(K));
  for (let i = 0; i < cellReach.length; i++) {
    const r = cellReach[i];
    let h = hand[i];
    if (r < 0 || !(h < y[K - 1])) continue;
    if (h < 0) h = 0;
    const w = aFp[i] / nFp[i];
    let k0 = 0;
    while (k0 < K && !(y[k0] > h)) k0++;
    for (let k = k0; k < K; k++) {
      F[r][k] += w * Math.pow(y[k] - h, 5 / 3);
      A[r][k] += cellArea;
    }
  }
  const Q = F.map((f, r) => {
    const q = new Float64Array(K);
    const s = Math.sqrt(S[r]), l = Math.max(L[r], 1e-9);
    for (let k = 0; k < K; k++) q[k] = s * (slotConveyance(W[r], D[r], nCh[r], y[k]) + f[k] / l);
    return q;
  });
  return { y, Q, A };
}

/** ratingCurves on a stage grid that doubles (to 100 m) until every reach fits. */
export function ratingCurvesFitting(qNeeded: ArrayLike<number>,
  args: Parameters<typeof ratingCurves> extends [...infer P, Float64Array] ? P : never, yMax = Y_FINE_MAX): Rating {
  for (;;) {
    const y = stageGrid(yMax);
    const rc = ratingCurves(...args, y);
    let fits = true;
    for (let r = 0; r < rc.Q.length; r++) if (qNeeded[r] > rc.Q[r][y.length - 1]) { fits = false; break; }
    if (yMax >= Y_CAP || fits) return rc;
    yMax = Math.min(2 * yMax, Y_CAP);
  }
}

/** Stage [m] for discharge q on one reach's curve (rating.stage_from_discharge). */
export function stageFromQ(Qr: ArrayLike<number>, y: ArrayLike<number>, q: number): { stage: number; clipped: boolean } {
  const K = y.length;
  if (!(q > Qr[0])) return { stage: 0, clipped: false };
  if (q >= Qr[K - 1]) return { stage: y[K - 1], clipped: true };
  let lo = 0, hi = K - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (Qr[mid] < q) lo = mid; else hi = mid;
  }
  const dq = Qr[hi] - Qr[lo];
  return { stage: y[lo] + (y[hi] - y[lo]) * (dq > 0 ? (q - Qr[lo]) / dq : 1), clipped: false };
}

// ── a whole flood map on a DEM (finegrid + mapping.Level / FloodModel) ───────
export interface HandGrid {
  ny: number; nx: number; dx: number; n: number;
  zRaw: Float64Array; d8: Uint8Array; ds: Int32Array; dist: Float64Array; order: Int32Array;
  zCond: Float64Array; area: Float64Array; river: Uint8Array; slopeReach: Float64Array;
  W: Float64Array; nFp: Float64Array; nCh: Float64Array; aChannel: number;
}

export interface GridOptions {
  aChannelKm2: number;
  outlets?: [number, number][]; // the only edge cells water may leave by (else every edge)
  extraKm2?: { cell: [number, number]; km2: number }[];
  nFloodplain?: number; nChannel?: number;
  width?: (areaKm2: number) => number; // channel width rule [m]
  reachM?: number; sFloor?: number;
  d8?: Uint8Array; // use these directions instead of the least-cost search
}

export const widthRule = (a: number) => 7.2 * Math.pow(0.6 * a, 0.5);

/** The flood-map network of a DEM: least-cost D8, drainage area, rivers, reach slopes. */
export function buildGrid(z: Float64Array, ny: number, nx: number, dx: number, o: GridOptions): HandGrid {
  const n = ny * nx;
  let noOutlet: Uint8Array | undefined;
  if (o.outlets) {
    noOutlet = new Uint8Array(n);
    for (let c = 0; c < nx; c++) { noOutlet[c] = 1; noOutlet[(ny - 1) * nx + c] = 1; }
    for (let r = 0; r < ny; r++) { noOutlet[r * nx] = 1; noOutlet[r * nx + nx - 1] = 1; }
    for (const [r, c] of o.outlets) noOutlet[r * nx + c] = 0;
  }
  const d8 = o.d8 ?? leastCostD8(z, ny, nx, { noOutlet }).d8;
  const { ds, dist } = downstreamFromD8(d8, ny, nx, dx);
  const order = downstreamFirstOrder(ds);
  const all = new Uint8Array(n).fill(1);
  const zCond = riverBedProfile(order, ds, all, z);
  let extra: Float64Array | undefined;
  if (o.extraKm2) {
    extra = new Float64Array(n);
    for (const e of o.extraKm2) extra[e.cell[0] * nx + e.cell[1]] += e.km2;
  }
  const area = upstreamArea(order, ds, (dx * dx) / 1e6, extra);
  const river = Uint8Array.from(area, (a) => (a >= o.aChannelKm2 ? 1 : 0));
  const sFloor = o.sFloor ?? 1e-4;
  const slopeLoc = Float64Array.from(ds, (d, i) => Math.max(d >= 0 ? (zCond[i] - zCond[d]) / dist[i] : sFloor, sFloor));
  const slopeReach = reachSlope(ds, zCond, dist, dx, area, slopeLoc, o.reachM ?? 1000, sFloor);
  const wf = o.width ?? widthRule;
  const W = Float64Array.from(area, (a, i) => (river[i] ? wf(a) : 0));
  return {
    ny, nx, dx, n, zRaw: z, d8, ds, dist, order, zCond, area, river, slopeReach, W,
    nFp: new Float64Array(n).fill(o.nFloodplain ?? 0.06), nCh: new Float64Array(n).fill(o.nChannel ?? 0.035),
    aChannel: o.aChannelKm2,
  };
}

export interface HandLevel {
  threshold: number;
  drains: Uint8Array;
  drainOf: Int32Array;
  bed: Float64Array; // carve-only bed of the drains
  hand: Float64Array; // NaN where no drain
  reachOf: Int32Array; // reach of each drain cell
  cellReach: Int32Array; // reach of each cell's drain
  nReach: number;
  L: Float64Array; S: Float64Array; W: Float64Array; nCh: Float64Array; area: Float64Array;
  outlet: Int32Array;
  rating: Rating;
}

/** HAND, reaches and rating curves of one drainage level (mapping.Level). */
export function handLevel(g: HandGrid, drains: Uint8Array, threshold: number, opts: {
  reachLenM?: number; qPeak?: ArrayLike<number>; slotDepth?: number;
} = {}): HandLevel & { qPeak: Float64Array } {
  const drainOf = nearestDrain(g.order, g.ds, drains);
  const bed = riverBedProfile(g.order, g.ds, drains, g.zRaw);
  const hand = new Float64Array(g.n);
  for (let i = 0; i < g.n; i++) hand[i] = drainOf[i] >= 0 ? Math.max(g.zRaw[i] - bed[drainOf[i]], 0) : NaN;
  const seg = segmentReaches(g.order, g.ds, drains, g.dist, opts.reachLenM ?? 1000);
  const R = seg.length.length;
  const cellReach = Int32Array.from(drainOf, (d) => (d >= 0 ? seg.reachOf[d] : -1));
  const cnt = new Float64Array(R), S = new Float64Array(R), W = new Float64Array(R), nCh = new Float64Array(R);
  const area = new Float64Array(R), qPeak = new Float64Array(R);
  for (let i = 0; i < g.n; i++) {
    if (!drains[i]) continue;
    const r = seg.reachOf[i];
    cnt[r]++; S[r] += g.slopeReach[i]; W[r] += g.W[i]; nCh[r] += g.nCh[i];
    if (g.area[i] > area[r]) area[r] = g.area[i];
    if (opts.qPeak && opts.qPeak[i] > qPeak[r]) qPeak[r] = opts.qPeak[i];
  }
  for (let r = 0; r < R; r++) { const c = Math.max(cnt[r], 1); S[r] /= c; W[r] /= c; nCh[r] /= c; }
  const aFp = floodplainArea(cellReach, hand, drains, g.W, g.dist, g.dx * g.dx, g.dx, R);
  const D = new Float64Array(R).fill(opts.slotDepth ?? 0); // 0: nothing below the DEM
  const rating = ratingCurvesFitting(qPeak, [cellReach, hand, aFp, g.nFp, g.dx * g.dx, seg.length, S, W, D, nCh]);
  return {
    threshold, drains, drainOf, bed, hand, reachOf: seg.reachOf, cellReach, nReach: R,
    L: seg.length, S, W, nCh, area, outlet: seg.outlet, rating, qPeak,
  };
}

/** Depth at every cell for reach stages (R,). */
export function levelDepth(lev: HandLevel, stage: ArrayLike<number>): Float64Array {
  const d = new Float64Array(lev.hand.length);
  for (let i = 0; i < d.length; i++) {
    const r = lev.cellReach[i];
    if (r >= 0) d[i] = Math.max(stage[r] - lev.hand[i], 0);
  }
  return d;
}

export interface FloodMap {
  levels: (HandLevel & { qPeak: Float64Array; stage: Float64Array; clipped: Uint8Array })[];
  depth: Float64Array; // deepest water of all levels
  level: Int8Array; // which level gave it (-1 = dry)
}

/**
 * HAND flood map for a peak discharge at every river cell (mapping.FloodModel
 * with backwater levels). qRiver: (n,) discharge [m³/s], read at river cells.
 */
export function floodMap(g: HandGrid, qRiver: ArrayLike<number>, opts: {
  backwater?: boolean; reachLenM?: number; slotDepth?: number;
} = {}): FloodMap {
  let aMax = 0;
  for (let i = 0; i < g.n; i++) if (g.river[i] && g.area[i] > aMax) aMax = g.area[i];
  const thr = opts.backwater === false ? [g.aChannel] : levelThresholds(g.aChannel, aMax);
  const levels: FloodMap['levels'] = [];
  for (let k = 0; k < thr.length; k++) {
    const drains = Uint8Array.from(g.river, (v, i) => (v && (k === 0 || g.area[i] >= thr[k]) ? 1 : 0));
    if (!drains.some((v) => v)) break;
    const lev = handLevel(g, drains, thr[k], { reachLenM: opts.reachLenM, qPeak: qRiver, slotDepth: opts.slotDepth });
    const stage = new Float64Array(lev.nReach), clipped = new Uint8Array(lev.nReach);
    for (let r = 0; r < lev.nReach; r++) {
      const s = stageFromQ(lev.rating.Q[r], lev.rating.y, lev.qPeak[r]);
      stage[r] = s.stage; clipped[r] = s.clipped ? 1 : 0;
    }
    levels.push({ ...lev, stage, clipped });
  }
  const depth = new Float64Array(g.n), level = new Int8Array(g.n).fill(-1);
  levels.forEach((lev, k) => {
    const d = levelDepth(lev, lev.stage);
    for (let i = 0; i < g.n; i++) if (d[i] > depth[i]) { depth[i] = d[i]; level[i] = k; }
  });
  return { levels, depth, level };
}

// ── the course's synthetic valley ────────────────────────────────────────────
export interface ValleyData {
  ny: number; nx: number; dx: number; zmin: number; z_cm: string;
  outlet: [number, number]; entry: [number, number];
  aEnterKm2: number; aChannelKm2: number; qSpecific: number; nFloodplain: number; nChannel: number;
}

export function valleyGrid(v: ValleyData, z?: Float64Array): HandGrid {
  return buildGrid(z ?? decodeZ(v.z_cm, v.zmin), v.ny, v.nx, v.dx, {
    aChannelKm2: v.aChannelKm2, outlets: [v.outlet], extraKm2: [{ cell: v.entry, km2: v.aEnterKm2 }],
    nFloodplain: v.nFloodplain, nChannel: v.nChannel,
  });
}

/** Discharge at every river cell = specific discharge × drainage area. */
export function specificQ(g: HandGrid, qPerKm2: number): Float64Array {
  return Float64Array.from(g.area, (a, i) => (g.river[i] ? qPerKm2 * a : 0));
}
