// The D8 tree, as MRRpy builds and walks it — a line-by-line TypeScript port.
//
//   fillDepressions     pyflwdir.dem.fill_depressions (MRRpy's default DEM engine)
//   upstreamArea        pyflwdir FlwdirRaster.upstream_area(unit="cell")
//   topologicalOrder    MRRpy/core/routing/terrain.py::topological_order
//   buildDownstreamMap  MRRpy/core/routing/terrain.py::build_downstream_map
//   strahlerOrder       MRRpy/core/routing/terrain.py::compute_strahler_order
//   scatterAdd          MRRpy/utils/gpu_utils.py::scatter_add (np.add.at)
//   mcSweep             MRRpy/core/routing/hydraulics.py::_mc_sweep
//   sweepSolve          MRRpy/core/routing/implicit.py::_sweep_solve
//   childrenCsr         MRRpy/core/routing/implicit.py::_build_children_csr
//
// Grids are row-major flat arrays (index = r * nx + c). Checked against MRRpy by
// scripts/check_tree_lib.ts. No relative imports, erasable TypeScript only, so
// Node runs this file directly.

/** D8 code → [row step, col step] (terrain.D8_MOVE; ESRI/pysheds/pyflwdir codes). */
export const D8_MOVE: Record<number, [number, number]> = {
  64: [-1, 0], 128: [-1, 1], 1: [0, 1], 2: [1, 1],
  4: [1, 0], 8: [1, -1], 16: [0, -1], 32: [-1, -1],
};
export const D8_NAME: Record<number, string> = {
  64: 'N', 128: 'NE', 1: 'E', 2: 'SE', 4: 'S', 8: 'SW', 16: 'W', 32: 'NW',
};
// pyflwdir.core_d8._us: the code of a neighbour at (dr, dc) that points back to the centre
const US: number[][] = [[2, 4, 8], [1, 0, 16], [128, 64, 32]];

// ── priority-flood fill + D8 (Wang & Liu 2006, as pyflwdir implements it) ─────
type Item = [number, number, number, number]; // (float32 z, on-edge flag, r, c)
function less(a: Item, b: Item) {
  for (let k = 0; k < 4; k++) if (a[k] !== b[k]) return a[k] < b[k];
  return false;
}
class MinHeap {
  a: Item[] = [];
  get size() { return this.a.length; }
  push(x: Item) {
    const a = this.a; a.push(x);
    let i = a.length - 1;
    while (i > 0) {
      const p = (i - 1) >> 1;
      if (!less(a[i], a[p])) break;
      [a[i], a[p]] = [a[p], a[i]]; i = p;
    }
  }
  pop(): Item {
    const a = this.a, top = a[0], last = a.pop()!;
    if (a.length) {
      a[0] = last;
      let i = 0;
      for (;;) {
        const l = 2 * i + 1, r = l + 1;
        let m = i;
        if (l < a.length && less(a[l], a[m])) m = l;
        if (r < a.length && less(a[r], a[m])) m = r;
        if (m === i) break;
        [a[i], a[m]] = [a[m], a[i]]; i = m;
      }
    }
    return top;
  }
}

/**
 * Fill every pit to its spill level and give every cell its D8 code in one
 * priority-flood sweep from the grid edge. A cell points back to the neighbour
 * the flood reached it from; edge cells the flood starts from keep code 0
 * (outlets). Returns the filled DEM and the D8 codes.
 */
export function fillDepressions(z: ArrayLike<number>, ny: number, nx: number) {
  const n = ny * nx;
  const delv = new Float64Array(n);
  const done = new Uint8Array(n);
  const queued = new Uint8Array(n);
  const d8 = new Int32Array(n);
  const q = new MinHeap();
  for (let r = 0; r < ny; r++) for (let c = 0; c < nx; c++) {
    if (r === 0 || c === 0 || r === ny - 1 || c === nx - 1) {
      queued[r * nx + c] = 1;
      q.push([Math.fround(z[r * nx + c]), 1, r, c]);
    }
  }
  while (q.size) {
    const [z0, , r0, c0] = q.pop();
    for (let dr = -1; dr <= 1; dr++) for (let dc = -1; dc <= 1; dc++) {
      const r = r0 + dr, c = c0 + dc;
      if (r < 0 || r === ny || c < 0 || c === nx) continue;
      const i = r * nx + c;
      if (done[i]) continue;
      let z1 = z[i];
      const dz = z0 - z1;
      if (dz > 0) { delv[i] = dz; z1 += dz; }
      if (!queued[i]) { q.push([Math.fround(z1), 0, r, c]); queued[i] = 1; }
      done[i] = 1;
      d8[i] = US[dr + 1][dc + 1];
    }
  }
  const filled = Array.from(z, (v, i) => v + delv[i]);
  return { filled, d8: Array.from(d8) };
}

/** Flat index of each cell's downstream cell, or −1 (pit/outlet or off the grid). */
export function downstreamOf(d8: ArrayLike<number>, ny: number, nx: number): number[] {
  const out = new Array<number>(ny * nx).fill(-1);
  for (let i = 0; i < ny * nx; i++) {
    const mv = D8_MOVE[d8[i]];
    if (!mv) continue;
    const r = Math.floor(i / nx) + mv[0], c = (i % nx) + mv[1];
    if (r >= 0 && r < ny && c >= 0 && c < nx) out[i] = r * nx + c;
  }
  return out;
}

/** Number of cells draining through each cell, itself included (flow accumulation). */
export function upstreamArea(d8: ArrayLike<number>, ny: number, nx: number): number[] {
  const n = ny * nx, ds = downstreamOf(d8, ny, nx);
  const nUp = new Int32Array(n);
  for (let i = 0; i < n; i++) if (ds[i] >= 0) nUp[ds[i]]++;
  const fa = new Array<number>(n).fill(1);
  const stack: number[] = [];
  for (let i = 0; i < n; i++) if (nUp[i] === 0) stack.push(i);
  while (stack.length) {
    const i = stack.pop()!, d = ds[i];
    if (d < 0) continue;
    fa[d] += fa[i];
    if (--nUp[d] === 0) stack.push(d);
  }
  return fa;
}

/** Cells whose water reaches `outlet` (the watershed), by upstream search. */
export function basinMask(d8: ArrayLike<number>, ny: number, nx: number, outlet: number): boolean[] {
  const n = ny * nx, ds = downstreamOf(d8, ny, nx);
  const kids: number[][] = Array.from({ length: n }, () => []);
  for (let i = 0; i < n; i++) if (ds[i] >= 0) kids[ds[i]].push(i);
  const mask = new Array<boolean>(n).fill(false);
  const stack = [outlet];
  mask[outlet] = true;
  while (stack.length) for (const k of kids[stack.pop()!]) { mask[k] = true; stack.push(k); }
  return mask;
}

/**
 * terrain.topological_order: the active cells sorted by flow accumulation,
 * smallest first (upstream → downstream). Returns flat grid indices.
 * NumPy's argsort does not promise an order among cells with equal
 * accumulation; this one keeps them in grid (row-major) order.
 */
export function topologicalOrder(fa: ArrayLike<number>, mask: ArrayLike<boolean | number>): number[] {
  const cells: number[] = [];
  for (let i = 0; i < fa.length; i++) if (mask[i]) cells.push(i);
  return cells
    .map((cell, k) => ({ cell, k }))
    .sort((a, b) => fa[a.cell] - fa[b.cell] || a.k - b.k)
    .map((x) => x.cell);
}

/**
 * terrain.build_downstream_map: for the cell at position i of `order`, the
 * position of its downstream cell in `order`, or −1 if it drains off the mask
 * (the outlet, or an edge cell in whole-DEM mode).
 */
export function buildDownstreamMap(
  order: ArrayLike<number>, d8: ArrayLike<number>, mask: ArrayLike<boolean | number>, ny: number, nx: number,
): number[] {
  const pos = new Map<number, number>();
  for (let i = 0; i < order.length; i++) pos.set(order[i], i);
  const ds = downstreamOf(d8, ny, nx);
  return Array.from(order, (cell) => {
    const d = ds[cell];
    return d >= 0 && mask[d] ? pos.get(d)! : -1;
  });
}

/** terrain.compute_strahler_order (cells in topological order). */
export function strahlerOrder(dsIdx: ArrayLike<number>): number[] {
  const n = dsIdx.length;
  const order = new Array<number>(n).fill(1);
  const maxOrder = new Int32Array(n), maxCount = new Int32Array(n);
  for (let i = 0; i < n; i++) {
    if (maxOrder[i] === 0) order[i] = 1;
    else if (maxCount[i] >= 2) order[i] = maxOrder[i] + 1;
    else order[i] = maxOrder[i];
    const ds = dsIdx[i];
    if (ds >= 0) {
      if (order[i] > maxOrder[ds]) { maxOrder[ds] = order[i]; maxCount[ds] = 1; }
      else if (order[i] === maxOrder[ds]) maxCount[ds] += 1;
    }
  }
  return order;
}

/** dst[idx[k]] += src[k] for every k (np.add.at / cupyx.scatter_add). */
export function scatterAdd(dst: number[], idx: ArrayLike<number>, src: ArrayLike<number>) {
  for (let k = 0; k < idx.length; k++) dst[idx[k]] += src[k];
  return dst;
}

/**
 * hydraulics._mc_sweep: one Muskingum–Cunge step walked upstream-first.
 * A cell's new outflow O2 needs its new inflow I2, which is complete only once
 * every upstream cell has been visited — so the visiting order matters.
 * `visit` (optional) replaces the natural order 0..n−1, to show what goes wrong;
 * a shorter `visit` stops part-way (cells not visited yet keep O2 = 0).
 */
export function mcSweep(
  C0: ArrayLike<number>, C1: ArrayLike<number>, C2: ArrayLike<number>, C3: ArrayLike<number>,
  I1: ArrayLike<number>, O1: ArrayLike<number>, QL: ArrayLike<number>, dsIdx: ArrayLike<number>,
  visit?: ArrayLike<number>,
) {
  const n = C0.length;
  const I2 = new Array<number>(n).fill(0);
  const O2 = new Array<number>(n).fill(0);
  let neg = 0;
  const steps = visit ? visit.length : n;
  for (let k = 0; k < steps; k++) {
    const i = visit ? visit[k] : k;
    let o = C0[i] * I2[i] + C1[i] * I1[i] + C2[i] * O1[i] + C3[i] * QL[i];
    if (o < 0) { o = 0; neg += 1; }
    O2[i] = o;
    const d = dsIdx[i];
    if (d >= 0) I2[d] += o;
  }
  return { O2, I2, neg };
}

/**
 * implicit._sweep_solve: solve M z = rhs for a tree matrix in O(n).
 * diag[i] = M_ii, off[i] = M_{i,parent[i]} = M_{parent[i],i}, parent[i] > i.
 * Forward: fold each cell into its parent. Back: parent first, then children.
 * Returns z (diag and rhs are copied, not changed).
 */
export function sweepSolve(
  diagIn: ArrayLike<number>, off: ArrayLike<number>, parent: ArrayLike<number>,
  isRoot: ArrayLike<boolean | number>, rhsIn: ArrayLike<number>,
) {
  const n = diagIn.length;
  const diag = Array.from(diagIn), rhs = Array.from(rhsIn);
  const z = new Array<number>(n).fill(0);
  for (let i = 0; i < n; i++) {
    if (!isRoot[i]) {
      const p = parent[i];
      const inv = 1.0 / diag[i];
      diag[p] -= off[i] * off[i] * inv;
      rhs[p] -= off[i] * rhs[i] * inv;
    }
  }
  for (let i = n - 1; i >= 0; i--) {
    if (isRoot[i]) z[i] = rhs[i] / diag[i];
    else z[i] = (rhs[i] - off[i] * z[parent[i]]) / diag[i];
  }
  return z;
}

/**
 * implicit._build_children_csr: for each parent p, its children are
 * childIdx[childOff[p] .. childOff[p+1]). Lets each parent gather its own
 * children's terms, so parallel workers never write to the same cell.
 */
export function childrenCsr(parent: ArrayLike<number>) {
  const n = parent.length;
  const counts = new Array<number>(n).fill(0);
  for (let i = 0; i < n; i++) if (parent[i] >= 0) counts[parent[i]] += 1;
  const childOff = new Array<number>(n + 1).fill(0);
  for (let i = 0; i < n; i++) childOff[i + 1] = childOff[i] + counts[i];
  const cursor = childOff.slice(0, n);
  const childIdx = new Array<number>(childOff[n]).fill(0);
  for (let i = 0; i < n; i++) {
    if (parent[i] >= 0) { const p = parent[i]; childIdx[cursor[p]] = i; cursor[p] += 1; }
  }
  return { childOff, childIdx };
}

// ── teaching helpers (not in MRRpy) ───────────────────────────────────────────

/** Everything a widget needs about one DEM, computed the way MRRpy does. */
export type TreeModel = {
  ny: number; nx: number;
  z: number[]; filled: number[]; d8: number[]; fa: number[];
  mask: boolean[];      // active cells
  order: number[];      // flat cell index at each topological position
  dsIdx: number[];      // downstream position (−1 = root)
  pos: number[];        // topological position of each flat cell (−1 = inactive)
  strahler: number[];   // per position
  roots: number[];      // positions with dsIdx < 0
};

export function buildModel(z: ArrayLike<number>, ny: number, nx: number, wholeDem = false): TreeModel {
  const { filled, d8 } = fillDepressions(z, ny, nx);
  const fa = upstreamArea(d8, ny, nx);
  let outlet = 0;
  for (let i = 1; i < fa.length; i++) if (fa[i] > fa[outlet]) outlet = i;
  const mask = wholeDem ? new Array<boolean>(ny * nx).fill(true) : basinMask(d8, ny, nx, outlet);
  const order = topologicalOrder(fa, mask);
  const dsIdx = buildDownstreamMap(order, d8, mask, ny, nx);
  const pos = new Array<number>(ny * nx).fill(-1);
  order.forEach((cell, i) => { pos[cell] = i; });
  const roots: number[] = [];
  dsIdx.forEach((d, i) => { if (d < 0) roots.push(i); });
  return { ny, nx, z: Array.from(z), filled, d8, fa, mask, order, dsIdx, pos, strahler: strahlerOrder(dsIdx), roots };
}

/** Children (upstream positions) of every position — the reverse of dsIdx. */
export function childrenOf(dsIdx: ArrayLike<number>): number[][] {
  const kids: number[][] = Array.from({ length: dsIdx.length }, () => []);
  for (let i = 0; i < dsIdx.length; i++) if (dsIdx[i] >= 0) kids[dsIdx[i]].push(i);
  return kids;
}

/**
 * A tidy drawing of the forest: `depth` = hops from the root (draw roots at the
 * bottom), `x` = horizontal slot, leaves one slot apart. Children (and roots) are
 * laid out by `key` (e.g. grid column) so the tree reads like the map.
 */
export function treeLayout(dsIdx: ArrayLike<number>, key?: (pos: number) => number) {
  const n = dsIdx.length, kids = childrenOf(dsIdx);
  const by = (a: number, b: number) => (key ? key(a) - key(b) : 0) || a - b;
  kids.forEach((k) => k.sort(by));
  const x = new Array<number>(n).fill(0), depth = new Array<number>(n).fill(0);
  let slot = 0;
  const place = (i: number, d: number) => {
    depth[i] = d;
    if (!kids[i].length) { x[i] = slot++; return; }
    for (const k of kids[i]) place(k, d + 1);
    x[i] = (x[kids[i][0]] + x[kids[i][kids[i].length - 1]]) / 2;
  };
  const roots: number[] = [];
  for (let i = 0; i < n; i++) if (dsIdx[i] < 0) roots.push(i);
  roots.sort(by).forEach((r, k) => { if (k) slot += 0.6; place(r, 0); });
  return { x, depth, slots: Math.max(slot, 1), maxDepth: Math.max(0, ...depth) };
}

/**
 * Level of each position for level scheduling: leaves are level 0, a cell's
 * level is one more than its highest child. All cells of one level can be
 * folded into their parents at the same time.
 */
export function levelsOf(dsIdx: ArrayLike<number>): number[] {
  const n = dsIdx.length, lev = new Array<number>(n).fill(0);
  for (let i = 0; i < n; i++) {
    const d = dsIdx[i];
    if (d >= 0) lev[d] = Math.max(lev[d], lev[i] + 1);
  }
  return lev;
}

/**
 * Symbolic Gaussian elimination of a symmetric matrix with the given
 * off-diagonal links, eliminating in index order 0..n−1. Returns the links
 * created along the way (fill-in) and, per step, which links were added.
 * On a tree in topological order this is always empty.
 */
export function eliminationFill(n: number, links: [number, number][]) {
  const adj: Set<number>[] = Array.from({ length: n }, () => new Set());
  for (const [a, b] of links) { adj[a].add(b); adj[b].add(a); }
  const fill: [number, number, number][] = []; // [a, b, created when eliminating]
  for (let v = 0; v < n; v++) {
    const later = [...adj[v]].filter((u) => u > v).sort((a, b) => a - b);
    for (let s = 0; s < later.length; s++) for (let t = s + 1; t < later.length; t++) {
      const a = later[s], b = later[t];
      if (!adj[a].has(b)) { adj[a].add(b); adj[b].add(a); fill.push([a, b, v]); }
    }
  }
  return fill;
}
