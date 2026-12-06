# Command-line interface

Installing MRRpy provides the `MRRpy` command. It is config-file driven,
so a run is fully reproducible from a single `.yaml` / `.json` / `.py` file.

```bash
MRRpy --help
```

## Commands

### `wizard` — build a config by answering questions

```bash
MRRpy wizard                    # new config; asks where to save (run.yaml)
MRRpy wizard --edit run.yaml    # change an existing config
```

Asks only the questions that matter for your earlier answers, explains each
one, shows the current value in `[brackets]` (Enter keeps it), checks the result
and saves it. Type `?` for help, `back`, `done` or `quit` at any question.
Options: `-o FILE`, `--advanced` (ask advanced questions too), `--start KEY`,
`--write-all`, `--brief`. See [Ways to set up a run](../getting-started/interfaces.md).

### `init-config` — write a commented template

```bash
MRRpy init-config -o my_run.yaml           # every setting, each explained
MRRpy init-config --short -o my_run.yaml   # only the main settings
MRRpy init-config -i -o my_run.yaml        # = MRRpy wizard
```

Writes every parameter at its default, grouped by topic, each with a
plain-language explanation, its choices and when it applies. At minimum set
`DEM_PATH`, `OUTPUT_POINT` and `OUTPUT_DIR`; the map projection
`TARGET_CRS_EPSG` is chosen for you (`auto`, the UTM zone of the outlet).

### `explain` — what does a setting do?

```bash
MRRpy explain ROUTING_SCHEME    # meaning, choices, default, when it applies
MRRpy explain rain              # search the settings
MRRpy explain --all             # list every setting
```

### `earth-engine-login` — sign in to Google Earth Engine

```bash
MRRpy earth-engine-login --project ee-yourname          # sign in once, then check
MRRpy earth-engine-login --project ee-yourname --check  # only check, never prompt
```

Needed only for Earth Engine options (DEM download, IMERG rain, curve-number,
soil and land-cover maps). If this computer has never signed in, it prints a
link: open it, sign in with your Google account, and paste the code back. That
also works over SSH. The sign-in is saved. Then one small request confirms that
the project works. Problems such as "not signed in" or "project not registered"
are explained in plain words. `--force` signs in again (e.g. with another
account). In Python: `MRRpy.connect_earth_engine("ee-yourname")`.

### `install-sfincs` — get SFINCS for SFINCS flood maps

```bash
MRRpy install-sfincs                          # build it for the processor (Linux, macOS)
MRRpy install-sfincs --gpu                    # build it for an NVIDIA graphics card
MRRpy install-sfincs --program /path/sfincs   # check and remember a SFINCS you have
MRRpy install-sfincs --check                  # which SFINCS MRRpy would use (exit code 1: none)
```

Needed only for `INUNDATION_METHOD: sfincs`. On Linux and macOS it downloads
SFINCS's free source code from Deltares's GitHub page and builds it on your
computer in a minute or two: with your computer's compilers if they are there,
otherwise with compilers it fetches from conda-forge into its own folder (it
needs conda or micromamba for that; no administrator rights). It then runs a
small test and remembers the program, so `SFINCS_PATH` is not needed. On
Windows, it opens Deltares's download page: download SFINCS there (you accept
Deltares's free licence), then pass the program with `--program`. `--gpu`
needs NVIDIA's free HPC compilers (`nvfortran`). In Python:
`MRRpy.install_sfincs()`.

### `validate` — pre-flight checks

```bash
MRRpy validate -c my_run.yaml
```

Loads the config and runs sanity checks (DEM exists, GEE project present when
needed, valid option values, …) **without** starting a simulation. When the
checks pass, it prints a plain-language summary of what the run will do.

### `run` — run the pipeline

```bash
MRRpy run -c my_run.yaml
MRRpy run -c my_run.yaml --stages process_dem routing
MRRpy run -c my_run.yaml --backend gpu --output-dir results/
```

| Flag | Purpose |
|---|---|
| `--stages` | subset/order of `process_dem`, `routing`, `inundation`, `vsa_opm` (`inundation` redraws the flood maps of a routed run) |
| `--backend` | override `BACKEND` (`cpu`/`gpu`) |
| `--output-dir` | override `OUTPUT_DIR` |

### `list-options` — discover option codes

```bash
MRRpy list-options
```

Prints every fixed-choice option with its integer codes, e.g.
`PRECIP_METHOD : 0=uniform  1=thiessen  …`. Handy because config values accept
either the string or the code.

### `list-dems` — discover DEM sources

```bash
MRRpy list-dems
```

Prints every DEM dataset MRRpy can auto-download from Google Earth
Engine (dataset id, native resolution, coverage) — set `DEM_SOURCE` to one
of these keys and `DEM_BOUNDS_WGS84` to skip needing a local `DEM_PATH`. See
[1.1 Elevation data](../manual/terrain.md#11-elevation-data-dem).

## Typical session

```bash
MRRpy wizard -o run.yaml    # answer the questions (or: init-config + edit the file)
MRRpy validate -c run.yaml
MRRpy run -c run.yaml
```
