"""Data for the routing chapters (4–6) of the study course, made with MRRpy's own router.

    ~/.conda/envs/mrrpy/bin/python study/scripts/export_ch4.py

Writes
  src/data/ch4/rivers.json          the small rivers the widgets run on
  scripts/fixtures/ch4_expected.json
                                    what MRRpy's routing stage computes on them; the
                                    browser code (src/lib/routing/route.ts) is checked
                                    against it by scripts/check_route_lib.ts

Each river is an N×1 strip of channel cells draining south, written as rasters and
run through MRRpy's real `initialise_grid` + `run_time_loop` (as
tests/test_routing_verification.py does): a rectangular channel of width B
(CHANNEL_SUBGRID off), no rain, a flood hydrograph entering the top cell.
"""
import contextlib
import io
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
STUDY = os.path.dirname(HERE)
REPO = os.path.dirname(STUDY)
sys.path.insert(0, REPO)

import numpy as np
import pandas as pd
import rasterio
from rasterio.transform import from_origin

from MRRpy import Config
from MRRpy.core.routing import router
from MRRpy.core.routing.fields import load_field_archive

DATA = os.path.join(STUDY, "src", "data", "ch4")
FIX = os.path.join(HERE, "fixtures")
EPSG = "EPSG:32614"
SCHEMES = ["kinematic", "muskingum", "diffusive_implicit"]


def flood(base, peak, t_rise, t_peak, t_fall):
    """Inflow hydrograph (time_s, Q): base flow, a straight rise to the peak and back."""
    return [0.0, t_rise, t_peak, t_fall, 1e9], [base, base, peak, base, base]


# Base flow fills the dry river first (spin-up); the flood starts at SPINUP.
SPINUP = 6 * 3600.0
FLOOD = flood(20.0, 300.0, SPINUP, SPINUP + 3600.0, SPINUP + 3 * 3600.0)

# Rivers. `segments` = [(cells, bed slope)], upstream first.
RIVERS = {
    "steady": dict(label="One steady slope", dx=250.0, B=30.0, n=0.035,
                   segments=[(40, 0.001)],
                   inflow=FLOOD, hours=15.0),
    "mountain": dict(label="Mountain to plain", dx=250.0, B=30.0, n=0.035,
                     segments=[(16, 0.008), (24, 0.0006)],
                     inflow=FLOOD, hours=15.0),
    "lake": dict(label="Plain into a lake", dx=250.0, B=30.0, n=0.035,
                 segments=[(14, 0.003), (14, 0.0004), (12, 0.0001)],
                 inflow=FLOOD, hours=15.0),
}
OUT_INTERVAL = 120.0
FIELD_STRIDE = 5          # keep every 5th output frame of the per-cell fields (fixture size)


def _sig(a, digits=9):
    """Round to `digits` significant digits: the fields are float32 in MRRpy anyway."""
    return [[float(f"{v:.{digits}g}") for v in row] for row in np.asarray(a, float)[::FIELD_STRIDE]]

# Extra runs that exercise other settings of the time loop.
EXTRA = [
    ("steady", "kinematic", dict(CFL_DT_MAX=None)),           # dt up to the output interval
    ("steady", "kinematic", dict(ADAPTIVE_TIMESTEP=False, TIME_STEP_SECONDS=40.0)),
    ("steady", "diffusive_implicit", dict(IMPLICIT_THETA=0.5, IMPLICIT_RELAX=1.0)),
    ("mountain", "diffusive_implicit", dict(OUTPUT_INTERVAL_SECONDS=900.0, IMPLICIT_CFL_TARGET=8.0)),
    ("lake", "muskingum", dict(CFL_DT_MAX=None)),
]


def elevations(r):
    slopes = [s for n, s in r["segments"] for _ in range(n)]
    N = len(slopes)
    z = np.zeros(N)
    z[-1] = 100.0
    for i in range(N - 2, -1, -1):
        z[i] = z[i + 1] + slopes[i] * r["dx"]
    return np.round(z, 6)


def write_strip(out, z, dx):
    N = len(z)
    os.makedirs(out, exist_ok=True)
    arrs = (("clipped_dem.tif", z.reshape(N, 1), "float64", -9999.0),
            ("flow_direction.tif", np.full((N, 1), 4), "int16", None),       # ESRI D8 south
            ("clipped_flow_accumulation.tif", np.arange(1, N + 1).reshape(N, 1), "float32", -1.0),
            ("watershed.tif", np.ones((N, 1)), "uint8", None))
    tr = from_origin(500000.0, 4000000.0 + N * dx, dx, dx)
    for name, a, dt, nd in arrs:
        with rasterio.open(os.path.join(out, name), "w", driver="GTiff", height=N, width=1,
                           count=1, crs=EPSG, transform=tr, dtype=dt, nodata=nd) as d:
            d.write(np.asarray(a).astype(dt), 1)
    return os.path.join(out, "clipped_dem.tif")


def make_cfg(out, r, z, scheme, extra=None):
    dem = write_strip(out, z, r["dx"])
    bc = os.path.join(out, "inflow.csv")
    pd.DataFrame({"time_s": r["inflow"][0], "Q_m3s": r["inflow"][1]}).to_csv(bc, index=False)
    cfg = Config(DEM_PATH=dem, OUTPUT_DIR=out, TARGET_CRS_EPSG=EPSG, OUTPUT_POINT=(36.0, -99.0),
                 ROUTING_SCHEME=scheme, PRECIP_METHOD="uniform", RAIN_INTENSITY_MM_HR=0.0,
                 RAIN_DURATION_HOURS=1e-6, RUNOFF_SOURCE="none",
                 TOTAL_SIMULATION_TIME_HOURS=r["hours"], MANNINGS_N_SOURCE="scalar",
                 OUTPUT_INTERVAL_SECONDS=OUT_INTERVAL, SAVE_FIELDS=True,
                 FIELD_VARS=["volume", "discharge"])
    cfg.CHANNEL_ROUTING = True
    cfg.CHANNEL_SUBGRID = False
    cfg.CHANNEL_MIN_AREA_KM2 = 1e-9
    cfg.CHANNEL_GEOMETRY = "area"
    cfg.CHANNEL_HG = dict(w_a=r["B"], w_b=0.0, d_a=2.0, d_b=0.0)
    cfg.MANNINGS_N = 0.05
    cfg.MANNINGS_N_CHANNEL = r["n"]
    cfg.ROUTING_INFLOW_BC = [dict(name="in", row=0, col=0, csv=bc, snap_to_channel=False)]
    for k, v in (extra or {}).items():
        setattr(cfg, k, v)
    cfg.update_output_paths()
    return cfg


def run(tmp, key, r, z, scheme, extra=None):
    tag = f"{key}_{scheme}_{len(os.listdir(tmp))}"
    cfg = make_cfg(os.path.join(tmp, tag), r, z, scheme, extra)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        g = router.initialise_grid(cfg)
        hg = router.run_time_loop(g, cfg)
    log = buf.getvalue()
    f = load_field_archive(os.path.join(cfg.OUTPUT_DIR, "fields"))
    t = [float(a) for a, *_ in hg]
    q = [float(b) for _, b, *_ in hg]
    steps = int(log.split(" steps ")[0].split("|")[-1].replace(",", "").strip()) \
        if " steps " in log else None
    return g, dict(river=key, scheme=scheme, extra=extra or {}, t=t, Q=q, steps=steps,
                   volume=_sig(f["volume"]), discharge=_sig(f["discharge"]),
                   log_tail=log[-600:])


def main():
    os.makedirs(DATA, exist_ok=True)
    os.makedirs(FIX, exist_ok=True)
    rivers_out, grids, runs = {}, {}, []
    with tempfile.TemporaryDirectory() as tmp:
        for key, r in RIVERS.items():
            z = elevations(r)
            rivers_out[key] = dict(label=r["label"], dx=r["dx"], B=r["B"], n=r["n"],
                                   z=z.tolist(), segments=r["segments"],
                                   inflow=dict(t=r["inflow"][0], q=r["inflow"][1]),
                                   hours=r["hours"], outInterval=OUT_INTERVAL, spinup=SPINUP)
            for s in SCHEMES:
                g, res = run(tmp, key, r, z, s)
                runs.append(res)
                print(f"{key:9s} {s:19s} peak {max(res['Q']):8.2f} m³/s  steps {res['steps']}")
            grids[key] = {k: np.asarray(g[k]).tolist() for k in
                          ("dem_1d", "slope_1d", "dist_1d", "width_1d", "store_area_1d",
                           "n_1d", "ds_idx")}
            grids[key]["chan_mask_1d"] = np.asarray(g["chan_mask_1d"]).astype(int).tolist()
        for key, s, extra in EXTRA:
            r = RIVERS[key]
            g, res = run(tmp, key, r, elevations(r), s, extra)
            runs.append(res)
            print(f"{key:9s} {s:19s} {extra}  peak {max(res['Q']):8.2f}  steps {res['steps']}")
    with open(os.path.join(DATA, "rivers.json"), "w") as fh:
        json.dump(rivers_out, fh)
    with open(os.path.join(FIX, "ch4_expected.json"), "w") as fh:
        json.dump(dict(grids=grids, runs=runs, out_interval=OUT_INTERVAL, field_stride=FIELD_STRIDE), fh)
    print("wrote", os.path.join(DATA, "rivers.json"), "and", os.path.join(FIX, "ch4_expected.json"))


if __name__ == "__main__":
    main()
