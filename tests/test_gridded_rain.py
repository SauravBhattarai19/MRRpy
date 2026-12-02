# -*- coding: utf-8 -*-
"""
PRECIP_METHOD = "gridded": rain from your own NetCDF files or GeoTIFF stacks
(issue #8).  Synthetic rain grids whose right answer is known:

* where each model cell lies wholly in one pixel it takes that pixel's rain,
  and a cell across a pixel border takes the pixels' rain by the share of the
  cell in each (checked against a 40 × 40-point count per cell);
* the same rain gives the same field whatever the file layout: (time, lat, lon)
  or (time, lon, lat), latitudes up or down, longitudes 0–360, packed integers,
  one file or one per step, NetCDF or GeoTIFF, lat/lon, projected or curved grids;
* units, time stamps, running totals, missing maps and values, the run window;
* a whole run gives exactly the hydrograph of the same rain as a gauge table
  or as a design storm, on the CPU and (if present) the GPU;
* the settings are checked before a run, with plain messages.
"""

import os
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import pytest
import rasterio
from pyproj import CRS, Transformer
from rasterio.transform import from_origin

from MRRpy import Config, run_pipeline
from MRRpy.core.precip import PrecipEngine
from MRRpy.core.precip import gridded as G

xr = pytest.importorskip("xarray")

UTM = "EPSG:32645"
T0 = datetime(2024, 9, 27, 0, 0)


# ═════════════════════════════════════════════════════════════════════════════
# Helpers: a model grid, rain files, a reference answer
# ═════════════════════════════════════════════════════════════════════════════
def model_grid(tmp_path, n=30, cell=30.0, x0=330000.0, y_top=3060900.0, crs=UTM, mask=None):
    """A DEM (for the model's projection) and the grid_data the engine needs."""
    dem = tmp_path / "dem.tif"
    transform = from_origin(x0, y_top, cell, cell)
    with rasterio.open(dem, "w", driver="GTiff", height=n, width=n, count=1,
                       dtype="float32", crs=crs, transform=transform, nodata=-9999.0) as ds:
        ds.write(np.zeros((n, n), dtype="float32"), 1)
    m = np.ones((n, n), bool) if mask is None else mask
    rows, cols = np.nonzero(m)
    grid = dict(transform=transform, s_rows=rows, s_cols=cols, nrows=n, ncols=n,
                n_cells=len(rows))
    return str(dem), grid


def cfg_for(tmp_path, dem, files, **kw):
    base = dict(DEM_PATH=dem, OUTPUT_DIR=str(tmp_path / "out"), PRECIP_METHOD="gridded",
                PRECIP_GRID_FILES=files, EVENT_START_UTC="2024-09-27 00:00",
                TOTAL_SIMULATION_TIME_HOURS=3.0)
    base.update(kw)
    return Config(**base)


def lonlat_box(grid, crs=UTM):
    """(west, south, east, north) in degrees of a model grid."""
    t, n = grid["transform"], grid["nrows"]
    tf = Transformer.from_crs(crs, "EPSG:4326", always_xy=True)
    return tf.transform_bounds(t.c, t.f + n * t.e, t.c + n * t.a, t.f, densify_pts=21)


def pixel_field(ny, nx, nt=3):
    """(nt, ny, nx) rain, every pixel and step different: 1 + step + pixel number."""
    base = 1.0 + np.arange(ny * nx, dtype=np.float64).reshape(ny, nx) / 10.0
    return np.stack([base + k for k in range(nt)])


def latlon_axes(grid, d=0.002, margin=4):
    """Pixel centres (lat ascending, lon ascending) of a grid around the model area."""
    w, s, e, n = lonlat_box(grid)
    lons = np.arange(np.floor(w / d) - margin, np.ceil(e / d) + margin) * d + d / 2
    lats = np.arange(np.floor(s / d) - margin, np.ceil(n / d) + margin) * d + d / 2
    return lats, lons


def times(n=3, step=timedelta(hours=1), first=T0 + timedelta(hours=1)):
    return [first + k * step for k in range(n)]


def write_nc(path, data, lats, lons, tms, units="mm", var="precipitation",
             order=("time", "lat", "lon"), bounds=None, encoding=None, attrs=None,
             lat_name="lat", lon_name="lon", extra_vars=None):
    da = xr.DataArray(data, dims=("time", lat_name, lon_name),
                      coords={"time": pd.to_datetime(tms), lat_name: lats, lon_name: lons},
                      attrs=dict({"units": units} if units else {}, **(attrs or {})))
    mapping = {"time": "time", "lat": lat_name, "lon": lon_name}
    da = da.transpose(*[mapping[d] for d in order])
    ds = da.to_dataset(name=var)
    ds[lat_name].attrs["units"] = "degrees_north"
    ds[lon_name].attrs["units"] = "degrees_east"
    if bounds is not None:
        ds["time_bnds"] = (("time", "nv"), np.array(pd.to_datetime(np.ravel(bounds)))
                           .reshape(-1, 2))
        ds["time"].attrs["bounds"] = "time_bnds"
        for v in ("time", "time_bnds"):
            ds[v].encoding["units"] = "minutes since 2024-01-01 00:00:00"
    for k, v in (extra_vars or {}).items():
        ds[k] = v
    ds.to_netcdf(path, encoding={var: encoding} if encoding else None)
    return str(path)


def write_tifs(folder, data, transform, crs, tms, fmt="rain_%Y%m%d%H.tif", unit=None,
               nodata=None, dtype="float64"):
    os.makedirs(folder, exist_ok=True)
    for tm, arr in zip(tms, data):
        path = os.path.join(folder, tm.strftime(fmt))
        with rasterio.open(path, "w", driver="GTiff", height=arr.shape[0], width=arr.shape[1],
                           count=1, dtype=dtype, crs=crs, transform=transform,
                           nodata=nodata) as ds:
            ds.write(arr.astype(dtype), 1)
            if unit:
                ds.set_band_unit(1, unit)
    return str(folder)


def load(cfg, grid):
    return G.load_gridded_rain(cfg, grid, log=lambda s: None)


def field_at(rain, k):
    """Depth field (mm, per cell) of table row *k*."""
    step = rain.time_s[k] - rain.time_s[k - 1]
    return np.asarray(rain.weights @ (rain.rates_ms[k] * 1000.0 * step)).ravel()


def reference_field(grid, pick, n_sub=40, crs=UTM):
    """
    The share-weighted value of each cell, counted on n_sub × n_sub points:
    *pick(x, y)* gives the value of the pixel holding model point (x, y) (NaN
    outside).  Also returns which cells lie wholly in one pixel.
    """
    t = grid["transform"]
    off = (np.arange(n_sub) + 0.5) / n_sub
    oy, ox = (a.ravel() for a in np.meshgrid(off, off, indexing="ij"))
    x = t.c + (grid["s_cols"][:, None] + ox[None, :]) * t.a
    y = t.f + (grid["s_rows"][:, None] + oy[None, :]) * t.e
    v = pick(x.ravel(), y.ravel()).reshape(x.shape)
    return v.mean(axis=1), np.all(v == v[:, :1], axis=1)


def latlon_picker(lats, lons, values2d, crs=UTM):
    tf = Transformer.from_crs(crs, "EPSG:4326", always_xy=True)
    d_lon, d_lat = lons[1] - lons[0], lats[1] - lats[0]

    def pick(x, y):
        lon, lat = tf.transform(x, y)
        ix = np.floor((np.asarray(lon) - (lons[0] - d_lon / 2)) / d_lon).astype(int)
        iy = np.floor((np.asarray(lat) - (lats[0] - d_lat / 2)) / d_lat).astype(int)
        return values2d[iy, ix]
    return pick


# ═════════════════════════════════════════════════════════════════════════════
# Files, units, times in names
# ═════════════════════════════════════════════════════════════════════════════
def test_find_rain_files_file_folder_pattern_list(tmp_path):
    d = tmp_path / "rain"
    d.mkdir()
    for name in ("b.nc", "a.nc", "notes.txt"):
        (d / name).write_text("x")
    files, kind = G.find_rain_files(str(d))
    assert kind == "netcdf" and [os.path.basename(f) for f in files] == ["a.nc", "b.nc"]
    assert G.find_rain_files(str(d / "*.nc"))[0] == files
    assert G.find_rain_files([str(d / "a.nc"), str(d / "b.nc")])[0] == files
    assert G.find_rain_files(str(d / "a.nc"))[0] == files[:1]


@pytest.mark.parametrize("spec, message", [
    ("", "is empty"), ("nowhere/*.nc", "no NetCDF"), ("missing.nc", "not found"),
])
def test_find_rain_files_says_what_is_wrong(spec, message, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises((ValueError, FileNotFoundError), match=message):
        G.find_rain_files(spec)


def test_find_rain_files_refuses_other_files_and_mixtures(tmp_path):
    (tmp_path / "rain.csv").write_text("x")
    with pytest.raises(ValueError, match="not a file MRRpy reads"):
        G.find_rain_files(str(tmp_path / "rain.csv"))
    (tmp_path / "a.nc").write_text("x")
    (tmp_path / "b.tif").write_text("x")
    with pytest.raises(ValueError, match="mixes NetCDF and GeoTIFF"):
        G.find_rain_files(str(tmp_path))
    (tmp_path / "empty").mkdir()
    with pytest.raises(FileNotFoundError, match="holds no NetCDF"):
        G.find_rain_files(str(tmp_path / "empty"))


@pytest.mark.parametrize("text, kind, factor", [
    ("mm", "depth", 1.0), ("kg m-2", "depth", 1.0), ("m", "depth", 1000.0),
    ("metres", "depth", 1000.0), ("in", "depth", 25.4), ("millimeters", "depth", 1.0),
    ("mm/hr", "rate", 1 / 3600), ("mm h-1", "rate", 1 / 3600), ("mm/hour", "rate", 1 / 3600),
    ("mm hr**-1", "rate", 1 / 3600), ("mm per hour", "rate", 1 / 3600),
    ("mm/day", "rate", 1 / 86400), ("mm d-1", "rate", 1 / 86400),
    ("kg m-2 s-1", "rate", 1.0), ("kg m**-2 s**-1", "rate", 1.0), ("kg/m2/s", "rate", 1.0),
    ("mm/s", "rate", 1.0), ("m/s", "rate", 1000.0), ("mm/3h", "rate", 1 / 10800),
    ("mm/30min", "rate", 1 / 1800), ("in/hr", "rate", 25.4 / 3600),
])
def test_units_written_in_files(text, kind, factor):
    k, f = G.units_of(text)
    assert k == kind and f == pytest.approx(factor)


@pytest.mark.parametrize("text", ["K", "dBZ", "percent", "", None, "mm/fortnight"])
def test_unknown_units_are_none(text):
    assert G.units_of(text) is None


@pytest.mark.parametrize("names, expected, hint", [
    (["rain_2024092706.tif", "rain_2024092707.tif"], datetime(2024, 9, 27, 6), None),
    (["r_20240927_0630.tif", "r_20240927_0700.tif"], datetime(2024, 9, 27, 6, 30), None),
    (["p_2024-09-27T06:00.nc", "p_2024-09-27T07:00.nc"], datetime(2024, 9, 27, 6), None),
    (["wrfout_d01_2024-09-27_06:00:00", "wrfout_d01_2024-09-27_07:00:00"],
     datetime(2024, 9, 27, 6), None),
    (["chirps_2024.09.27.tif", "chirps_2024.09.28.tif"], datetime(2024, 9, 27), None),
    (["3B-HHR.MS.MRG.3IMERG.20240927-S060000-E062959.0360.V07B.tif",
      "3B-HHR.MS.MRG.3IMERG.20240927-S063000-E065959.0390.V07B.tif"],
     datetime(2024, 9, 27, 6), "start"),
])
def test_times_from_names(names, expected, hint):
    tms, _fmt, h = G.times_from_names(names)
    assert tms[0] == expected and h == hint


def test_time_format_given_and_its_errors():
    names = ["v2_x_27092024-06.tif", "v2_x_27092024-07.tif"]
    tms, _f, _h = G.times_from_names(names, "%d%m%Y-%H")
    assert tms == [datetime(2024, 9, 27, 6), datetime(2024, 9, 27, 7)]
    with pytest.raises(ValueError, match="does not match"):
        G.times_from_names(names, "%Y%m%d%H")
    with pytest.raises(ValueError, match="same time"):
        G.times_from_names(["a_20240927.tif", "b_20240927.tif"], "%Y%m%d")
    with pytest.raises(ValueError, match="not supported"):
        G.times_from_names(names, "%Y%b%d")
    with pytest.raises(ValueError, match="PRECIP_GRID_TIME_FORMAT"):
        G.times_from_names(["rain_a.tif", "rain_b.tif"])


def test_a_date_inside_a_longer_number_is_not_read():
    assert G.time_from_name("id_12024092706999.tif", "%Y%m%d%H") is None


# ═════════════════════════════════════════════════════════════════════════════
# Where the rain lands: each cell takes the pixels it lies in
# ═════════════════════════════════════════════════════════════════════════════
def test_cells_take_their_pixels_rain_by_area(tmp_path):
    dem, grid = model_grid(tmp_path)
    lats, lons = latlon_axes(grid)
    data = pixel_field(len(lats), len(lons))
    f = write_nc(tmp_path / "rain.nc", data, lats, lons, times())
    rain = load(cfg_for(tmp_path, dem, f), grid)
    for k in (1, 2, 3):                        # table rows 1..3 = the three maps
        got = field_at(rain, k)
        want, whole = reference_field(grid, latlon_picker(lats, lons, data[k - 1]))
        assert whole.any() and (~whole).any()   # both kinds of cell are tested
        np.testing.assert_allclose(got[whole], want[whole], rtol=0, atol=1e-12)
        spread = np.ptp(data[k - 1])
        assert np.max(np.abs(got - want)) < 0.04 * spread
        assert got.mean() == pytest.approx(want.mean(), rel=2e-4)   # the volume


def test_weights_are_sparse_rows_of_one_and_zones_are_pixels(tmp_path):
    dem, grid = model_grid(tmp_path)
    lats, lons = latlon_axes(grid)
    f = write_nc(tmp_path / "rain.nc", pixel_field(len(lats), len(lons)), lats, lons, times())
    rain = load(cfg_for(tmp_path, dem, f), grid)
    W = rain.weights
    assert W.shape == (grid["n_cells"], rain.rates_ms.shape[1])
    np.testing.assert_allclose(np.asarray(W.sum(axis=1)).ravel(), 1.0)
    assert W.nnz < 2 * grid["n_cells"]                     # mostly one pixel per cell
    assert rain.cell_zone.min() >= 0 and rain.cell_zone.max() < W.shape[1]
    # A pixel's area is about (0.002° × 111 km)² ≈ 220 m × 197 m; 900 m × 900 m
    # of model area touches some 5 × 6 of them, plus the border ones.
    assert 20 <= W.shape[1] <= 45


def test_same_projection_grid_shares_are_exact(tmp_path):
    """Rain pixels of 3 × 3 model cells, offset by half a cell: shares of ½ and 1."""
    dem, grid = model_grid(tmp_path, n=12)
    t = grid["transform"]
    pix = from_origin(t.c - 45.0, t.f + 45.0, 90.0, 90.0)      # 1.5 cells off
    ny = nx = 6
    data = pixel_field(ny, nx)
    folder = write_tifs(tmp_path / "tifs", data, pix, UTM, times(), unit="mm")
    rain = load(cfg_for(tmp_path, dem, folder), grid)
    got = field_at(rain, 1)

    def pick(x, y):
        ix = np.floor((x - pix.c) / 90.0).astype(int)
        iy = np.floor((pix.f - y) / 90.0).astype(int)
        return data[0][iy, ix]
    want, _whole = reference_field(grid, pick, n_sub=8)
    np.testing.assert_allclose(got, want, rtol=0, atol=1e-12)
    assert set(np.round(np.asarray(rain.weights.data), 12)) <= {0.25, 0.5, 1.0}


def test_cells_larger_than_pixels_average_them(tmp_path):
    """Model cells of 900 m over 100 m rain pixels: each cell the mean of its 81 pixels."""
    dem, grid = model_grid(tmp_path, n=4, cell=900.0)
    t = grid["transform"]
    pix = from_origin(t.c - 500.0, t.f + 500.0, 100.0, 100.0)
    ny = nx = 46
    data = pixel_field(ny, nx)
    folder = write_tifs(tmp_path / "tifs", data, pix, UTM, times(), unit="mm")
    rain = load(cfg_for(tmp_path, dem, folder), grid)
    got = field_at(rain, 1)
    want = np.array([data[0][5 + 9 * r: 14 + 9 * r, 5 + 9 * c: 14 + 9 * c].mean()
                     for r, c in zip(grid["s_rows"], grid["s_cols"])])
    np.testing.assert_allclose(got, want, rtol=1e-12)


@pytest.mark.parametrize("variant", ["lon_lat_order", "lat_down", "lon_0_360", "packed",
                                     "lat_lon_names", "one_file_per_step", "no_time_dim"])
def test_file_layouts_give_the_same_rain(variant, tmp_path):
    dem, grid = model_grid(tmp_path)
    lats, lons = latlon_axes(grid)
    data = pixel_field(len(lats), len(lons))
    ref = load(cfg_for(tmp_path, dem, write_nc(tmp_path / "ref.nc", data, lats, lons,
                                               times())), grid)
    kw, folder = {}, tmp_path / variant
    folder.mkdir()
    if variant == "lon_lat_order":           # stored (time, lon, lat), as IMERG does
        f = write_nc(folder / "r.nc", data, lats, lons, times(), order=("time", "lon", "lat"))
    elif variant == "lat_down":
        f = write_nc(folder / "r.nc", data[:, ::-1], lats[::-1], lons, times())
    elif variant == "lon_0_360":
        f = write_nc(folder / "r.nc", data, lats, lons % 360.0, times())
    elif variant == "packed":               # int16 with scale_factor, add_offset, _FillValue
        f = write_nc(folder / "r.nc", data, lats, lons, times(),
                     encoding=dict(dtype="int16", scale_factor=0.01, add_offset=50.0,
                                   _FillValue=-32768))
    elif variant == "lat_lon_names":
        f = write_nc(folder / "r.nc", data, lats, lons, times(), lat_name="latitude",
                     lon_name="longitude", var="tp")
    elif variant == "one_file_per_step":
        for k, tm in enumerate(times()):
            write_nc(folder / f"r_{k}.nc", data[k:k + 1], lats, lons, [tm])
        f = str(folder / "r_*.nc")
    else:                                    # 2-D maps, the time in each name
        for k, tm in enumerate(times()):
            da = xr.DataArray(data[k], dims=("lat", "lon"), coords={"lat": lats, "lon": lons},
                              attrs={"units": "mm"})
            ds = da.to_dataset(name="rain")
            ds.lat.attrs["units"] = "degrees_north"
            ds.lon.attrs["units"] = "degrees_east"
            ds.to_netcdf(folder / tm.strftime("rain_%Y%m%d%H.nc"))
        f = str(folder)
    got = load(cfg_for(tmp_path, dem, f, **kw), grid)
    np.testing.assert_allclose(got.time_s, ref.time_s)
    tol = 0.006 if variant == "packed" else 1e-12        # packed to 0.01
    for k in (1, 2, 3):
        np.testing.assert_allclose(field_at(got, k), field_at(ref, k), rtol=0, atol=tol)


def test_geotiff_stack_in_degrees_matches_netcdf(tmp_path):
    dem, grid = model_grid(tmp_path)
    lats, lons = latlon_axes(grid)
    data = pixel_field(len(lats), len(lons))
    ref = load(cfg_for(tmp_path, dem, write_nc(tmp_path / "ref.nc", data, lats, lons,
                                               times())), grid)
    d = lons[1] - lons[0]
    tr = from_origin(lons[0] - d / 2, lats[-1] + d / 2, d, d)
    folder = write_tifs(tmp_path / "tifs", data[:, ::-1], tr, "EPSG:4326", times(),
                        fmt="imerg_%Y%m%d_%H%M.tif", unit="mm")
    got = load(cfg_for(tmp_path, dem, folder), grid)
    for k in (1, 2, 3):
        np.testing.assert_allclose(field_at(got, k), field_at(ref, k), atol=1e-12)


def test_projected_netcdf_with_grid_mapping_in_metres_or_km(tmp_path):
    dem, grid = model_grid(tmp_path)
    t = grid["transform"]
    xc = t.c - 500.0 + 100.0 * (np.arange(20) + 0.5)
    yc = t.f + 500.0 - 100.0 * (np.arange(20) + 0.5)
    data = pixel_field(20, 20)
    cf = CRS(UTM).to_cf()

    def write(path, scale, units, mapping=True):
        da = xr.DataArray(data, dims=("time", "y", "x"),
                          coords={"time": pd.to_datetime(times()), "y": yc / scale,
                                  "x": xc / scale}, attrs={"units": "mm"})
        if mapping:
            da.attrs["grid_mapping"] = "crs"
        ds = da.to_dataset(name="rainfall")
        ds.x.attrs.update(units=units, standard_name="projection_x_coordinate")
        ds.y.attrs.update(units=units, standard_name="projection_y_coordinate")
        if mapping:
            ds["crs"] = xr.DataArray(0, attrs=cf)
        ds.to_netcdf(path)
        return str(path)

    def pick(x, y):
        ix = np.floor((x - (t.c - 500.0)) / 100.0).astype(int)
        iy = np.floor(((t.f + 500.0) - y) / 100.0).astype(int)
        return data[0][iy, ix]
    want, _ = reference_field(grid, pick, n_sub=8)
    for f in (write(tmp_path / "m.nc", 1.0, "m"), write(tmp_path / "km.nc", 1000.0, "km")):
        np.testing.assert_allclose(field_at(load(cfg_for(tmp_path, dem, f), grid), 1), want,
                                   atol=1e-12)
    bare = write(tmp_path / "bare.nc", 1.0, "m", mapping=False)
    with pytest.raises(ValueError, match="PRECIP_GRID_CRS"):
        load(cfg_for(tmp_path, dem, bare), grid)
    np.testing.assert_allclose(
        field_at(load(cfg_for(tmp_path, dem, bare, PRECIP_GRID_CRS=UTM), grid), 1), want,
        atol=1e-12)


def test_curvilinear_grid_each_cell_takes_its_nearest_pixel(tmp_path):
    """A grid turned by 30°, given by 2-D latitude/longitude (as WRF writes it)."""
    dem, grid = model_grid(tmp_path)
    t = grid["transform"]
    cx, cy = t.c + 450.0, t.f - 450.0
    a = np.deg2rad(30.0)
    j, i = np.mgrid[-8:9, -8:9].astype(float)
    ux = cx + 150.0 * (i * np.cos(a) - j * np.sin(a))
    uy = cy + 150.0 * (i * np.sin(a) + j * np.cos(a))
    lon, lat = Transformer.from_crs(UTM, "EPSG:4326", always_xy=True).transform(ux, uy)
    data = pixel_field(*ux.shape)
    ds = xr.Dataset({"RAINNC": (("time", "south_north", "west_east"), data,
                                {"units": "mm", "coordinates": "XLAT XLONG"})},
                    coords={"time": pd.to_datetime(times()),
                            "XLAT": (("south_north", "west_east"), lat,
                                     {"units": "degrees_north"}),
                            "XLONG": (("south_north", "west_east"), lon,
                                      {"units": "degrees_east"})})
    f = str(tmp_path / "wrf.nc")
    ds.to_netcdf(f)
    rain = load(cfg_for(tmp_path, dem, f), grid)
    from scipy.spatial import cKDTree
    tree = cKDTree(np.column_stack([ux.ravel(), uy.ravel()]))

    def pick(x, y):
        _, k = tree.query(np.column_stack([x, y]))
        return data[0].ravel()[k]
    want, whole = reference_field(grid, pick)
    got = field_at(rain, 1)
    np.testing.assert_allclose(got[whole], want[whole], atol=1e-12)
    assert got.mean() == pytest.approx(want.mean(), rel=2e-3)


def test_a_global_file_reads_only_the_pixels_near_the_basin(tmp_path):
    dem, grid = model_grid(tmp_path)
    lons = np.arange(1440) * 0.25 + 0.125            # 0–360, as many global sets
    lats = 89.875 - np.arange(720) * 0.25
    data = np.ones((3, 720, 1440), dtype="float32")
    f = write_nc(tmp_path / "global.nc", data, lats, lons, times(), units="mm/h")
    rain = load(cfg_for(tmp_path, dem, f), grid)
    assert rain.rates_ms.shape[1] <= 4
    np.testing.assert_allclose(field_at(rain, 1), 1.0)


def test_western_longitudes_on_a_0_to_360_grid(tmp_path):
    """A basin at 75° W (UTM 18N) in a file whose longitudes run 0–360."""
    dem, grid = model_grid(tmp_path, x0=500000.0, y_top=4430000.0, crs="EPSG:32618")
    w, s, e, n = lonlat_box(grid, "EPSG:32618")
    lons = np.arange(np.floor(w / 0.01) - 3, np.ceil(e / 0.01) + 3) * 0.01 + 0.005
    lats = np.arange(np.floor(s / 0.01) - 3, np.ceil(n / 0.01) + 3) * 0.01 + 0.005
    data = pixel_field(len(lats), len(lons))
    ref = load(cfg_for(tmp_path, dem, write_nc(tmp_path / "a.nc", data, lats, lons, times())),
               grid)
    wrapped = load(cfg_for(tmp_path, dem, write_nc(tmp_path / "b.nc", data, lats,
                                                   lons % 360.0, times())), grid)
    np.testing.assert_allclose(field_at(wrapped, 1), field_at(ref, 1), atol=1e-12)


# ═════════════════════════════════════════════════════════════════════════════
# Units, time stamps, running totals, gaps, the window of the run
# ═════════════════════════════════════════════════════════════════════════════
def one_pixel(tmp_path, n_steps=3, step=timedelta(hours=1), first=None):
    """A model grid inside one big pixel (lon/lat 1° grid), and the pixel's axes."""
    dem, grid = model_grid(tmp_path)
    w, s, e, n = lonlat_box(grid)
    lats = np.array([np.floor(s) - 0.5, np.floor(s) + 0.5, np.floor(s) + 1.5])
    lons = np.array([np.floor(w) - 0.5, np.floor(w) + 0.5, np.floor(w) + 1.5])
    tms = times(n_steps, step, first or T0 + step)
    return dem, grid, lats, lons, tms


def series(rain):
    """(time_s, mm/h) of the one pixel of a one-pixel grid."""
    assert rain.rates_ms.shape[1] == 1
    return rain.time_s, rain.rates_ms[:, 0] * 1000.0 * 3600.0


def flat(values, ny=3, nx=3):
    return np.repeat(np.asarray(values, float)[:, None, None], ny, 1).repeat(nx, 2)


@pytest.mark.parametrize("units, values, setting", [
    ("mm", [2.0, 4.0, 6.0], "auto"),
    ("mm/h", [2.0, 4.0, 6.0], "auto"),
    ("kg m-2 s-1", [2 / 3600, 4 / 3600, 6 / 3600], "auto"),
    ("m", [0.002, 0.004, 0.006], "auto"),
    ("mm/day", [48.0, 96.0, 144.0], "auto"),
    (None, [2.0, 4.0, 6.0], "mm"),
    ("K", [2.0, 4.0, 6.0], "mm/h"),               # a wrong unit in the file, set right
])
def test_units_give_the_same_rates(units, values, setting, tmp_path):
    dem, grid, lats, lons, tms = one_pixel(tmp_path)
    f = write_nc(tmp_path / "r.nc", flat(values), lats, lons, tms, units=units)
    t, mmh = series(load(cfg_for(tmp_path, dem, f, PRECIP_GRID_UNITS=setting), grid))
    np.testing.assert_allclose(t, [0, 3600, 7200, 10800])
    np.testing.assert_allclose(mmh, [0, 2, 4, 6])


def test_missing_or_unknown_unit_asks_for_the_setting(tmp_path):
    dem, grid, lats, lons, tms = one_pixel(tmp_path)
    for units, message in ((None, "does not say the unit"), ("dBZ", "does not know the unit")):
        f = write_nc(tmp_path / f"r{units}.nc", flat([1, 2, 3]), lats, lons, tms, units=units)
        with pytest.raises(ValueError, match=message):
            load(cfg_for(tmp_path, dem, f), grid)


def test_daily_depths_over_daily_steps(tmp_path):
    dem, grid, lats, lons, tms = one_pixel(tmp_path, step=timedelta(days=1))
    f = write_nc(tmp_path / "r.nc", flat([24.0, 48.0, 0.0]), lats, lons, tms)
    t, mmh = series(load(cfg_for(tmp_path, dem, f, TOTAL_SIMULATION_TIME_HOURS=72), grid))
    np.testing.assert_allclose(t, [0, 86400, 172800, 259200])
    np.testing.assert_allclose(mmh, [0, 1, 2, 0])


@pytest.mark.parametrize("stamp, shift_h", [("auto", 0), ("end", 0), ("start", 1)])
def test_time_stamps(stamp, shift_h, tmp_path):
    dem, grid, lats, lons, tms = one_pixel(tmp_path, first=T0 + timedelta(hours=1))
    f = write_nc(tmp_path / "r.nc", flat([2, 4, 6]), lats, lons, tms)
    rain = load(cfg_for(tmp_path, dem, f, PRECIP_GRID_TIME_STAMP=stamp,
                        TOTAL_SIMULATION_TIME_HOURS=4), grid)
    t, mmh = series(rain)
    np.testing.assert_allclose(t, np.array([0, 3600, 7200, 10800]) + shift_h * 3600)
    np.testing.assert_allclose(mmh, [0, 2, 4, 6])


def test_time_bounds_in_the_file_say_where_each_step_ends(tmp_path):
    dem, grid, lats, lons, _ = one_pixel(tmp_path)
    starts = times(3, first=T0)                          # stamped at the start, as IMERG
    bnds = [(s, s + timedelta(hours=1)) for s in starts]
    f = write_nc(tmp_path / "r.nc", flat([2, 4, 6]), lats, lons, starts, units="mm/h",
                 bounds=bnds)
    t, mmh = series(load(cfg_for(tmp_path, dem, f), grid))
    np.testing.assert_allclose(t, [0, 3600, 7200, 10800])
    np.testing.assert_allclose(mmh, [0, 2, 4, 6])


def test_imerg_file_names_mark_the_start(tmp_path):
    dem, grid, lats, lons, _ = one_pixel(tmp_path)
    starts = times(3, timedelta(minutes=30), first=T0)
    tr = from_origin(lons[0] - 0.5, lats[-1] + 0.5, 1.0, 1.0)
    folder = write_tifs(tmp_path / "imerg", flat([2, 4, 6]), tr, "EPSG:4326", starts,
                        fmt="3B-HHR.MS.MRG.3IMERG.%Y%m%d-S%H%M%S-E000000.V07B.tif",
                        unit="mm/hr")
    t, mmh = series(load(cfg_for(tmp_path, dem, folder), grid))
    np.testing.assert_allclose(t, [0, 1800, 3600, 5400])
    np.testing.assert_allclose(mmh, [0, 2, 4, 6])


def test_running_totals_and_their_resets(tmp_path):
    dem, grid, lats, lons, tms = one_pixel(tmp_path, n_steps=5)
    f = write_nc(tmp_path / "r.nc", flat([2, 6, 12, 3, 5]), lats, lons, tms)
    t, mmh = series(load(cfg_for(tmp_path, dem, f, PRECIP_GRID_RUNNING_TOTAL=True,
                                 TOTAL_SIMULATION_TIME_HOURS=5), grid))
    np.testing.assert_allclose(mmh, [0, 2, 4, 6, 3, 2])     # 3 < 12: a new total


def test_running_total_window_starts_from_the_map_before(tmp_path):
    """A run starting after the first map: its first step is a difference too."""
    dem, grid, lats, lons, tms = one_pixel(tmp_path, n_steps=5)
    f = write_nc(tmp_path / "r.nc", flat([2, 6, 12, 20, 30]), lats, lons, tms)
    t, mmh = series(load(cfg_for(tmp_path, dem, f, PRECIP_GRID_RUNNING_TOTAL=True,
                                 EVENT_START_UTC="2024-09-27 02:00",
                                 TOTAL_SIMULATION_TIME_HOURS=2), grid))
    # Steps ending 02:00 (before), 03:00, 04:00 (the run), 05:00 (after).
    np.testing.assert_allclose(t, [0, 3600, 7200, 10800])
    np.testing.assert_allclose(mmh, [4, 6, 8, 10])


def test_missing_maps_are_steps_without_rain(tmp_path):
    dem, grid, lats, lons, tms = one_pixel(tmp_path, n_steps=5)
    keep = [0, 1, 4]
    f = write_nc(tmp_path / "r.nc", flat([2, 4, 6, 8, 10])[keep], lats, lons,
                 [tms[k] for k in keep])
    said = []
    rain = G.load_gridded_rain(cfg_for(tmp_path, dem, f, TOTAL_SIMULATION_TIME_HOURS=5),
                               grid, log=said.append)
    t, mmh = series(rain)
    np.testing.assert_allclose(t, [0, 3600, 7200, 10800, 14400, 18000])
    np.testing.assert_allclose(mmh, [0, 2, 4, 0, 0, 10])
    assert any("2 time step(s) have no map" in s for s in said)


def test_missing_values_are_no_rain_and_blank_pixels_borrow_a_neighbour(tmp_path):
    dem, grid = model_grid(tmp_path)
    lats, lons = latlon_axes(grid, d=0.004)
    data = pixel_field(len(lats), len(lons))
    data[1, :, :] = np.nan                       # one whole map missing values
    rain = load(cfg_for(tmp_path, dem, write_nc(tmp_path / "a.nc", data, lats, lons,
                                                 times())), grid)
    assert np.all(field_at(rain, 2) == 0.0)
    data = pixel_field(len(lats), len(lons))
    iy, ix = np.unravel_index(np.argmin(np.abs(lats[:, None] - lats.mean())
                                        + np.abs(lons[None, :] - lons.mean())), data[0].shape)
    data[:, iy, ix] = np.nan                     # one pixel blank all the time
    said = []
    rain = G.load_gridded_rain(cfg_for(tmp_path, dem, write_nc(tmp_path / "b.nc", data, lats,
                                                               lons, times())),
                               grid, log=said.append)
    assert np.all(np.isfinite(field_at(rain, 1))) and field_at(rain, 1).min() > 0
    assert any("nearest pixel with data" in s or "pixel value(s)" in s for s in said)


def test_the_run_window_and_its_messages(tmp_path):
    dem, grid, lats, lons, tms = one_pixel(tmp_path, n_steps=6)
    f = write_nc(tmp_path / "r.nc", flat([1, 2, 3, 4, 5, 6]), lats, lons, tms)
    # A window inside the files: one step before and one after are kept.
    t, mmh = series(load(cfg_for(tmp_path, dem, f, EVENT_START_UTC="2024-09-27 02:00",
                                 TOTAL_SIMULATION_TIME_HOURS=2), grid))
    np.testing.assert_allclose(t, [0, 3600, 7200, 10800])
    np.testing.assert_allclose(mmh, [2, 3, 4, 5])
    # No start given: the run starts with the first step of the files.
    t, mmh = series(load(cfg_for(tmp_path, dem, f, EVENT_START_UTC=None,
                                 TOTAL_SIMULATION_TIME_HOURS=6), grid))
    np.testing.assert_allclose(t, np.arange(7) * 3600.0)
    np.testing.assert_allclose(mmh, [0, 1, 2, 3, 4, 5, 6])
    # A run longer than the files: told so.
    said = []
    G.load_gridded_rain(cfg_for(tmp_path, dem, f, TOTAL_SIMULATION_TIME_HOURS=10), grid,
                        log=said.append)
    assert any("end 4.00 h before the run" in s for s in said)
    # A run outside the files: refused, with both time spans.
    with pytest.raises(ValueError, match="cover 2024-09-27 00:00 to 2024-09-27 06:00"):
        load(cfg_for(tmp_path, dem, f, EVENT_START_UTC="2024-10-05 00:00"), grid)


def test_rain_grid_that_misses_part_of_the_basin_is_refused(tmp_path):
    dem, grid = model_grid(tmp_path)
    lats, lons = latlon_axes(grid, margin=0)
    keep = lons < lons.mean()                     # only the west half
    f = write_nc(tmp_path / "r.nc", pixel_field(len(lats), int(keep.sum())), lats,
                 lons[keep], times())
    with pytest.raises(ValueError, match="does not cover the whole model area"):
        load(cfg_for(tmp_path, dem, f), grid)
    far = write_nc(tmp_path / "far.nc", pixel_field(3, 3), lats[:3] + 10, lons[:3], times())
    with pytest.raises(ValueError, match="does not reach the model area"):
        load(cfg_for(tmp_path, dem, far), grid)


def test_variable_is_found_or_asked_for(tmp_path):
    dem, grid, lats, lons, tms = one_pixel(tmp_path)
    other = xr.DataArray(flat([9, 9, 9]), dims=("time", "lat", "lon"),
                         attrs={"units": "K", "long_name": "air temperature"})
    f = write_nc(tmp_path / "r.nc", flat([2, 4, 6]), lats, lons, tms, var="tp",
                 extra_vars={"t2m": other})
    _, mmh = series(load(cfg_for(tmp_path, dem, f), grid))       # "tp" is a rain name
    np.testing.assert_allclose(mmh, [0, 2, 4, 6])
    g = write_nc(tmp_path / "s.nc", flat([2, 4, 6]), lats, lons, tms, var="field_a",
                 extra_vars={"field_b": other})
    with pytest.raises(ValueError, match="Which variable.*field_a.*field_b.*air temperature"):
        load(cfg_for(tmp_path, dem, g), grid)
    _, mmh = series(load(cfg_for(tmp_path, dem, g, PRECIP_GRID_VARIABLE="field_a"), grid))
    np.testing.assert_allclose(mmh, [0, 2, 4, 6])
    with pytest.raises(ValueError, match="has no variable 'rain'"):
        load(cfg_for(tmp_path, dem, g, PRECIP_GRID_VARIABLE="rain"), grid)
    std = write_nc(tmp_path / "t.nc", flat([2, 4, 6]), lats, lons, tms, var="field_a",
                   attrs={"standard_name": "precipitation_amount"},
                   extra_vars={"field_b": other})
    _, mmh = series(load(cfg_for(tmp_path, dem, std), grid))     # marked as precipitation
    np.testing.assert_allclose(mmh, [0, 2, 4, 6])


def test_files_with_two_maps_at_one_time_or_one_map_are_refused(tmp_path):
    dem, grid, lats, lons, tms = one_pixel(tmp_path)
    write_nc(tmp_path / "a.nc", flat([1]), lats, lons, tms[:1])
    write_nc(tmp_path / "b.nc", flat([1]), lats, lons, tms[:1])
    with pytest.raises(ValueError, match="same time"):
        load(cfg_for(tmp_path, dem, str(tmp_path / "*.nc")), grid)
    with pytest.raises(ValueError, match="one time step only"):
        load(cfg_for(tmp_path, dem, str(tmp_path / "a.nc")), grid)


def test_geotiffs_on_different_grids_are_refused(tmp_path):
    dem, grid, lats, lons, tms = one_pixel(tmp_path)
    tr = from_origin(lons[0] - 0.5, lats[-1] + 0.5, 1.0, 1.0)
    folder = tmp_path / "tifs"
    write_tifs(folder, flat([1, 2]), tr, "EPSG:4326", tms[:2], unit="mm")
    write_tifs(folder, flat([3])[:, :2], tr, "EPSG:4326", tms[2:], unit="mm")
    with pytest.raises(ValueError, match="another grid"):
        load(cfg_for(tmp_path, dem, str(folder)), grid)


# ═════════════════════════════════════════════════════════════════════════════
# Whole runs: the same rain gives the same flow
# ═════════════════════════════════════════════════════════════════════════════
def basin_kw(tiny_basin, out, **kw):
    dem, outlet = tiny_basin
    base = dict(DEM_PATH=dem, OUTPUT_POINT=outlet, OUTPUT_DIR=str(out),
                DELINEATION_ENGINE="pysheds", TOTAL_SIMULATION_TIME_HOURS=3.0,
                OUTPUT_INTERVAL_SECONDS=300, EVENT_START_UTC="2024-09-27 00:00")
    base.update(kw)
    return base


def big_pixel_rain(tmp_path, tiny_basin, values, step_h=1.0):
    """A NetCDF whose one 1° pixel covers the tiny basin, hourly depths *values*."""
    _dem, (lat, lon) = tiny_basin
    lats = np.floor(lat) + np.array([-0.5, 0.5, 1.5])
    lons = np.floor(lon) + np.array([-0.5, 0.5, 1.5])
    tms = times(len(values), timedelta(hours=step_h))
    return write_nc(tmp_path / "rain.nc", flat(values), lats, lons, tms)


def _quiet_run(cfg):
    return run_pipeline(cfg, on_log=lambda m: None)


@pytest.fixture
def no_ee(monkeypatch):
    from MRRpy.core.routing import qbf
    monkeypatch.setattr(qbf, "_outlet_attrs", lambda cfg, point=None: None)


def test_run_equals_the_same_rain_as_a_gauge_table(tiny_basin, tmp_path, no_ee):
    depths = [5.0, 12.0, 3.0]
    f = big_pixel_rain(tmp_path, tiny_basin, depths)
    _quiet_run(Config(**basin_kw(tiny_basin, tmp_path / "grid", PRECIP_METHOD="gridded",
                                 PRECIP_GRID_FILES=f)))
    gauges = tmp_path / "g.csv"
    pd.DataFrame({"gauge_id": ["G1"], "name": ["one"], "easting_m": [330450.0],
                  "northing_m": [3060450.0]}).to_csv(gauges, index=False)
    table = tmp_path / "t.csv"
    pd.DataFrame({"time_s": [0, 3600, 7200, 10800], "G1": [0.0] + depths}).to_csv(table,
                                                                                 index=False)
    _quiet_run(Config(**basin_kw(tiny_basin, tmp_path / "gauge", PRECIP_METHOD="thiessen",
                                 PRECIP_GAUGE_FILE=str(gauges),
                                 PRECIP_TIMESERIES_FILE=str(table))))
    a = pd.read_csv(tmp_path / "grid" / "hydrograph.csv")
    b = pd.read_csv(tmp_path / "gauge" / "hydrograph.csv")
    assert a["Q_m3s"].max() > 0
    pd.testing.assert_frame_equal(a, b)


def test_run_equals_a_design_storm_of_the_same_intensity(tiny_basin, tmp_path, no_ee):
    f = big_pixel_rain(tmp_path, tiny_basin, [20.0] * 5)            # 20 mm/h, 5 h
    _quiet_run(Config(**basin_kw(tiny_basin, tmp_path / "grid", PRECIP_METHOD="gridded",
                                 PRECIP_GRID_FILES=f, EVENT_START_UTC="2024-09-27 01:00")))
    _quiet_run(Config(**basin_kw(tiny_basin, tmp_path / "storm", PRECIP_METHOD="uniform",
                                 RAIN_INTENSITY_MM_HR=20.0, RAIN_DURATION_HOURS=10.0)))
    a = pd.read_csv(tmp_path / "grid" / "hydrograph.csv")
    b = pd.read_csv(tmp_path / "storm" / "hydrograph.csv")
    np.testing.assert_allclose(a["Q_m3s"], b["Q_m3s"], rtol=1e-10, atol=1e-12)


def test_run_with_saturation_excess_zones_on_pixels(tiny_basin, tmp_path, no_ee):
    """The rain zones of the saturation-excess sandbox are the rain pixels."""
    dem, (lat, lon) = tiny_basin
    lats = lat + (np.arange(-6, 7) + 0.5) * 0.002
    lons = lon + (np.arange(-6, 7) + 0.5) * 0.002
    f = write_nc(tmp_path / "rain.nc", pixel_field(len(lats), len(lons)) * 5, lats, lons,
                 times())
    out = _quiet_run(Config(**basin_kw(
        tiny_basin, tmp_path / "run", PRECIP_METHOD="gridded", PRECIP_GRID_FILES=f,
        RUNOFF_SOURCE="physical", RUNOFF_MECHANISMS=["saturation_excess"],
        VSA_SD_SOURCE="manual")))
    q = pd.read_csv(tmp_path / "run" / "hydrograph.csv")["Q_m3s"]
    assert np.isfinite(q).all() and q.max() > 0
    assert out is not None


def test_cpu_and_gpu_give_the_same_field(tmp_path):
    cp = pytest.importorskip("cupy")
    try:
        cp.cuda.runtime.getDeviceCount()
    except Exception:  # noqa: BLE001
        pytest.skip("no GPU")
    from MRRpy.core.precip.gpu import PrecipEngineGPU
    dem, grid = model_grid(tmp_path)
    lats, lons = latlon_axes(grid)
    f = write_nc(tmp_path / "r.nc", pixel_field(len(lats), len(lons)), lats, lons, times())
    cfg = cfg_for(tmp_path, dem, f)
    cpu = PrecipEngine(cfg, grid)
    gpu = PrecipEngineGPU(cfg, grid)
    for t in (0.0, 1800.0, 3600.0, 9000.0):
        np.testing.assert_allclose(cp.asnumpy(gpu.get_field_1d(t)), cpu.get_field_1d(t),
                                   rtol=1e-12)


def test_engine_reports_pixels_and_zones(tmp_path, capsys):
    dem, grid = model_grid(tmp_path)
    lats, lons = latlon_axes(grid)
    f = write_nc(tmp_path / "r.nc", pixel_field(len(lats), len(lons)), lats, lons, times())
    eng = PrecipEngine(cfg_for(tmp_path, dem, f), grid)
    said = capsys.readouterr().out
    assert "method=gridded" in said and "pixels=" in said and "Gridded rain" in said
    assert eng.cell_polygon.shape == (grid["n_cells"],)
    assert eng.is_raining(3600.0) and not eng.is_raining(20000.0)


# ═════════════════════════════════════════════════════════════════════════════
# The settings: codes, checks before a run, the run description
# ═════════════════════════════════════════════════════════════════════════════
def test_method_code_and_choices():
    assert Config(PRECIP_METHOD=7).PRECIP_METHOD == "gridded"
    assert Config(PRECIP_GRID_UNITS="MM/H").PRECIP_GRID_UNITS == "mm/h"
    assert Config(PRECIP_GRID_TIME_STAMP=2).PRECIP_GRID_TIME_STAMP == "start"
    with pytest.raises(ValueError, match="not a valid choice"):
        Config(PRECIP_GRID_UNITS="furlongs")


def test_validate_accepts_good_files(tmp_path):
    dem, grid, lats, lons, tms = one_pixel(tmp_path)
    f = write_nc(tmp_path / "r.nc", flat([1, 2, 3]), lats, lons, tms)
    cfg_for(tmp_path, dem, f).validate()
    tr = from_origin(lons[0] - 0.5, lats[-1] + 0.5, 1.0, 1.0)
    folder = write_tifs(tmp_path / "tifs", flat([1, 2, 3]), tr, "EPSG:4326", tms)
    cfg_for(tmp_path, dem, folder, PRECIP_GRID_UNITS="mm").validate()


@pytest.mark.parametrize("case, message", [
    ("no_files", "PRECIP_GRID_FILES is empty"),
    ("missing", "not found"),
    ("tif_no_unit", "does not say the unit"),
    ("tif_bad_names", "could not read the time from the file names"),
    ("bad_format", "does not match the name"),
    ("bad_crs", "PRECIP_GRID_CRS 'EPSG:999999'"),
    ("bad_variable", "has no variable 'nope'"),
])
def test_validate_says_what_is_wrong(case, message, tmp_path):
    dem, grid, lats, lons, tms = one_pixel(tmp_path)
    tr = from_origin(lons[0] - 0.5, lats[-1] + 0.5, 1.0, 1.0)
    nc = write_nc(tmp_path / "r.nc", flat([1, 2, 3]), lats, lons, tms)
    kw = {"no_files": dict(PRECIP_GRID_FILES=""),
          "missing": dict(PRECIP_GRID_FILES=str(tmp_path / "nope.nc")),
          "tif_no_unit": dict(PRECIP_GRID_FILES=write_tifs(tmp_path / "a", flat([1, 2]), tr,
                                                           "EPSG:4326", tms[:2])),
          "tif_bad_names": dict(PRECIP_GRID_FILES=write_tifs(
              tmp_path / "b", flat([1, 2]), tr, "EPSG:4326", tms[:2], fmt="rain_%H.tif"),
              PRECIP_GRID_UNITS="mm"),
          "bad_format": dict(PRECIP_GRID_FILES=write_tifs(tmp_path / "c", flat([1, 2]), tr,
                                                          "EPSG:4326", tms[:2]),
                             PRECIP_GRID_UNITS="mm", PRECIP_GRID_TIME_FORMAT="%Y-%m-%d"),
          "bad_crs": dict(PRECIP_GRID_FILES=nc, PRECIP_GRID_CRS="EPSG:999999"),
          "bad_variable": dict(PRECIP_GRID_FILES=nc, PRECIP_GRID_VARIABLE="nope")}[case]
    cfg = cfg_for(tmp_path, dem, nc)
    for k, v in kw.items():
        setattr(cfg, k, v)
    with pytest.raises(ValueError, match=message):
        cfg.validate()


def test_validate_and_run_say_what_to_install_without_netcdf(tmp_path, monkeypatch):
    dem, grid, lats, lons, tms = one_pixel(tmp_path)
    f = write_nc(tmp_path / "r.nc", flat([1, 2, 3]), lats, lons, tms)
    monkeypatch.setattr(G, "netcdf_available", lambda: "Reading NetCDF rain needs xarray")
    with pytest.raises(ValueError, match="needs xarray"):
        cfg_for(tmp_path, dem, f).validate()
    with pytest.raises(ImportError, match="needs xarray"):
        load(cfg_for(tmp_path, dem, f), grid)


def test_run_description_names_the_files(tmp_path):
    from MRRpy.interactive import render
    dem, grid, lats, lons, tms = one_pixel(tmp_path)
    f = write_nc(tmp_path / "r.nc", flat([1, 2, 3]), lats, lons, tms)
    text = " ".join(render.describe_run(cfg_for(tmp_path, dem, f)))
    assert "gridded NetCDF (1 file" in text and "r.nc" in text
