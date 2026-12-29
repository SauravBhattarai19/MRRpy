# Changelog

## Unreleased

### Fixed
- **Muskingum–Cunge could release more water than it received and still report
  `PASS`.** The extra outflow was counted as negative storage, so the balance
  closed. A run now reports `WARN`, with the amount, when cells end up below zero
  by more than 1 % of the water that entered. Flows are unchanged.

## 1.2.1 — 2026-12-21

### Fixed
- **Water could drain beside a river entering a flood map.** The built-in
  solver and SFINCS now close the valley floor beside an entering river.
  They keep it open beside a river leaving the map. Where the two overlap,
  the nearer river decides. At Pineville, North Carolina (1 m lidar, the
  November 2020 flood), SFINCS had stood 1.1 m below the gauge's level for
  the model's flow and the built-in solver 0.1 m below; now they come 0.25 m
  and 0.05 m above it, and share 94 % of the flooded land (82 % before).
- **Negative inflows could take water out of SFINCS maps.** SFINCS now
  skips them just as the built-in solver does.

## 1.2.0 — 2026-12-19

### Added
- **Starting soil moisture from SMAP.** `VSA_SD_SOURCE: smap` reads NASA's SMAP
  root-zone soil wetness for the last 3 hours before the storm (9 km grid, from
  April 2015, through Earth Engine). MRRpy interpolates it onto the routing grid
  and applies it to the local soil's porosity, so both the Green-Ampt starting
  deficit and the saturation store start from it. Built-up cells, which the soil
  maps leave out, take the soil of the nearest mapped cell. It takes about 5
  seconds for a 470 km² basin, and the files are reused on a rerun.
- **Curve number with the soil's storage from SMAP.** `RUNOFF_CN_SOURCE: smap`
  sets each cell's storage S to the room left in its soil at the storm start
  (SMAP wetness, local porosity and root depth), times one factor per basin,
  `RUNOFF_CN_SMAP_FACTOR`. Paved areas shed all their rain. Same land, only
  the start and the rain change from flood to flood. In two US basins with
  dense 15-minute rain gauges (Sugar Creek, NC and South River, GA), the factor
  was fitted on 3 floods each and checked on 3 others. Those 6 floods came within 15 %
  of the gauged flood volume (Nash–Sutcliffe 0.76–0.97); Green-Ampt with a
  SERVES start was off by 6–69 %.

### Fixed
- **2D and SFINCS flood maps on fine ground stood too high.** On a map finer
  than the river, such as 1 m lidar, the river is many cells wide, but only the
  one-cell river line had the channel's roughness. The rest of the channel took
  the land's roughness, 0.4 under trees instead of 0.05. Now the whole channel
  takes the channel's roughness: every cell within half the routed channel width
  of the river and no higher than the river plus the routed bankfull depth (so
  on a 30 m DEM, the river cells as before). The ground is not changed. On
  Little Sugar Creek in Pineville, NC (Nov 2020 flood, 2.5 m lidar), the peak
  water at the USGS gauge went from 2.2 m too high to 0.1 m too high with `2d`,
  and from 0.7 m too high to 0.25 m too low with `sfincs`; the two now share
  89 % of the flooded area (79 % before). HAND maps do not change. Flood-map
  data saved before this version still work, with the width alone.

## 1.1.2 — 2026-12-13

### Fixed
- **Your own runoff method can be chosen.** A `RunoffMode` class registered
  from your own code with `@register("my_method")` was refused by
  `Config(RUNOFF_SOURCE="my_method")` ("not a valid choice"), although the
  manual showed exactly this. `RUNOFF_SOURCE` now takes any registered name
  (by name; it gets no number code, so the codes 0–4 of the built-in methods
  stay the same). A new test registers the manual's example, a method that
  turns 60 % of the rain into runoff, and routes a small basin with it: the
  water balance gives 60 % of the rain as runoff and closes to 10⁻⁶. The manual
  now also says what a new process for `physical` needs (it is not a plug-in).

## 1.1.1 — 2026-12-06

### Fixed
- **SFINCS flood maps in steep rivers.** SFINCS's speed limit is now its own
  default, 10 m/s, instead of 4 m/s. The lower limit held the water back where
  rivers run fast: on the Roshi Khola (Nepal) flood of September 2024 it put
  the water 1–2 m above the levels of the 2D method at three gauges. With
  10 m/s they are within 0.2 m, and the flooded areas agree better (critical
  success index 0.96 against 0.93). Slow lowland rivers are not affected.

## 1.1.0 — 2026-12-06

### Added
- **Map projection chosen for you** ([#9](https://github.com/SauravBhattarai19/MRRpy/issues/9)).
  `TARGET_CRS_EPSG` now defaults to `auto`: when the run starts, MRRpy picks the
  UTM zone of the outlet (of the DEM's centre for a whole-DEM run, with pyproj),
  says which one it chose, and uses it for the whole run. An EPSG code still
  works as before. Runs whose outlet lies in UTM zone 45N (the old default,
  `EPSG:32645`) give the same results.
- `validate()` stops a projection made for another part of the world (more than
  one UTM zone from the outlet), such as one copied from an example, and
  suggests the right one.
- **Rain from your own maps** ([#8](https://github.com/SauravBhattarai19/MRRpy/issues/8)).
  `PRECIP_METHOD: gridded` (code 7) reads rain grids from NetCDF files (one or
  many) or from a stack of GeoTIFFs, one per time step, set by
  `PRECIP_GRID_FILES` (a file, a folder or a pattern). A model cell inside one
  pixel takes that pixel's rain; a cell across a pixel border takes each pixel's
  rain by its share of the cell, so the basin gets the rain volume of the maps.
  The variable, unit (depths or rates), times (with time bounds, or from the
  file names), projection and grid (regular, in degrees or metres, or curved,
  with 2-D latitude/longitude) come from the files; `PRECIP_GRID_VARIABLE`,
  `PRECIP_GRID_UNITS`, `PRECIP_GRID_TIME_STAMP`, `PRECIP_GRID_TIME_FORMAT` and
  `PRECIP_GRID_CRS` set them when the files do not say. Running totals
  (`PRECIP_GRID_RUNNING_TOTAL`), missing maps and values, and files much larger
  than the basin or the run are handled; only the pixels and time steps the run
  needs are read. Works on the GPU, in the wizard, the notebook form, the QGIS
  plugin (tab and Processing algorithm) and `validate()`. New example 14 runs
  the September 2024 Kathmandu storm from an IMERG NetCDF file.
- `xarray` and `netCDF4` are now dependencies (to read NetCDF rain).
- **Flood maps by SFINCS.** `INUNDATION_METHOD: sfincs` (code 2) runs the 2D
  flood simulation of `2d` (the same area, ground, roughness, rivers flowing in,
  local inflow and outflow edges) with the SFINCS program (Leijnse et al. 2021;
  van Ormondt et al. 2025), which the user installs; MRRpy writes its input
  files, including the subgrid tables, runs it and draws the same maps, files
  and animation from its water levels. SFINCS computes on cells
  `SFINCS_CELL_SIZE_M` wide (by default 2 map cells) with the map's ground in
  tables, and on a graphics card when built for one: on a 139 km² box of 10 m
  cells it took 20 s on one graphics card (the 2D method: 234 s on 32 cores;
  SFINCS on the same processor: 184 s), with the same flood extent against a
  radar image and the peak water about 0.2 m lower; on 10 m cells, 95 s with
  the levels of the 2D method.
  `MRRpy install-sfincs` (`MRRpy.install_sfincs()`) gets the program: on Linux
  and macOS it builds SFINCS from its GPL-3.0 source code on the user's
  computer (its compilers, or compilers from conda-forge in a private folder,
  no administrator rights), with `--gpu` for an NVIDIA graphics card; on
  Windows it opens Deltares's download page (their ready-made programs come
  under the Deltares Freeware licence, which each user accepts, so MRRpy never
  downloads or ships them) and `--program` checks and remembers the program
  the user downloaded. `SFINCS_PATH`, its environment variable or the `PATH`
  also work; `validate()` says when no program is found. In the wizard, the
  notebook form and the QGIS plugin (tab and Processing algorithm).

## 1.0.0 — 2026-11-09

### Added
- **Restart files.** `SAVE_STATE_AT_HOURS` saves the model state (the water in
  every cell, the Muskingum–Cunge flows, the step size, the runoff model's soil
  water) at output times, and `RESTART_FROM` starts a run from one. A run split
  in two gives the same flow as one long run: exactly with fixed steps, to
  round-off with adaptive steps. A state that does not fit the model is
  refused, and the message names what changed: the grid, the routing method,
  the runoff settings, the river sizes, the roughness, or the soil (e.g. a
  missing Ksat raster that fell back to the plain value). With both settings
  off, results are unchanged.
- `make_flood_maps(cfg, out_dir=, cache_dir=)`: several flood areas from one
  routed run, each with its own folder and DEM cache.
- The SERVES soil parameters a run fetches from Earth Engine are saved in the
  results folder (`serves_params_<date>_<band>.json`) and reused by later runs
  that ask for the same ones, so a rerun no longer needs Earth Engine for them.
- **Flood depth and extent maps.** With `INUNDATION_MAP: true` a run turns the
  routed river flow into flood maps, drawn on the real ground: the DEM as it
  is, with no channel cut below it (a DEM's river surface is already the water
  of the day it was made; cutting the model's bankfull channel below a 30 m DEM
  drew floods 1–8 m too low at Nakhu, Montpelier and the Pearl River). Only
  bridges and DEM bumps across the river line are cleared. Writes
  `inundation/flood_depth_max.tif`, `flood_extent_max.tif/.geojson`,
  `flood_animation.gif`, the time of the peak, first-wet time and duration.
  Routing results do not change: the recorder only reads the flow. Flow paths
  for the maps are traced on the original DEM by least-cost search (Metz et al.
  2011), so rivers stay in their real channels across flat valley floors; on
  the Kathmandu valley floor, a filled DEM gave straight-line rivers and flood
  stripes. `INUNDATION_METHOD` picks how the water is spread:
  - `hand` (default): every cell gets its height above the river it drains to;
    each ~1 km reach gets a rating curve from the land that drains to it, each
    cell with its own roughness; the reach's flow gives the water level that
    floods all lower land, and main rivers are mapped again on their own so
    they back up into side streams. Seconds for a whole basin. Also writes
    HAND, per-reach tables and rating curves.
  - `2d`: a 2D flood simulation over `INUNDATION_AREA` (local-inertial
    equations, Bates et al. 2010, compiled and parallel): every river entering
    the area brings its routed flow, the land inside adds the water the routing
    passed into its rivers there, and water leaves at normal depth where the
    rivers leave the area. Water spreads, ponds and backs up as on the ground.
    MRRpy simulates the period around the largest flood, after filling the
    rivers with its starting flow. Also writes the fastest flow and the
    inflows; warns when the flood reaches the edge of the area. Tested against
    high-water marks (Montpelier, VT, 2023: water level within 0.2–0.4 m on
    LiDAR), a gauge (Pearl River at Jackson, MS, 2020: 0.4 m RMSE) and
    satellite flood traces (Kathmandu 2024), closer than `hand` everywhere.
- Finer flood maps than the model grid: `INUNDATION_DEM: auto` uses the run's
  Earth Engine DEM at its native resolution when the model ran coarser (e.g.
  FABDEM 30 m for a 90 m run); `file` takes your own DEM (e.g. LiDAR); a dataset
  name downloads one. Each fine river takes the flow of the routed river nearby
  that drains about the same area. `INUNDATION_AREA` limits the maps to a box;
  the flow still comes from the whole basin. A finer DEM cut out around the
  area lets water out only where the routed water leaves it, so rivers flowing
  in cannot drain the land behind a DEM dam backwards (the Kathmandu valley
  floor behind the Chobhar gorge), an entering river joins the fine network at
  the lowest ground near where the routed river crosses the edge, and a river
  that leaves and re-enters the cut-out DEM round a meander brings its area
  once (the Ahr had doubled).
- Example 13 and `notebooks/flood_maps_2d.ipynb`: a 2D flood map for a town
  from satellite rain, step by step, with how big to make the area and measured
  run times at five places (Montpelier, Kathmandu, East Rapti, the Ahr valley,
  the Pearl at Jackson). In the notebook form's map, the rectangle tool now sets
  either the area to download or the area for the flood maps.
- A new `inundation` pipeline stage (`MRRpy run --stages inundation`) redraws
  the maps without routing again. `plot_inundation` and `animate_inundation` in
  Python.
- QGIS plugin: a flood-maps group on the Routing tab (with the method),
  **Load Flood Maps** and **Open Flood Animation** on the Results tab, and
  `INUNDATION_MAP`, `INUNDATION_METHOD` and `INUNDATION_AREA` Processing
  parameters.
- Open-Meteo weather-model rain: `PRECIP_METHOD: openmeteo_thiessen` (code 5)
  or `openmeteo_idw` (code 6). Rain from the world's weather models (ECMWF,
  GFS, ICON, HRRR, …) and reanalyses (ERA5) for **a past storm or a forecast
  up to 16 days ahead**, from the storm start `EVENT_START_UTC` for the
  simulation length. It needs internet but no account or Earth Engine. Each
  model cell over the basin becomes a rain gauge at its centre, like the
  IMERG pixels. `OPENMETEO_SOURCE` (`auto` picks the forecast or the
  historical archive from the date), `OPENMETEO_MODEL`, `OPENMETEO_MINUTELY_15`,
  `OPENMETEO_POINT_SPACING_M`, `OPENMETEO_BBOX_BUFFER_M` and
  `PRECIP_OPENMETEO_FORCE_DOWNLOAD` tune it; the rain is cached in
  `<results>/openmeteo/` and downloaded again when the request changes.
- `OPENMETEO_SOURCE: single_run` with `OPENMETEO_RUN`: replay one model run as
  it was issued (ECMWF IFS from March 2024), for forecast hindcasts with no
  look-ahead.
- The manual lists the Open-Meteo models that give rain (global, regional and
  historical), what `best_match` uses, and the names that return no rain.
- A "real or forecast storm with weather-model rain" starting point in the
  wizard and the notebook form; Open-Meteo panels in the QGIS plugin and its
  Processing algorithm.

### Fixed
- Virtual gauges, the whole-DEM exit report, the HydroATLAS lookup point and the
  saved maps' CRS now use the routing DEM's own CRS (as inflow points already
  did), not `TARGET_CRS_EPSG`. Nothing changes when the two are the same.
- Earth Engine downloads (terrain, soils, land cover) no longer hang a run on a
  stalled connection: a connection silent for 5 minutes is dropped and the
  download tried again, then reported.

### Tests
- `tests/test_restart.py`: split against continuous runs for kinematic, implicit
  diffusive and Muskingum–Cunge routing × no runoff, SCS-CN and physical runoff
  (GA recovery on and off), and refused states.
- `tests/test_inundation.py`: HAND and reaches on hand-built networks; the
  rating curve equals the model's channel section with no floodplain and the
  analytic V-valley; full runs (peak = hydrograph peak for kinematic,
  Muskingum–Cunge and implicit; routing unchanged; redraw; finer DEM; area;
  `auto` fallback; whole DEM); the maps lie on the DEM (no channel below it);
  the 2D maps (water balance, a river flowing into an area with its routed
  flow, redraw, switching methods, old flood-map data); a DEM cut out around
  an area with a 15 m DEM dam still drains down the valley.
- `tests/test_flood2d.py`: the 2D solver — lake at rest, exact water balance,
  Manning normal depth, the Hunter et al. (2005) flood wave, restarting, the
  same result on any number of threads; river-bed grading.
- `tests/test_gee_download.py`: a stalled download ends in a clear error, a good
  one arrives whole (a local server, no Earth Engine needed).
- `tests/test_openmeteo.py`: API choice by date, the query grid, merging
  points into model cells, the time convention, trimming past the forecast
  horizon, single model runs, the cache, error messages, and full routed runs (against a fake
  server; `MRRPY_LIVE_OPENMETEO=1` also calls the real API).

## 0.3.0

**Results change for Green-Ampt runs longer than one storm.** Set
`GA_RECOVERY: false` to reproduce 0.2.0.

### Added
- `GA_RECOVERY` (on by default): Green-Ampt soil dries out between storms,
  using the EPA SWMM 5 method (Rossman & Huber 2016). Soaked-in water fills a
  shallow upper soil layer that drains in dry weather. After a dry spell the
  next rain starts a new storm on drier soil. Every parameter follows from
  Ksat, so no extra data is needed. Without recovery the soil only gets wetter
  for the whole run. Checked against the SWMM 5.2 engine.
- QGIS plugin 3.1.0: a "Let the soil dry out between storms" checkbox on the
  Runoff tab.

### Fixed
- `diffusive_implicit` could create water on the first storm after a dry
  spell. The adaptive time step had grown to the output interval, and the
  first wet step over-drained cells that were then reset to zero (+11.5 % water
  in a two-storm test). Such steps are now retried at half the time step. The
  log reports how many steps were retried.

### Tests
- `tests/test_runoff_recovery.py`: recovery over dry spells, short gaps and
  repeating storms; mass conservation; GPU matching CPU; and
  `GA_RECOVERY: false` reproducing the 0.2.0 update exactly.
- `tests/test_component_matrix.py`: every routing scheme with every runoff
  mechanism, including CPU against GPU.

## 0.2.0

First release under the `MRRpy` name.
