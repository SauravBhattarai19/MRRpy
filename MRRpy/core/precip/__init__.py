# -*- coding: utf-8 -*-
"""
vsa_opm.core.precip — precipitation forcing engines.

Modules
-------
engine    : PrecipEngine — uniform / Thiessen / IDW / IMERG / Open-Meteo / gridded
            (thiessen or IDW) rainfall fields on the routing grid.
openmeteo : Open-Meteo weather-model rain (forecast or past weather) as
            pseudo-gauges; HTTP only, no account needed.
gridded   : your own rain maps (NetCDF, GeoTIFF stacks); each cell takes the
            pixels it lies in, by area.
gpu       : PrecipEngineGPU — CuPy device-array variant (import explicitly;
            kept out of this namespace so CPU-only installs never touch CuPy).
"""

from .engine import PrecipEngine

__all__ = ["PrecipEngine"]
