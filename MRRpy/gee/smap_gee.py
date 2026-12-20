# -*- coding: utf-8 -*-
"""
smap_gee.py — SMAP root-zone soil moisture at the storm start (Earth Engine).

NASA SMAP Level-4 soil moisture (SPL4SMGP, version 8): the SMAP satellite's
measurements merged into a land model, as 3-hour averages on a ~9 km grid
(stored in Earth Engine at 0.095°), from 31 March 2015, about 2 days behind
real time.

Two small downloads:

* ``download_smap_wetness`` — root-zone wetness (soil water as a share of the
  pore space, 0–1, top 1 m) on SMAP's own grid, for the last 3-hour average
  that ends before the storm starts, over the basin plus a margin, so every
  basin cell has SMAP pixels on all sides for the interpolation;
* ``download_smap_soil`` — the local soil on the routing grid: porosity
  (HiHydroSoil v2.0), field capacity (SoilGrids) and root-zone depth (from
  the land-cover table), the same layers the SERVES method uses.

The move onto the routing grid is done locally, in
``core/runoff/soil.py::smap_start_fields``, so it needs no Earth Engine and
is tested offline.
"""

import os
import logging

import numpy as np
import pandas as pd

from .auth import authenticate as _authenticate  # noqa: E402

logger = logging.getLogger(__name__)

try:
    import ee
    GEE_AVAILABLE = True
except ImportError:  # pragma: no cover - exercised only without the extra
    GEE_AVAILABLE = False

SMAP_COLLECTION = "NASA/SMAP/SPL4SMGP/008"
SMAP_FIRST_UTC = pd.Timestamp("2015-03-31 03:00")   # end of the first 3-hour average
SMAP_WINDOW_H = 3.0          # each image is a 3-hour average centred on its time stamp
SMAP_LOOKBACK_DAYS = 10      # SMAP runs ~2 days behind real time: forecasts look back
NODATA = -9999.0


def _utc(ts):
    """'YYYY-MM-DD HH:MM' (or a Timestamp) → naive UTC Timestamp."""
    t = pd.Timestamp(ts)
    if t.tzinfo is not None:
        t = t.tz_convert("UTC").tz_localize(None)
    return t


def _set_nodata(path, tags=None):
    """Mark the -9999 fill as nodata in a downloaded GeoTIFF (and add tags)."""
    import rasterio
    with rasterio.open(path, "r+") as dst:
        dst.nodata = NODATA
        if tags:
            dst.update_tags(**{k: str(v) for k, v in tags.items()})


def download_smap_wetness(watershed_geojson_path, start_utc, output_path,
                          project=None, lookback_days=SMAP_LOOKBACK_DAYS,
                          margin_m=25000.0):
    """
    Download SMAP root-zone wetness for the storm start, on SMAP's own grid.

    Picks the latest 3-hour average whose window ends at or before
    *start_utc* (no rain of the storm itself leaks in), looking back up to
    *lookback_days* for forecasts made before SMAP has caught up. Band 1 is
    ``sm_rootzone_wetness`` (0–1), band 2 ``sm_rootzone`` (m³/m³); pixels with
    no SMAP value (open water) are -9999. The SMAP time and its age at the
    storm start are written into the file's tags.

    Returns a dict ``{path, smap_time_utc, age_hours}`` or None.
    """
    if not GEE_AVAILABLE:
        logger.warning("earthengine-api not installed")
        return None
    t0 = _utc(start_utc)
    if t0 < SMAP_FIRST_UTC:
        print(f"  [WARN] SMAP soil moisture starts on 31 March 2015; the storm "
              f"starts {t0:%Y-%m-%d}.")
        return None
    if not _authenticate(project):
        return None

    from .serves_gee import _load_watershed_geometry
    from ._http import fetch

    geometry = _load_watershed_geometry(watershed_geojson_path)
    region = geometry.bounds().buffer(margin_m).bounds()

    half_ms = SMAP_WINDOW_H / 2.0 * 3600e3
    t0_ms = (t0 - pd.Timestamp("1970-01-01")).total_seconds() * 1e3
    col = (ee.ImageCollection(SMAP_COLLECTION)
           .filterDate(ee.Date(t0_ms - lookback_days * 86400e3), ee.Date(t0_ms))
           .filter(ee.Filter.lte("system:time_start", t0_ms - half_ms))
           .sort("system:time_start", False))
    first = col.first()
    info = ee.Dictionary({
        "n": col.size(),
        "t": ee.Algorithms.If(col.size().gt(0), first.get("system:time_start"), None),
    }).getInfo()
    if not info.get("n"):
        print(f"  [WARN] no SMAP soil moisture in the {lookback_days} days before "
              f"{t0:%Y-%m-%d %H:%M} UTC.")
        return None
    smap_t = pd.Timestamp(int(info["t"]), unit="ms")
    img = (ee.Image(first).select(["sm_rootzone_wetness", "sm_rootzone"])
           .toFloat().unmask(NODATA))
    proj = ee.Image(first).select("sm_rootzone_wetness").projection().getInfo()

    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    url = img.getDownloadURL({
        "region": region, "crs": proj["crs"], "crs_transform": proj["transform"],
        "format": "GEO_TIFF",
    })
    fetch(url, output_path)
    age_h = (t0 - (smap_t + pd.Timedelta(hours=SMAP_WINDOW_H / 2))).total_seconds() / 3600.0
    _set_nodata(output_path, {
        "SMAP_COLLECTION": SMAP_COLLECTION,
        "SMAP_TIME_UTC": f"{smap_t:%Y-%m-%d %H:%M}",
        "SMAP_WINDOW": f"{SMAP_WINDOW_H:g}-hour average centred on SMAP_TIME_UTC",
        "STORM_START_UTC": f"{t0:%Y-%m-%d %H:%M}",
        "AGE_HOURS": f"{age_h:.1f}",
    })
    return {"path": output_path, "smap_time_utc": smap_t, "age_hours": age_h}


def download_smap_soil(dem_path, output_path, lookup_csv_path,
                       soil_depth_band="b30", project=None,
                       lulc_source="worldcover"):
    """
    Download the local soil on the routing grid (pixel-aligned to *dem_path*):
    band 1 porosity (HiHydroSoil v2.0 ``wcsat``), band 2 field capacity
    (SoilGrids, 33 kPa), band 3 root-zone depth [m] (land-cover table). Gaps
    are -9999. Covers the whole DEM rectangle, not only the basin.

    Returns *output_path* on success, None on failure.
    """
    if not GEE_AVAILABLE:
        logger.warning("earthengine-api not installed")
        return None
    if not _authenticate(project):
        return None

    import rasterio
    from rasterio.warp import transform_bounds
    from .serves_gee import (_DEPTH_BANDS, _download_aligned_image,
                             _get_root_depth_image, _hihydro_porosity)

    with rasterio.open(dem_path) as dem:
        w, s, e, n = transform_bounds(dem.crs, "EPSG:4326", *dem.bounds)
    rect = ee.Geometry.Rectangle([w, s, e, n], None, False)

    band = _DEPTH_BANDS.get(soil_depth_band, "val_15_30cm_mean")
    porosity = _hihydro_porosity(soil_depth_band)
    fc = ee.Image("ISRIC/SoilGrids250m/v2_0/wv0033").select(band).rename("fc")
    root = _get_root_depth_image(lulc_source, lookup_csv_path, geometry=rect)
    img = ee.Image.cat(porosity, fc, root).toFloat().unmask(NODATA)
    got = _download_aligned_image(img, dem_path, rect, output_path, n_bands=3)
    if got:
        _set_nodata(got, {"SOIL_DEPTH_BAND": soil_depth_band,
                          "LAND_COVER": lulc_source,
                          "LOOKUP": os.path.basename(str(lookup_csv_path))})
    return got
