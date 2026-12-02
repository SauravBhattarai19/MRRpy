# 14 Your own rain maps

**Goal:** drive the model with rain you already have on a grid, from a NetCDF
file or a stack of GeoTIFFs, and see how the rain pixels become rain on the
model's cells.

**You need:** a DEM (`dem.tif`, 90 m, as in [Example 1](first-run.md)) and the
rain file [imerg_sept2024.nc](../assets/data/imerg_sept2024.nc) (31 KB). It holds
NASA's IMERG V07 rain for the storm of **26–30 September 2024** over the
Kathmandu valley: 0.1° pixels (about 11 km), every 30 minutes, for 96 hours. The
file is laid out as NASA's IMERG NetCDF files are: the variable `precipitation`
in mm/hr, stored as (time, lon, lat), with each time at the start of its half
hour and the time bounds written in the file. No internet, no Earth Engine.

**Settings used:** [[PRECIP_METHOD]], [[PRECIP_GRID_FILES]], [[EVENT_START_UTC]],
[[TOTAL_SIMULATION_TIME_HOURS]], [[RUNOFF_SOURCE]], [[RUNOFF_CN_SOURCE]],
[[RUNOFF_CN]], [[ROUTING_SCHEME]].

MRRpy reads the variable, the unit, the times and the grid from the file. Each
90 m cell inside a pixel takes that pixel's rain; a cell across a pixel border
takes each pixel's rain by its share of the cell
([3.6](../manual/precipitation.md#36-your-own-rain-maps-netcdf-or-geotiff)).
Runoff is SCS Curve Number with one curve number, 76, everywhere; routing is the
implicit diffusive wave.

## Set it up

=== "Notebook form"

    1. **3 Precipitation** → *Rain maps — your own NetCDF or GeoTIFF files*.
       Underneath: *Rain files (NetCDF or GeoTIFF)* `imerg_sept2024.nc`, *Storm
       start (UTC)* `2024-09-26 00:00`. *Unit of the rain values* stays `auto`:
       the file says mm/hr.
    2. **4 Runoff** → `scs_cn`, *Curve numbers from* `scalar`, *Curve number*
       `76`, *Soil wetness before the storm* `ii`.
    3. **5 Routing** → `diffusive_implicit`, simulation length `96`.

=== "Config file + CLI"

    ```yaml
    DEM_PATH: dem.tif
    OUTPUT_POINT: [27.632222, 85.293333]
    OUTPUT_DIR: results/rain_maps/
    PRECIP_METHOD: gridded
    PRECIP_GRID_FILES: imerg_sept2024.nc
    EVENT_START_UTC: '2024-09-26 00:00'
    TOTAL_SIMULATION_TIME_HOURS: 96.0
    OUTPUT_INTERVAL_SECONDS: 1800
    RUNOFF_SOURCE: scs_cn
    RUNOFF_CN_SOURCE: scalar
    RUNOFF_CN: 76
    RUNOFF_CN_AMC: ii
    ROUTING_SCHEME: diffusive_implicit
    ```

    ```bash
    MRRpy validate -c rain_maps.yaml     # opens the rain file and checks it first
    MRRpy run -c rain_maps.yaml
    ```

=== "Python"

    ```python
    from MRRpy import Config, run_pipeline, plot_hydrograph

    cfg = Config(
        DEM_PATH="dem.tif", OUTPUT_POINT=(27.632222, 85.293333),
        OUTPUT_DIR="results/rain_maps/",
        PRECIP_METHOD="gridded", PRECIP_GRID_FILES="imerg_sept2024.nc",
        EVENT_START_UTC="2024-09-26 00:00",
        TOTAL_SIMULATION_TIME_HOURS=96.0, OUTPUT_INTERVAL_SECONDS=1800,
        RUNOFF_SOURCE="scs_cn", RUNOFF_CN_SOURCE="scalar", RUNOFF_CN=76.0,
        RUNOFF_CN_AMC="ii",
        ROUTING_SCHEME="diffusive_implicit",
    )
    out = run_pipeline(cfg)
    plot_hydrograph(out)
    ```

=== "QGIS plugin"

    1. Tab **2 · Precipitation** → *Method* **Rain maps — your own NetCDF or
       GeoTIFF files**. *Rain files*: **Files…** → `imerg_sept2024.nc`; the line
       below then says *Found 1 NetCDF file.* In the *Event* group, tick *Start
       the run at a chosen time* and enter 2024-09-26 00:00.
    2. Tab **3 · Runoff** → **SCS Curve Number**, *CN source* **scalar**, *Curve
       number* 76, *AMC* II.
    3. Tab **4 · Routing** → `diffusive_implicit`, *Simulation duration* 96 h.

    Reading NetCDF in QGIS needs `xarray` and `netCDF4`: the plugin's dependency
    window installs them with **Install missing + optional**.

## Results

![Storm-total rain on the basin's cells with the IMERG pixels drawn over it, the basin-average rain every 30 minutes, and the outlet hydrograph](../assets/img/ex14_rain_maps.png)

- **16 pixels** touch the basin. Each cell inside a pixel takes that pixel's
  rain, so the map shows the pixels as blocks. The 1,155 cells along the pixel
  borders (1.5 % of the 74,795) take a share of each pixel they cross.
- The basin gets **393 mm** on average in the 96 hours: 370 mm on its driest
  cells, 426 mm on its wettest, in the south. The rain falls in two bursts, on 27
  September and from late on 27 September into 28 September.
- With a curve number of 76, **79 %** of the rain runs off. The outlet peaks at
  **1,793 m³/s, 58 hours** after the start (10:00 UTC on 28 September).
- The run took about 75 seconds on a CPU.

The run log says what MRRpy read from the file:

```text
  Gridded rain    |  1 NetCDF file, variable 'precipitation'
  Gridded rain    |  unit 'mm/hr' read from the file
  Gridded rain    |  192 steps of 30 min, 2024-09-26 00:00 to 2024-09-30 00:00 UTC; steps from the time bounds written in the file
  Gridded rain    |  run starts 2024-09-26 00:00 UTC (EVENT_START_UTC)
  Gridded rain    |  16 pixels over the model area, from a rain grid of 5 × 5 pixels of 0.1°, centres at longitude 85.150 to 85.550, latitude 27.450 to 27.850
  Gridded rain    |  rain during the run: basin average 393.0 mm, wettest cell 426.0 mm
```

[Example 7](satellite-storm.md) downloads the same IMERG rain from Earth Engine
and uses the centre of each pixel as a rain gauge. Here the pixels are read as
areas, from a file you keep.

## The same rain as GeoTIFFs

Rain often comes as one GeoTIFF per time step instead. Saved that way, one file
per half hour named by its start time (`rain_202409260000.tif`,
`rain_202409260030.tif`, …), the storm needs two more settings, because a GeoTIFF
says neither its unit nor where its time lies in the step:

```yaml
PRECIP_GRID_FILES: rain_tifs/        # the folder, or rain_tifs/*.tif
PRECIP_GRID_UNITS: mm/h
PRECIP_GRID_TIME_STAMP: start        # each name gives the start of its half hour
```

MRRpy finds the date in each name by itself (`PRECIP_GRID_TIME_FORMAT` gives the
pattern for names it can't read). With these settings the cells get exactly the
same rain as from the NetCDF file. Without `PRECIP_GRID_TIME_STAMP: start`, each
time is taken as the end of its step, so every half hour of rain would come 30
minutes early. The run log warns that it assumed this.

## Other options to try

| Change | Setting | See |
|---|---|---|
| several files, e.g. one per day | `PRECIP_GRID_FILES: rain/*.nc` | [3.6](../manual/precipitation.md#36-your-own-rain-maps-netcdf-or-geotiff) |
| a file with several variables | `PRECIP_GRID_VARIABLE: precipitation` | [3.6](../manual/precipitation.md#36-your-own-rain-maps-netcdf-or-geotiff) |
| weather-model rain added up since the start | `PRECIP_GRID_RUNNING_TOTAL: true` | [3.6](../manual/precipitation.md#36-your-own-rain-maps-netcdf-or-geotiff) |
| only part of the storm | `EVENT_START_UTC: '2024-09-27 00:00'`, `TOTAL_SIMULATION_TIME_HOURS: 48` | [3.6](../manual/precipitation.md#36-your-own-rain-maps-netcdf-or-geotiff) |
| a soil store per rain pixel | `RUNOFF_SOURCE: physical`, `RUNOFF_MECHANISMS: [saturation_excess]` | [4.6.3](../manual/runoff.md#463-saturation-excess-vsa-opm) |
| curve numbers from a map | `RUNOFF_CN_SOURCE: gee` | [Example 7](satellite-storm.md) |
