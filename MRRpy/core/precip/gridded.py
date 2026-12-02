# -*- coding: utf-8 -*-
"""
gridded.py
==========
Rain from your own gridded files, for ``PRECIP_METHOD = "gridded"``:

* NetCDF — one file, or several (e.g. one per day), read with xarray;
* GeoTIFF — a stack of files, one time step each, the time in each file name.

How the rain reaches the model
------------------------------
Every rain pixel is read like a rain gauge whose record is that pixel's
series: the depth (mm) that fell in each time step, stamped at the end of the
step.  The table is then read by the same engine as a rain-gauge table
(``engine.PrecipEngine``), so in time gridded rain behaves exactly like gauge
rain.

In space, a pixel's depth holds everywhere inside the pixel.  A model cell
that lies inside one pixel takes that pixel's depth.  A cell that straddles a
pixel border takes the depths of the pixels it touches, weighted by the share
of the cell inside each.  The shares are measured on a fine set of points in
each straddling cell, so cell and pixel sizes may be anything, and the rain
grid may be in any projection (latitude/longitude included).

Only the pixels that touch the model area and the time steps of the run are
read, so a large file (a whole country, years of hours) costs little.
"""

import glob
import os
import re
from datetime import datetime

import numpy as np

#: File extensions read, and what they are.
SUPPORTED = {".nc": "netcdf", ".nc4": "netcdf", ".netcdf": "netcdf", ".cdf": "netcdf",
             ".tif": "geotiff", ".tiff": "geotiff"}

#: PRECIP_GRID_UNITS → (kind, factor): 'depth' in mm per step, or 'rate' in mm/s.
UNIT_CHOICES = {
    "mm": ("depth", 1.0), "m": ("depth", 1000.0), "in": ("depth", 25.4),
    "mm/h": ("rate", 1.0 / 3600.0), "mm/day": ("rate", 1.0 / 86400.0),
    "mm/s": ("rate", 1.0), "in/h": ("rate", 25.4 / 3600.0),
}

# Names and CF standard names that mark a rain variable, in order of preference.
_RAIN_STANDARD_NAMES = (
    "precipitation_flux", "precipitation_amount", "lwe_precipitation_rate",
    "lwe_thickness_of_precipitation_amount", "rainfall_flux", "rainfall_amount",
    "rainfall_rate", "lwe_thickness_of_rainfall_amount", "thickness_of_rainfall_amount",
)
_RAIN_NAMES = ("precipitation", "precip", "pr", "tp", "prcp", "rain", "rainfall",
               "precipitationcal", "precipitation_amount", "apcp", "tot_prec", "rr")

# Time patterns tried on file names when PRECIP_GRID_TIME_FORMAT is not set,
# longest first.  The second item says which end of the step the time marks
# when the pattern itself tells (IMERG names carry the start, "-S hhmmss").
_AUTO_TIME_FORMATS = (
    ("%Y%m%d-S%H%M%S", "start"),
    ("%Y-%m-%d_%H:%M:%S", None), ("%Y-%m-%dT%H:%M:%S", None),
    ("%Y-%m-%d_%H-%M-%S", None), ("%Y-%m-%d %H:%M", None), ("%Y-%m-%dT%H:%M", None),
    ("%Y-%m-%d_%H%M", None), ("%Y-%m-%dT%H%M", None), ("%Y-%m-%d_%H-%M", None),
    ("%Y%m%d_%H%M%S", None), ("%Y%m%dT%H%M%S", None), ("%Y%m%d%H%M%S", None),
    ("%Y%m%d_%H%M", None), ("%Y%m%dT%H%M", None), ("%Y%m%d%H%M", None),
    ("%Y%m%d_%H", None), ("%Y%m%d%H", None),
    ("%Y-%m-%d", None), ("%Y_%m_%d", None), ("%Y.%m.%d", None), ("%Y%m%d", None),
)
_CODE_RE = {"%Y": r"\d{4}", "%y": r"\d{2}", "%m": r"\d{2}", "%d": r"\d{2}",
            "%H": r"\d{2}", "%M": r"\d{2}", "%S": r"\d{2}", "%j": r"\d{3}", "%%": "%"}


# ═════════════════════════════════════════════════════════════════════════════
# Finding the files
# ═════════════════════════════════════════════════════════════════════════════
def find_rain_files(spec):
    """
    The rain files named by PRECIP_GRID_FILES: a file, a folder (every NetCDF
    or GeoTIFF in it), a pattern such as ``rain/*.tif``, or a list of these.
    Returns (sorted paths, 'netcdf' | 'geotiff').  Raises ValueError /
    FileNotFoundError with a plain message.
    """
    if spec is None or (isinstance(spec, str) and not spec.strip()) or \
            (isinstance(spec, (list, tuple)) and not spec):
        raise ValueError("PRECIP_GRID_FILES is empty: give a NetCDF file, a folder of rain "
                         "files, or a pattern such as rain/*.tif.")
    if isinstance(spec, os.PathLike):
        spec = os.fspath(spec)
    specs = ([s for s in spec.split(";") if s.strip()] if isinstance(spec, str)
             else list(spec))                      # "a.nc; b.nc" is a list too
    found = []
    for s in specs:
        s = os.path.expanduser(str(s).strip())
        if os.path.isdir(s):
            hits = [os.path.join(s, f) for f in os.listdir(s)
                    if os.path.splitext(f)[1].lower() in SUPPORTED]
            if not hits:
                raise FileNotFoundError(
                    f"PRECIP_GRID_FILES: the folder {s!r} holds no NetCDF (.nc) or "
                    "GeoTIFF (.tif) files.")
        elif any(ch in s for ch in "*?["):
            hits = [h for h in glob.glob(s) if os.path.isfile(h)
                    and os.path.splitext(h)[1].lower() in SUPPORTED]
            if not hits:
                raise FileNotFoundError(
                    f"PRECIP_GRID_FILES: no NetCDF (.nc) or GeoTIFF (.tif) file matches "
                    f"{s!r} (looking from {os.getcwd()}).")
        elif os.path.isfile(s):
            if os.path.splitext(s)[1].lower() not in SUPPORTED:
                raise ValueError(
                    f"PRECIP_GRID_FILES: {os.path.basename(s)!r} is not a file MRRpy reads; "
                    "use NetCDF (.nc, .nc4) or GeoTIFF (.tif, .tiff).")
            hits = [s]
        else:
            raise FileNotFoundError(
                f"PRECIP_GRID_FILES: {s!r} not found (looking from {os.getcwd()}).")
        found += hits
    files = sorted(set(os.path.abspath(f) for f in found))
    kinds = {SUPPORTED[os.path.splitext(f)[1].lower()] for f in files}
    if len(kinds) > 1:
        raise ValueError("PRECIP_GRID_FILES mixes NetCDF and GeoTIFF files; give one kind.")
    return files, kinds.pop()


def netcdf_available():
    """None when NetCDF files can be read, else a message saying what to install."""
    try:
        import xarray  # noqa: F401
    except ImportError:
        return ("Reading NetCDF rain needs the xarray package: pip install xarray netCDF4 "
                "(both come with pip install MRRpy).")
    for engine in ("netCDF4", "h5netcdf"):
        try:
            __import__(engine)
            return None
        except ImportError:
            pass
    return ("Reading NetCDF rain needs the netCDF4 package: pip install netCDF4 "
            "(it comes with pip install MRRpy).")


# ═════════════════════════════════════════════════════════════════════════════
# Times in file names
# ═════════════════════════════════════════════════════════════════════════════
def _format_regex(fmt):
    """A regex matching what *fmt* (strftime codes) prints, not inside a longer number."""
    out, i = [], 0
    while i < len(fmt):
        if fmt[i] == "%":
            code = fmt[i:i + 2]
            if code not in _CODE_RE:
                raise ValueError(f"PRECIP_GRID_TIME_FORMAT: {code!r} is not supported; use "
                                 "%Y %y %m %d %j %H %M %S (e.g. %Y%m%d%H).")
            out.append(_CODE_RE[code])
            i += 2
        else:
            out.append(re.escape(fmt[i]))
            i += 1
    return re.compile(r"(?<!\d)" + "".join(out) + r"(?!\d)")


def time_from_name(path, fmt):
    """The time written in the name of *path* in format *fmt*, or None."""
    name = os.path.basename(path)
    for m in _format_regex(fmt).finditer(name):
        try:
            return datetime.strptime(m.group(0), fmt)
        except ValueError:
            continue
    return None


def times_from_names(paths, fmt=None):
    """
    (times, format, stamp hint) for files whose names hold their time.  With
    *fmt* None the common patterns are tried; the first that reads every name
    with no two names alike is used.  Raises ValueError otherwise.
    """
    tries = [(fmt, None)] if fmt else _AUTO_TIME_FORMATS
    for f, hint in tries:
        times = [time_from_name(p, f) for p in paths]
        if all(t is not None for t in times) and len(set(times)) == len(times):
            return times, f, hint
        if fmt:
            bad = next((p for p, t in zip(paths, times) if t is None), None)
            if bad:
                raise ValueError(
                    f"PRECIP_GRID_TIME_FORMAT {fmt!r} does not match the name "
                    f"{os.path.basename(bad)!r}.")
            raise ValueError(f"PRECIP_GRID_TIME_FORMAT {fmt!r} gives two files the same time.")
    raise ValueError(
        "MRRpy could not read the time from the file names (e.g. "
        f"{os.path.basename(paths[0])!r}). Set PRECIP_GRID_TIME_FORMAT to the pattern of "
        "the date in the names, e.g. %Y%m%d%H for rain_2024092706.tif.")


# ═════════════════════════════════════════════════════════════════════════════
# Units
# ═════════════════════════════════════════════════════════════════════════════
def units_of(text):
    """
    ('depth', mm per value) or ('rate', mm/s per value) for a unit written in a
    file (e.g. 'mm/hr', 'kg m-2 s-1', 'm'); None if it is not understood.
    """
    if text is None:
        return None
    s = " " + str(text).strip().lower() + " "
    for a, b in (("millimeters", "mm"), ("millimetres", "mm"), ("millimeter", "mm"),
                 ("millimetre", "mm"), ("meters", "m"), ("metres", "m"), ("meter", "m"),
                 ("metre", "m"), ("inches", "in"), ("inch", "in"), ("**", ""), ("^", ""),
                 (" per ", "/"), ("hours", "h"), ("hour", "h"), ("hrs", "h"), ("hr", "h"),
                 ("days", "d"), ("day", "d"), ("minutes", "min"), ("minute", "min"),
                 ("seconds", "s"), ("second", "s"), ("sec", "s"), (" ", ""), ("·", "")):
        s = s.replace(a, b)
    depth = {"mm": 1.0, "kgm-2": 1.0, "kg/m2": 1.0, "m": 1000.0, "cm": 10.0, "in": 25.4}
    if s in depth:
        return "depth", depth[s]
    for unit, mm in (("kgm-2", 1.0), ("kg/m2", 1.0), ("mm", 1.0), ("cm", 10.0),
                     ("in", 25.4), ("m", 1000.0)):
        if not s.startswith(unit):
            continue
        rest = s[len(unit):]
        m = (re.fullmatch(r"/(\d*\.?\d*)(s|min|h|d)", rest)
             or re.fullmatch(r"(\d*\.?\d*)(s|min|h|d)-1", rest))
        if m:
            n = float(m.group(1)) if m.group(1) else 1.0
            sec = {"s": 1.0, "min": 60.0, "h": 3600.0, "d": 86400.0}[m.group(2)] * n
            return "rate", mm / sec
    return None


def _resolve_units(choice, written, where):
    """(kind, factor, words) from PRECIP_GRID_UNITS or the unit written in the file."""
    if choice and choice != "auto":
        kind, factor = UNIT_CHOICES[choice]
        return kind, factor, f"{choice} (PRECIP_GRID_UNITS)"
    if written in (None, ""):
        raise ValueError(
            f"{where} does not say the unit of its rain values. Set PRECIP_GRID_UNITS: "
            "mm (depth fallen in each time step), mm/h (a rate), or another choice.")
    parsed = units_of(written)
    if parsed is None:
        raise ValueError(
            f"{where}: MRRpy does not know the unit {written!r}. Set PRECIP_GRID_UNITS: "
            "mm (depth in each step), m, in, mm/h, mm/day, mm/s or in/h.")
    return parsed[0], parsed[1], f"{written!r} read from the file"


# ═════════════════════════════════════════════════════════════════════════════
# Rain grids: what one file offers
# ═════════════════════════════════════════════════════════════════════════════
class _Grid:
    """
    Where the pixels of a rain grid are.

    kind 'regular'     : 1-D pixel centres *xc* (nx) and *yc* (ny) in *crs*.
    kind 'curvilinear' : 2-D pixel centres *lon* and *lat* (ny, nx), degrees.
    """

    def __init__(self, kind, crs, xc=None, yc=None, lon=None, lat=None):
        self.kind, self.crs = kind, crs
        self.xc = None if xc is None else np.asarray(xc, dtype=np.float64)
        self.yc = None if yc is None else np.asarray(yc, dtype=np.float64)
        self.lon = None if lon is None else np.asarray(lon, dtype=np.float64)
        self.lat = None if lat is None else np.asarray(lat, dtype=np.float64)

    @property
    def shape(self):
        if self.kind == "regular":
            return len(self.yc), len(self.xc)
        return self.lon.shape

    def same_as(self, other):
        if self.kind != other.kind or self.shape != other.shape:
            return False
        if self.kind == "regular":
            return (np.allclose(self.xc, other.xc) and np.allclose(self.yc, other.yc)
                    and _crs_equal(self.crs, other.crs))
        return np.allclose(self.lon, other.lon) and np.allclose(self.lat, other.lat)

    def geographic(self):
        return self.kind == "curvilinear" or _crs_obj(self.crs).is_geographic

    def describe(self):
        """Size, pixel spacing and the span of the pixel centres, in words."""
        if self.kind == "curvilinear":
            ny, nx = self.lon.shape
            return (f"a curved grid of {ny} × {nx} pixels, centres at longitude "
                    f"{np.nanmin(self.lon):.3f} to {np.nanmax(self.lon):.3f}, "
                    f"latitude {np.nanmin(self.lat):.3f} to {np.nanmax(self.lat):.3f}")
        ny, nx = len(self.yc), len(self.xc)
        x0, x1 = sorted((self.xc[0], self.xc[-1]))
        y0, y1 = sorted((self.yc[0], self.yc[-1]))
        dx = abs(self.xc[1] - self.xc[0]) if nx > 1 else abs(self.yc[1] - self.yc[0])
        if self.geographic():
            return (f"{ny} × {nx} pixels of {dx:.4g}°, centres at longitude {x0:.3f} to "
                    f"{x1:.3f}, latitude {y0:.3f} to {y1:.3f}")
        return (f"{ny} × {nx} pixels of {dx:.4g} m, centres at x {x0:.0f} to {x1:.0f}, "
                f"y {y0:.0f} to {y1:.0f} ({_crs_name(self.crs)})")


def _crs_obj(crs):
    from pyproj import CRS
    return crs if isinstance(crs, CRS) else CRS.from_user_input(crs)


def _user_crs(text):
    """PRECIP_GRID_CRS as a pyproj CRS; ValueError in words if it is not one."""
    try:
        return _crs_obj(text)
    except Exception:  # noqa: BLE001 — pyproj raises its own error types
        raise ValueError(f"PRECIP_GRID_CRS {text!r} is not a projection pyproj knows; use "
                         "an EPSG code such as EPSG:4326.") from None


def _crs_equal(a, b):
    try:
        return _crs_obj(a).equals(_crs_obj(b), ignore_axis_order=True)
    except Exception:  # noqa: BLE001
        return False


def _crs_name(crs):
    c = _crs_obj(crs)
    epsg = c.to_epsg()
    return f"EPSG:{epsg}" if epsg else c.name


def _spacing(c):
    d = np.abs(np.diff(c))
    return float(np.median(d)) if d.size else float("nan")


def _edges(c):
    """Pixel edges from 1-D centres (ascending or descending, even unevenly spaced)."""
    c = np.asarray(c, dtype=np.float64)
    if c.size < 2:
        raise ValueError("The rain grid is only one pixel wide; MRRpy cannot tell its size.")
    mid = 0.5 * (c[1:] + c[:-1])
    return np.concatenate(([c[0] - (mid[0] - c[0])], mid, [c[-1] + (c[-1] - mid[-1])]))


def _index(edges, p):
    """Index of the pixel holding each value of *p* between *edges*; -1 outside."""
    n = len(edges) - 1
    p = np.asarray(p, dtype=np.float64)
    if edges[0] <= edges[-1]:
        i = np.searchsorted(edges, p, side="right") - 1
    else:
        i = n - 1 - (np.searchsorted(edges[::-1], p, side="right") - 1)
    i = np.where(np.isfinite(p) & (i >= 0) & (i < n), i, -1)
    return i.astype(np.int64)


# ── NetCDF ───────────────────────────────────────────────────────────────────
def _open_netcdf(path):
    import xarray as xr
    try:
        return xr.open_dataset(path, mask_and_scale=True, decode_times=True,
                               decode_timedelta=False, cache=False)
    except Exception as exc:  # noqa: BLE001 — engines raise many types
        raise ValueError(f"Could not open {os.path.basename(path)!r} as NetCDF: {exc}") from None


def _is_time_coord(var):
    if var is None:
        return False
    if np.issubdtype(var.dtype, np.datetime64):
        return True
    if var.dtype == object and var.size:
        first = var.values.ravel()[0]
        return hasattr(first, "calendar") or isinstance(first, datetime)
    return False


def _to_datetimes(values):
    """numpy datetime64 or cftime values → list of datetime (UTC, naive)."""
    arr = np.asarray(values).ravel()
    if np.issubdtype(arr.dtype, np.datetime64):
        import pandas as pd
        return list(pd.to_datetime(arr).to_pydatetime())
    out = []
    for v in arr:
        if isinstance(v, datetime):
            out.append(v.replace(tzinfo=None))
            continue
        try:                                          # cftime (another calendar)
            out.append(datetime(v.year, v.month, v.day, v.hour, v.minute, v.second))
        except ValueError:
            raise ValueError(
                f"The rain file uses the {getattr(v, 'calendar', '?')!r} calendar, whose "
                f"date {v} is not a real date; MRRpy needs real dates (UTC).") from None
    return out


def _axis(ds, name):
    """'X', 'Y', 'lon', 'lat' or None for the coordinate *name* of *ds*."""
    v = ds.variables.get(name)
    attrs = v.attrs if v is not None else {}
    n = name.lower()
    sn = str(attrs.get("standard_name", "")).lower()
    un = str(attrs.get("units", "")).lower().replace(" ", "")
    ax = str(attrs.get("axis", "")).upper()
    if sn == "longitude" or un in ("degrees_east", "degree_east", "degrees_e", "degree_e",
                                   "degreese", "degreee") or n in ("lon", "longitude", "long"):
        return "lon"
    if sn == "latitude" or un in ("degrees_north", "degree_north", "degrees_n", "degree_n",
                                  "degreesn", "degreen") or n in ("lat", "latitude"):
        return "lat"
    if sn in ("projection_x_coordinate", "grid_longitude") or ax == "X" or \
            n in ("x", "xc", "easting", "rlon", "x_coordinate"):
        return "X"
    if sn in ("projection_y_coordinate", "grid_latitude") or ax == "Y" or \
            n in ("y", "yc", "northing", "rlat", "y_coordinate"):
        return "Y"
    return None


def _pick_variable(ds, wanted, where):
    """The name of the rain variable in *ds*."""
    names = [k for k, v in ds.data_vars.items() if v.ndim >= 2]
    if wanted:
        if wanted in ds.data_vars:
            return wanted
        raise ValueError(f"{where} has no variable {wanted!r} (PRECIP_GRID_VARIABLE); it has: "
                         f"{', '.join(_describe_vars(ds, names)) or 'no gridded variables'}.")
    by_std = [k for k in names
              if str(ds[k].attrs.get("standard_name", "")).lower() in _RAIN_STANDARD_NAMES]
    if len(by_std) == 1:
        return by_std[0]
    pool = by_std or names
    lower = {k.lower(): k for k in pool}
    for n in _RAIN_NAMES:
        if n in lower:
            return lower[n]
    if len(pool) == 1:
        return pool[0]
    raise ValueError(f"Which variable of {where} holds the rain? It has: "
                     f"{', '.join(_describe_vars(ds, names)) or 'no gridded variables'}. "
                     "Set PRECIP_GRID_VARIABLE to its name.")


def _describe_vars(ds, names):
    out = []
    for k in names:
        a = ds[k].attrs
        extra = ", ".join(str(x) for x in (a.get("long_name"), a.get("units")) if x)
        out.append(f"{k} ({extra})" if extra else k)
    return out


def _netcdf_crs(ds, da, axes, override):
    """The CRS of a regular NetCDF grid."""
    from pyproj import CRS
    if override:
        return _user_crs(override)
    gm = da.attrs.get("grid_mapping") or da.encoding.get("grid_mapping")
    if gm and gm in ds.variables:
        attrs = dict(ds[gm].attrs)
        for build in (lambda: CRS.from_cf(attrs),
                      lambda: CRS.from_wkt(attrs["crs_wkt"]),
                      lambda: CRS.from_wkt(attrs["spatial_ref"])):
            try:
                return build()
            except Exception:  # noqa: BLE001
                continue
    if set(axes) == {"lon", "lat"}:
        return CRS.from_epsg(4326)
    raise ValueError(
        "The rain file gives its grid as x/y but not their projection (no grid_mapping). "
        "Set PRECIP_GRID_CRS to it, e.g. EPSG:32645.")


class _NetcdfSource:
    """One NetCDF file: its rain variable, times and grid."""

    def __init__(self, path, cfg, var_name=None):
        self.path = path
        where = repr(os.path.basename(path))
        ds = _open_netcdf(path)
        try:
            self.var = _pick_variable(ds, var_name or _setting(cfg, "PRECIP_GRID_VARIABLE"), where)
            da = ds[self.var]
            self.units = da.attrs.get("units")
            self.long_name = da.attrs.get("long_name") or self.var
            # Which dimension is time, which are the map axes, and any extra.
            tdim, extra, spatial = None, [], []
            for d in da.dims:
                coord = ds.variables.get(d)
                if _is_time_coord(coord) or d.lower() in ("time", "t", "times", "valid_time"):
                    tdim = d
                else:
                    spatial.append(d)
            if len(spatial) > 2:
                for d in list(spatial):
                    if da.sizes[d] == 1 and len(spatial) > 2:
                        spatial.remove(d)
                        extra.append(d)
            if len(spatial) != 2:
                raise ValueError(
                    f"{where}: the rain variable {self.var!r} has dimensions "
                    f"{', '.join(da.dims)}; MRRpy reads one map per time (time, y, x).")
            self.extra = extra
            self.tdim = tdim
            # Times: a decoded time coordinate, else the file name.
            tcoord = ds.variables.get(tdim) if tdim else None
            if tdim and _is_time_coord(tcoord):
                self.times = _to_datetimes(tcoord.values)
                self.bounds = None
                bname = tcoord.attrs.get("bounds")
                if bname and bname in ds.variables and _is_time_coord(ds.variables[bname]):
                    b = np.asarray(_to_datetimes(ds.variables[bname].values), dtype=object)
                    self.bounds = b.reshape(len(self.times), 2)
                self.time_from_name = False
            else:
                if tdim and da.sizes[tdim] != 1:
                    raise ValueError(f"{where}: MRRpy could not read the times of the "
                                     f"{da.sizes[tdim]} maps (dimension {tdim!r}).")
                self.times, self.bounds = None, None      # set from the name later
                self.time_from_name = True
            # The grid: 1-D axes, or 2-D latitude/longitude.
            ydim, xdim = spatial
            axes = (_axis(ds, ydim), _axis(ds, xdim))
            if ydim in ds.variables and xdim in ds.variables and \
                    ds[xdim].ndim == 1 and ds[ydim].ndim == 1 and None not in axes:
                if axes[0] in ("lon", "X") and axes[1] in ("lat", "Y"):
                    ydim, xdim = xdim, ydim                # stored (…, x, y): swap
                    axes = axes[::-1]
                xc = np.asarray(ds[xdim].values, dtype=np.float64)
                yc = np.asarray(ds[ydim].values, dtype=np.float64)
                crs = _netcdf_crs(ds, da, axes, _setting(cfg, "PRECIP_GRID_CRS"))
                scale = 1.0
                if not crs.is_geographic:
                    un = str(ds[xdim].attrs.get("units", "")).lower()
                    if un in ("km", "kilometer", "kilometre", "kilometers", "kilometres"):
                        scale = 1000.0
                self.grid = _Grid("regular", crs, xc * scale, yc * scale)
            else:
                lon, lat = _latlon_2d(ds, da, (ydim, xdim))
                if lon is None:
                    raise ValueError(
                        f"{where}: MRRpy could not find the coordinates of the map axes "
                        f"{ydim!r} and {xdim!r} (no 1-D x/y or 2-D latitude/longitude).")
                self.grid = _Grid("curvilinear", "EPSG:4326", lon=lon, lat=lat)
            self.ydim, self.xdim = ydim, xdim
        finally:
            ds.close()

    def read(self, t_index, rows, cols):
        """Values (n_t, n) at time indices *t_index* for pixels (rows, cols) of the grid."""
        ds = _open_netcdf(self.path)
        try:
            da = ds[self.var]
            sel = {d: 0 for d in self.extra}
            r0, r1, c0, c1 = rows.min(), rows.max() + 1, cols.min(), cols.max() + 1
            sel[self.ydim] = slice(int(r0), int(r1))
            sel[self.xdim] = slice(int(c0), int(c1))
            if self.tdim:
                sel[self.tdim] = list(t_index) if not self.time_from_name else [0]
            sub = da.isel(sel)
            dims = ([self.tdim] if self.tdim else []) + [self.ydim, self.xdim]
            arr = np.asarray(sub.transpose(*dims).values, dtype=np.float64)
            if not self.tdim:
                arr = arr[np.newaxis]
            return arr[:, rows - r0, cols - c0]
        finally:
            ds.close()


def _latlon_2d(ds, da, dims):
    """2-D (lon, lat) arrays on *dims* for a curvilinear grid, or (None, None)."""
    lon = lat = None
    for name, v in list(da.coords.items()) + list(ds.variables.items()):
        if v.ndim < 2:
            continue
        kind = _axis(ds, name) or {"xlong": "lon", "xlat": "lat", "nav_lon": "lon",
                                    "nav_lat": "lat"}.get(name.lower())
        if kind not in ("lon", "lat"):
            continue
        arr = v
        while arr.ndim > 2:                     # e.g. WRF XLAT(Time, y, x)
            arr = arr.isel({arr.dims[0]: 0})
        if tuple(arr.dims) != tuple(dims):
            continue
        if kind == "lon" and lon is None:
            lon = np.asarray(arr.values, dtype=np.float64)
        if kind == "lat" and lat is None:
            lat = np.asarray(arr.values, dtype=np.float64)
    return lon, lat


# ── GeoTIFF ──────────────────────────────────────────────────────────────────
class _GeotiffSource:
    """One GeoTIFF: one map, its time from the file name."""

    def __init__(self, path, cfg):
        import rasterio
        self.path = path
        where = repr(os.path.basename(path))
        with rasterio.open(path) as src:
            if src.count != 1:
                raise ValueError(f"{where} has {src.count} bands; MRRpy reads one time step "
                                 "per GeoTIFF (one band).")
            t = src.transform
            if t.b != 0 or t.d != 0:
                raise ValueError(f"{where} is rotated; MRRpy reads north-up GeoTIFFs.")
            override = _setting(cfg, "PRECIP_GRID_CRS")
            if override:
                crs = _user_crs(override)
            elif src.crs is not None:
                crs = _crs_obj(src.crs.to_wkt())
            else:
                raise ValueError(f"{where} has no projection; set PRECIP_GRID_CRS "
                                 "(e.g. EPSG:4326 for latitude/longitude).")
            xc = t.c + (np.arange(src.width) + 0.5) * t.a
            yc = t.f + (np.arange(src.height) + 0.5) * t.e
            self.grid = _Grid("regular", crs, xc, yc)
            self.units = (src.units[0] if src.units and src.units[0] else
                          src.tags(1).get("units") or src.tags().get("units"))
            self.long_name = src.descriptions[0] or os.path.basename(path)
        self.var = None
        self.times, self.bounds, self.time_from_name, self.tdim = None, None, True, None

    def read(self, t_index, rows, cols):
        import rasterio
        from rasterio.windows import Window
        r0, r1, c0, c1 = rows.min(), rows.max() + 1, cols.min(), cols.max() + 1
        with rasterio.open(self.path) as src:
            a = src.read(1, window=Window(int(c0), int(r0), int(c1 - c0), int(r1 - r0)),
                         masked=True)
            scale = src.scales[0] if src.scales else 1.0
            offset = src.offsets[0] if src.offsets else 0.0
        a = np.ma.filled(a.astype(np.float64), np.nan) * scale + offset
        return a[np.newaxis, rows - r0, cols - c0]


def _setting(cfg, name):
    v = getattr(cfg, name, None)
    return v.strip() if isinstance(v, str) and v.strip() else (None if isinstance(v, str) else v)


# ═════════════════════════════════════════════════════════════════════════════
# Checking the settings before a run (Config.validate)
# ═════════════════════════════════════════════════════════════════════════════
def check_settings(cfg):
    """Plain-language problems with the gridded-rain settings (an empty list if none)."""
    errors = []
    try:
        files, kind = find_rain_files(getattr(cfg, "PRECIP_GRID_FILES", ""))
    except (ValueError, FileNotFoundError) as exc:
        return [str(exc)]
    crs = _setting(cfg, "PRECIP_GRID_CRS")
    if crs:
        try:
            _user_crs(crs)
        except ValueError as exc:
            return [str(exc)]
    fmt = _setting(cfg, "PRECIP_GRID_TIME_FORMAT")
    if fmt:
        try:
            _format_regex(fmt)
        except ValueError as exc:
            errors.append(str(exc))
            fmt = None
    units = getattr(cfg, "PRECIP_GRID_UNITS", "auto") or "auto"
    try:
        if kind == "netcdf":
            missing = netcdf_available()
            if missing:
                return errors + [missing]
            src = _NetcdfSource(files[0], cfg)
            if src.time_from_name:
                times_from_names(files, fmt)
        else:
            src = _GeotiffSource(files[0], cfg)
            times_from_names(files, fmt)
        _resolve_units(units, src.units, repr(os.path.basename(files[0])))
    except (ValueError, FileNotFoundError, OSError) as exc:
        errors.append(str(exc))
    return errors


def describe(cfg):
    """One line saying what gridded rain the run will read (for `MRRpy validate`)."""
    try:
        files, kind = find_rain_files(getattr(cfg, "PRECIP_GRID_FILES", ""))
    except (ValueError, FileNotFoundError):
        return "Rain: gridded files — not found yet (set PRECIP_GRID_FILES)."
    what = "NetCDF" if kind == "netcdf" else "GeoTIFF"
    n = len(files)
    return (f"Rain: gridded {what} ({n} file{'s' if n != 1 else ''}, e.g. "
            f"{os.path.basename(files[0])}); each cell takes the rain of the pixel it lies in.")


# ═════════════════════════════════════════════════════════════════════════════
# Loading the rain for a run
# ═════════════════════════════════════════════════════════════════════════════
class GriddedRain:
    """What the engine needs: the rain table and the cell → pixel weights."""

    def __init__(self, time_s, rates_ms, weights, cell_zone, pixel_ids):
        self.time_s = time_s            # (T,) s from the run start, end of each step
        self.rates_ms = rates_ms        # (T, G) mean rain rate of each step, m/s
        self.weights = weights          # scipy.sparse CSR (n_cells, G); rows sum to 1
        self.cell_zone = cell_zone      # (n_cells,) the pixel each cell mostly lies in
        self.pixel_ids = pixel_ids      # (G, 2) row, col of each pixel in the file grid


def load_gridded_rain(cfg, grid_data, log=print):
    """
    Read the rain files of *cfg* for the model grid in *grid_data* (transform,
    s_rows, s_cols).  Returns a GriddedRain.
    """
    from ..io_utils import routing_grid_crs

    files, kind = find_rain_files(getattr(cfg, "PRECIP_GRID_FILES", ""))
    if kind == "netcdf":
        missing = netcdf_available()
        if missing:
            raise ImportError(missing)
    fmt = _setting(cfg, "PRECIP_GRID_TIME_FORMAT")
    model_crs = _crs_obj(routing_grid_crs(cfg))

    # ── 1. Every map in the files: (source, index in its file, time) ───────
    sources, rows = _catalogue(files, kind, cfg, fmt)
    first = sources[0]
    where = repr(os.path.basename(first.path))
    for s in sources[1:]:
        if kind == "netcdf" and not s.grid.same_as(first.grid):
            raise ValueError(f"{os.path.basename(s.path)!r} has another grid than {where}; "
                             "all rain files must share one grid.")
    times = [r[2] for r in rows]
    if len(set(times)) != len(times):
        dup = next(t for t in times if times.count(t) > 1)
        raise ValueError(f"Two rain maps have the same time, {dup:%Y-%m-%d %H:%M}.")
    if len(times) < 2:
        raise ValueError("The rain files hold one time step only; MRRpy needs at least two "
                         "to know how long a step lasts.")
    kind_u, factor, unit_words = _resolve_units(
        getattr(cfg, "PRECIP_GRID_UNITS", "auto") or "auto", first.units, where)

    # ── 2. The steps: when each ends and how long it lasts ────────────────
    ends, steps, stamp_words, filled = _step_ends(cfg, rows, sources)

    # ── 3. The steps of the run (with one before and one after) ───────────
    start = getattr(cfg, "EVENT_START_UTC", None)
    if start:
        t0 = datetime.fromisoformat(str(start).strip())
        start_words = f"{t0:%Y-%m-%d %H:%M} UTC (EVENT_START_UTC)"
    else:
        t0 = ends[0] - steps[0]
        start_words = (f"{t0:%Y-%m-%d %H:%M} UTC, the start of the first step in the files "
                       "(set EVENT_START_UTC to start elsewhere)")
    sim_end = float(getattr(cfg, "TOTAL_SIMULATION_TIME_HOURS", 0) or 0) * 3600.0
    e_s = np.array([(e - t0).total_seconds() for e in ends])
    d_s = np.array([s.total_seconds() for s in steps])
    inside = (e_s > 0) & (e_s - d_s < sim_end)
    if not inside.any():
        raise ValueError(
            f"The rain files cover {ends[0] - steps[0]:%Y-%m-%d %H:%M} to "
            f"{ends[-1]:%Y-%m-%d %H:%M} UTC, but the run is {t0:%Y-%m-%d %H:%M} UTC plus "
            f"{sim_end / 3600:g} h. Set EVENT_START_UTC inside the files' time span.")
    lo = int(np.argmax(inside))
    hi = int(len(inside) - 1 - np.argmax(inside[::-1]))
    # The step before shapes the first minutes (as a gauge table's first row
    # does) when it joins the first step; the step after, the last minutes.
    before = lo - 1 if lo > 0 and e_s[lo - 1] >= e_s[lo] - d_s[lo] - 1.0 else None
    after = hi + 1 if hi + 1 < len(e_s) else None
    keep = list(range(lo if before is None else before, (hi if after is None else after) + 1))
    running = bool(getattr(cfg, "PRECIP_GRID_RUNNING_TOTAL", False))
    read = ([keep[0] - 1] if running and keep[0] > 0 else []) + keep

    # ── 4. The model cells and the pixels they touch ──────────────────────
    t = grid_data["transform"]
    s_rows = np.asarray(_cpu(grid_data["s_rows"]), dtype=np.int64)
    s_cols = np.asarray(_cpu(grid_data["s_cols"]), dtype=np.int64)
    finder = _PixelFinder(first.grid, model_crs, _model_bbox(t, s_rows, s_cols))
    if finder.n_pix == 0:
        raise ValueError(f"The rain grid ({first.grid.describe()}) does not reach the model "
                         "area. Check PRECIP_GRID_FILES (and PRECIP_GRID_CRS, if set).")
    pairs = _cell_pixel_shares(t, s_rows, s_cols, finder)
    touched = np.unique(pairs[1][pairs[1] >= 0])
    if touched.size == 0:
        raise ValueError(f"The rain grid ({first.grid.describe()}) does not reach the model "
                         "area. Check PRECIP_GRID_FILES (and PRECIP_GRID_CRS, if set).")
    p_rows = touched // finder.nx + finder.r_off
    p_cols = touched % finder.nx + finder.c_off

    # ── 5. The pixels' rain in each step of the run, in mm ────────────────
    vals, gap_rows = _read_values(sources, rows, read, p_rows, p_cols)
    n_missing = int(np.isnan(np.delete(vals, gap_rows, axis=0)).sum())
    if running:                       # a missing map: the total did not change
        for k in gap_rows:
            vals[k] = vals[k - 1] if k > 0 else np.nan
        depth = _difference(_to_depth(vals, kind_u, factor, d_s[read]), read[0] == 0)
        if read[0] != keep[0]:
            depth = depth[1:]
    else:
        vals[gap_rows] = 0.0          # a missing map: no rain in that step
        depth = _to_depth(vals, kind_u, factor, d_s[read])
    valid_pixel = np.isfinite(depth).any(axis=0)
    negative = int((np.nan_to_num(depth) < -1e-9).sum())
    depth = np.where(np.isfinite(depth), np.maximum(depth, 0.0), 0.0)

    # ── 6. Each cell's shares of the pixels it touches ─────────────────────
    W, zone, used, notes = _weights(pairs, touched, valid_pixel, s_rows, s_cols, t, finder,
                                    first.grid)
    depth = depth[:, used]

    # ── 7. The table: end of each step (s from the run start), rate in m/s ─
    k_e, k_d = e_s[keep], d_s[keep]
    rates = depth / 1000.0 / k_d[:, None]
    in_run = inside[keep]
    total = np.asarray(W @ depth[in_run].sum(axis=0)).ravel()
    if before is None:                # no rain known before the first step
        k_e = np.concatenate(([k_e[0] - k_d[0]], k_e))
        rates = np.vstack([np.zeros((1, rates.shape[1])), rates])

    _log_summary(log, files, kind, first, unit_words, stamp_words, start_words, d_s,
                 depth.shape[1], ends, steps, total, notes, n_missing, negative, filled,
                 sim_end, e_s, d_s, inside)
    return GriddedRain(k_e.astype(np.float64), rates.astype(np.float64), W, zone,
                       np.column_stack([p_rows[used], p_cols[used]]))


def _cpu(a):
    return a.get() if hasattr(a, "get") else a


def _model_bbox(t, s_rows, s_cols):
    """(x0, y0, x1, y1) of the model cells, in the model's projection."""
    xs = (t.c + s_cols.min() * t.a, t.c + (s_cols.max() + 1) * t.a)
    ys = (t.f + s_rows.min() * t.e, t.f + (s_rows.max() + 1) * t.e)
    return min(xs), min(ys), max(xs), max(ys)


def _catalogue(files, kind, cfg, fmt):
    """All sources, and one row (source index, index in file, time) per map, by time."""
    if kind == "geotiff":
        times, _f, hint = times_from_names(files, fmt)
        first = _GeotiffSource(files[0], cfg)
        first.stamp_hint = hint
        sources = [first] + [_LazyGeotiff(f, cfg, first) for f in files[1:]]
        rows = [(i, 0, times[i]) for i in range(len(files))]
    else:
        first = _NetcdfSource(files[0], cfg)
        sources = [first] + [_NetcdfSource(f, cfg, first.var) for f in files[1:]]
        named = [s for s in sources if s.time_from_name]
        hint = None
        if named:
            times, _f, hint = times_from_names([s.path for s in named], fmt)
            for s, tm in zip(named, times):
                s.times = [tm]
        for s in sources:
            s.stamp_hint = hint if s.time_from_name else None
        rows = [(i, j, tm) for i, s in enumerate(sources) for j, tm in enumerate(s.times)]
    rows.sort(key=lambda r: r[2])
    return sources, rows


class _LazyGeotiff:
    """A GeoTIFF of the stack, opened only if its time falls in the run."""

    def __init__(self, path, cfg, first):
        self.path, self._cfg, self._first = path, cfg, first
        self.grid, self.units, self.bounds = first.grid, first.units, None
        self.time_from_name, self.tdim, self.stamp_hint = True, None, first.stamp_hint
        self._real = None

    def read(self, t_index, rows, cols):
        if self._real is None:
            self._real = _GeotiffSource(self.path, self._cfg)
            if not self._real.grid.same_as(self._first.grid):
                raise ValueError(f"{os.path.basename(self.path)!r} has another grid than "
                                 f"{os.path.basename(self._first.path)!r}; all rain files "
                                 "must share one grid.")
        return self._real.read(t_index, rows, cols)


def _step_ends(cfg, rows, sources):
    """
    End time and length of the step of each map, words saying what was
    assumed, and how many missing maps were added (as rows None).

    PRECIP_GRID_TIME_STAMP 'auto': the time bounds written in a NetCDF file,
    else what the file-name pattern says, else 'end' (as in a gauge table).
    """
    from datetime import timedelta

    choice = getattr(cfg, "PRECIP_GRID_TIME_STAMP", "auto") or "auto"
    times = [r[2] for r in rows]
    n = len(times)
    bounds = [None if sources[r[0]].bounds is None else sources[r[0]].bounds[r[1]]
              for r in rows]
    diffs = np.array([(b - a).total_seconds() for a, b in zip(times[:-1], times[1:])])
    vals, counts = np.unique(np.round(diffs), return_counts=True)
    step = float(vals[np.argmax(counts)])
    ratio = diffs / step
    regular = bool(np.all(ratio > 1 - 1e-6) and np.allclose(ratio, np.round(ratio), atol=1e-6))

    hint = getattr(sources[0], "stamp_hint", None)
    if choice == "auto" and all(b is not None for b in bounds):
        stamp = "bounds"
    else:
        stamp = choice if choice != "auto" else (hint or "end")
    if stamp == "bounds":
        ends = [b[1] for b in bounds]
        lengths = [b[1] - b[0] for b in bounds]
        words = "steps from the time bounds written in the file"
    else:
        if regular:
            lengths = [timedelta(seconds=step)] * n
        elif stamp == "start":           # uneven times: the gap to the next map
            lengths = [times[i + 1] - times[i] for i in range(n - 1)]
            lengths.append(lengths[-1])
        else:                            # uneven times: the gap from the previous map
            lengths = [times[1] - times[0]] + [times[i] - times[i - 1] for i in range(1, n)]
        ends = [tm + ln for tm, ln in zip(times, lengths)] if stamp == "start" else list(times)
        if choice != "auto":
            words = f"each time marks the {stamp} of its step (PRECIP_GRID_TIME_STAMP)"
        elif hint:
            words = f"each time marks the {stamp} of its step (from the file names)"
        else:
            words = ("each time marks the end of its step, as in a gauge table (assumed; set "
                     "PRECIP_GRID_TIME_STAMP: start if the times mark the start)")

    filled = 0
    if regular:                          # a missing map inside a regular series
        r_new, e_new, l_new = [rows[0]], [ends[0]], [lengths[0]]
        for r, e, ln in zip(rows[1:], ends[1:], lengths[1:]):
            gap = int(round((e - e_new[-1]).total_seconds() / step))
            for _ in range(gap - 1):
                r_new.append(None)
                e_new.append(e_new[-1] + timedelta(seconds=step))
                l_new.append(timedelta(seconds=step))
                filled += 1
            r_new.append(r)
            e_new.append(e)
            l_new.append(ln)
        rows[:] = r_new
        ends, lengths = e_new, l_new
    return ends, lengths, words, filled


def _read_values(sources, rows, read, p_rows, p_cols):
    """
    (values, gap rows): the touched pixels' values (len(read), P) for the maps
    in *read* (NaN = missing value), and which of those rows are missing maps.
    """
    out = np.full((len(read), len(p_rows)), np.nan, dtype=np.float64)
    wanted, gaps = {}, []
    for k, i in enumerate(read):
        if rows[i] is None:
            gaps.append(k)
        else:
            wanted.setdefault(rows[i][0], []).append((rows[i][1], k))
    for src_i, items in wanted.items():
        items.sort()
        out[[k for _, k in items]] = sources[src_i].read([j for j, _ in items], p_rows, p_cols)
    return out, gaps


def _to_depth(vals, kind, factor, step_s):
    """Values → mm fallen in each step."""
    if kind == "depth":
        return vals * factor
    return vals * factor * np.asarray(step_s, dtype=np.float64)[:, None]


def _difference(tot, first_is_start):
    """Running totals → the depth of each step; where the total drops, a new total starts."""
    d = np.empty_like(tot)
    d[1:] = tot[1:] - tot[:-1]
    reset = d[1:] < -1e-6
    d[1:][reset] = tot[1:][reset]
    d[0] = tot[0] if first_is_start else np.nan
    return d


class _PixelFinder:
    """
    The pixels of a rain grid near the model area (a window of the file grid),
    and which of them (flat index in the window, -1 outside) holds a point
    given in the model's projection.
    """

    def __init__(self, grid, model_crs, bbox):
        from pyproj import Transformer

        self.grid = grid
        x0, y0, x1, y1 = bbox
        if grid.kind == "regular":
            tf = Transformer.from_crs(model_crs, grid.crs, always_xy=True)
            gx0, gy0, gx1, gy1 = tf.transform_bounds(x0, y0, x1, y1, densify_pts=21)
            self.wrap = grid.geographic() and float(np.nanmax(grid.xc)) > 180.0
            if self.wrap:
                gx0, gx1 = gx0 % 360.0, gx1 % 360.0
            dx, dy = abs(_spacing(grid.xc)), abs(_spacing(grid.yc))
            if gx0 > gx1:                    # across the 0° / 180° seam: every column
                cols = np.arange(len(grid.xc))
            else:
                cols = np.flatnonzero((grid.xc >= gx0 - 2 * dx) & (grid.xc <= gx1 + 2 * dx))
            rows = np.flatnonzero((grid.yc >= gy0 - 2 * dy) & (grid.yc <= gy1 + 2 * dy))
            self._window(rows, cols, len(grid.yc), len(grid.xc))
            if self.n_pix == 0:
                return
            self.xc = grid.xc[self.c_off:self.c_off + self.nx]
            self.yc = grid.yc[self.r_off:self.r_off + self.ny]
            self.tf = tf
            self.ex, self.ey = _edges(self.xc), _edges(self.yc)
            self.size = min(dx, dy)
            if grid.geographic():            # degrees → metres, roughly
                lat = float(np.mean(self.yc))
                self.size *= 111_000.0 * max(np.cos(np.deg2rad(lat)), 0.05)
            back = Transformer.from_crs(grid.crs, model_crs, always_xy=True)
            X, Y = np.meshgrid(self.xc, self.yc)
            self.cx, self.cy = (np.asarray(v, dtype=np.float64)
                                for v in back.transform(X.ravel(), Y.ravel()))
        else:
            from scipy.spatial import cKDTree
            tf = Transformer.from_crs(model_crs, "EPSG:4326", always_xy=True)
            w, s, e, n = tf.transform_bounds(x0, y0, x1, y1, densify_pts=21)
            step = np.nanmedian(np.abs(np.diff(grid.lat, axis=0))) if grid.lat.shape[0] > 1 \
                else np.nanmedian(np.abs(np.diff(grid.lon, axis=1)))
            m = 3.0 * float(step)
            near = ((grid.lon >= w - m) & (grid.lon <= e + m)
                    & (grid.lat >= s - m) & (grid.lat <= n + m))
            self._window(np.flatnonzero(near.any(axis=1)), np.flatnonzero(near.any(axis=0)),
                         grid.lon.shape[0], grid.lon.shape[1])
            if self.n_pix == 0:
                return
            lon = grid.lon[self.r_off:self.r_off + self.ny, self.c_off:self.c_off + self.nx]
            lat = grid.lat[self.r_off:self.r_off + self.ny, self.c_off:self.c_off + self.nx]
            fwd = Transformer.from_crs("EPSG:4326", model_crs, always_xy=True)
            self.cx, self.cy = (np.asarray(v, dtype=np.float64)
                                for v in fwd.transform(lon.ravel(), lat.ravel()))
            ok = np.isfinite(self.cx) & np.isfinite(self.cy)
            self.ok = np.flatnonzero(ok)
            self.tree = cKDTree(np.column_stack([self.cx[ok], self.cy[ok]]))
            d, _ = self.tree.query(self.tree.data, k=2)
            self.size = float(np.median(d[:, 1]))
            self.reach = 0.75 * self.size        # beyond: outside the grid

    def _window(self, rows, cols, ny, nx):
        """Keep the pixels of *rows* × *cols* (at least two each way, if there are)."""
        if rows.size == 0 or cols.size == 0:
            self.r_off = self.c_off = self.ny = self.nx = self.n_pix = 0
            return
        r0, r1 = int(rows.min()), int(rows.max()) + 1
        c0, c1 = int(cols.min()), int(cols.max()) + 1
        if r1 - r0 < 2:
            r0, r1 = max(0, r0 - 1), min(ny, r1 + 1)
        if c1 - c0 < 2:
            c0, c1 = max(0, c0 - 1), min(nx, c1 + 1)
        self.r_off, self.c_off, self.ny, self.nx = r0, c0, r1 - r0, c1 - c0
        self.n_pix = self.ny * self.nx

    def find(self, x, y):
        x = np.asarray(x, dtype=np.float64).ravel()
        y = np.asarray(y, dtype=np.float64).ravel()
        if self.grid.kind == "regular":
            px, py = self.tf.transform(x, y)
            px = np.asarray(px, dtype=np.float64)
            if self.wrap:
                px = np.where(px < 0, px + 360.0, px)
            ix, iy = _index(self.ex, px), _index(self.ey, np.asarray(py, dtype=np.float64))
            return np.where((ix >= 0) & (iy >= 0), iy * self.nx + ix, -1).astype(np.int64)
        d, i = self.tree.query(np.column_stack([x, y]))
        return np.where(d <= self.reach, self.ok[np.minimum(i, len(self.ok) - 1)],
                        -1).astype(np.int64)


def _cell_pixel_shares(t, s_rows, s_cols, finder, max_points=4_000_000):
    """
    (cell, pixel, share) arrays: the share of each model cell inside each pixel
    (pixel -1 = outside the rain grid).  A cell whose four corners lie in one
    pixel lies wholly in it; the others are measured on k × k points, k from 8
    (cells smaller than pixels) up to 32 (cells larger than pixels).
    """
    stride = int(s_cols.max()) + 2
    keys = [(s_rows + dr) * stride + (s_cols + dc) for dr in (0, 1) for dc in (0, 1)]
    nodes = np.unique(np.concatenate(keys))
    on_node = finder.find(t.c + (nodes % stride) * t.a, t.f + (nodes // stride) * t.e)
    c = [on_node[np.searchsorted(nodes, k)] for k in keys]
    whole = (c[0] == c[1]) & (c[0] == c[2]) & (c[0] == c[3]) & (c[0] >= 0)
    cells, pix, share = [np.flatnonzero(whole)], [c[0][whole]], [np.ones(int(whole.sum()))]
    split = np.flatnonzero(~whole)
    if split.size:
        cell_m = max(abs(t.a), abs(t.e))
        k = int(np.clip(np.ceil(4.0 * cell_m / max(finder.size, 1e-9)), 8, 32))
        off = (np.arange(k) + 0.5) / k
        oy, ox = (a.ravel() for a in np.meshgrid(off, off, indexing="ij"))
        per = k * k
        base = finder.n_pix + 1
        for a in range(0, split.size, max(1, max_points // per)):
            idx = split[a:a + max(1, max_points // per)]
            x = t.c + (s_cols[idx, None] + ox[None, :]) * t.a
            y = t.f + (s_rows[idx, None] + oy[None, :]) * t.e
            flat = finder.find(x, y)
            u, cnt = np.unique(np.repeat(idx, per) * base + (flat + 1), return_counts=True)
            cells.append(u // base)
            pix.append(u % base - 1)
            share.append(cnt / per)
    return (np.concatenate(cells).astype(np.int64), np.concatenate(pix).astype(np.int64),
            np.concatenate(share).astype(np.float64))


def _weights(pairs, touched, valid_pixel, s_rows, s_cols, t, finder, grid):
    """
    The (n_cells × G) weight matrix over the pixels used, each cell's main
    pixel, which touched pixels are used (indices into *touched*), and notes.
    """
    from scipy import sparse

    n_cells = len(s_rows)
    cell, pix, share = pairs
    col = np.full(finder.n_pix + 1, -1, dtype=np.int64)
    col[touched] = np.arange(touched.size)
    inside = pix >= 0
    good = inside.copy()
    good[inside] = valid_pixel[col[pix[inside]]]
    seen = np.bincount(cell[inside], weights=share[inside], minlength=n_cells)
    have = np.bincount(cell[good], weights=share[good], minlength=n_cells)
    notes = {}
    outside = seen <= 0
    if outside.any():
        raise ValueError(
            f"The rain grid ({grid.describe()}) does not cover the whole model area: "
            f"{outside.mean() * 100.0:.1f} % of the cells lie outside it. Use rain files "
            "that cover the basin.")
    edge = seen < 0.999
    if edge.any():
        notes["edge"] = int(edge.sum())
    r, c, v = [cell[good]], [col[pix[good]]], [share[good] / have[cell[good]]]
    blind = have <= 0                  # only on pixels with no data in the run
    if blind.any():
        ok = np.flatnonzero(valid_pixel)
        if ok.size == 0:
            raise ValueError("The rain files hold no values (all missing) over the model "
                             "area for the time of the run.")
        from scipy.spatial import cKDTree
        tree = cKDTree(np.column_stack([finder.cx[touched[ok]], finder.cy[touched[ok]]]))
        b = np.flatnonzero(blind)
        _, near = tree.query(np.column_stack([t.c + (s_cols[b] + 0.5) * t.a,
                                              t.f + (s_rows[b] + 0.5) * t.e]))
        r.append(b)
        c.append(ok[near])
        v.append(np.ones(b.size))
        notes["blind"] = int(b.size)
    r, c, v = np.concatenate(r), np.concatenate(c), np.concatenate(v)
    used, c = np.unique(c, return_inverse=True)
    W = sparse.csr_matrix((v, (r, c.ravel())), shape=(n_cells, used.size))
    W.sum_duplicates()
    sums = np.asarray(W.sum(axis=1)).ravel()
    if not np.allclose(sums, 1.0, atol=1e-9):
        raise RuntimeError(f"Rain weights do not add up to 1 (min {sums.min():.6f}, "
                           f"max {sums.max():.6f}).")
    zone = np.asarray(W.argmax(axis=1)).ravel().astype(np.int64)
    return W, zone, used, notes


def _log_summary(log, files, kind, first, unit_words, stamp_words, start_words, d_all,
                 n_pix, ends, steps, total, notes, n_missing, negative, filled, sim_end,
                 e_s, d_s, inside):
    what = "NetCDF" if kind == "netcdf" else "GeoTIFF"
    var = f", variable {first.var!r}" if getattr(first, "var", None) else ""
    log(f"  Gridded rain    |  {len(files)} {what} file{'s' if len(files) != 1 else ''}{var}")
    log(f"  Gridded rain    |  unit {unit_words}")
    span = f"{ends[0] - steps[0]:%Y-%m-%d %H:%M} to {ends[-1]:%Y-%m-%d %H:%M} UTC"
    log(f"  Gridded rain    |  {len(ends)} steps of {_dur(np.median(d_all))}, {span}; "
        f"{stamp_words}")
    log(f"  Gridded rain    |  run starts {start_words}")
    log(f"  Gridded rain    |  {n_pix} pixels over the model area, from a rain grid of "
        f"{first.grid.describe()}")
    if total.size:
        log(f"  Gridded rain    |  rain during the run: basin average {total.mean():.1f} mm, "
            f"wettest cell {total.max():.1f} mm")
    if filled:
        log(f"  [WARN] Gridded rain: {filled} time step(s) have no map in the files; "
            "they are read as no rain.")
    if n_missing:
        log(f"  [WARN] Gridded rain: {n_missing} pixel value(s) over the model area are "
            "missing; they are read as no rain.")
    if negative:
        log(f"  [WARN] Gridded rain: {negative} negative value(s) read as no rain.")
    if notes.get("edge"):
        log(f"  Gridded rain    |  {notes['edge']} cells at the edge of the rain grid take "
            "the rain of their part inside it")
    if notes.get("blind"):
        log(f"  Gridded rain    |  {notes['blind']} cells on pixels with no data take their "
            "nearest pixel with data")
    last = e_s[inside].max()
    if last < sim_end - 1.0:
        log(f"  [WARN] The rain files end {(sim_end - last) / 3600:.2f} h before the run "
            "does; no rain after that.")
    first_start = (e_s - d_s)[inside].min()
    if first_start > 1.0:
        log(f"  [WARN] The rain files start {first_start / 3600:.2f} h after the run does; "
            "no rain before that.")


def _dur(seconds):
    s = float(seconds)
    if s % 86400 == 0:
        return f"{s / 86400:g} day" + ("s" if s != 86400 else "")
    if s % 3600 == 0:
        return f"{s / 3600:g} h"
    if s % 60 == 0:
        return f"{s / 60:g} min"
    return f"{s:g} s"
