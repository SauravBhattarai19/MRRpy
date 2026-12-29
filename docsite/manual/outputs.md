# 6 Outputs and run

Every run writes the outlet hydrograph and checks its water balance. This step
adds optional results, **virtual gauges**, **maps over time** and **flood
maps**, and picks the
**computer** (CPU or GPU). It ends with the files a run writes and how to plot
them.

!!! info "Where to set it"
    Notebook form: step **6 Outputs and run** (with *Check settings*, *Save* and
    *Run the model*) · Wizard: part **6 Outputs and computer** · QGIS: tab
    **4 · Routing** (*Compute Backend*, *Save maps over time*) and tab
    **5 · Results**.

## 6.1 Virtual gauges

A virtual gauge records the water depth, flow and speed at a point, every
`OUTPUT_INTERVAL_SECONDS`, into `gauges.csv`. Use gauges where you have
observations, at bridges or towns, or along a river to watch a flood travel.
Each point is moved to the nearest river cell, like an
[inflow point](inflows.md).

```yaml
ROUTING_GAUGES:
  - {name: Sundarijal, lat: 27.76, lon: 85.42}
  - {name: Kathmandu, lat: 27.70, lon: 85.32}
```

<!-- settings: ROUTING_GAUGES -->

## 6.2 Maps over time

With `SAVE_FIELDS` on, the run keeps a map of each quantity in `FIELD_VARS`
(depth, velocity, discharge, volume) at every output time. They are written as
one compact file, `fields/fields.npz`, with `fields_meta.json`. From them MRRpy
draws maps and animations, and writes peak maps as GeoTIFFs for QGIS:

```python
from MRRpy import plot_field, animate_fields, export_peak_maps
plot_field(out, "depth")                     # the deepest water each cell reached
plot_field(out, "discharge", time=2.5)       # the flow 2.5 h into the run
animate_fields(out, ["depth", "discharge"])  # a GIF, side by side, with the hydrograph
export_peak_maps(out)                        # max_<var>.tif and time_of_max_<var>_hours.tif
```

The maps stay in memory until the run ends: about *(number of output times) ×
(cells) × (quantities) × 4 bytes*. The log prints the estimate and warns above
2 GB. For big grids, save fewer times (a larger `OUTPUT_INTERVAL_SECONDS` or
`FIELD_STRIDE`) or fewer quantities.

<!-- settings: SAVE_FIELDS FIELD_VARS FIELD_STRIDE FIELD_OUTPUT_DIR -->

## 6.3 Flood depth and extent maps

The routing moves water from cell to cell along one flow path, so water above
the banks stays in the river cell: the depth maps of 6.2 show a one-cell-wide
ribbon, not how far a flood spreads. With `INUNDATION_MAP` on, MRRpy spreads
the routed river flow over the land beside the rivers and draws **flood depth
and extent maps**. The routing itself does not change.

The maps are drawn **on the real ground**: the DEM as it is. No channel is cut
below it, because a DEM's river surface is already the water that was in the
river when the DEM was made. (Cutting the model's bankfull channel below a 30 m
DEM counted the river's room twice and drew floods 1–8 m too low at every test
site.) The only change is along the river line itself: bridges and small DEM
bumps across it are cleared so the water can run. The river therefore shows as
water at any flow, not only in a flood.

`INUNDATION_METHOD` chooses how the water is spread:

**`hand` — quick water levels for every river.** The HAND method (Height Above
Nearest Drainage), the method behind the flood maps of the US National Water
Model:

1. Every cell is linked to the river cell its water reaches first, and gets its
   **height above that river cell**. Flow paths are traced on the original DEM
   by a least-cost search, which keeps rivers in their real channels; filling
   the DEM instead would turn a valley floor behind a bridge into a flat that
   flow crosses in straight lines.
2. Rivers are cut into reaches about 1 km long. Each reach gets a **rating
   curve** (water level against flow) from the land that drains to it, every
   cell below the water level with its own roughness.
3. The reach's routed flow gives its water level. Every cell lower than that is
   flooded: **depth = water level − height above the river**. The big rivers are
   mapped again on their own, so a high main river also floods the mouths of
   the streams that join it.

It takes seconds for a whole basin, but each reach gets one level for a steady
flow: water held back by a narrow gorge or a bridge downstream is not seen, and
floodplain storage and timing are not modelled.

**`2d` — a flood simulation over one area.** Inside `INUNDATION_AREA` the water
is moved over the ground in two dimensions (the local-inertial equations of
Bates et al. 2010, as in LISFLOOD-FP), every few seconds, with the routed rivers
flowing in:

1. Every river that enters the area brings its routed flow across the edge,
   and the land inside the area adds the water the routing passed into its
   rivers there.
2. The water spreads, ponds behind narrow places and backs up into side
   valleys as it does on the ground. It leaves wherever the ground slopes out
   of the area, and across the valley floor beside every river that leaves
   it. Where rivers flow in, the edge holds the water like a wall: if a big
   flood backs up to it, the log says where, so you can make the area larger
   there.
3. MRRpy picks the period around the largest flood entering the area and fills
   the rivers with the flow at its start first.

The river cells take the routed channel's roughness, and so does the rest of
the channel: every cell within half the routed channel width of them and no
higher than the river plus the routed bankfull depth. On a 30 m DEM that is the
river cells alone; on a map finer than the river, such as 1 m lidar, it is the
channel the ground shows, between its banks, even where the routed width is
too wide (55 m for Little Sugar Creek, which is 15–20 m wide on the lidar). The
land beyond keeps its own roughness, and the ground is not changed. (Before MRRpy 1.2.0 only the
one-cell river line had the channel's roughness. Where a land-cover map shows
trees over a creek, the rest of the channel had the roughness of a forest
floor. On 2.5 m lidar of Little Sugar Creek in Pineville, North Carolina, the
water of `2d` stood 2.1 m higher at the USGS gauge than with the channel's
roughness on the whole channel, and that of `sfincs` 0.9 m higher.)

In tests against measured flood levels (high-water marks at Montpelier,
Vermont, July 2023; a river gauge on the Pearl River at Jackson, Mississippi,
February 2020) and satellite flood traces (Nakhu and Bagmati, Kathmandu,
September 2024), `2d` was closer than `hand` everywhere: with LiDAR it put the
water level within 0.2–0.4 m. It needs more time: on a 32-core workstation a
50 km² valley at 30 m ran a day of flood in 6 seconds, and the 520 km² Pearl
River box (575,000 cells of 30 m) 15 days of flood in 5 minutes; expect a few
times longer on a laptop. Use it for the town or valley you care about; [Example 13](../examples/flood-2d-town.md) has the steps, how big to make the area and measured times at five places.

**`sfincs` — the same flood simulation by the SFINCS program.** SFINCS
(Leijnse et al. 2021; van Ormondt et al. 2025) is a free flood model from
Deltares that you install yourself; it is not part of MRRpy. MRRpy builds the
same area as `2d` (the ground as it is, the roughness, the rivers flowing in, the
local inflow and the edges the water leaves by), writes SFINCS's input files,
runs the program and reads its water levels back into the same maps. One
difference: SFINCS lets the water leave those edges freely, where `2d` lets it
leave at the depth of a steady flow down the slope. SFINCS's water therefore
falls over the last few hundred metres before the downstream edge, and stands
a little lower above them (Little Sugar Creek, both on 2.5 m cells: 1.4 m lower
than `2d` over the last 500 m, 0.35 m lower above that). Let the area reach
past the place you care about. It is
fast for two reasons:

* **Larger cells that remember the fine ground.** SFINCS computes on cells
  `SFINCS_CELL_SIZE_M` wide (by default 2 map cells: 20 m on a 10 m map) and
  keeps the ground of the map's cells inside each one in tables: how much water
  the cell holds at each level, and how much passes to its neighbour. MRRpy
  works out these tables itself. The maps are drawn on the fine ground.
* **A graphics card,** when your copy of SFINCS was built for one.

On the 139 km² South River box (Georgia, March 2024 flood; 1.4 million map
cells of 10 m), where `2d` took 234 s on a 32-core processor and matched a
radar image of the flood with a CSI of 0.51:

| SFINCS cells | One graphics card | 32-core processor | Flood extent against the radar image (CSI) | Peak water against `2d` (median) |
|---|---|---|---|---|
| 10 m (`SFINCS_CELL_SIZE_M: 10`) | 95 s | about 1,100 s | 0.50 | 0.04 m higher |
| 20 m (the default), 10 m ground in tables | 20 s | 184 s | 0.53 | 0.18 m lower |
| 40 m, 10 m ground in tables | 14 s | 29 s | 0.55 | 0.44 m lower |

The times include writing the files and drawing the maps. The large gain needs
a graphics card: on a processor, SFINCS on 20 m cells took about as long as
`2d`. Larger cells are faster and flood about the same area, but put the peak
water lower; the map's own cell size gives the levels of `2d`. On a processor,
set `OMP_NUM_THREADS` to the number of physical cores: the program on all 192
threads of the test computer took 263 s instead of 184 s.

To use it:

1. Get SFINCS once per computer:

    ```bash
    MRRpy install-sfincs          # add --gpu for an NVIDIA graphics card
    ```

    On Linux and macOS this builds SFINCS from its free source code on your
    computer (a minute or two) and remembers it. On Windows it opens
    Deltares's download page; download SFINCS there, then run
    `MRRpy install-sfincs --program C:\path\to\sfincs.exe`. A SFINCS you
    already have works too: pass it with `--program`, set `SFINCS_PATH` (the
    program file or its folder), or put it on the `PATH` as `sfincs`.
    `MRRpy validate` says if none is found. Details:
    [`install-sfincs`](../reference/cli.md).
2. Choose it:

```yaml
INUNDATION_MAP: true
INUNDATION_METHOD: sfincs
INUNDATION_AREA: [-84.265, 33.615, -84.115, 33.700] # west, south, east, north
```

SFINCS's own input and output files are kept in `inundation/sfincs/`, with its
log in `sfincs_log.txt`; if it stops with an error, the log's last lines are
shown.

**Licences.** SFINCS belongs to Deltares and is not part of MRRpy. Its source
code is free software under the GNU GPL-3.0: anyone may build and use it, which
is what `install-sfincs` does on your own computer, keeping a copy of the
licence beside the program. Deltares's ready-made programs (Windows, Docker)
are free under the Deltares SFINCS Freeware licence, which you accept when you
download them and which does not allow passing them on, so MRRpy never
downloads or ships them itself. MRRpy only writes SFINCS's input files, starts
the program and reads its results.

**Finer maps.** The maps can be drawn on a finer DEM than the model ran on: the
flow of each routed river cell is passed to the fine river nearby that drains
about the same area. `INUNDATION_DEM: auto` does this by itself when the run
downloaded its DEM from Earth Engine at a coarser size (e.g. FABDEM averaged to
90 m → flood maps at FABDEM's 30 m). Choose `file` for your own DEM (e.g. LiDAR)
or name a dataset to download. Without Earth Engine, `auto` keeps the model grid
and says why. The DEM sets how good the map is: in the tests a LiDAR DEM put
the water within 0.2–0.4 m, and FABDEM within 0.7–2 m (its big rivers' water
surface can sit metres too low).

**One area.** `INUNDATION_AREA` limits the maps to a box, such as a town or a
valley. The flow still comes from the whole basin. With a finer DEM only the box
and 3 km around it are downloaded and processed.

```yaml
INUNDATION_MAP: true
INUNDATION_METHOD: 2d                            # or hand
INUNDATION_AREA: [85.276, 27.595, 85.325, 27.683] # west, south, east, north
INUNDATION_DEM: auto                             # model_grid | file | fabdem | …
```

The maps are written to `inundation/` in the results folder:

| File | Contents |
|---|---|
| `flood_depth_max.tif` | the deepest water each place reached (m), rivers included |
| `flood_extent_max.tif`, `flood_extent_max.geojson` | where there was water (raster 1/0, and outlines with their area in km²) |
| `flood_animation.gif` | the largest flood spreading and draining, with the hydrograph (`INUNDATION_ANIMATION`) |
| `flood_time_of_max_hours.tif`, `flood_first_wet_hours.tif`, `flood_duration_hours.tif` | when the water was deepest, when it first passed 10 cm, and for how many hours |
| `inundation_summary.json` | the method and grid used, area under water, deepest water, how the flow was passed to a finer DEM; for `2d` and `sfincs` also the period simulated, the water balance and any place the flood reached the edge |
| `hand.tif` (`hand`) | height of every cell above its nearest river (m) |
| `reaches.csv`, `reaches.geojson` (`hand`) | each reach: length, slope, channel width, peak flow, water level above the DEM's river surface, flooded area |
| `rating_curves.csv` (`hand`) | each reach's water level against flow and flooded area |
| `flood_velocity_max.tif` (`2d`, `sfincs`) | the fastest flow at each place (m/s), where the water was at least 10 cm deep |
| `inflows.csv` (`2d`, `sfincs`) | each river flowing into the area (where, drainage area, peak flow) and the local inflow |
| `sfincs/` (`sfincs`) | SFINCS's input files, its results (`sfincs_map.nc`) and its log |
| `network.npz`, `flood_model.npz` | the data to redraw the maps |

To redraw the maps (another area, another DEM, the other method) without
routing again, run the `inundation` stage on its own (see [6.6](#66-running)).
In Python:

```python
from MRRpy import plot_inundation, animate_inundation
plot_inundation(out)                 # the deepest water, outlined
plot_inundation(out, time=30.0)      # the flood 30 h into the run
animate_inundation(out, start_hours=20, end_hours=60, out_path="flood.gif")
```

!!! warning "What the flood maps leave out"
    Embankments, levees, walls, culverts and bridges count only if the DEM shows
    them: a levee narrower than a DEM cell does not, and the land behind it is
    drawn flooded. The map is only as good as the DEM: in cities use a
    bare-earth DEM such as FABDEM, or LiDAR. `hand` draws floods too shallow
    just above a narrow gorge or bridge (use `2d` there). The maps show river
    flooding only, not rain ponding away from rivers. Comparing with a
    satellite image? Optical satellites (Sentinel-2, Landsat) cannot see water
    under trees, so a correct map can show more water than they do.

<!-- settings: INUNDATION_MAP INUNDATION_METHOD INUNDATION_AREA INUNDATION_DEM INUNDATION_DEM_PATH INUNDATION_DEM_SCALE_M INUNDATION_ANIMATION SFINCS_PATH SFINCS_CELL_SIZE_M -->

## 6.4 Computer: CPU or GPU

The **CPU** works everywhere. An NVIDIA **GPU** (`pip install "MRRpy[gpu]"`) can
be much faster for large grids with the explicit routing methods. If no usable
GPU is found, MRRpy says so and runs on the CPU. The implicit diffusive method
always runs on the CPU. On a GPU, `float32` is faster and `float64` more exact.

<!-- settings: BACKEND GPU_PRECISION -->

## 6.5 The water balance

At the end of every routing run MRRpy checks that no water was lost or created:

$$
\text{error} = \text{input} - \text{outflow} - \text{storage},
\qquad \text{input} = \text{runoff} + \text{inflow hydrographs}
$$

It prints the result and, with `MASS_BALANCE_REPORT` on, **adds one row** to
`mass_balance.csv`. Rows accumulate, so many runs into the same folder line up in
one table. Columns:

| Column | Meaning |
|---|---|
| `timestamp`, `run_tag`, `scheme`, `theta`, `runoff_source`, `sd_source`, `sd_max`, `ksat_scale`, `infiltration`, `impervious` | what was run |
| `rain_m3` | rain that fell on the modelled area (m³) |
| `input_m3` | water that entered the routing: runoff plus inflow hydrographs |
| `bc_inflow_m3` | of which, inflow hydrographs |
| `outflow_m3` | water that left the model |
| `storage_m3` | water still in the model at the end; below zero means [Muskingum–Cunge](routing.md#51-routing-method) released more water than it received |
| `error_m3`, `rel_error` | the closure error, in m³ and as a fraction of the input (about 1e-15 is machine precision) |
| `runoff_ratio` | runoff ÷ rain: the share of the rain that ran off |
| `dunne_m3`, `horton_m3`, `imperv_m3` and `*_frac` | physical runoff by process: saturation excess, infiltration excess, impervious |

<!-- settings: MASS_BALANCE_REPORT -->

## 6.6 Running

A run has two **stages**, three with flood maps; you can run them separately:

| Stage | Does | Writes |
|---|---|---|
| `process_dem` | [1 Terrain](terrain.md): DEM, flow directions, the area to model | the terrain files |
| `routing` | rain → runoff → routing | `hydrograph.csv`, `mass_balance.csv`, … |
| `inundation` | flood maps from the routed flow ([6.3](#63-flood-depth-and-extent-maps)); runs after `routing` when `INUNDATION_MAP` is on | `inundation/` |

Running `routing` alone reuses the terrain already in the results folder, which
is the quick way to try other rain, runoff or routing settings on the same basin.

=== "Notebook form"

    Step **6**: **Check settings**, then **Run the model**. *What to run* picks a
    full run, delineation only, or routing only. The log scrolls underneath and
    is saved as `mrrpy_run.log`; a **Results** panel then shows the peak flow,
    the water-balance check, the files and a hydrograph.

=== "Terminal"

    ```bash
    MRRpy validate -c run.yaml
    MRRpy run -c run.yaml                          # both stages
    MRRpy run -c run.yaml --stages routing         # routing only
    MRRpy run -c run.yaml --stages inundation      # redraw the flood maps
    MRRpy run -c run.yaml --backend gpu --output-dir results_gpu/
    ```

=== "Python"

    ```python
    from MRRpy import Config, run_pipeline
    cfg = Config.from_file("run.yaml")
    out = run_pipeline(cfg)                                # both stages
    out = run_pipeline(cfg, stages=("routing",))           # routing only
    ```

=== "QGIS plugin"

    Tab **1**: **Analyze terrain**, then **Delineate watershed** (or **Use whole
    DEM**). Then **Run** at the bottom of the dialog. Tab **5 · Results** shows
    the hydrograph; **Load Layers into QGIS**, **Load Peak Maps** and **Save Flow
    Animation…** load the results.

## 6.7 Files a run writes

| File | Contents |
|---|---|
| `hydrograph.csv` | `time_s`, `time_hr`, `Q_m3s` at the outlet; whole-DEM runs add `Q_total_outflow_m3s` |
| `mass_balance.csv` | one row per run (above) |
| `partition.csv` | physical runoff: cumulative volume by process over time |
| `gauges.csv` | virtual gauges: `time_s`, `time_hr`, then `<name>_depth_m`, `<name>_Q_m3s`, `<name>_vel_ms` for each gauge |
| `fields/fields.npz`, `fields/fields_meta.json` | maps over time |
| `max_<var>.tif`, `time_of_max_<var>_hours.tif` | peak maps, from `export_peak_maps` |
| `inundation/` | flood depth and extent maps ([6.3](#63-flood-depth-and-extent-maps)) |
| `state/state_<hours>h.npz`, `state/index.csv` | saved model states, when asked for ([6.8](#68-carrying-on-from-a-saved-state)) |
| `mrrpy_run.log` | the run's log (notebook form) |
| the terrain files | see [1.3 Results folder](terrain.md#13-results-folder) |
| downloads | `raw_dem_gee.tif`, `imerg/`, `cn_gcn250_amc*.tif`, `ksat_hihydro_*.tif`, `deficit_serves_*.tif`, … reused by later runs |

Plot them in Python. Each function takes the result of `run_pipeline`, a
`Config` or the results folder:

```python
from MRRpy import plot_hydrograph, plot_watershed, plot_mass_balance
plot_hydrograph(out)       # Q(t) at the outlet, peak marked
plot_watershed(out)        # the DEM with the basin outline
plot_mass_balance(out)     # input, outflow, storage, error
```

## 6.8 Carrying on from a saved state

Every run starts **dry**, or with the baseflow, and the soil at its starting
moisture. A run can instead start from the **state** an earlier run saved: the
water in every river and on every slope, and the soil water of the runoff model.
The two runs together then give the same flow as one long run. This is how a
live forecast carries the basin from one update to the next.

- The earlier run saves states at the hours listed in `SAVE_STATE_AT_HOURS`
  (a Python or YAML list, e.g. `[24, 48]`; each must be an output time). Each
  goes into `state/state_<hours>h.npz`, and `state/index.csv` lists them with
  the clock time when `EVENT_START_UTC` is set.
- The new run names one of them in `RESTART_FROM`. Its rain, inflow
  hydrographs and storm times count from **its own** start, as in every run, so
  its rain file begins where the saved state ends.

A state only fits **the same model**. MRRpy refuses one saved on another grid
(DEM, outlet or resolution), with other runoff settings, with Muskingum–Cunge
routing for another method or the other way round, or with different river
sizes, roughness or soil values. The message names what changed. A soil or
land-cover file that has gone missing is the usual cause, because MRRpy then
uses the plain setting instead. The kinematic and the two diffusive methods
can carry on from each other's states. The dynamic method cannot use states yet.

<!-- settings: RESTART_FROM -->
