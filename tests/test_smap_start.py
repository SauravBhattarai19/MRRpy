"""SMAP starting soil moisture: the move onto the routing grid (no Earth Engine)."""
import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from MRRpy.config import Config
from MRRpy.core.runoff.soil import resolve_sd_params, smap_start_fields

NODATA = -9999.0


def _tif(path, arrays, transform, crs, nodata=NODATA):
    arrays = [np.asarray(a, dtype="float32") for a in arrays]
    with rasterio.open(path, "w", driver="GTiff", height=arrays[0].shape[0],
                       width=arrays[0].shape[1], count=len(arrays), dtype="float32",
                       crs=crs, transform=transform, nodata=nodata) as dst:
        for i, a in enumerate(arrays, 1):
            dst.write(a, i)
    return str(path)


@pytest.fixture
def grids(tmp_path):
    """A 10 km x 10 km routing grid (100 m cells) and a 4x4 SMAP grid of
    5 km pixels around it, both in UTM 17N."""
    crs = "EPSG:32617"
    dem = np.full((100, 100), 100.0)
    dem[:10, :10] = NODATA                                     # outside the basin
    dem_path = _tif(tmp_path / "dem.tif", [dem], from_origin(500000, 4000000, 100, 100), crs)
    # SMAP pixels: wetness rises west → east, 0.5 0.6 0.7 0.8 (centres 5 km apart)
    w = np.tile([0.5, 0.6, 0.7, 0.8], (4, 1))
    wet_path = _tif(tmp_path / "wet.tif", [w, w * 0.45],
                    from_origin(495000, 4005000, 5000, 5000), crs)
    por = np.full((100, 100), 0.40); fc = np.full((100, 100), 0.25)
    zr = np.full((100, 100), 1.5)
    soil_path = _tif(tmp_path / "soil.tif", [por, fc, zr],
                     from_origin(500000, 4000000, 100, 100), crs)
    return tmp_path, dem_path, wet_path, soil_path


def test_wetness_is_interpolated_not_blocky(grids):
    _, dem_path, wet_path, soil_path = grids
    f = smap_start_fields(wet_path, soil_path, dem_path)
    w = f["wetness"][50]                         # one row, west → east
    # bilinear between pixel centres: smooth, inside the SMAP range, no 5 km steps
    assert 0.5 <= w.min() and w.max() <= 0.8
    assert np.all(np.diff(w) >= -1e-9)
    assert np.abs(np.diff(w)).max() < 0.01       # ≤ 0.1 per 5 km over 100 m cells
    assert w[50] == pytest.approx(0.65, abs=0.01)   # basin centre, between 0.6 and 0.7


def test_wetness_carries_over_to_the_local_soil(grids):
    _, dem_path, wet_path, soil_path = grids
    f = smap_start_fields(wet_path, soil_path, dem_path)
    # Δθ₀ = local porosity × (1 − W), deficit = Δθ₀ × root depth
    np.testing.assert_allclose(f["dtheta0"], 0.40 * (1.0 - f["wetness"]), rtol=1e-6)
    np.testing.assert_allclose(f["deficit"], f["dtheta0"] * 1.5, rtol=1e-6)
    np.testing.assert_allclose(f["phi_drain"], 0.15, rtol=1e-6)
    assert f["basin"].sum() == 100 * 100 - 10 * 10


def test_gaps_take_the_nearest_value(grids):
    tmp, dem_path, wet_path, _ = grids
    crs = "EPSG:32617"
    por = np.full((100, 100), 0.40); por[:, 60:] = 0.45
    por[40:60, 70:90] = NODATA                       # a built-up area with no soil data
    soil_path = _tif(tmp / "soil_gap.tif",
                     [por, np.full((100, 100), 0.25), np.full((100, 100), 1.5)],
                     from_origin(500000, 4000000, 100, 100), crs)
    w = np.tile([0.5, 0.6, 0.7, 0.8], (4, 1)); w[1, 2] = NODATA   # an open-water SMAP pixel
    wet_path2 = _tif(tmp / "wet_gap.tif", [w, w * 0.45],
                     from_origin(495000, 4005000, 5000, 5000), crs)
    f = smap_start_fields(wet_path2, soil_path, dem_path)
    assert f["filled"]["porosity"] == 20 * 20
    assert np.all(f["porosity"][40:60, 70:90] == pytest.approx(0.45))
    assert np.isfinite(f["wetness"]).all() and np.isfinite(f["dtheta0"]).all()
    assert f["wetness"].min() >= 0.5 - 1e-6 and f["wetness"].max() <= 0.8 + 1e-6


def test_no_storm_start_falls_back_to_typed_values(tmp_path, capsys):
    cfg = Config(OUTPUT_DIR=str(tmp_path), VSA_SD_SOURCE="smap",
                 VSA_SD_MAX_INITIAL=0.2, EVENT_START_UTC=None)
    p = resolve_sd_params(cfg, 90.0)
    assert p["sd_max"] == 0.2 and p["deficit_raster"] is None
    assert "needs the storm start" in capsys.readouterr().out


def test_cached_smap_is_used_without_earth_engine(grids, capsys):
    tmp, dem_path, wet_path, soil_path = grids
    import shutil
    shutil.copy(wet_path, tmp / "smap_wetness_20240302T1600.tif")
    with rasterio.open(soil_path) as src:
        prof, data = src.profile, src.read()
    with rasterio.open(tmp / "smap_soil_b30_worldcover.tif", "w", **prof) as dst:
        dst.write(data)
        dst.update_tags(SOIL_DEPTH_BAND="b30", LAND_COVER="worldcover",
                        LOOKUP="lulc_lookup.csv")
    cfg = Config(OUTPUT_DIR=str(tmp), VSA_SD_SOURCE="smap",
                 EVENT_START_UTC="2024-03-02 16:00", MANNINGS_N_SOURCE="lulc",
                 LULC_LOOKUP_CSV="lulc_lookup.csv")
    cfg.ROUTING_DEM_PATH = dem_path
    p = resolve_sd_params(cfg, 100.0)
    assert p["dtheta0_raster"].endswith("dtheta0_smap_20240302T1600_b30.tif")
    with rasterio.open(p["dtheta0_raster"]) as src:
        d = src.read(1)
    assert np.nanmax(d) <= 0.40 * 0.5 + 1e-6 and np.nanmin(d) >= 0.40 * 0.2 - 1e-6
    assert 0.40 * 0.2 < p["sd_max"] / 1.5 < 0.40 * 0.5
    assert "reused" in capsys.readouterr().out


def test_smap_is_a_choice_and_keeps_old_codes():
    from MRRpy.config import _ENUM_CHOICES
    assert _ENUM_CHOICES["VSA_SD_SOURCE"][:2] == ["manual", "gee"]
    cfg = Config(VSA_SD_SOURCE="smap")
    assert cfg.VSA_SD_SOURCE == "smap"
    assert Config(VSA_SD_SOURCE=2).VSA_SD_SOURCE == "smap"


# ── Curve number with the soil's storage from SMAP (RUNOFF_CN_SOURCE: smap) ──

def _cached_smap(tmp, wet_path, soil_path):
    import shutil
    shutil.copy(wet_path, tmp / "smap_wetness_20240302T1600.tif")
    with rasterio.open(soil_path) as src:
        prof, data = src.profile, src.read()
    with rasterio.open(tmp / "smap_soil_b30_worldcover.tif", "w", **prof) as dst:
        dst.write(data)
        dst.update_tags(SOIL_DEPTH_BAND="b30", LAND_COVER="worldcover",
                        LOOKUP="lulc_lookup.csv")


def _cn_mode(cfg, dem_path):
    from MRRpy.core.runoff.engine import ScsCnMode
    with rasterio.open(dem_path) as src:
        dem = src.read(1)
    rows, cols = np.nonzero(dem != NODATA)
    grid = {"n_cells": rows.size, "s_rows": rows, "s_cols": cols,
            "nrows": dem.shape[0], "ncols": dem.shape[1], "xp": np}
    return ScsCnMode(cfg, grid), rows, cols


def _cn_cfg(tmp, dem_path, **kw):
    cfg = Config(OUTPUT_DIR=str(tmp), RUNOFF_SOURCE="scs_cn", RUNOFF_CN_SOURCE="smap",
                 EVENT_START_UTC="2024-03-02 16:00", MANNINGS_N_SOURCE="lulc",
                 LULC_LOOKUP_CSV="lulc_lookup.csv", **kw)
    cfg.ROUTING_DEM_PATH = dem_path
    return cfg


def test_cn_storage_is_the_room_left_in_the_soil(grids):
    tmp, dem_path, wet_path, soil_path = grids
    _cached_smap(tmp, wet_path, soil_path)
    f = smap_start_fields(wet_path, soil_path, dem_path)
    for c in (1.0, 1.25):
        mode, rows, cols = _cn_mode(_cn_cfg(tmp, dem_path, RUNOFF_CN_SMAP_FACTOR=c), dem_path)
        # S [mm] = c × porosity × (1 − W) × root depth; wetter cells hold less
        np.testing.assert_allclose(mode._S_1d, c * 1000.0 * f["deficit"][rows, cols], rtol=1e-5)
        np.testing.assert_allclose(mode._Ia_1d, 0.2 * mode._S_1d)
        assert mode._imp is not None and not mode._imp.any()


def test_cn_paved_cells_shed_all_their_rain(grids):
    tmp, dem_path, wet_path, soil_path = grids
    _cached_smap(tmp, wet_path, soil_path)
    imp = np.zeros((100, 100)); imp[:, :50] = 0.4
    imp_path = _tif(tmp / "imp.tif", [imp], from_origin(500000, 4000000, 100, 100),
                    "EPSG:32617")
    cfg = _cn_cfg(tmp, dem_path, IMPERVIOUS_SOURCE="raster", IMPERVIOUS_RASTER_PATH=imp_path)
    mode, rows, cols = _cn_mode(cfg, dem_path)
    rain = np.full(rows.size, 10.0 / 1000.0 / 3600.0)        # 10 mm/h
    dt = 900.0
    total = np.zeros(rows.size)
    for _ in range(4):                                        # 1 hour, 10 mm: below Ia
        total += mode.get_effective_1d(0.0, rain) * dt
        mode.update_state(rain, dt)
    paved = cols < 50
    np.testing.assert_allclose(total[paved] * 1000.0, 0.4 * 10.0, rtol=1e-6)
    np.testing.assert_allclose(total[~paved], 0.0, atol=1e-12)


def test_cn_without_smap_uses_the_typed_curve_number(tmp_path, capsys):
    from MRRpy.core.runoff.engine import ScsCnMode
    cfg = Config(OUTPUT_DIR=str(tmp_path), RUNOFF_SOURCE="scs_cn", RUNOFF_CN_SOURCE="smap",
                 RUNOFF_CN=80.0, EVENT_START_UTC=None)
    grid = {"n_cells": 3, "s_rows": np.arange(3), "s_cols": np.zeros(3, int),
            "nrows": 3, "ncols": 1, "xp": np}
    mode = ScsCnMode(cfg, grid)
    np.testing.assert_allclose(mode._S_1d, 25400.0 / 80.0 - 254.0)
    assert "RUNOFF_CN=80" in capsys.readouterr().out


def test_cn_smap_is_a_choice_and_is_checked():
    from MRRpy.config import _ENUM_CHOICES
    assert _ENUM_CHOICES["RUNOFF_CN_SOURCE"][:3] == ["scalar", "gee", "raster"]
    assert Config(RUNOFF_CN_SOURCE=3).RUNOFF_CN_SOURCE == "smap"
    cfg = Config(RUNOFF_SOURCE="scs_cn", RUNOFF_CN_SOURCE="smap", GEE_PROJECT="p",
                 EVENT_START_UTC=None, RUNOFF_CN_SMAP_FACTOR=0.0)
    with pytest.raises(ValueError) as e:
        cfg.validate()
    assert "EVENT_START_UTC" in str(e.value) and "RUNOFF_CN_SMAP_FACTOR" in str(e.value)
