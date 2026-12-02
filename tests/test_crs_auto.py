# -*- coding: utf-8 -*-
"""TARGET_CRS_EPSG = "auto" (the default): the map projection is the UTM zone of
the outlet, or of the DEM's centre for a whole-DEM run (issue #9), and
validate() stops a projection made for another part of the world."""

import pytest
import rasterio

from MRRpy import Config, run_pipeline
from MRRpy import config_schema as S
from MRRpy.core.io_utils import routing_grid_crs
from MRRpy.core.routing import qbf
from MRRpy.interactive import render
from MRRpy.utils.crs import crs_mismatch, is_auto, resolve_target_crs


def _cfg(dem, out, **kw):
    base = dict(DEM_PATH=dem, OUTPUT_DIR=str(out), TOTAL_SIMULATION_TIME_HOURS=0.5,
                RAIN_INTENSITY_MM_HR=20.0, RAIN_DURATION_HOURS=0.25,
                OUTPUT_INTERVAL_SECONDS=300, DELINEATION_ENGINE="pysheds")
    base.update(kw)
    return Config(**base)


def test_default_is_auto_and_auto_is_a_valid_answer():
    assert Config().TARGET_CRS_EPSG == "auto"
    assert is_auto("auto") and is_auto("AUTO") and is_auto("") and is_auto(None)
    assert not is_auto("EPSG:32645")
    assert S.parse_value("TARGET_CRS_EPSG", "auto") == "auto"
    assert S.parse_value("TARGET_CRS_EPSG", "32645") == "EPSG:32645"


@pytest.mark.parametrize("model_area", ["watershed", "whole_dem"])
def test_terrain_stage_chooses_the_utm_zone(tiny_basin, tmp_path, model_area):
    dem, outlet = tiny_basin
    cfg = _cfg(dem, tmp_path, OUTPUT_POINT=outlet, MODEL_AREA=model_area)
    said = []
    run_pipeline(cfg, stages=("process_dem",), on_log=said.append)
    assert cfg.TARGET_CRS_EPSG == "EPSG:32645"            # the basin is in UTM zone 45N
    with rasterio.open(tmp_path / "clipped_dem.tif") as ds:
        assert ds.crs.to_epsg() == 32645
    assert any("UTM zone 45N" in line and "auto" in line for line in said)


def test_auto_gives_the_same_flow_as_the_code_it_chooses(tiny_basin, tmp_path, monkeypatch):
    monkeypatch.setattr(qbf, "_outlet_attrs", lambda cfg, point=None: None)
    dem, outlet = tiny_basin
    flows = []
    for name, crs in (("auto", "auto"), ("code", "EPSG:32645")):
        cfg = _cfg(dem, tmp_path / name, OUTPUT_POINT=outlet, TARGET_CRS_EPSG=crs)
        run_pipeline(cfg, on_log=lambda m: None)
        flows.append(open(tmp_path / name / "hydrograph.csv").read())
    assert flows[0] == flows[1]


def test_auto_without_a_place_says_what_to_give():
    cfg = Config(MODEL_AREA="whole_dem")          # no DEM, no download box
    with pytest.raises(ValueError, match="OUTPUT_POINT"):
        resolve_target_crs(cfg, log=lambda s: None)


def test_grid_crs_before_any_dem_file_is_the_outlets_zone():
    cfg = Config(OUTPUT_POINT=(40.0, -75.0))       # Philadelphia: UTM 18N
    assert routing_grid_crs(cfg) == "EPSG:32618"


@pytest.mark.parametrize("lat, lon, crs, wrong", [
    (27.6, 85.3, "EPSG:32618", True),     # UTM 18N (eastern USA) for a basin in Nepal
    (27.6, 85.3, "EPSG:32644", False),    # the next zone: a basin may straddle two
    (27.6, 85.3, "auto", False),
    (40.0, -75.0, "EPSG:5070", False),    # a national grid made for the place
    (-33.9, 151.2, "EPSG:32756", False),  # Sydney, zone 56S
])
def test_projection_for_another_part_of_the_world_is_found(lat, lon, crs, wrong):
    problem = crs_mismatch(crs, (lat, lon))
    assert bool(problem) is wrong
    if wrong:
        assert "EPSG:32645" in problem and "auto" in problem


def test_validate_stops_a_projection_copied_from_another_place(tiny_basin, tmp_path):
    dem, outlet = tiny_basin
    with pytest.raises(ValueError, match="made for longitudes"):
        _cfg(dem, tmp_path, OUTPUT_POINT=outlet, TARGET_CRS_EPSG="EPSG:32618").validate()
    _cfg(dem, tmp_path, OUTPUT_POINT=outlet, TARGET_CRS_EPSG="EPSG:32644").validate()
    _cfg(dem, tmp_path, OUTPUT_POINT=outlet).validate()


def test_run_description_names_the_zone_auto_will_use(tiny_basin, tmp_path):
    dem, outlet = tiny_basin
    text = " ".join(render.describe_run(_cfg(dem, tmp_path, OUTPUT_POINT=outlet)))
    assert "UTM zone of the outlet (EPSG:32645)" in text
