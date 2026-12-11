// MRRpy's routing time loop, as it runs on a small river — a line-by-line TypeScript port.
//
//   stripGrid            terrain.compute_slope_grid + surface.build_channel_geometry for an
//                        N×1 strip of channel cells of constant width (CHANNEL_SUBGRID off)
//   manningDischarge     hydraulics.mannings_discharge (no sub-grid bank)
//   normalDepth          hydraulics.normal_depth (no bank)
//   mcCoefficients       the Cunge coefficients of hydraulics.muskingum_cunge_sweep
//   mcSweep              hydraulics._mc_sweep
//   faceConveyance       implicit._conveyance (one cell)
//   implicitStep         implicit.ImplicitDiffusiveSolver.solve_step (the multi-core
//                        _assemble_parallel path MRRpy runs when Numba is installed)
//   sweepSolve           implicit._sweep_solve
//   runRouting           router.run_time_loop for ROUTING_SCHEME kinematic, muskingum,
//                        diffusive_implicit; inflow at one cell + uniform rain; no runoff
//                        engine, no baseflow, no sub-grid channel
//
// Cells are in topological order (ds[i] > i, −1 = outlet), as MRRpy keeps them.
// Checked against MRRpy by scripts/check_route_lib.ts. No relative imports, erasable
// TypeScript only, so Node runs this file directly.

export type Scheme = 'kinematic' | 'muskingum' | 'diffusive_implicit';

export type Grid = {
  n: number;            // active cells
  dx: number;           // cell size [m]
  cellArea: number;     // [m²]
  dem: number[];        // bed elevation [m]
  slope: number[];      // bed slope along the flow path [m/m], floored at MIN_SLOPE
  dist: number[];       // flow-path length to the downstream cell [m]
  ds: number[];         // downstream position, −1 for the outlet
  nMan: number[];       // Manning's n
  width: number[];      // flow width [m] (channel width B)
  store: number[];      // depth-from-volume footprint [m²] (B·L, never more than the cell)
  chan: boolean[];      // confined rectangular channel
};

/**
 * An N×1 strip of channel cells draining to the last one (the export script's rivers).
 * Slope = max((z_i − z_{i+1})/dx, minSlope); the outlet uses the backward gradient.
 */
export function stripGrid(z: number[], dx: number, B: number, n: number, minSlope = 1e-4): Grid {
  const N = z.length;
  const slope = z.map((zi, i) =>
    i < N - 1 ? Math.max((zi - z[i + 1]) / dx, minSlope)
      : N > 1 ? Math.max((z[i - 1] - zi) / dx, minSlope) : minSlope);
  const cellArea = dx * dx;
  const width = z.map(() => Math.min(B, dx));
  const dist = z.map(() => dx);
  return {
    n: N, dx, cellArea, dem: z.slice(), slope, dist,
    ds: z.map((_, i) => (i < N - 1 ? i + 1 : -1)),
    nMan: z.map(() => n), width,
    store: width.map((w, i) => Math.min(w * dist[i], cellArea)),
    chan: z.map(() => true),
  };
}

// ── kernels ──────────────────────────────────────────────────────────────────

/** Kinematic Manning discharge [m³/s] and flow area [m²] of one cell (mannings_discharge). */
export function manningDischarge(h: number, S: number, n: number, width: number, chan: boolean, cellSize: number) {
  if (!chan) {
    const velocity = (1.0 / n) * (h ** (2.0 / 3.0)) * Math.sqrt(S);   // NumPy: array ** 0.5 is sqrt
    return { Q: velocity * cellSize * h, A: h * cellSize };
  }
  const A = h * width;
  const R = A / (width + 2.0 * h);
  return { Q: (1.0 / n) * (R ** (2.0 / 3.0)) * Math.sqrt(S) * A, A };
}

/** Manning normal depth for a discharge (normal_depth, 3 Newton steps on channel cells). */
export function normalDepth(Q: number, S: number, n: number, width: number, chan: boolean, iters = 3) {
  const sqrtS = Math.sqrt(S);
  const Qpos = Math.max(Q, 0.0);
  let h = (n * Qpos / (width * sqrtS + 1e-30)) ** 0.6;
  const ref = chan && Qpos > 1e-12;
  for (let k = 0; k < iters; k++) {
    const A = width * h;
    const P = width + 2.0 * h;
    const Qp = (1.0 / n) * sqrtS * A ** (5.0 / 3.0) / P ** (2.0 / 3.0);
    const dQ = (1.0 / n) * sqrtS * A ** (2.0 / 3.0) * P ** (-5.0 / 3.0)
      * ((5.0 / 3.0) * width * P - (4.0 / 3.0) * A);
    const step = ref ? (Qp - Qpos) / Math.max(dQ, 1e-30) : 0.0;
    h = Math.max(h - step, 0.0);
  }
  return { h, A: width * h };
}

/** Cunge coefficients (muskingum_cunge_sweep, wide-channel Dg). */
export function mcCoefficients(c: number, A: number, width: number, slope: number, dist: number, dt: number) {
  const Cr = c * dt / dist;
  const hEff = A / Math.max(width, 1e-30);
  const Dg = 0.6 * hEff / (slope * dist);
  const den = 1.0 + Cr + Dg;
  return {
    Cr, Dg,
    C0: (-1.0 + Cr + Dg) / den,
    C1: (1.0 + Cr - Dg) / den,
    C2: (1.0 - Cr + Dg) / den,
    C3: (2.0 * Cr) / den,
  };
}

/** hydraulics._mc_sweep: upstream-first, each cell's inflow is this step's outflow above. */
export function mcSweep(C0: number[], C1: number[], C2: number[], C3: number[],
  I1: number[], O1: number[], QL: number[], ds: number[]) {
  const n = C0.length;
  const I2 = new Array(n).fill(0);
  const O2 = new Array(n).fill(0);
  let neg = 0;
  for (let i = 0; i < n; i++) {
    let o = C0[i] * I2[i] + C1[i] * I1[i] + C2[i] * O1[i] + C3[i] * QL[i];
    if (o < 0.0) { o = 0.0; neg += 1; }
    O2[i] = o;
    const d = ds[i];
    if (d >= 0) I2[d] += o;
  }
  return { O2, I2, neg };
}

/** implicit._conveyance for one cell: C = (1/n) R^(2/3) A. */
export function faceConveyance(h: number, width: number, chan: boolean, n: number, cellSize: number) {
  if (chan) {
    const A = h * width;
    const R = A / (width + 2.0 * h);
    return (1.0 / n) * R ** (2.0 / 3.0) * A;
  }
  const A = h * cellSize;
  return (1.0 / n) * h ** (2.0 / 3.0) * A;
}

/** implicit._sweep_solve: exact O(n) solve of a tree system (mutates diag and rhs). */
export function sweepSolve(diag: number[], off: number[], parent: number[], isRoot: boolean[], rhs: number[]) {
  const n = diag.length;
  const z = new Array(n).fill(0);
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

export type ImplicitOpts = { maxIters: number; tol: number; slopeFloor: number; theta: number; relax: number; minDepth: number };

/**
 * One semi-implicit diffusion-wave step (ImplicitDiffusiveSolver.solve_step via
 * _assemble_parallel). Returns the new volumes, the outflow of every cell, the Picard
 * iterations and the last residual, plus the solved water levels and conductances.
 */
export function implicitStep(g: Grid, volume: number[], q: number[], dt: number, o: ImplicitOpts) {
  const n = g.n;
  const ds = g.ds.map((d) => (d >= 0 ? d : 0));
  const valid = g.ds.map((d) => d >= 0);
  const root = g.ds.map((d) => d < 0);
  const sqrtSbed = g.slope.map((s) => Math.sqrt(Math.max(s, 0.0)));
  const children: number[][] = Array.from({ length: n }, () => []);
  g.ds.forEach((d, i) => { if (d >= 0) children[d].push(i); });
  const z0 = volume.map((v, i) => g.dem[i] + v / g.store[i]);
  let z = z0.slice();
  const Aodt = g.store.map((s) => s / dt);
  let Kint = new Array(n).fill(0);
  let Kbnd = new Array(n).fill(0);
  let first = true;
  let iters = 0, residual = 0;
  const theta = o.theta, eps = o.minDepth;
  for (let it = 0; it < o.maxIters; it++) {
    iters = it + 1;
    const Ki = new Array(n), Kb = new Array(n), diag = new Array(n), rhs = new Array(n);
    const off = new Array(n).fill(0), fInt = new Array(n).fill(0), FnOwn = new Array(n).fill(0);
    for (let i = 0; i < n; i++) {
      const di = ds[i], zi = z[i], zds = z[di];
      const dz = zi - zds;
      const adz = dz >= 0.0 ? dz : -dz;
      let Sf = adz / g.dist[i];
      if (Sf < o.slopeFloor) Sf = o.slopeFloor;
      const wseHi = zi > zds ? zi : zds;
      const bedHi = g.dem[i] > g.dem[di] ? g.dem[i] : g.dem[di];
      const hHb = wseHi - bedHi;
      const hFlow = hHb > eps ? hHb : eps;
      const C = faceConveyance(hFlow, g.width[i], g.chan[i], g.nMan[i], g.dx);
      const kNew = valid[i] ? C / (g.dist[i] * Math.sqrt(Sf)) : 0.0;
      let hOwn = zi - g.dem[i];
      if (hOwn < eps) hOwn = eps;
      const C2 = faceConveyance(hOwn, g.width[i], g.chan[i], g.nMan[i], g.dx);
      const Qkin = C2 * sqrtSbed[i];
      const kbNew = root[i] ? Qkin / hOwn : 0.0;
      let ki: number, kb: number;
      if (first) { ki = kNew; kb = kbNew; }
      else {
        ki = o.relax * kNew + (1.0 - o.relax) * Kint[i];
        kb = o.relax * kbNew + (1.0 - o.relax) * Kbnd[i];
      }
      Ki[i] = ki; Kb[i] = kb;
      const tk = valid[i] ? theta * ki : 0.0;
      off[i] = -tk;
      diag[i] = Aodt[i] + tk + theta * kb;
      rhs[i] = Aodt[i] * z0[i] + q[i] + theta * kb * g.dem[i];
      if (theta < 1.0) {
        const dz0 = z0[i] - z0[di];
        const fi = valid[i] ? ki * dz0 : 0.0;
        fInt[i] = fi;
        FnOwn[i] = -fi - kb * (z0[i] - g.dem[i]);
      }
    }
    for (let p = 0; p < n; p++) {
      let accDiag = 0.0;
      for (const c of children[p]) accDiag += theta * Ki[c];
      diag[p] += accDiag;
      if (theta < 1.0) {
        let accF = 0.0;
        for (const c of children[p]) accF += fInt[c];
        rhs[p] += (1.0 - theta) * (FnOwn[p] + accF);
      }
    }
    Kint = Ki; Kbnd = Kb; first = false;
    const zNew = sweepSolve(diag.slice(), off, g.ds, root, rhs.slice());
    residual = 0;
    for (let i = 0; i < n; i++) residual = Math.max(residual, Math.abs(zNew[i] - z[i]));
    z = zNew;
    if (residual < o.tol) break;
  }
  const volumeNew = z.map((zi, i) => (zi - g.dem[i]) * g.store[i]);
  const qOut = z.map((zi, i) => (valid[i] ? Kint[i] * (zi - z[ds[i]]) : Kbnd[i] * (zi - g.dem[i])));
  return { volume: volumeNew, qOut, iters, residual, z, Kint, Kbnd };
}

// ── the time loop ────────────────────────────────────────────────────────────

export type RouteConfig = {
  scheme: Scheme;
  hours: number;                       // TOTAL_SIMULATION_TIME_HOURS
  outInterval?: number;                // OUTPUT_INTERVAL_SECONDS (600)
  adaptive?: boolean;                  // ADAPTIVE_TIMESTEP (true)
  timeStep?: number;                   // TIME_STEP_SECONDS (2.0): fixed dt, and MC's first dt
  cflTarget?: number;                  // CFL_TARGET (0.85)
  cflDtMax?: number | null;            // CFL_DT_MAX (5.0); null → the output interval
  cflDtMin?: number;                   // CFL_DT_MIN (0.01)
  cflDtGrow?: number;                  // CFL_DT_GROW (1.5)
  minDepth?: number;                   // MIN_DEPTH_M (1e-6)
  fluxLimiter?: boolean;               // FLUX_LIMITER (true)
  implicitCfl?: number;                // IMPLICIT_CFL_TARGET (2.0)
  implicitTol?: number;                // IMPLICIT_TOL (1e-4)
  implicitMaxIters?: number;           // IMPLICIT_MAX_ITERS (8)
  implicitSlopeFloor?: number;         // IMPLICIT_SLOPE_FLOOR (1e-8)
  implicitTheta?: number;              // IMPLICIT_THETA (1.0)
  implicitRelax?: number;              // IMPLICIT_RELAX (0.7)
  inflow?: { cell: number; t: number[]; q: number[] };   // ROUTING_INFLOW_BC (one point)
  rainMmHr?: number;                   // uniform rain RAIN_INTENSITY_MM_HR
  rainHours?: number;                  // RAIN_DURATION_HOURS
  maxSteps?: number;                   // safety stop for the browser
};

/** One recorded output time: the state after the step that reached it. */
export type Frame = {
  t: number;            // [s]
  Qout: number;         // interval-mean outlet discharge [m³/s] (hydrograph.csv)
  volume: number[];     // stored water per cell [m³]
  q: number[];          // outflow of every cell in the last step [m³/s]
  depth: number[];      // water depth for drawing [m] (MC: normal depth of its outflow)
};

export type StepInfo = {
  t: number; dt: number; scheme: Scheme;
  volumeBefore: number[]; volume: number[]; q: number[]; inflowVol: number[];
  qManning?: number[]; qCap?: number[]; celerity?: number[];
  iters?: number; residual?: number;
};

export type RouteResult = {
  frames: Frame[];
  t: number[]; Q: number[];            // the hydrograph
  steps: number; dts: number[];        // every step's dt
  massIn: number; massOut: number; storage0: number; storage: number; closure: number;
  clipped: number;                     // steps in which the flux limiter clipped any wet cell
  unstable: boolean;
};

/** np.interp with end values held. */
export function interp(x: number, xs: number[], ys: number[]) {
  if (x <= xs[0]) return ys[0];
  if (x >= xs[xs.length - 1]) return ys[ys.length - 1];
  let k = 1;
  while (xs[k] < x) k++;
  if (xs[k] === x) return ys[k];
  const slope = (ys[k] - ys[k - 1]) / (xs[k] - xs[k - 1]);   // numpy's arithmetic
  return slope * (x - xs[k - 1]) + ys[k - 1];
}

/** router.run_time_loop on a Grid. `onStep` sees every step (for step-by-step widgets). */
export function runRouting(g: Grid, cfg: RouteConfig, onStep?: (s: StepInfo) => boolean | void): RouteResult {
  const n = g.n, dx = g.dx, cellArea = g.cellArea;
  const T = cfg.hours * 3600.0;
  const adaptive = cfg.adaptive ?? true;
  const cflTarget = cfg.cflTarget ?? 0.85;
  const outInterval = cfg.outInterval ?? 600;
  const cflDtMax = cfg.cflDtMax === undefined ? 5.0 : cfg.cflDtMax === null ? outInterval : cfg.cflDtMax;
  const cflDtMin = cfg.cflDtMin ?? 0.01;
  const cflDtGrow = cfg.cflDtGrow ?? 1.5;
  const timeStep = cfg.timeStep ?? 2.0;
  const minDepth = cfg.minDepth ?? 1e-6;
  const limiter = cfg.fluxLimiter ?? true;
  const scheme = cfg.scheme;
  const mc = scheme === 'muskingum';
  const implicit = scheme === 'diffusive_implicit';
  const impl: ImplicitOpts = {
    maxIters: cfg.implicitMaxIters ?? 8, tol: cfg.implicitTol ?? 1e-4,
    slopeFloor: cfg.implicitSlopeFloor ?? 1e-8, theta: cfg.implicitTheta ?? 1.0,
    relax: cfg.implicitRelax ?? 0.7, minDepth,
  };
  const implCfl = cfg.implicitCfl ?? 2.0;
  const rainRate = (cfg.rainMmHr ?? 0) / (1000.0 * 3600.0);
  const rainEnd = (cfg.rainHours ?? 0) * 3600.0;
  const rainAt = (t: number) => interp(t, [0.0, rainEnd - 1e-6, rainEnd], [rainRate, rainRate, 0.0]);
  const maxSteps = cfg.maxSteps ?? 2_000_000;

  let volume = new Array(n).fill(0);
  const storage0 = 0;
  let Qout = new Array(n).fill(0);
  let QoutVol = new Array(n).fill(0);
  let inflowVol = new Array(n).fill(0);
  let Iprev = new Array(n).fill(0);
  let dtPrevMc = timeStep;
  let cMaxPrev = 0.0;

  const eps = 1e-9, epsDiv = 1e-12;
  let t = 0.0, steps = 0, dt = timeStep;
  let dtCflPrev = cflDtMax;
  let nextOut = outInterval;
  let lastOut = 0.0;
  let outVol = 0.0;
  let massIn = 0.0, massOut = 0.0, clipped = 0;
  const frames: Frame[] = [];
  const dts: number[] = [];
  const outlet = n - 1;
  let unstable = false;

  while (t < T - eps) {
    if (!adaptive) dt = timeStep;
    const rain = rainAt(t);
    const bc = new Array(n).fill(0);
    if (cfg.inflow) bc[cfg.inflow.cell] += interp(t, cfg.inflow.t, cfg.inflow.q);

    if (mc) {
      inflowVol = new Array(n).fill(0);
      for (let i = 0; i < n; i++) if (g.ds[i] >= 0) inflowVol[g.ds[i]] += QoutVol[i];
    }
    const depth = volume.map((v, i) => Math.max(v / g.store[i], 0.0));
    const volumeBefore = volume.slice();

    let Aarr: number[] = [];
    let cMc: number[] = [];
    let QL: number[] = [];
    let I1: number[] = [];
    let O1: number[] = [];
    let qManning: number[] | undefined;
    if (implicit) {
      // geometry lives inside the solver
    } else if (mc) {
      const I2 = inflowVol.map((v) => v / Math.max(dtPrevMc, eps));
      I1 = Iprev; O1 = Qout;
      QL = bc.map((b) => rain * cellArea + b);
      const Qref = QL.map((ql, i) => Math.max((I1[i] + I2[i] + O1[i]) / 3.0, ql));
      Aarr = Qref.map((qr, i) => normalDepth(qr, g.slope[i], g.nMan[i], g.width[i], g.chan[i]).A);
      cMc = Qref.map((qr, i) => (5.0 / 3.0) * qr / Math.max(Aarr[i], epsDiv));
      Qout = Qref;
    } else {
      const r = depth.map((h, i) => manningDischarge(h, g.slope[i], g.nMan[i], g.width[i], g.chan[i], dx));
      Qout = r.map((x, i) => (depth[i] > minDepth ? x.Q : 0.0));
      Aarr = r.map((x) => x.A);
      qManning = Qout.slice();
    }

    // adaptive dt
    let celerity: number[] | undefined;
    if (implicit) {
      if (adaptive) {
        let dtNew = cMaxPrev > epsDiv ? implCfl * dx / cMaxPrev : outInterval;
        dtNew = Math.min(dtNew, outInterval, dtCflPrev * cflDtGrow);
        dtNew = Math.max(dtNew, cflDtMin);
        dtCflPrev = dtNew;
        dt = dtNew;
      } else dt = timeStep;
    } else if (adaptive) {
      celerity = Qout.map((q, i) => (5.0 / 3.0) * q / Math.max(Aarr[i], epsDiv));
      let invMax = -Infinity;
      for (const c of celerity) invMax = Math.max(invMax, c / dx);
      let dtNew = cflTarget / Math.max(invMax, epsDiv);
      dtNew = Math.min(dtNew, cflDtMax);
      dtNew = Math.min(dtNew, dtCflPrev * cflDtGrow);
      if (dtNew < cflDtMin) dtNew = cflDtMin;
      dtCflPrev = dtNew;
      dt = dtNew;
    }
    dt = Math.min(dt, nextOut - t, T - t);
    dt = Math.max(dt, eps);

    let qCap: number[] | undefined;
    let iters: number | undefined, residual: number | undefined;
    let I2mc: number[] = [];
    if (implicit) {
      const q = bc.map((b) => rain * cellArea + b);
      const r = implicitStep(g, volume, q, dt, impl);
      volume = r.volume; Qout = r.qOut;
      QoutVol = Qout.map((x) => x * dt);
      iters = r.iters; residual = r.residual;
      massIn += q.reduce((a, b) => a + b, 0) * dt;
      const d2 = volume.map((v, i) => Math.max(v / g.store[i], minDepth));
      const A2 = d2.map((h, i) => h * g.width[i]);
      let cm = 0;
      for (let i = 0; i < n; i++) {
        const V = d2[i] > minDepth ? Qout[i] / Math.max(A2[i], epsDiv) : 0.0;
        cm = Math.max(cm, (5.0 / 3.0) * V);
      }
      cMaxPrev = n ? cm : 0.0;
      if (adaptive && residual > impl.tol) dtCflPrev = Math.max(dt * 0.5, cflDtMin);
    } else if (mc) {
      const co = cMc.map((c, i) => mcCoefficients(c, Aarr[i], g.width[i], g.slope[i], g.dist[i], dt));
      const r = mcSweep(co.map((x) => x.C0), co.map((x) => x.C1), co.map((x) => x.C2),
        co.map((x) => x.C3), I1, O1, QL, g.ds);
      Qout = r.O2; I2mc = r.I2;
    } else if (limiter) {
      qCap = volume.map((v) => Math.max(v, 0.0) / dt);
      let any = false;
      Qout = Qout.map((q, i) => {
        if (q > qCap![i] && volume[i] > 0.0) any = true;
        return Math.min(q, qCap![i]);
      });
      if (any) clipped++;
    }

    if (!implicit) QoutVol = Qout.map((x) => x * dt);
    if (!mc && !implicit) {
      inflowVol = new Array(n).fill(0);
      for (let i = 0; i < n; i++) if (g.ds[i] >= 0) inflowVol[g.ds[i]] += QoutVol[i];
    }
    if (mc) {
      const rainVol = rain * cellArea * dt;
      volume = volume.map((v, i) => v + rainVol + I2mc[i] * dt - QoutVol[i] + bc[i] * dt);
      massIn += rainVol * n + bc.reduce((a, b) => a + b, 0) * dt;
      Iprev = I2mc;
      dtPrevMc = dt;
    } else if (!implicit) {
      const rainVol = rain * cellArea * dt;
      volume = volume.map((v, i) => Math.max(v + rainVol + inflowVol[i] - QoutVol[i] + bc[i] * dt, 0.0));
      massIn += rainVol * n + bc.reduce((a, b) => a + b, 0) * dt;
    }
    for (let i = 0; i < n; i++) if (g.ds[i] < 0) massOut += QoutVol[i];
    outVol += QoutVol[outlet];

    t += dt;
    steps++;
    dts.push(dt);
    if (!Number.isFinite(volume[outlet]) || !Number.isFinite(Qout[outlet])) { unstable = true; break; }

    if (onStep) {
      const stop = onStep({
        t, dt, scheme, volumeBefore, volume, q: Qout,
        inflowVol: mc ? I2mc.map((x) => x * dt) : implicit ? [] : inflowVol,
        qManning, qCap, celerity, iters, residual,
      });
      if (stop) break;
    }

    if (t >= nextOut - eps || t >= T - eps) {
      const interval = t - lastOut;
      const depthNow = mc
        ? Qout.map((q, i) => normalDepth(q, g.slope[i], g.nMan[i], g.width[i], g.chan[i]).h)
        : volume.map((v, i) => Math.max(v / g.store[i], 0));
      frames.push({ t, Qout: outVol / Math.max(interval, eps), volume: volume.slice(), q: Qout.slice(), depth: depthNow });
      outVol = 0;
      lastOut = t;
      nextOut += outInterval;
    }
    if (steps >= maxSteps) break;
  }
  const storage = volume.reduce((a, b) => a + b, 0);
  const closure = (storage0 + massIn - massOut - storage) / Math.max(massIn + storage0, 1e-30);
  return {
    frames, t: frames.map((f) => f.t), Q: frames.map((f) => f.Qout), steps, dts,
    massIn, massOut, storage0, storage, closure, clipped, unstable,
  };
}
