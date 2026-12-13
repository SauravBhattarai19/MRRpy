"""A runoff method registered from the user's own code is selected by RUNOFF_SOURCE.

This is the example in docsite/reference/developers.md (and Listing 2 of the
SoftwareX paper): a class with two functions, registered by name, then chosen
with Config(RUNOFF_SOURCE=...) and routed like any built-in method.
"""
import contextlib
import io
import shutil

import numpy as np
import pandas as pd
import pytest
import rasterio

from MRRpy import Config, run_pipeline
from MRRpy.config import _ENUM_CHOICES
from MRRpy.core.runoff import RUNOFF_MODES, RunoffMode, register

NAME = "test_sixty_percent"


@pytest.fixture
def sixty_percent():
    """Register the example method for one test, then remove it again."""
    @register(NAME)
    class SixtyPercent(RunoffMode):
        def get_effective_1d(self, t_seconds, rain_1d):
            return rain_1d * 0.6          # runoff (m/s) of every cell

        def update_state(self, rain_1d, dt):
            pass                          # no soil state

    yield SixtyPercent
    RUNOFF_MODES.pop(NAME, None)


def test_registered_name_is_accepted(sixty_percent):
    cfg = Config(RUNOFF_SOURCE=NAME)
    assert cfg.RUNOFF_SOURCE == NAME
    cfg.RUNOFF_SOURCE = NAME.upper()              # names are case-insensitive
    assert cfg.RUNOFF_SOURCE == NAME
    assert Config.from_dict({"RUNOFF_SOURCE": NAME}).RUNOFF_SOURCE == NAME


def test_builtin_codes_do_not_change(sixty_percent):
    for code, name in enumerate(_ENUM_CHOICES["RUNOFF_SOURCE"]):
        assert Config(RUNOFF_SOURCE=code).RUNOFF_SOURCE == name
    with pytest.raises(ValueError, match="out of range"):
        Config(RUNOFF_SOURCE=len(_ENUM_CHOICES["RUNOFF_SOURCE"]))   # no code for it


def test_unknown_name_still_rejected(sixty_percent):
    with pytest.raises(ValueError, match="not a valid choice") as err:
        Config(RUNOFF_SOURCE="no_such_method")
    assert NAME in str(err.value)                   # the message lists registered names


def test_name_rejected_once_unregistered():
    with pytest.raises(ValueError, match="not a valid choice"):
        Config(RUNOFF_SOURCE=NAME)


@pytest.fixture(autouse=True)
def _no_land_cover_download(monkeypatch):
    """Root-zone depth without Earth Engine (the basin sits near Kathmandu)."""
    from MRRpy.core.routing import surface
    monkeypatch.setattr(surface, "resolve_lulc_field",
                        lambda cfg, grid, column, default, source:
                            np.full(len(grid["s_rows"]), 0.5))


def test_registered_method_routes_end_to_end(sixty_percent, tiny_basin, tmp_path):
    """Delineate and route the tiny basin: runoff is 60 % of rain, water balance closes."""
    dem_p, outlet = tiny_basin
    with rasterio.open(dem_p) as ds:
        cx, cy = ds.xy(ds.height // 2, ds.width // 2)
    g, r = str(tmp_path / "gauges.csv"), str(tmp_path / "rain.csv")
    pd.DataFrame({"gauge_id": ["G1"], "name": ["G1"], "easting_m": [cx],
                  "northing_m": [cy]}).to_csv(g, index=False)
    t = np.arange(0, 8 * 3600 + 1, 1800)
    pd.DataFrame({"time_s": t, "G1": np.where(t < 2 * 3600, 30.0, 0.0)}).to_csv(r, index=False)
    out = str(tmp_path / "run")
    cfg = Config(DEM_PATH=dem_p, OUTPUT_POINT=outlet, OUTPUT_DIR=out,
                 TARGET_CRS_EPSG="EPSG:32645", DELINEATION_ENGINE="pysheds",
                 PRECIP_METHOD="thiessen", PRECIP_GAUGE_FILE=g, PRECIP_TIMESERIES_FILE=r,
                 ROUTING_SCHEME="kinematic", TOTAL_SIMULATION_TIME_HOURS=8.0,
                 CFL_DT_MAX=30.0, OUTPUT_INTERVAL_SECONDS=600, CHANNEL_QBF_M3S=1.0,
                 RUNOFF_SOURCE=NAME)
    cfg.validate()                                  # raises if any check fails
    with contextlib.redirect_stdout(io.StringIO()):
        run_pipeline(cfg, stages=("process_dem", "routing"), on_log=lambda *_: None)
    mb = pd.read_csv(cfg.MASS_BALANCE_CSV).iloc[-1]
    assert float(mb["input_m3"]) == pytest.approx(0.6 * float(mb["rain_m3"]), rel=1e-6)
    assert abs(float(mb["rel_error"])) < 1e-6
    q = pd.read_csv(cfg.HYDROGRAPH_CSV)["Q_m3s"].to_numpy()
    assert np.all(np.isfinite(q)) and q.max() > 0.0
    shutil.rmtree(out, ignore_errors=True)
