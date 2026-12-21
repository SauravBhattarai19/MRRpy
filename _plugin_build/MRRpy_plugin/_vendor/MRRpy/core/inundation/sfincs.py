# -*- coding: utf-8 -*-
"""
sfincs.py — flood maps by the SFINCS program (``INUNDATION_METHOD: sfincs``).

The same 2D flood simulation as ``INUNDATION_METHOD: 2d`` (model2d.py): the same
area, ground as it is, roughness, rivers flowing in, local inflow and outflow
edges (``model2d.Box``), but the water is moved by SFINCS (Deltares; Leijnse
et al. 2021, van Ormondt et al. 2025), a separate program the user installs.
One difference: at the outflow edges SFINCS lets the water out freely (its
outflow cells hold the water outside at their lowest ground), where the 2D
method lets it out at normal depth.  SFINCS's water therefore falls over the
last few hundred metres before a downstream edge.  Little Sugar Creek, Nov 2020,
both on the same 2.5 m cells: SFINCS 0.35 m below the 2D method along the
creek, 1.4 m below over the last 500 m.  With the 2D method given SFINCS's
edges (in a test with the channel's roughness over the whole routed width), the
two agreed within 0.05 m (TestCases/mrms_flagship/scripts/fig5_check.py).
SFINCS is fast for two reasons:

* **Subgrid cells.**  It computes on cells larger than the map
  (``SFINCS_CELL_SIZE_M``, by default 2 map cells) that keep the fine ground in
  tables: how much water a cell holds at each level, and how much water passes
  between two cells at each level.  The maps are drawn back on the fine ground.
* **A graphics card,** when the installed program was built for one.

The tables are computed here (``subgrid_tables``) from their definitions in the
solver: per cell, the water level at evenly spaced fractions of the volume the
cell holds when full; per face between two cells, at evenly spaced water levels,
the mean depth, the wet fraction and the Manning's n that gives the face's
conveyance worked out pixel by pixel on the half of each cell next to the face,
the half that carries less water setting the face (van Ormondt et al. 2025).

MRRpy writes SFINCS's input files itself; nothing of SFINCS or its
preprocessing is part of MRRpy.  The program is found from ``SFINCS_PATH``,
the ``SFINCS_PATH`` environment variable, the one ``MRRpy install-sfincs``
set up (sfincs_install.py) or ``sfincs`` on the PATH.
"""

import json
import os
import shutil
import subprocess
import time as _time
from datetime import datetime, timedelta

import numpy as np

from .mapping import WET_M, FloodGrid, _to_grid, _write_tif, write_flood_maps
from .model2d import FRAME_BYTES, Box, _hours, _latlon

SUBGRID_LEVELS = 20         # levels in each subgrid table
CELL_FACTOR = 2             # default SFINCS cell: this many map cells across (20 m on a 10 m map)
SPINUP_S = 24 * 3600.0      # [s] rivers filled at the starting flow before the flood window
TREF = datetime(2000, 1, 1)  # SFINCS needs dates; times are counted from here
BLOCKED_Z = 1.0e4           # [m] the level of a face no water can pass
HUTHRESH = 0.01             # [m] a face carries water from this depth above its lowest pixel
UVLIM = 10.0                # [m/s] SFINCS's speed limit (its default).  4 m/s held the water
                            # back in steep rivers: 1–2 m above the 2D method's levels on the
                            # Roshi Khola, Sept 2024 flood (10 m/s: within 0.2 m, CSI 0.96)
G = 9.81
MAX_MAP_CELLS = 30_000_000  # map cells in the area (the subgrid cells are f² fewer)

INSTALL_HELP = ("Get it with the command  MRRpy install-sfincs  (it builds SFINCS from its free "
                "source code on this computer; on Windows it shows where to download it), or "
                "set SFINCS_PATH to a SFINCS program you have.")


# ── The program ──────────────────────────────────────────────────────────────
def find_sfincs(path=None):
    """Absolute path of the SFINCS program, or None.

    *path* (``SFINCS_PATH``) may be the program or a folder holding it (or its
    ``bin``); without it the ``SFINCS_PATH`` environment variable, then the
    program ``MRRpy install-sfincs`` remembered, then ``sfincs`` on the PATH
    are tried."""
    from .sfincs_install import registered
    names = ("sfincs", "sfincs.exe")
    reg = registered()
    tries = [path] if path else [os.environ.get("SFINCS_PATH"), reg and reg["path"],
                                 shutil.which("sfincs")]
    for c in tries:
        if not c:
            continue
        c = os.path.abspath(os.path.expanduser(str(c)))
        if os.path.isdir(c):
            for d in (c, os.path.join(c, "bin")):
                for nm in names:
                    p = os.path.join(d, nm)
                    if os.path.isfile(p) and os.access(p, os.X_OK):
                        return p
        elif os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return None


def program_info(exe):
    """{'path', 'gpu'}: gpu is True when the program is linked to NVIDIA's
    OpenACC runtime (a graphics-card build), False when not, None when unknown."""
    gpu = None
    if exe and shutil.which("ldd"):
        try:
            out = subprocess.run(["ldd", exe], capture_output=True, text=True, timeout=20).stdout
            if "=>" in out:                      # a program, not a script that starts one
                gpu = any(k in out for k in ("libacc", "libnvhpc", "libcudart", "libnvc"))
        except (OSError, subprocess.SubprocessError):
            gpu = None
    return {"path": exe, "gpu": gpu}


# ── Subgrid tables ───────────────────────────────────────────────────────────
def _blocks(a, f, NY, NX):
    """(NY*f, NX*f) → (NY, NX, f, f) blocks of f × f pixels."""
    return a.reshape(NY, f, NX, f).transpose(0, 2, 1, 3)


def _cell_tables(z, inside, f, NY, NX, area_px, nl):
    """zmin, zmax, volmax (NY, NX) and level (NY, NX, nl) of every cell."""
    zb = _blocks(z, f, NY, NX).reshape(NY, NX, f * f)
    ib = _blocks(inside, f, NY, NX).reshape(NY, NX, f * f)
    zs = np.sort(np.where(ib, zb, np.inf), axis=2)
    k = ib.sum(axis=2)                                   # pixels inside, per cell
    zmin = np.where(k > 0, zs[..., 0], np.nan)
    j = np.arange(f * f)
    valid = j[None, None, :] < k[..., None]
    zv = np.where(valid, zs, 0.0)
    csum = np.cumsum(zv, axis=2) - zv                    # sum of the pixels below pixel j
    vol = np.where(valid, area_px * (j * zv - csum), np.inf)   # volume when the level is at pixel j
    last = np.maximum(k - 1, 0)[..., None]
    zmax = np.where(k > 0, np.take_along_axis(zv, last, 2)[..., 0], np.nan)
    volmax = np.where(k > 0, np.take_along_axis(np.where(valid, vol, 0.0), last, 2)[..., 0], 0.0)
    level = np.empty((NY, NX, nl))
    for q in range(nl):
        target = volmax * q / (nl - 1)
        jj = np.maximum((vol <= target[..., None] + 1e-9).sum(axis=2) - 1, 0)
        zj = np.take_along_axis(zv, jj[..., None], 2)[..., 0]
        vj = np.take_along_axis(np.where(valid, vol, 0.0), jj[..., None], 2)[..., 0]
        level[..., q] = zj + (target - vj) / (area_px * (jj + 1))
    level[..., 0] = zmin
    level[..., -1] = np.where(volmax > 0, zmax, zmin)
    return zmin, zmax, volmax, level


def _face_tables(zb, nb, ib, nl):
    """Tables of faces from their pixel blocks (F, along, across): the half of
    each of the two cells next to the face (along index < f/2: the first cell).

    Lowest level: the higher of the two halves' lowest pixels (+ HUTHRESH); highest: the
    highest pixel (van Ormondt et al. 2025, Eqs. 14-15); levels evenly spaced.
    At each level each half's mean depth, wet fraction and conveyance (the mean
    of depth^(5/3)/n over its pixels) are worked out; the half that carries less
    water sets the face (the two halves are in series and the tighter one
    controls the flow), with n = depth^(5/3) / conveyance."""
    F, f = zb.shape[0], zb.shape[1]
    h = f // 2
    halves = [(slice(None), slice(0, f - h)), (slice(None), slice(f - h, f))]
    big = np.where(ib, zb, np.inf)
    mins = [big[:, s_[1], :].reshape(F, -1).min(axis=1) for s_ in halves]
    open_ = np.isfinite(mins[0]) & np.isfinite(mins[1])
    zmin = np.where(open_, np.maximum(mins[0], mins[1]) + HUTHRESH, BLOCKED_Z)
    zmax = np.where(open_, np.where(ib, zb, -np.inf).max(axis=(1, 2)), BLOCKED_Z)
    zmax = np.maximum(zmax, zmin + 0.01)
    inv_n = np.where(ib, 1.0 / np.maximum(nb, 1e-4), 0.0)
    zfill = np.where(ib, zb, 0.0)
    parts = [(zfill[:, s_[1], :].reshape(F, -1), ib[:, s_[1], :].reshape(F, -1),
              inv_n[:, s_[1], :].reshape(F, -1)) for s_ in halves]

    def at(level):
        res = []
        for z_, i_, w_ in parts:
            d = np.where(i_, np.maximum(level[:, None] - z_, 0.0), 0.0)
            res.append((d.mean(axis=1), (d ** (5.0 / 3.0) * w_).mean(axis=1), (d > 0).mean(axis=1)))
        (ha, ka, pa), (hb, kb, pb) = res
        a_ = ka <= kb
        havg, k, pwet = np.where(a_, ha, hb), np.where(a_, ka, kb), 0.5 * (pa + pb)
        with np.errstate(divide="ignore", invalid="ignore"):
            n_rep = np.where(k > 0, havg ** (5.0 / 3.0) / k, np.nan)
        return havg, n_rep, pwet

    havg = np.zeros((F, nl))
    nrep = np.full((F, nl), np.nan)
    pwet = np.zeros((F, nl))
    for q in range(nl):
        havg[:, q], nrep[:, q], pwet[:, q] = at(zmin + (zmax - zmin) * q / (nl - 1))
    for q in range(nl - 2, -1, -1):           # no water passes yet: the n of the next level up
        nrep[:, q] = np.where(np.isfinite(nrep[:, q]), nrep[:, q], nrep[:, q + 1])
    with np.errstate(invalid="ignore"):
        navg = np.nanmean(np.where(ib, nb, np.nan).reshape(F, -1), axis=1)   # deep water: the mean n
    # above zmax, n goes from its value at zmax towards navg: SFINCS uses
    # n² = navg² - (navg² - n_top²) / (ffit (z - zmax) + 1), fitted at zmax + (zmax - zmin)
    d_fit = np.maximum(zmax - zmin, 0.01)
    _, n_fit, _ = at(zmax + d_fit)
    top = nrep[:, -1]
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = (navg ** 2 - top ** 2) / (navg ** 2 - n_fit ** 2)
        ffit = np.where(np.isfinite(ratio) & (ratio > 1.0), (ratio - 1.0) / d_fit, 0.0)
    fallback = float(np.nanmedian(np.where(ib, nb, np.nan))) if ib.any() else 0.05
    navg = np.where(np.isfinite(navg), navg, fallback)
    nrep = np.where(np.isfinite(nrep), nrep, navg[:, None])
    havg[~open_], pwet[~open_] = 0.0, 0.0
    return dict(zmin=zmin, zmax=zmax, havg=havg, nrep=nrep, pwet=pwet, navg=navg, ffit=ffit)


def subgrid_tables(z, n, inside, f, pixel_m, nl=SUBGRID_LEVELS):
    """Subgrid tables of an (NY*f, NX*f) south-up pixel grid on cells of f × f
    pixels.  Returns a dict: cell arrays (NY, NX) 'zmin', 'zmax', 'volmax',
    'level' (NY, NX, nl); 'u' faces between (n, m) and (n, m+1) and 'v' faces
    between (n, m) and (n+1, m), each a dict of (NY, NX-1) / (NY-1, NX) arrays
    (levels last)."""
    NY, NX = z.shape[0] // f, z.shape[1] // f
    zmin, zmax, volmax, level = _cell_tables(z, inside, f, NY, NX, pixel_m ** 2, nl)
    h = f // 2
    out = dict(zmin=zmin, zmax=zmax, volmax=volmax, level=level, shape=(NY, NX))
    # u faces: pixel columns from the middle of cell m to the middle of cell m+1
    if NX > 1:
        sl = (slice(None), slice(h, h + (NX - 1) * f))
        blk = lambda a: _blocks(a[sl], f, NY, NX - 1).transpose(0, 1, 3, 2).reshape(-1, f, f)
        t = _face_tables(blk(z), blk(n), blk(inside), nl)
        out["u"] = {k: v.reshape((NY, NX - 1) + v.shape[1:]) for k, v in t.items()}
    if NY > 1:
        sl = (slice(h, h + (NY - 1) * f), slice(None))
        blk = lambda a: _blocks(a[sl], f, NY - 1, NX).reshape(-1, f, f)
        t = _face_tables(blk(z), blk(n), blk(inside), nl)
        out["v"] = {k: v.reshape((NY - 1, NX) + v.shape[1:]) for k, v in t.items()}
    return out


# ── The model files ──────────────────────────────────────────────────────────
def _date(seconds):
    return (TREF + timedelta(seconds=float(seconds))).strftime("%Y%m%d %H%M%S")


class SfincsGrid:
    """The SFINCS grid over a Box: cells of f × f map pixels, rows from the south."""

    def __init__(self, box, f):
        ny, nx = box.shape
        self.f = f = max(int(f), 1)
        self.NY, self.NX = NY, NX = -(-ny // f), -(-nx // f)
        self.pad = (NY * f - ny, NX * f - nx)
        self.px = float(box.dx)
        self.dx = self.px * f
        tr = box.transform
        self.x0 = float(tr.c)
        self.y0 = float(tr.f) - NY * f * self.px              # south edge of the padded grid

        def pad_north_up(a, fill):
            out = np.full((NY * f, NX * f), fill, dtype=np.asarray(a).dtype)
            out[:ny, :nx] = a
            return out
        self.inside = pad_north_up(box.inside, False)[::-1]   # south-up pixels
        self.z = pad_north_up(np.where(box.inside, box.z, np.nan), np.nan)[::-1]
        self.n = pad_north_up(box.n, np.nan)[::-1]
        act = _blocks(self.inside, f, NY, NX).any(axis=(2, 3))  # (NY, NX)
        self.msk = act.astype(np.int8)
        self.box_nx = nx
        # Cells where a river flows in stay walls, as in the 2D method, also when
        # a SFINCS cell holds both an entry and an edge pixel that lets water out.
        fed = np.zeros((NY, NX), dtype=bool)
        entry = np.asarray(getattr(box, "entry_cells", ()), dtype=np.int64)
        if entry.size:
            fed[self.coarse_of(entry)] = True
        for r, c, _side, _s in box.outflow:                   # free outflow where MRRpy lets water out
            n_, m_ = (NY * f - 1 - r) // f, c // f
            if self.msk[n_, m_] and not fed[n_, m_]:
                self.msk[n_, m_] = 3
        # active cells in SFINCS order: nm = m * NY + n, ascending
        self.m_act, self.n_act = np.nonzero(self.msk.T > 0)   # m outer, n inner
        self.nm = self.m_act * NY + self.n_act
        self.tabs = None

    def coarse_of(self, box_cell):
        """SFINCS (n, m) of box cells (flat, north-up)."""
        r, c = np.divmod(np.asarray(box_cell, dtype=np.int64), self.box_nx)
        return (self.NY * self.f - 1 - r) // self.f, c // self.f

    def centre(self, n_, m_):
        return self.x0 + (np.asarray(m_) + 0.5) * self.dx, self.y0 + (np.asarray(n_) + 0.5) * self.dx

    def to_pixels(self, coarse):
        """(NY, NX) south-up cell values → (ny, nx) north-up map pixels."""
        f = self.f
        a = np.repeat(np.repeat(np.asarray(coarse), f, axis=0), f, axis=1)[::-1]
        return a[:a.shape[0] - self.pad[0], :a.shape[1] - self.pad[1]]


def _write_subgrid(path, sg, tabs):
    """sfincs_subgrid.nc: cells in SFINCS order, then each cell's right face and
    top face (when that neighbour is active), as SFINCS numbers them."""
    import netCDF4
    n_a, m_a = sg.n_act, sg.m_act
    NY, NX = sg.NY, sg.NX
    act = sg.msk > 0
    has_u = (m_a + 1 < NX) & act[n_a, np.minimum(m_a + 1, NX - 1)]
    has_v = (n_a + 1 < NY) & act[np.minimum(n_a + 1, NY - 1), m_a]
    order = np.flatnonzero(np.column_stack([has_u, has_v]).ravel())     # u then v, cell by cell
    cell, is_v = order // 2, order % 2 == 1
    lv = tabs["level"].shape[-1]

    def face(key, shape_tail=()):
        out = np.empty((order.size,) + shape_tail, dtype=np.float32)
        u, v = ~is_v, is_v
        if u.any():                       # a grid one cell wide has no u faces (one tall: no v)
            out[u] = tabs["u"][key][n_a[cell[u]], m_a[cell[u]]]
        if v.any():
            out[v] = tabs["v"][key][n_a[cell[v]], m_a[cell[v]]]
        return out
    with netCDF4.Dataset(path, "w") as d:
        d.createDimension("np", n_a.size)
        d.createDimension("npuv", order.size)
        d.createDimension("levels", lv)
        for key in ("zmin", "zmax", "volmax"):
            d.createVariable(f"z_{key}", "f4", ("np",))[:] = tabs[key][n_a, m_a]
        d.createVariable("z_level", "f4", ("np", "levels"))[:] = tabs["level"][n_a, m_a]
        for key in ("zmin", "zmax", "ffit", "navg"):
            d.createVariable(f"uv_{key}", "f4", ("npuv",))[:] = face(key)
        for key in ("havg", "nrep", "pwet"):
            d.createVariable(f"uv_{key}", "f4", ("npuv", "levels"))[:] = face(key, (lv,))
    return order.size


def _positive_inflows(t, q, inv, n_cells):
    """Match Flood2D: interpolate each source, skip negative flow, then sum.

    SFINCS interpolates the sums. Add a record at each change of sign so
    a source stays off until it actually crosses zero. Times are seconds
    from the SFINCS start, at the precision of its input clock.
    """
    i, k = np.nonzero((q[:-1] * q[1:]) < 0)
    fraction = q[i, k] / (q[i, k] - q[i + 1, k])
    crossings = t[i] + fraction * (t[i + 1] - t[i])
    times = np.unique(np.concatenate((t, crossings)).astype(np.float32)).astype(float)
    rates = np.empty((times.size, n_cells))
    for j, moment in enumerate(times):
        right = np.searchsorted(t, moment)
        if right == 0 or right == len(t):
            row = q[0] if right == 0 else q[-1]
        else:
            w = (moment - t[right - 1]) / (t[right] - t[right - 1])
            row = (1 - w) * q[right - 1] + w * q[right]
        rates[j] = np.bincount(inv, weights=np.maximum(row, 0), minlength=n_cells)
    return times, rates


def write_model(folder, sg, t_stop, dt_map, src_xy, dis_t, dis_q, zsini, t_out=0.0):
    """All the input files of one SFINCS run in *folder*; times in seconds
    from the start of the SFINCS run.  Maps and the maxima start at *t_out*
    (after the spin-up; SFINCS releases before 2.5 keep the maxima from the start)."""
    os.makedirs(folder, exist_ok=True)
    p = lambda name: os.path.join(folder, name)
    nm1 = (sg.nm + 1).astype(np.int32)
    with open(p("sfincs.ind"), "wb") as fh:
        np.array([nm1.size], dtype=np.int32).tofile(fh)
        nm1.tofile(fh)
    sg.msk[sg.n_act, sg.m_act].astype(np.int8).tofile(p("sfincs.msk"))
    keys = dict(mmax=sg.NX, nmax=sg.NY, dx=sg.dx, dy=sg.dx, x0=sg.x0, y0=sg.y0, rotation=0.0,
                tref=_date(0), tstart=_date(0), tstop=_date(t_stop), tspinup=0.0,
                t0out=float(t_out), dtmapout=float(dt_map), dtmaxout=float(t_stop),
                alpha=0.5, theta=1.0,
                huthresh=HUTHRESH, uvlim=UVLIM, advection=0, viscosity=0, coriolis=0, zsini=float(zsini), qinf=0.0,
                inputformat="bin", outputformat="net", indexfile="sfincs.ind", mskfile="sfincs.msk",
                depfile="sfincs.dep", srcfile="sfincs.src", disfile="sfincs.dis", storevelmax=1,
                storevel=0, storetzsmax=0, btfilter=-1.0)
    if sg.f > 1:
        tabs = subgrid_tables(sg.z, sg.n, sg.inside, sg.f, sg.px)
        tabs["zmin"][sg.msk == 0] = 0.0
        _write_subgrid(p("sfincs_subgrid.nc"), sg, tabs)
        dep = tabs["zmin"][sg.n_act, sg.m_act]
        keys["sbgfile"] = "sfincs_subgrid.nc"
        sg.tabs = tabs
    else:
        dep = sg.z[sg.n_act, sg.m_act]
        sg.n[sg.n_act, sg.m_act].astype(np.float32).tofile(p("sfincs.man"))
        keys["manningfile"] = "sfincs.man"
        sg.tabs = None
    dep.astype(np.float32).tofile(p("sfincs.dep"))
    with open(p("sfincs.src"), "w") as fh:
        for x, y in src_xy:
            fh.write(f"{x:.3f} {y:.3f}\n")
    np.savetxt(p("sfincs.dis"), np.column_stack([dis_t, dis_q]), fmt="%.9g")
    with open(p("sfincs.inp"), "w") as fh:
        for k, v in keys.items():
            fh.write(f"{k:<20} = {v}\n")


def run_program(exe, folder, log=print):
    """Run SFINCS in *folder*, its screen output going to sfincs_log.txt; *log*
    hears once a minute that it is still running (with how far it got when the
    program's output arrives as it goes). Returns the seconds it took."""
    import threading
    w0 = _time.time()
    tail, last = [], [""]
    try:
        env = dict(os.environ, GFORTRAN_UNBUFFERED_PRECONNECTED="y")   # progress lines as they come
        proc = subprocess.Popen([exe], cwd=folder, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, errors="replace", env=env)
    except OSError as e:
        raise RuntimeError(f"SFINCS could not be started ({exe}): {e}. {INSTALL_HELP}") from e

    def read(logf):
        try:
            for line in proc.stdout:
                logf.write(line)
                tail.append(line.rstrip())
                del tail[:-15]
                if "% complete" in line:
                    last[0] = line.strip().split(",")[0]
        except (OSError, ValueError):          # the log closed under it: nothing more to keep
            pass
    with open(os.path.join(folder, "sfincs_log.txt"), "w") as logf:
        reader = threading.Thread(target=read, args=(logf,), daemon=True)
        reader.start()
        try:
            while True:
                try:
                    code = proc.wait(timeout=60.0)
                    break
                except subprocess.TimeoutExpired:
                    log(f"  Flood maps     |  SFINCS running, {(_time.time() - w0) / 60:.0f} min so "
                        "far" + (f" ({last[0]})" if last[0] else ""))
        finally:
            if proc.poll() is None:            # MRRpy stopped (an error, Ctrl+C): stop SFINCS too
                proc.kill()
                proc.wait()
            reader.join(timeout=10.0)
    if code != 0 or not os.path.exists(os.path.join(folder, "sfincs_map.nc")):
        msg = "\n    ".join(t for t in tail if t.strip())
        hint = (" The program could not find a library it needs: start it once by hand from a "
                "terminal to see which, and set up its environment (for a graphics-card build, "
                "NVIDIA's HPC runtime libraries)." if "shared librar" in msg else "")
        raise RuntimeError(f"SFINCS stopped with an error (exit code {code}).{hint} Its last lines "
                           f"(all in {os.path.join(folder, 'sfincs_log.txt')}):\n    {msg}")
    return _time.time() - w0


# ── The flood maps ───────────────────────────────────────────────────────────
def make_sfincs_flood_maps(cfg, arrays, meta, grid, out_dir, log=print):
    """Simulate the largest flood with SFINCS over the area and write the same
    maps as the 2D method; returns {name: path}."""
    import netCDF4
    import pandas as pd

    exe = find_sfincs(getattr(cfg, "SFINCS_PATH", None))
    if exe is None:
        where = getattr(cfg, "SFINCS_PATH", None)
        raise RuntimeError("The SFINCS program was not found"
                           + (f" at SFINCS_PATH = {where}" if where else "") + ". " + INSTALL_HELP)
    area = getattr(cfg, "INUNDATION_AREA", None)
    w0 = _time.time()
    box = Box(grid, arrays, meta, area, mannings_n=float(getattr(cfg, "MANNINGS_N", 0.05)),
              max_cells=MAX_MAP_CELLS)
    ny, nx = box.shape
    px = box.dx
    size = getattr(cfg, "SFINCS_CELL_SIZE_M", None)
    f = CELL_FACTOR if size in (None, "", "auto") else max(1, int(round(float(size) / px)))
    sg = SfincsGrid(box, f)
    info = program_info(exe)
    device = {True: "graphics card", False: "processor"}.get(info["gpu"], "")
    log(f"  Flood maps     |  SFINCS on {grid.label}: {nx} × {ny} map cells "
        f"({ny * nx * px * px / 1e6:.1f} km²), computed on {int((sg.msk > 0).sum()):,} cells of "
        f"{sg.dx:g} m" + (" with the map's ground in subgrid tables" if f > 1 else "")
        + f"; {box.n_entering} river(s) flow in, {int((sg.msk == 3).sum())} cells let water out"
        + (f"; program built for the {device}" if device else ""))
    if box.ends_inside:
        log(f"  [WARN] {box.ends_inside} river(s) end inside the area (the DEM stops there); "
            "water collects at their ends.")

    # Times: the flood window, after the rivers are filled at the starting flow.
    t0, t1, t_pk = box.flood_window()
    t_src, q_src = box.source_slice(t0, t1)
    q_start = np.array([np.interp(t0, t_src, q_src[:, k]) for k in range(q_src.shape[1])]) \
        if t_src.size else np.zeros(q_src.shape[1])
    t_start = t0 - SPINUP_S
    keep = t_src > t0
    dis_t = np.concatenate([[t_start, t0], t_src[keep]])
    dis_q_px = np.vstack([q_start, q_start, q_src[keep]])          # (T, sources) per map cell
    # sources: summed per SFINCS cell, put at its centre
    n_s, m_s = sg.coarse_of(box.src_cells)
    key = n_s * sg.NX + m_s
    uniq, inv = np.unique(key, return_inverse=True)
    dis_t, dis_q = _positive_inflows(dis_t - t_start, dis_q_px, inv, uniq.size)
    src_xy = np.column_stack(sg.centre(uniq // sg.NX, uniq % sg.NX))
    # depth frames for plots and the animation (as the 2D method), from t0 on
    dt_out = float(np.median(np.diff(box.times))) if box.times.size > 1 else 3600.0
    n_keep = max(24, int(FRAME_BYTES // max(ny * nx * 2, 1)))
    dt_map = max(dt_out, (t1 - t0) / n_keep)
    dt_map = (t1 - t0) / max(1, int(round((t1 - t0) / dt_map)))
    zsini = float(np.nanmin(box.ground)) - 1.0                   # dry everywhere at the start

    folder = os.path.join(out_dir, "sfincs")
    if os.path.isdir(folder):
        shutil.rmtree(folder)
    write_model(folder, sg, t1 - t_start, dt_map, src_xy, dis_t, dis_q, zsini,
                t_out=t0 - t_start)
    log(f"  Flood maps     |  simulating hours {t0 / 3600:.1f}–{t1 / 3600:.1f} of the run, "
        f"around the largest flood entering the area (peak inflow at {_hours(t_pk)}), after "
        f"{SPINUP_S / 3600:.0f} h filling the rivers at the starting flow")
    run_s = run_program(exe, folder, log=log)

    # Read back: levels per SFINCS cell → depth on the map's ground
    ground = np.where(box.inside, box.ground, np.nan)
    with netCDF4.Dataset(os.path.join(folder, "sfincs_map.nc")) as d:
        times = np.asarray(d["time"][:], dtype=np.float64) + t_start   # → seconds of the run
        zsmax = np.ma.filled(d["zsmax"][0], np.nan).astype(np.float64)
        vmax = np.ma.filled(d["vmax"][0], np.nan).astype(np.float64) if "vmax" in d.variables else None
        zs_var = d["zs"]
        depth_max = np.nan_to_num(np.maximum(sg.to_pixels(zsmax) - ground, 0.0), nan=0.0)
        t_max = np.full((ny, nx), np.nan)
        best = np.full((ny, nx), -1.0)
        first = np.full((ny, nx), np.nan)
        wet_time = np.zeros((ny, nx))
        idx = np.flatnonzero(times >= t0 - 1e-6)             # the flood window, after the spin-up
        if not idx.size:
            raise RuntimeError("SFINCS wrote no water levels for the flood window (see "
                               f"{os.path.join(folder, 'sfincs_log.txt')}).")
        frame_t = times[idx]
        frames = np.empty((idx.size, ny * nx), dtype=np.float16)
        for j, i in enumerate(idx):
            t = frame_t[j]
            zs_i = np.ma.filled(zs_var[i], np.nan).astype(np.float64)
            if j == 0:
                zs_first = zs_i
            h = np.nan_to_num(np.maximum(sg.to_pixels(zs_i) - ground, 0.0), nan=0.0)
            up = h > best
            best = np.where(up, h, best)
            t_max = np.where(up, t, t_max)
            wet = h >= WET_M
            first = np.where(wet & ~np.isfinite(first), t, first)
            if j:
                wet_time += wet * (t - frame_t[j - 1])
            frames[j] = h.astype(np.float16).ravel()
        zs_end = zs_i
    speed = (np.nan_to_num(sg.to_pixels(vmax), nan=0.0) if vmax is not None else np.zeros((ny, nx)))
    wall_s = _time.time() - w0

    # Water over the flood window, as the 2D method counts it: what came in, what
    # was held at its start and end (SFINCS loses or creates none; the rest flowed out)
    v_in = _inflow(dis_t + t_start, dis_q.sum(axis=1), frame_t[0], frame_t[-1])
    v_start = _stored(sg, zs_first, ground)
    v_end = _stored(sg, zs_end, ground)

    # Maps: the same files as the 2D method
    rows, cols = np.divmod(np.arange(ny * nx), nx)
    inside = box.inside.ravel()
    bg = FloodGrid(label=f"{grid.label} (SFINCS)", fine=getattr(grid, "fine", False), nrows=ny,
                   ncols=nx, transform=box.transform, crs=grid.crs, cell_size=px, rows=rows,
                   cols=cols, inside=inside, z=box.ground.ravel(), z_raw=box.ground.ravel())
    depth = np.where(inside, depth_max.ravel(), 0.0)
    out, win, sel, wet = write_flood_maps(bg, out_dir, None, depth, t_max.ravel(), first.ravel(),
                                          wet_time.ravel() / 3600.0)
    p = lambda name: os.path.join(out_dir, name)
    for stale in ("hand.tif", "reaches.csv", "reaches.geojson", "rating_curves.csv"):
        if os.path.exists(p(stale)):
            os.remove(p(stale))
    spd = speed.ravel()
    out["flood_velocity_max"] = _write_tif(
        p("flood_velocity_max.tif"), _to_grid(np.where(wet & (spd > 0), spd, np.nan), bg, sel, win),
        bg, win)
    out["inflows_csv"] = p("inflows.csv")
    pd.DataFrame(box.inflows).to_csv(out["inflows_csv"], index=False)
    smeta = dict(label=bg.label, nrows=ny, ncols=nx, transform=list(box.transform)[:6],
                 crs=grid.crs, cell_size=px, n_levels=0, method="sfincs",
                 dt_series_s=float(np.median(np.diff(frame_t))) if len(frame_t) > 1 else 0.0,
                 hydrograph_csv=meta.get("hydrograph_csv"))
    out["flood_model"] = p("flood_model.npz")
    np.savez_compressed(
        out["flood_model"], meta_json=np.array(json.dumps(smeta)), rows=rows.astype(np.int32),
        cols=cols.astype(np.int32), z=box.ground.ravel().astype(np.float32), inside=inside,
        river=box.river.ravel(), times_s=np.asarray(frame_t, dtype=np.float64), frames=frames,
        depth_max=depth.astype(np.float32), time_of_max_s=t_max.ravel().astype(np.float32))

    pools = box.edge_pools(depth_max)
    in_area = sel & wet
    summ = dict(
        method="sfincs", grid=bg.label, cell_size_m=px, cells=int(ny * nx),
        sfincs_cell_size_m=sg.dx, sfincs_cells=int((sg.msk > 0).sum()), subgrid=bool(f > 1),
        sfincs_program=exe, graphics_card_build=info["gpu"],
        area_km2=round(ny * nx * px * px / 1e6, 3),
        flooded_km2=float(in_area.sum() * px * px / 1e6),
        max_depth_m=float(depth[in_area].max()) if in_area.any() else 0.0,
        max_speed_m_s=float(spd[in_area].max()) if in_area.any() else 0.0,
        simulated_hours=[round(t0 / 3600.0, 2), round(t1 / 3600.0, 2)],
        rivers_filled_hours=round(SPINUP_S / 3600.0, 2),
        rivers_entering=box.n_entering, outflow_cells=int((sg.msk == 3).sum()),
        water_in_hm3=v_in / 1e6, water_held_at_start_hm3=v_start / 1e6,
        water_held_at_end_hm3=v_end / 1e6, water_out_hm3=(v_in + v_start - v_end) / 1e6,
        sfincs_seconds=round(run_s, 1),
        seconds=round(wall_s, 1),
        water_against_edge=[dict(lat=a, lon=b, depth_m=dd) for a, b, dd in pools],
        area_bbox=list(area) if area else None,
        discharge_transfer=getattr(grid, "match", None),
    )
    out["summary_json"] = p("inundation_summary.json")
    with open(out["summary_json"], "w") as fh:
        json.dump(summ, fh, indent=2)
    log(f"  Flood maps     |  SFINCS done in {run_s:.0f} s ({wall_s:.0f} s with the files): "
        f"{summ['flooded_km2']:.2f} km² under water (rivers included), deepest "
        f"{summ['max_depth_m']:.2f} m, fastest {summ['max_speed_m_s']:.1f} m/s.")
    if pools:
        where = "; ".join(f"{_latlon(a, b)} ({dd:.1f} m deep)" for a, b, dd in pools)
        log(f"  [WARN] The flood reached the edge of the area, which held it back like a wall "
            f"(near {where}). Make INUNDATION_AREA larger there.")
    return out


def _inflow(t, q, ta, tb):
    """Water [m³] of the flow q(t) (straight lines between records, as SFINCS
    reads it) from ta to tb."""
    if tb <= ta:
        return 0.0
    tt = np.concatenate([[ta], t[(t > ta) & (t < tb)], [tb]])
    qq = np.interp(tt, t, q)
    return float(np.sum(0.5 * (qq[1:] + qq[:-1]) * np.diff(tt)))


def _stored(sg, zs, ground_px):
    """Water [m³] held at levels *zs* (NY, NX): from the volume tables with
    subgrid cells, from the depth over each cell without."""
    act = sg.msk > 0
    zs = np.where(act, zs, np.nan)
    if sg.tabs is None:
        h = np.maximum(sg.to_pixels(zs) - ground_px, 0.0)
        return float(np.nansum(h) * sg.px * sg.px)
    t = sg.tabs
    lv = t["level"]
    nl = lv.shape[-1]
    vol = np.zeros(zs.shape)
    above = zs >= t["zmax"]
    vol[above] = t["volmax"][above] + (zs[above] - t["zmax"][above]) * sg.dx * sg.dx
    mid = act & ~above & (zs > t["zmin"])
    z, L, vmax = zs[mid], lv[mid], t["volmax"][mid]
    j = np.clip((L <= z[:, None]).sum(axis=1) - 1, 0, nl - 2)
    lo, hi = L[np.arange(z.size), j], L[np.arange(z.size), j + 1]
    frac = np.where(hi > lo, (z - lo) / np.where(hi > lo, hi - lo, 1.0), 0.0)
    vol[mid] = vmax * (j + np.clip(frac, 0.0, 1.0)) / (nl - 1)
    return float(np.nansum(np.where(act, vol, 0.0)))
