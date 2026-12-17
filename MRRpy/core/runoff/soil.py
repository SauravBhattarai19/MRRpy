# -*- coding: utf-8 -*-
"""
soil.py — OPM soil-parameter resolution (SD_max, phi, K_sat, suction).

Resolves the saturation-deficit / porosity parameters from the manual config
values, from the SERVES/SoilGrids rasters, or from SMAP root-zone soil moisture
(both via MRRpy.gee), plus the Rawls (1983) Green-Ampt suction lookup by USDA
texture class.
"""

import os

import numpy as np
import rasterio


# ── OPM physical constants (Pradhan & Ogden 2010) ────────────────────────────
OPM_SD_MIN = 0.001          # m   minimum saturation deficit
OPM_Q_MIN  = 0.001          # m³/s  minimum discharge (Eq 10)


def resolve_sd_params(cfg, cell_size):
    """
    Resolve OPM soil parameters from config (manual) or GEE.

    Returns dict with keys: sd_max, sd_min, phi, sd_max_per_polygon, ksat_ms,
    deficit_raster.  Per-zone SD is reduced from 'deficit_raster' in
    _init_vsa_opm using the rainfall partition (cell_polygon), not here.
    """
    sd_source   = getattr(cfg, 'VSA_SD_SOURCE', 'manual').lower()
    ksat_ms     = float(getattr(cfg, 'VSA_K_SAT', 44.0)) / 86400.0
    sd_min      = float(getattr(cfg, 'VSA_SD_MIN', OPM_SD_MIN))

    _manual_params = {
        'sd_max': float(cfg.VSA_SD_MAX_INITIAL),
        'sd_min': sd_min,
        'phi': float(getattr(cfg, 'VSA_PHI', 0.10)),
        'sd_max_per_polygon': None,
        'ksat_ms': ksat_ms,
        'deficit_raster': None,
    }

    if sd_source == 'smap':
        return _resolve_smap(cfg, _manual_params)
    if sd_source != 'gee':
        return _manual_params

    # Primary: EVENT_START_UTC is the event start — its date IS the SERVES target date.
    target_date = None
    evt = getattr(cfg, 'EVENT_START_UTC', None)
    if evt:
        target_date = str(evt).split()[0]   # 'YYYY-MM-DD'
        print(f"  SERVES target date → {target_date}  (from EVENT_START_UTC)")

    # Legacy fallback: IMERG_START_LOCAL (for old configs that predate EVENT_START_UTC)
    if target_date is None:
        method = getattr(cfg, 'PRECIP_METHOD', '').lower()
        start  = getattr(cfg, 'IMERG_START_LOCAL', None)
        if method.startswith('imerg') and start:
            target_date = str(start).split()[0]
            print(f"  SERVES target date → {target_date}  "
                  f"(legacy: derived from IMERG_START_LOCAL)")

    if target_date is None:
        print("  [WARN] EVENT_START_UTC not set; using manual SD/phi values.")
        return _manual_params

    try:
        from ...gee.serves_gee import compute_opm_params, download_deficit_raster
    except ImportError:
        print("  [WARN] earthengine-api not installed; using manual values.")
        return _manual_params

    geojson = getattr(cfg, 'WATERSHED_GEOJSON', 'output/watershed.geojson')
    sat     = getattr(cfg, 'SERVES_SATELLITE', 'landsat')
    window  = getattr(cfg, 'SERVES_SEARCH_WINDOW', 16)
    band    = getattr(cfg, 'SOILGRIDS_DEPTH', 'b30')
    project = getattr(cfg, 'GEE_PROJECT', None)

    # Select lookup CSV and GEE land cover source to match MANNINGS_N_SOURCE.
    _n_source = getattr(cfg, 'MANNINGS_N_SOURCE', 'lulc').lower()
    if _n_source == 'lcz':
        lut          = getattr(cfg, 'LCZ_LOOKUP_CSV',  'lcz_lookup.csv')
        gee_lc_source = 'lcz'
    else:
        lut          = getattr(cfg, 'LULC_LOOKUP_CSV', 'lulc_lookup.csv')
        gee_lc_source = 'worldcover'

    # Watershed-level SD_max + phi + diagnostics (scalars; no partition).
    # Kept in the results folder like the deficit raster, so a later run (or a
    # run without Earth Engine) gets the same values without asking again.
    reducer = getattr(cfg, 'VSA_SD_REDUCER', 'mean')
    request = {'target_date': target_date, 'satellite': sat, 'search_window': window,
               'band': band, 'lookup': os.path.basename(str(lut)), 'reducer': reducer,
               'lulc_source': gee_lc_source, 'cell_size': float(cell_size),
               'watershed_mtime': (os.path.getmtime(geojson)
                                   if os.path.exists(geojson) else None)}
    cache = os.path.join(getattr(cfg, 'OUTPUT_DIR', 'output/'),
                         f'serves_params_{target_date}_{band}.json')
    gee_result = _read_params_cache(cache, request)
    if gee_result is None:
        gee_result = compute_opm_params(
            watershed_geojson_path=geojson, cell_size=cell_size,
            lookup_csv_path=lut, target_date=target_date,
            satellite=sat, search_window=window, soil_depth_band=band,
            project=project,
            sd_reducer=reducer,
            lulc_source=gee_lc_source,
        )
        _write_params_cache(cache, request, gee_result)
    else:
        print(f"  SERVES params  |  reused {os.path.basename(cache)}")

    if gee_result is not None:
        sd_max = gee_result['sd_max']
        phi    = gee_result['phi']
    else:
        sd_max = float(cfg.VSA_SD_MAX_INITIAL)
        phi    = float(getattr(cfg, 'VSA_PHI', 0.10))

    # Per-cell deficit raster (aligned to the routing grid, clipped to the
    # watershed).  The engine reduces it per precipitation zone (cell_polygon),
    # so the SD partition is identical to the rainfall partition.
    #
    # Date-stamp the filename so each event caches its own raster:
    #   deficit_serves_2024-09-26.tif vs deficit_serves_2024-10-05.tif
    # Re-runs of the same event reuse the cached file (no re-download).
    # Falls back to the plain name when target_date is None (manual SD mode).
    out_path = getattr(cfg, 'VSA_DEFICIT_RASTER', None) \
        or os.path.join(getattr(cfg, 'OUTPUT_DIR', 'output/'), 'deficit_serves.tif')
    if target_date:
        _base, _ext = os.path.splitext(out_path)
        # the soil depth band is in the name so a raster built for another
        # depth (or by the pre-fix mosaic of HiHydroSoil layers) is never reused
        out_path = f"{_base}_{target_date}_{band}{_ext}"
    deficit_raster = None
    try:
        deficit_raster = download_deficit_raster(
            dem_path=cfg.ROUTING_DEM_PATH, watershed_geojson_path=geojson,
            output_path=out_path, lookup_csv_path=lut, target_date=target_date,
            satellite=sat, search_window=window, soil_depth_band=band,
            project=project, lulc_source=gee_lc_source,
        )
    except Exception as exc:
        print(f"  [WARN] deficit raster download failed: {exc}")

    # ── Print diagnostics ────────────────────────────────────────────────
    print(f"  OPM params    |  SD_max(ws)={sd_max:.4f} m  (source={sd_source})"
          f"  phi={phi:.4f}  K_sat={ksat_ms * 86400:.2f} m/day")
    if gee_result is not None:
        print(f"                |  theta=[{gee_result.get('theta_min', 0):.3f},"
              f" {gee_result.get('theta_max', 0):.3f}]"
              f"  Z_r_mean={gee_result.get('root_depth_mean', 0):.2f} m")
    print(f"                |  deficit raster: "
          f"{'ready' if deficit_raster else 'unavailable → per-zone SD = watershed SD'}")

    return {
        'sd_max': sd_max,
        'sd_min': sd_min,
        'phi': phi,
        'sd_max_per_polygon': None,   # resolved per-zone from the raster instead
        'ksat_ms': ksat_ms,
        'deficit_raster': deficit_raster,
    }


# ═════════════════════════════════════════════════════════════════════════════
# SMAP root-zone soil moisture → starting deficit on the routing grid
# ═════════════════════════════════════════════════════════════════════════════
def _fill_nearest(arr, valid):
    """Give every invalid cell the value of the nearest valid cell (None if
    no cell is valid)."""
    if valid.all():
        return arr
    if not valid.any():
        return None
    from scipy.ndimage import distance_transform_edt
    idx = distance_transform_edt(~valid, return_distances=False,
                                 return_indices=True)
    return arr[tuple(idx)]


def smap_start_fields(wetness_path, soil_path, dem_path):
    """
    Move SMAP root-zone wetness onto the routing grid and turn it into the
    starting soil deficit of the local soil.

    1. **Interpolate, don't copy pixels.** Wetness W (soil water as a share of
       the pore space) is interpolated bilinearly between SMAP pixel centres
       (~9–11 km apart), so the field has no steps at SMAP pixel edges. SMAP
       pixels with no value (open water) are left out of the interpolation;
       a routing cell that still has no value takes the nearest one.
    2. **Carry over the wetness, not the water content.** SMAP's land model has
       its own soil, usually more porous than the local soil map. W is a
       degree of saturation, so it transfers between the two soils:
       θ = W·φ and the deficit per unit volume Δθ₀ = φ·(1 − W), with φ the
       local porosity (HiHydroSoil v2.0).
    3. **Deficit as a depth**: deficit [m] = Δθ₀·Z_r, Z_r the root-zone depth
       of the cell's land cover (the same quantity the SERVES map gives).

    *wetness_path*: SMAP grid, band 1 wetness (0–1). *soil_path*: routing
    grid, bands porosity, field capacity, root-zone depth [m]. Gaps in the
    soil bands take the nearest valid cell: SoilGrids, and HiHydroSoil built
    from it, leave out built-up areas (42 % of the South River basin near
    Atlanta), and the pervious ground there is closest to the soil around it
    (the pavement itself is the impervious mechanism's job).

    Returns a dict of 2-D arrays on the DEM grid (``wetness``, ``porosity``,
    ``dtheta0``, ``deficit``, ``phi_drain``, ``root_depth``) plus ``basin``
    (cells with DEM data) and ``filled`` (cells per layer that took the
    nearest value), or None if a layer has no valid value at all.
    """
    from ..io_utils import align_raster_to_dem

    with rasterio.open(dem_path) as dem:
        z = dem.read(1).astype(np.float64)
        nod = dem.nodata
    basin = np.isfinite(z)
    if nod is not None:
        basin &= z != nod

    wet = align_raster_to_dem(wetness_path, dem_path, resampling='bilinear',
                              fill=np.nan)
    soil = [align_raster_to_dem(soil_path, dem_path, resampling='nearest',
                                fill=np.nan, band=b) for b in (1, 2, 3)]
    por, fc, zr = soil

    ok_w = np.isfinite(wet) & (wet >= 0.0) & (wet <= 1.0 + 1e-6)
    ok_p = np.isfinite(por) & (por > 0.05) & (por < 0.95)
    ok_f = np.isfinite(fc) & (fc >= 0.0) & (fc < 0.95)
    ok_z = np.isfinite(zr) & (zr > 0.0)
    filled = {k: int((~ok & basin).sum())
              for k, ok in (('wetness', ok_w), ('porosity', ok_p),
                            ('field_capacity', ok_f), ('root_depth', ok_z))}
    wet, por, fc, zr = (_fill_nearest(a, ok) for a, ok in
                        ((wet, ok_w), (por, ok_p), (fc, ok_f), (zr, ok_z)))
    if any(a is None for a in (wet, por, fc, zr)):
        return None

    wet = np.clip(wet, 0.0, 1.0)
    dtheta0 = por * (1.0 - wet)
    return {
        'wetness': wet, 'porosity': por, 'root_depth': zr,
        'dtheta0': dtheta0,
        'deficit': dtheta0 * zr,
        'phi_drain': np.clip(por - fc, 0.01, por),
        'basin': basin, 'filled': filled,
    }


def _write_like(dem_path, path, arr):
    """Write a float32 GeoTIFF on the DEM grid."""
    with rasterio.open(dem_path) as dem:
        prof = dem.profile.copy()
    prof.update(driver='GTiff', dtype='float32', count=1, nodata=np.nan,
                compress='deflate')
    for k in ('blockxsize', 'blockysize', 'tiled'):
        prof.pop(k, None)
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    with rasterio.open(path, 'w', **prof) as dst:
        dst.write(np.asarray(arr, dtype=np.float32), 1)


def _smap_soil_cache_ok(path, dem_path, tags):
    """A cached soil raster is reused only on the same grid and settings."""
    if not os.path.isfile(path):
        return False
    try:
        with rasterio.open(path) as src, rasterio.open(dem_path) as dem:
            same_grid = (src.shape == dem.shape and src.transform == dem.transform
                         and src.crs == dem.crs and src.count == 3)
            have = src.tags()
        return same_grid and all(have.get(k) == str(v) for k, v in tags.items())
    except Exception:
        return False


def _resolve_smap(cfg, manual, fallback_note=None):
    """
    ``VSA_SD_SOURCE='smap'``: starting deficit from NASA SMAP root-zone soil
    moisture at ``EVENT_START_UTC`` (see ``smap_start_fields``). Writes
    ``deficit_smap_<time>_<depth>.tif`` (m, for the saturation store) and
    ``dtheta0_smap_<time>_<depth>.tif`` (Green-Ampt Δθ₀) on the routing grid.
    Falls back to the typed values, with a message, when SMAP cannot be had.
    """
    import pandas as pd

    def _fallback(why):
        note = fallback_note or (f"using the typed soil storage "
                                 f"(VSA_SD_MAX_INITIAL={manual['sd_max']:g} m)")
        print(f"  [WARN] {why}; {note}.")
        return manual

    evt = getattr(cfg, 'EVENT_START_UTC', None)
    if not evt:
        return _fallback("SMAP soil moisture needs the storm start (EVENT_START_UTC)")
    try:
        t0 = pd.Timestamp(str(evt))
        if t0.tzinfo is not None:
            t0 = t0.tz_convert('UTC').tz_localize(None)
    except Exception:
        return _fallback(f"cannot read EVENT_START_UTC={evt!r}")

    out_dir  = getattr(cfg, 'OUTPUT_DIR', 'output/')
    dem_path = getattr(cfg, 'ROUTING_DEM_PATH', '') or cfg.DEM_PATH
    band     = getattr(cfg, 'SOILGRIDS_DEPTH', 'b30')
    geojson  = getattr(cfg, 'WATERSHED_GEOJSON', 'output/watershed.geojson')
    project  = getattr(cfg, 'GEE_PROJECT', None)
    if getattr(cfg, 'MANNINGS_N_SOURCE', 'lulc').lower() == 'lcz':
        lut, lc = getattr(cfg, 'LCZ_LOOKUP_CSV', 'lcz_lookup.csv'), 'lcz'
    else:
        lut, lc = getattr(cfg, 'LULC_LOOKUP_CSV', 'lulc_lookup.csv'), 'worldcover'

    stamp = f"{t0:%Y%m%dT%H%M}"
    wet_path  = os.path.join(out_dir, f"smap_wetness_{stamp}.tif")
    soil_path = os.path.join(out_dir, f"smap_soil_{band}_{lc}.tif")
    soil_tags = {'SOIL_DEPTH_BAND': band, 'LAND_COVER': lc,
                 'LOOKUP': os.path.basename(str(lut))}
    need_wet  = not os.path.isfile(wet_path)
    need_soil = not _smap_soil_cache_ok(soil_path, dem_path, soil_tags)
    if need_wet or need_soil:
        try:
            from ...gee.smap_gee import download_smap_soil, download_smap_wetness
        except ImportError:
            return _fallback("earthengine-api is not installed")
        try:
            if need_wet and not download_smap_wetness(geojson, t0, wet_path,
                                                      project=project):
                return _fallback("SMAP soil moisture could not be downloaded")
            if need_soil and not download_smap_soil(dem_path, soil_path, lut,
                                                    soil_depth_band=band,
                                                    project=project,
                                                    lulc_source=lc):
                return _fallback("the soil maps for SMAP could not be downloaded")
        except Exception as exc:
            return _fallback(f"the SMAP download failed ({exc})")
    else:
        print(f"  SMAP start    |  reused {os.path.basename(wet_path)}")

    f = smap_start_fields(wet_path, soil_path, dem_path)
    if f is None:
        return _fallback("the SMAP or soil map has no valid value over the basin")

    base = getattr(cfg, 'VSA_DEFICIT_RASTER', None) \
        or os.path.join(out_dir, 'deficit_smap.tif')
    _b, _e = os.path.splitext(base)
    deficit_path = f"{_b}_{stamp}_{band}{_e or '.tif'}"
    dtheta_path  = os.path.join(out_dir, f"dtheta0_smap_{stamp}_{band}.tif")
    _write_like(dem_path, deficit_path, f['deficit'])
    _write_like(dem_path, dtheta_path, f['dtheta0'])

    b = f['basin']
    reducer = getattr(cfg, 'VSA_SD_REDUCER', 'mean')
    d = f['deficit'][b]
    sd_max = float(d.mean() if reducer == 'mean' else d.max())
    phi = float(f['phi_drain'][b].mean())

    with rasterio.open(wet_path) as src:
        tags = src.tags()
    w, dt = f['wetness'][b], f['dtheta0'][b]
    age = tags.get('AGE_HOURS')
    print(f"  SMAP start    |  root-zone wetness {w.mean():.2f} "
          f"({w.min():.2f}–{w.max():.2f}) from the 3-hour mean at "
          f"{tags.get('SMAP_TIME_UTC', '?')} UTC"
          + (f", {float(age):.1f} h before the storm start" if age else ""))
    print(f"                |  porosity {f['porosity'][b].mean():.2f}  "
          f"dtheta0 {dt.mean():.3f} ({dt.min():.3f}–{dt.max():.3f})  "
          f"SD_max(ws)={sd_max:.4f} m  phi={phi:.3f}")
    gaps = {k: v for k, v in f['filled'].items() if v}
    if gaps:
        print(f"                |  cells given the nearest value: {gaps}")
    if age and float(age) > 24.0:
        print(f"  [NOTE] SMAP is about 2 days behind real time: the soil moisture "
              f"is {float(age) / 24.0:.1f} days older than the storm start.")

    return {
        'sd_max': max(sd_max, manual['sd_min']),
        'sd_min': manual['sd_min'],
        'phi': phi,
        'sd_max_per_polygon': None,
        'ksat_ms': manual['ksat_ms'],
        'deficit_raster': deficit_path,
        'dtheta0_raster': dtheta_path,
    }


def resolve_zone_divides(cell_polygon, n_polygons, faccum_1d, dem,
                          s_rows, s_cols, transform):
    """
    Per precipitation zone, resolve the divide cell (topographic headwater —
    minimum flow accumulation, tie-broken by maximum elevation — where that
    zone's OPM sandbox water-balance state actually runs) plus two extra
    pieces of geometry used only for SD_max gap-filling (per_zone_sd_from_raster,
    reducer='divide'); the divide-cell *selection rule itself* is unchanged
    from before this helper existed.

    Returns
    -------
    divide_idx : (n_polygons,) intp ndarray
        Single best cell per zone.  This is what drives sandbox physics
        (assigned to ``_polygon_divide_idx`` and used by
        ``_divide_infiltration``) — identical values to the old inline loops.
    divide_candidates : list[np.ndarray], length n_polygons
        Per zone, EVERY cell tied at that zone's minimum flow accumulation,
        ranked by elevation descending.  ``divide_candidates[p][0] ==
        divide_idx[p]`` by construction.  Zones owning zero cells (e.g.
        gridded-precip edge pixels) get the catchment-wide fallback divide
        as their sole one-element candidate list, so they participate in
        SD_max resolution like any other zone.
    divide_xy : (n_polygons, 2) float64 ndarray
        Real-world (easting, northing) of divide_idx[p], via
        ``rasterio.transform.xy`` — used to find the physically nearest
        zone when borrowing an SD_max estimate.
    """
    _to_np = lambda a: a.get() if hasattr(a, 'get') else np.asarray(a)
    faccum_np = _to_np(faccum_1d)
    sr = _to_np(s_rows); sc = _to_np(s_cols)

    # Catchment-wide fallback divide (min faccum, highest elevation on tie).
    # Used for zones that contain no watershed cells — possible when the
    # precipitation stations come from a gridded product (e.g. IMERG) whose
    # buffered footprint includes pixels with no cell nearest to them.
    g_cand = np.where(faccum_np == faccum_np.min())[0]
    g_elev = dem[sr[g_cand], sc[g_cand]]
    global_divide = int(g_cand[g_elev.argmax()])

    divide_idx = np.empty(n_polygons, dtype=np.intp)
    divide_candidates = [None] * n_polygons

    for p in range(n_polygons):
        local_idx = np.where(cell_polygon == p)[0]
        if local_idx.size == 0:
            divide_idx[p] = global_divide
            divide_candidates[p] = np.array([global_divide], dtype=np.intp)
            continue
        local_fa = faccum_np[local_idx]
        candidates = local_idx[local_fa == local_fa.min()]
        elev = dem[sr[candidates], sc[candidates]]
        ranked = candidates[np.argsort(-elev)]         # elevation descending
        divide_idx[p] = ranked[0]
        divide_candidates[p] = ranked

    xs, ys = rasterio.transform.xy(transform, sr[divide_idx], sc[divide_idx])
    divide_xy = np.column_stack([xs, ys]).astype(np.float64)

    return divide_idx, divide_candidates, divide_xy


def per_zone_sd_from_raster(deficit_path, cell_polygon, n_polygons,
                             s_rows, s_cols, reducer, sd_min, ws_default,
                             divide_candidates=None, divide_xy=None):
    """
    Reduce the per-cell deficit raster into one SD_max per precipitation zone.

    Reducer modes (``VSA_SD_REDUCER``):
      'mean'   – zone-average deficit (representative; outlier-robust).
      'max'    – largest deficit in the zone (max soil-STORAGE-capacity cell;
                 biased toward deep-rooted cells via Z_r, not pure dryness).
      'divide' – deficit measured at (or near) the zone's divide cell, so the
                 SD_max ceiling stays consistent with where the OPM sandbox
                 actually runs.  Tiered fallback when the exact divide pixel
                 has no SERVES data (cloud gap) — see the 'divide' branch
                 below for the full tier order and rationale.

    For 'mean'/'max', SD_max[p] is reduced over ONLY the watershed cells that zone
    owns (cell_polygon == p) — the exact same nearest-station partition the
    rainfall uses.  Zones with no deficit data (or out-of-basin stations that own
    no cells) get *ws_default* (the watershed SD_max).  The result is therefore
    watershed-bounded and consistent with the rain zoning.
    """
    with rasterio.open(deficit_path) as src:
        deficit2d = src.read(1).astype(np.float64)
        nodata    = src.nodata
    if nodata is not None:
        deficit2d[deficit2d == nodata] = np.nan

    _to_np = lambda a: a.get() if hasattr(a, 'get') else np.asarray(a)
    sr = _to_np(s_rows); sc = _to_np(s_cols)

    # Guard against a cached raster on a different grid than the routing DEM.
    if sr.max() >= deficit2d.shape[0] or sc.max() >= deficit2d.shape[1]:
        print("  [WARN] deficit raster grid ≠ routing grid; "
              "per-zone SD → watershed SD.")
        return np.full(n_polygons, ws_default, dtype=np.float64)

    deficit_1d = deficit2d[sr, sc]                 # (n_cells,) deficit per cell
    finite     = np.isfinite(deficit_1d)

    if reducer == 'divide' and divide_candidates is not None:
        sd = np.full(n_polygons, ws_default, dtype=np.float64)
        resolved_tier12 = np.zeros(n_polygons, dtype=bool)
        rank_used = np.full(n_polygons, -1, dtype=np.intp)   # diagnostics only

        # Tier 1+2 (merged): walk each zone's elevation-ranked candidates —
        # every cell tied at that zone's min flow accumulation — and take the
        # first one with a finite deficit value.  Rank 0 is the exact divide
        # cell; deeper ranks are still topographically "divide-equivalent"
        # (same min-faccum tier), just a different elevation among the ties.
        # Nothing downstream distinguishes "exact divide cell" from "topo
        # fallback" for SD_max purposes (the only other divide-cell consumer,
        # _polygon_divide_idx, is used solely for sandbox physics in
        # _divide_infiltration — entirely disjoint from this function), so
        # merging these two tiers is safe.  Rank is kept only to report how
        # far down the list each zone had to go.
        for p in range(n_polygons):
            for rank, ci in enumerate(divide_candidates[p]):
                v = deficit_1d[ci]
                if np.isfinite(v):
                    sd[p] = float(v)
                    resolved_tier12[p] = True
                    rank_used[p] = rank
                    break

        # Tier 3: for zones whose ENTIRE divide-candidate set is NODATA,
        # borrow the SD_max value from the nearest OTHER zone that itself
        # resolved in tier 1+2 (divide-cell-to-divide-cell distance).
        # lender_mask is a fixed snapshot taken before this loop and never
        # mutated inside it, so a borrower can never itself become a lender
        # later in the same pass (no borrow-chains).
        #
        # Deliberately NOT falling back to "max deficit anywhere in the
        # zone, any elevation" first (the old behavior): empirically, of the
        # zones whose divide-candidate set was fully NODATA (across 4 tested
        # events x 7 zones for this basin), most had their WHOLE zone at
        # exactly 0% coverage (0 finite cells) — that fallback would have
        # found nothing there either.  One zone/event was the exception, at
        # 0.01% coverage (a single stray finite pixel out of ~8,800 cells,
        # topographically unverified — no better justified than the
        # "nearest raw pixel" approach this session already showed to be
        # misleading).  Reintroducing that tier would trade a single
        # untrustworthy pixel for the topographic consistency 'divide' mode
        # exists to provide, so it's skipped in favor of tier 3/4 below.
        # This is an empirical finding for the tested basin/events, not a
        # universal guarantee; a future basin could have more off-ridge-only
        # coverage, in which case it still resolves correctly here, just
        # without that (rejected) single-pixel shortcut.
        n_borrowed = 0
        if divide_xy is not None:
            lenders = np.where(resolved_tier12)[0]
            for p in range(n_polygons):
                if resolved_tier12[p] or lenders.size == 0:
                    continue
                d2 = np.sum((divide_xy[lenders] - divide_xy[p]) ** 2, axis=1)
                sd[p] = sd[lenders[np.argmin(d2)]]
                n_borrowed += 1

        # Tier 4: zones still unresolved keep ws_default (already sd[]'s
        # initial value) — e.g. every zone in the basin is dark that date,
        # or n_polygons == 1 with nothing to borrow from.
        n_default = int(n_polygons - resolved_tier12.sum() - n_borrowed)
        print(f"  SD_max (divide) | {int(resolved_tier12.sum())}/{n_polygons} "
              f"resolved via topo walk"
              + (f" (max rank {int(rank_used[resolved_tier12].max())})"
                 if resolved_tier12.any() else "")
              + f", {n_borrowed}/{n_polygons} borrowed from nearest zone, "
                f"{n_default}/{n_polygons} watershed default")

        return np.maximum(sd, sd_min)

    redux = np.max if reducer == 'max' else np.mean
    sd = np.full(n_polygons, ws_default, dtype=np.float64)
    for p in range(n_polygons):
        m = (cell_polygon == p) & finite
        if m.any():
            sd[p] = float(redux(deficit_1d[m]))
    return np.maximum(sd, sd_min)


# Rawls, Brakensiek & Miller (1983) Green-Ampt wetting-front suction head [cm]
# by USDA texture class.  (Silt → silt-loam value; Rawls has no silt class.)
RAWLS_PSI_CM = {
    'sand': 4.95, 'loamy_sand': 6.13, 'sandy_loam': 11.01, 'loam': 8.89,
    'silt_loam': 16.68, 'silt': 16.68, 'sandy_clay_loam': 21.85,
    'clay_loam': 20.88, 'silty_clay_loam': 27.30, 'sandy_clay': 23.90,
    'silty_clay': 29.22, 'clay': 31.63,
}


def usda_psi_m(sand, clay):
    """
    Per-cell Green-Ampt suction ψ [m] from sand% / clay% via the USDA texture
    triangle → Rawls (1983) table.  Vectorised (numpy).  `silt = 100−sand−clay`.
    First-matching class wins (np.select), default = loam.
    """
    sand = np.asarray(sand, dtype=np.float64)
    clay = np.asarray(clay, dtype=np.float64)
    silt = 100.0 - sand - clay
    P = RAWLS_PSI_CM
    conds = [
        (clay >= 40) & (sand <= 45) & (silt < 40),                  # clay
        (clay >= 40) & (silt >= 40),                                # silty clay
        (clay >= 35) & (sand >= 45),                                # sandy clay
        (clay >= 27) & (clay < 40) & (sand > 20) & (sand <= 45),    # clay loam
        (clay >= 27) & (clay < 40) & (sand <= 20),                  # silty clay loam
        (clay >= 20) & (clay < 35) & (silt < 28) & (sand > 45),     # sandy clay loam
        (clay >= 7) & (clay < 27) & (silt >= 28) & (silt < 50) & (sand <= 52),  # loam
        ((silt >= 50) & (clay >= 12) & (clay < 27))
        | ((silt >= 50) & (silt < 80) & (clay < 12)),               # silt loam
        (silt >= 80) & (clay < 12),                                 # silt
        ((clay >= 7) & (clay < 20) & (sand > 52) & (silt + 2 * clay >= 30))
        | ((clay < 7) & (silt < 50) & (silt + 2 * clay >= 30)),     # sandy loam
        (silt + 1.5 * clay >= 15) & (silt + 1.5 * clay < 30),       # loamy sand
        (silt + 1.5 * clay < 15),                                   # sand
    ]
    psi_cm = [
        P['clay'], P['silty_clay'], P['sandy_clay'], P['clay_loam'],
        P['silty_clay_loam'], P['sandy_clay_loam'], P['loam'], P['silt_loam'],
        P['silt'], P['sandy_loam'], P['loamy_sand'], P['sand'],
    ]
    return np.select(conds, psi_cm, default=P['loam']) / 100.0   # cm → m


def _read_params_cache(path, request):
    """Saved SERVES watershed parameters for *request*, or None."""
    import json
    try:
        with open(path) as f:
            saved = json.load(f)
    except (OSError, ValueError):
        return None
    return saved.get('result') if saved.get('request') == request else None


def _write_params_cache(path, request, result):
    """Save the SERVES watershed parameters as JSON (never a failure)."""
    import json
    if not result:
        return
    try:
        text = json.dumps({'request': request, 'result': result}, indent=1,
                          default=lambda o: o.item() if hasattr(o, 'item') else str(o))
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, 'w') as f:
            f.write(text)
    except (OSError, TypeError, ValueError):
        pass
