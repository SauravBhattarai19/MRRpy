# -*- coding: utf-8 -*-
"""
tests/test_ui.py
================
Headless tests of the plugin dialog ↔ Config mapping.

They need QGIS's Python (``qgis.core`` / ``qgis.gui``) and are skipped
elsewhere.  On Linux:

    QT_QPA_PLATFORM=offscreen /usr/bin/python3 -m pytest MRRpy_plugin/tests/test_ui.py -v

The point is to catch drift between the core ``Config`` and the plugin: every
routing scheme the core registers must be selectable, and every knob the UI
exposes must survive a Config → widgets → Config round trip.
"""

import os
import sys
from unittest import mock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("qgis.core")
pytest.importorskip("qgis.gui")

_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _REPO not in sys.path:
    sys.path.insert(0, _REPO)

from qgis.core import QgsApplication  # noqa: E402

from MRRpy.config import Config, _ENUM_CHOICES  # noqa: E402

_ALL_SCHEMES = _ENUM_CHOICES["ROUTING_SCHEME"]


@pytest.fixture(scope="module")
def qgis_app():
    app = QgsApplication.instance()
    if app is None:
        app = QgsApplication([], True)
        app.initQgis()
    return app


@pytest.fixture
def dialog(qgis_app):
    from MRRpy_plugin.ui.main_dialog import MainDialog
    dlg = MainDialog(mock.MagicMock())
    yield dlg
    dlg.deleteLater()


def _roundtrip(tab, cfg):
    tab.apply_config(cfg)
    out = Config()
    tab.write_to_config(out)
    return out


# ── Routing ───────────────────────────────────────────────────────────────────

def test_every_core_scheme_is_selectable(dialog):
    assert dialog.tab_routing._SCHEMES == list(_ALL_SCHEMES)


def test_processing_alg_offers_every_core_scheme(qgis_app):
    from MRRpy_plugin.processing.alg_router import RoutingAlgorithm
    assert RoutingAlgorithm._SCHEME_OPTIONS == list(_ALL_SCHEMES)


@pytest.mark.parametrize("scheme", _ALL_SCHEMES)
def test_scheme_roundtrip(dialog, scheme):
    assert _roundtrip(dialog.tab_routing, Config(ROUTING_SCHEME=scheme)).ROUTING_SCHEME == scheme


def test_scheme_specific_knobs_roundtrip(dialog):
    cfg = Config(
        ROUTING_SCHEME="diffusive_implicit",
        DIFFUSION_THETA=0.4, DYNAMIC_FLUX_THETA=0.75,
        IMPLICIT_MAX_ITERS=12, IMPLICIT_TOL=5e-5, IMPLICIT_SLOPE_FLOOR=1e-7,
        IMPLICIT_THETA=0.6, IMPLICIT_RELAX=0.9, IMPLICIT_CFL_TARGET=3.5,
        IMPLICIT_SOLVER="splu", IMPLICIT_NUM_THREADS=16,
        MANNING_SLOPE_CAP=0.08, FLUX_LIMITER=False, ADAPTIVE_TIMESTEP=True,
    )
    out = _roundtrip(dialog.tab_routing, cfg)
    for key in ("ROUTING_SCHEME", "IMPLICIT_MAX_ITERS", "IMPLICIT_SOLVER",
                "IMPLICIT_NUM_THREADS", "FLUX_LIMITER", "ADAPTIVE_TIMESTEP"):
        assert getattr(out, key) == getattr(cfg, key), key
    for key in ("DIFFUSION_THETA", "DYNAMIC_FLUX_THETA", "IMPLICIT_TOL",
                "IMPLICIT_SLOPE_FLOOR", "IMPLICIT_THETA", "IMPLICIT_RELAX",
                "IMPLICIT_CFL_TARGET", "MANNING_SLOPE_CAP"):
        assert getattr(out, key) == pytest.approx(getattr(cfg, key)), key


def test_off_values_map_back_to_none(dialog):
    out = _roundtrip(dialog.tab_routing,
                     Config(MANNING_SLOPE_CAP=None, IMPLICIT_NUM_THREADS=None))
    assert out.MANNING_SLOPE_CAP is None
    assert out.IMPLICIT_NUM_THREADS is None


def test_implicit_disclosure(dialog):
    tab = dialog.tab_routing
    shown = lambda w: w.isVisibleTo(tab)  # noqa: E731 — tab page need not be current
    tab.apply_config(Config(ROUTING_SCHEME="diffusive_implicit", ADAPTIVE_TIMESTEP=True))
    assert shown(tab.implicit_cfl_target)
    assert not shown(tab.cfl_target)               # explicit C ≤ 1 doesn't apply
    assert shown(tab._grp_implicit)                # solver settings (collapsed group)
    assert tab._grp_implicit.isCollapsed()
    assert not shown(tab.diffusion_theta)
    tab.apply_config(Config(ROUTING_SCHEME="dynamic", ADAPTIVE_TIMESTEP=True))
    assert shown(tab.dynamic_flux_theta)
    assert shown(tab.cfl_target)
    assert not shown(tab._grp_implicit)


@pytest.mark.parametrize("rule", [
    {1: 0.05, 2: 0.04, 3: 0.03},            # per Strahler order
    [(1000.0, 0.05), (3000.0, 0.035)],      # elevation breakpoints
])
def test_non_scalar_channel_n_is_preserved(dialog, rule):
    out = _roundtrip(dialog.tab_routing, Config(MANNINGS_N_CHANNEL=rule))
    assert out.MANNINGS_N_CHANNEL == rule


def test_channel_n_scalar_and_off(dialog):
    assert _roundtrip(dialog.tab_routing, Config(MANNINGS_N_CHANNEL=0.042)).MANNINGS_N_CHANNEL \
        == pytest.approx(0.042)
    tab = dialog.tab_routing
    tab.apply_config(Config(MANNINGS_N_CHANNEL={1: 0.05}))
    tab.channel_n_override.setChecked(False)   # user drops the custom rule
    out = Config()
    tab.write_to_config(out)
    assert out.MANNINGS_N_CHANNEL is None


# ── Runoff: SCS-CN source ─────────────────────────────────────────────────────

@pytest.mark.parametrize("src", ["scalar", "gee", "raster"])
def test_scs_cn_source_roundtrip(dialog, src):
    cfg = Config(RUNOFF_SOURCE="scs_cn", RUNOFF_CN_SOURCE=src,
                 RUNOFF_CN_AMC="iii", RUNOFF_CN=82.0)
    out = _roundtrip(dialog.tab_runoff, cfg)
    assert (out.RUNOFF_SOURCE, out.RUNOFF_CN_SOURCE, out.RUNOFF_CN_AMC) == ("scs_cn", src, "iii")
    assert out.RUNOFF_CN == pytest.approx(82.0)


def test_scs_cn_ui_default_runs_offline(dialog):
    """Picking SCS-CN in a fresh dialog must not silently require Earth Engine."""
    tab = dialog.tab_runoff
    tab.mode_combo.setCurrentIndex(tab._MODES.index("scs_cn"))
    out = Config()
    tab.write_to_config(out)
    assert out.RUNOFF_CN_SOURCE == "scalar"


# ── Precipitation: rain/snow partition ────────────────────────────────────────

def test_rain_snow_partition_roundtrip(dialog):
    out = _roundtrip(dialog.tab_precip,
                     Config(RAIN_SNOW_ELEV_LOW=3200.0, RAIN_SNOW_ELEV_HIGH=4100.0))
    assert (out.RAIN_SNOW_ELEV_LOW, out.RAIN_SNOW_ELEV_HIGH) == (3200.0, 4100.0)
    out = _roundtrip(dialog.tab_precip, Config())
    assert out.RAIN_SNOW_ELEV_LOW is None and out.RAIN_SNOW_ELEV_HIGH is None


def test_rain_snow_single_threshold(dialog):
    out = _roundtrip(dialog.tab_precip, Config(RAIN_SNOW_ELEV_HIGH=3500.0))
    assert (out.RAIN_SNOW_ELEV_LOW, out.RAIN_SNOW_ELEV_HIGH) == (3500.0, 3500.0)


# ── Whole dialog: load / build / save ─────────────────────────────────────────

def test_load_config_keeps_settings_without_widgets(dialog, tmp_path):
    dem = tmp_path / "dem.tif"
    dem.write_bytes(b"")
    src = Config(
        DEM_PATH=str(dem), OUTPUT_DIR=str(tmp_path / "out"),
        ROUTING_SCHEME="dynamic", DYNAMIC_FLUX_THETA=0.7,
        ROUTING_GAUGES=[{"name": "g1", "lat": 27.9, "lon": 85.2}],
        SAVE_FIELDS=True, FIELD_STRIDE=3,
    )
    path = tmp_path / "run.json"
    src.save(str(path))

    dialog.load_config(str(path))
    cfg = dialog._build_config()
    assert cfg.ROUTING_SCHEME == "dynamic"
    assert cfg.DYNAMIC_FLUX_THETA == pytest.approx(0.7)
    assert cfg.ROUTING_GAUGES == src.ROUTING_GAUGES
    assert cfg.SAVE_FIELDS is True and cfg.FIELD_STRIDE == 3
    assert cfg.DEM_PATH == str(dem)
    cfg.validate()


def test_saved_config_reloads(dialog, tmp_path):
    dialog.tab_routing.scheme_combo.setCurrentIndex(
        dialog.tab_routing._SCHEMES.index("diffusive_implicit"))
    dialog.tab_routing.implicit_cfl_target.setValue(4.0)
    cfg = dialog._build_config()
    for ext in (".json", ".py"):
        path = str(tmp_path / f"saved{ext}")
        if ext == ".py":
            from MRRpy_plugin.ui.main_dialog import _write_config_py
            _write_config_py(cfg, path)
        else:
            cfg.save(path)
        back = Config.from_file(path)
        assert back.ROUTING_SCHEME == "diffusive_implicit"
        assert back.IMPLICIT_CFL_TARGET == pytest.approx(4.0)



def test_discharge_channel_geometry_roundtrip(dialog):
    tab = dialog.tab_routing
    shown = lambda w: w.isVisibleTo(tab)  # noqa: E731
    # a number at a gauge
    tab.apply_config(Config(CHANNEL_GEOMETRY="discharge", CHANNEL_QBF_M3S=589.0,
                            CHANNEL_QBF_AREA_KM2=1632.0))
    assert tab.channel_qbf_mode.currentData() == "value"
    assert shown(tab.channel_qbf) and shown(tab.channel_qbf_area) and not shown(tab.channel_qbf_formula)
    out = Config()
    tab.write_to_config(out)
    assert out.CHANNEL_GEOMETRY == "discharge"
    assert out.CHANNEL_QBF_M3S == pytest.approx(589.0)
    assert out.CHANNEL_QBF_AREA_KM2 == pytest.approx(1632.0)
    # a formula / preset
    for text in ("wecs_nepal", "1.8767*(A_below(3000)+1)^0.8783"):
        tab.apply_config(Config(CHANNEL_QBF_M3S=text))
        assert tab.channel_qbf_mode.currentData() == "formula"
        assert shown(tab.channel_qbf_formula) and not shown(tab.channel_qbf)
        out = Config()
        tab.write_to_config(out)
        assert out.CHANNEL_QBF_M3S == text and out.CHANNEL_QBF_AREA_KM2 is None
    # defaults: discharge geometry, automatic Q_bf; no stale value or area leaks through
    tab.apply_config(Config())
    assert tab.channel_qbf_mode.currentData() == "auto"
    assert not shown(tab.channel_qbf) and not shown(tab.channel_qbf_formula)
    out = Config(CHANNEL_QBF_M3S=5.0, CHANNEL_QBF_AREA_KM2=3.0)
    tab.write_to_config(out)
    assert out.CHANNEL_GEOMETRY == "discharge" and out.CHANNEL_QBF_M3S is None
    assert out.CHANNEL_QBF_AREA_KM2 is None
    # the 'area' geometry shows its preset, not the Q_bf fields
    tab.apply_config(Config(CHANNEL_GEOMETRY="area"))
    assert shown(tab.channel_hg) and not shown(tab.channel_qbf_mode)


def test_ksat_depth_roundtrip(dialog):
    tab = dialog.tab_runoff
    tab.apply_config(Config(GA_KSAT_SOURCE="gee", GA_KSAT_DEPTH_CM=100.0))
    out = Config()
    tab.write_to_config(out)
    assert out.GA_KSAT_DEPTH_CM == pytest.approx(100.0)


def test_ga_recovery_roundtrip(dialog):
    tab = dialog.tab_runoff
    for on in (False, True):
        tab.apply_config(Config(GA_RECOVERY=on))
        out = Config(GA_RECOVERY=not on)
        tab.write_to_config(out)
        assert out.GA_RECOVERY is on

# ── Naming, labels and first-run behaviour ────────────────────────────────────

def test_plugin_names(qgis_app):
    import configparser
    meta = configparser.ConfigParser()
    meta.read(os.path.join(_REPO, "MRRpy_plugin", "metadata.txt"))
    assert meta["general"]["name"] == "MRRpy_plugin"
    from MRRpy_plugin.processing.provider import ProcessingProvider
    prov = ProcessingProvider()
    assert (prov.id(), prov.name()) == ("mrrpy_plugin", "MRRpy_plugin")
    from MRRpy_plugin.processing.alg_router import RoutingAlgorithm
    from MRRpy_plugin.processing.alg_process_dem import ProcessDemAlgorithm
    assert (RoutingAlgorithm().name(), ProcessDemAlgorithm().name()) == ("routing", "process_dem")


def test_labels_render_literally(dialog):
    """No single '&' (Qt would eat it as a shortcut) and no emoji on buttons."""
    import re
    from qgis.PyQt.QtWidgets import QAbstractButton, QGroupBox
    texts = [dialog.tabs.tabText(i) for i in range(dialog.tabs.count())]
    texts += [w.title() for w in dialog.findChildren(QGroupBox)]
    texts += [w.text() for w in dialog.findChildren(QAbstractButton)]
    for t in texts:
        assert not re.search(r"(?<!&)&(?!&)", t), t
        assert not re.search("[\U0001F300-\U0001FAFF\u2600-\u27BF]", t), t


def test_fresh_dialog_runs_offline(dialog, tmp_path):
    """Pick a DEM, press Run: the defaults must not need Earth Engine."""
    dem = tmp_path / "dem.tif"
    dem.write_bytes(b"")
    dialog.tab_dem.dem_widget.setFilePath(str(dem))
    cfg = dialog._build_config()
    cfg.validate()
    assert not dialog.tab_precip._grp_ee.isVisibleTo(dialog.tab_precip)
    assert not dialog.tab_runoff._grp_ee.isVisibleTo(dialog.tab_runoff)


def test_earth_engine_fields_follow_the_options(dialog):
    precip, runoff = dialog.tab_precip, dialog.tab_runoff
    shown = lambda w, tab: w.isVisibleTo(tab)  # noqa: E731
    # SERVES soil moisture → project on both tabs + the event date on Precipitation
    runoff.mode_combo.setCurrentIndex(runoff._MODES.index("physical"))
    runoff._chk_sat.setChecked(True)
    runoff._sd_source.setCurrentIndex(1)
    assert shown(runoff._grp_ee, runoff) and shown(precip._grp_ee, precip)
    assert shown(precip.event_dt, precip) and not shown(precip.utc_offset, precip)
    runoff._sd_source.setCurrentIndex(0)
    assert not shown(precip._grp_ee, precip)
    # LULC Manning's n → project only
    dialog.tab_routing.mannings_source.setCurrentIndex(1)
    assert shown(precip._grp_ee, precip) and not shown(precip.event_dt, precip)
    dialog.tab_routing.mannings_source.setCurrentIndex(0)
    # IMERG → project, event date and UTC offset
    precip.method_combo.setCurrentIndex(precip._METHODS.index("imerg_idw"))
    assert all(shown(w, precip) for w in (precip._grp_ee, precip.event_dt, precip.utc_offset))
    cfg = Config()
    precip.write_to_config(cfg)
    assert cfg.EVENT_START_UTC                      # required date is always written
    # Open-Meteo → event date only (no project, no UTC offset)
    precip.method_combo.setCurrentIndex(precip._METHODS.index("openmeteo_idw"))
    assert shown(precip._grp_ee, precip) and shown(precip.event_dt, precip)
    assert not shown(precip.gee_project, precip) and not shown(precip.utc_offset, precip)


def test_openmeteo_settings_round_trip(dialog):
    precip = dialog.tab_precip
    cfg = Config(PRECIP_METHOD="openmeteo_idw", EVENT_START_UTC="2024-09-27 00:00",
                 OPENMETEO_SOURCE="single_run", OPENMETEO_MODEL="ecmwf_ifs",
                 OPENMETEO_RUN="2024-09-25 00:00",
                 OPENMETEO_MINUTELY_15=True, OPENMETEO_POINT_SPACING_M=2500.0,
                 PRECIP_IDW_POWER=3.0)
    precip.apply_config(cfg)
    out = Config()
    precip.write_to_config(out)
    for name in ("PRECIP_METHOD", "EVENT_START_UTC", "OPENMETEO_SOURCE", "OPENMETEO_MODEL",
                 "OPENMETEO_RUN",
                 "OPENMETEO_MINUTELY_15", "OPENMETEO_POINT_SPACING_M", "PRECIP_IDW_POWER"):
        assert getattr(out, name) == getattr(cfg, name), name


def test_every_core_rain_source_is_selectable(qgis_app, dialog):
    assert dialog.tab_precip._METHODS == list(_ENUM_CHOICES["PRECIP_METHOD"])
    assert dialog.tab_precip._GRID_UNITS == list(_ENUM_CHOICES["PRECIP_GRID_UNITS"])
    assert dialog.tab_precip._GRID_STAMPS == list(_ENUM_CHOICES["PRECIP_GRID_TIME_STAMP"])
    from MRRpy_plugin.processing.alg_router import RoutingAlgorithm
    assert RoutingAlgorithm._PRECIP_OPTIONS == list(_ENUM_CHOICES["PRECIP_METHOD"])


def test_gridded_rain_settings_round_trip(dialog, tmp_path):
    precip = dialog.tab_precip
    (tmp_path / "a.nc").write_bytes(b"")
    (tmp_path / "b.nc").write_bytes(b"")
    files = f"{tmp_path / 'a.nc'}; {tmp_path / 'b.nc'}"
    cfg = Config(PRECIP_METHOD="gridded", PRECIP_GRID_FILES=files,
                 PRECIP_GRID_VARIABLE="precipitationCal", PRECIP_GRID_UNITS="mm/h",
                 PRECIP_GRID_TIME_STAMP="start", PRECIP_GRID_RUNNING_TOTAL=True,
                 PRECIP_GRID_TIME_FORMAT="%Y%m%d_%H%M", PRECIP_GRID_CRS="EPSG:4326",
                 EVENT_START_UTC="2024-09-27 00:00")
    precip.apply_config(cfg)
    assert precip.grid_more.isChecked()                    # advanced values are shown
    assert "Found 2 NetCDF files" in precip.grid_files_status.text()
    out = Config()
    precip.write_to_config(out)
    for name in ("PRECIP_METHOD", "PRECIP_GRID_FILES", "PRECIP_GRID_VARIABLE",
                 "PRECIP_GRID_UNITS", "PRECIP_GRID_TIME_STAMP", "PRECIP_GRID_RUNNING_TOTAL",
                 "PRECIP_GRID_TIME_FORMAT", "PRECIP_GRID_CRS", "EVENT_START_UTC"):
        assert getattr(out, name) == getattr(cfg, name), name
    # Defaults: advanced options folded away; no start = the first map.
    precip.apply_config(Config(PRECIP_METHOD="gridded", PRECIP_GRID_FILES="nowhere/*.nc"))
    shown = lambda w: w.isVisibleTo(precip)  # noqa: E731
    assert not precip.grid_more.isChecked() and not shown(precip.grid_crs)
    assert "Problem:" in precip.grid_files_status.text()
    assert shown(precip._grp_ee) and shown(precip.use_event)
    assert not shown(precip.gee_project) and not shown(precip.utc_offset)
    assert not shown(precip.exclude_outside)
    out = Config()
    precip.write_to_config(out)
    assert out.EVENT_START_UTC is None and out.PRECIP_GRID_UNITS == "auto"
    assert out.PRECIP_GRID_VARIABLE is None and out.PRECIP_GRID_CRS is None


def test_processing_alg_reads_gridded_rain(qgis_app):
    from MRRpy_plugin.processing.alg_router import RoutingAlgorithm
    r = RoutingAlgorithm()
    r.initAlgorithm()
    for name in ("PRECIP_GRID_FILES", "PRECIP_GRID_VARIABLE", "PRECIP_GRID_UNITS",
                 "PRECIP_GRID_TIME_STAMP", "PRECIP_GRID_RUNNING_TOTAL",
                 "PRECIP_GRID_TIME_FORMAT", "PRECIP_GRID_CRS"):
        assert r.parameterDefinition(name) is not None, name


def test_processing_alg_sets_up_sfincs(qgis_app):
    from MRRpy_plugin.processing.alg_router import RoutingAlgorithm
    r = RoutingAlgorithm()
    r.initAlgorithm()
    assert r._FLOOD_METHODS == list(_ENUM_CHOICES["INUNDATION_METHOD"])
    for name in ("SFINCS_PATH", "SFINCS_CELL_SIZE_M"):
        assert r.parameterDefinition(name) is not None, name


def test_delineation_links_to_dem_stage(dialog):
    assert dialog.chk_dem.isChecked()
    dialog._on_dem_step_finished({"task": "delineate"})
    assert not dialog.chk_dem.isChecked()           # Run reuses the watershed
    dialog.tab_dem.lat_spin.setValue(dialog.tab_dem.lat_spin.value() + 0.01)
    assert dialog.chk_dem.isChecked()               # new outlet → recompute


def test_processing_algs_offer_whole_dem(qgis_app):
    from MRRpy_plugin.processing.alg_router import RoutingAlgorithm
    from MRRpy_plugin.processing.alg_process_dem import ProcessDemAlgorithm
    for alg in (RoutingAlgorithm(), ProcessDemAlgorithm()):
        alg.initAlgorithm()
        p = alg.parameterDefinition("MODEL_AREA")
        assert p is not None and len(p.options()) == 2 and "Whole DEM" in p.options()[1]
    r = RoutingAlgorithm()
    r.initAlgorithm()
    assert r.parameterDefinition("SAVE_FIELDS") is not None


def test_model_area_roundtrip(dialog):
    tab = dialog.tab_dem
    assert not tab.is_whole_dem() and tab.delineate_btn.text() == "Delineate watershed"
    cfg = Config(MODEL_AREA="whole_dem")
    tab.apply_config(cfg)
    assert tab.is_whole_dem() and tab.delineate_btn.text() == "Use whole DEM"
    assert tab._coord_box.isHidden()                 # no outlet to pick
    out = Config()
    tab.write_to_config(out)
    assert out.MODEL_AREA == "whole_dem"
    tab.apply_config(Config(MODEL_AREA="watershed"))
    assert not tab.is_whole_dem() and not tab._coord_box.isHidden()


def test_whole_dem_step_dispatch(dialog, tmp_path, monkeypatch):
    monkeypatch.setattr(dialog, "_deps_ok", lambda: True)
    (tmp_path / "flow_direction.tif").write_bytes(b"")
    dialog.tab_dem.output_dir_widget.setFilePath(str(tmp_path))
    dialog.tab_dem.area_whole.setChecked(True)
    started = []
    monkeypatch.setattr(dialog, "_start_dem_step", lambda task, params: started.append(task))
    dialog._on_delineate()
    assert started == ["whole_dem"]
    dialog._on_dem_step_finished({"task": "whole_dem"})
    assert not dialog.chk_dem.isChecked()           # Run reuses the whole-DEM set-up


def test_save_fields_roundtrip_and_map_buttons(dialog, tmp_path):
    dialog.tab_routing.apply_config(Config(SAVE_FIELDS=True))
    cfg = Config()
    dialog.tab_routing.write_to_config(cfg)
    assert cfg.SAVE_FIELDS is True
    res = dialog.tab_results
    res.update_results({"fields_dir": str(tmp_path)})          # no fields.npz yet
    assert not res.peak_maps_btn.isEnabled()
    (tmp_path / "fields.npz").write_bytes(b"")
    res.update_results({"fields_dir": str(tmp_path)})
    assert res.peak_maps_btn.isEnabled()


def test_routing_without_watershed_is_blocked(dialog, tmp_path, monkeypatch):
    from qgis.PyQt.QtWidgets import QMessageBox
    shown = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: shown.append(a[1]))
    # the dependency guard is not under test here; without it a QGIS Python that
    # lacks e.g. pyflwdir opens a modal installer prompt and the test hangs
    monkeypatch.setattr(dialog, "_deps_ok", lambda: True)
    dem = tmp_path / "dem.tif"
    dem.write_bytes(b"")
    dialog.tab_dem.dem_widget.setFilePath(str(dem))
    dialog.tab_dem.output_dir_widget.setFilePath(str(tmp_path / "empty_out"))
    dialog.chk_dem.setChecked(False)
    dialog._on_run()
    assert shown == ["No watershed yet"] and dialog._worker is None


def test_cancel_reenables_run(dialog, tmp_path):
    from MRRpy_plugin.bridge.runner import PipelineWorker
    w = PipelineWorker(Config(OUTPUT_DIR=str(tmp_path)), ["routing"])
    got = []
    w.cancelled.connect(lambda: got.append("cancelled"))
    w.finished.connect(lambda r: got.append("finished"))
    w.cancel()
    w.run()                                          # synchronous: stops before stage 1
    assert got == ["cancelled"]
    dialog.run_btn.setEnabled(False)
    dialog._on_cancelled()
    assert dialog.run_btn.isEnabled()


def test_flood_maps_roundtrip_disclosure_and_buttons(dialog, tmp_path):
    tab = dialog.tab_routing
    assert tab.flood_dem.isHidden() and tab.flood_dem_path.isHidden()   # off → hidden
    assert tab.flood_method.isHidden()
    tab.apply_config(Config(INUNDATION_MAP=True, INUNDATION_METHOD="2d", INUNDATION_DEM="file",
                            INUNDATION_DEM_PATH="/data/lidar.tif",
                            INUNDATION_AREA=(85.26, 27.63, 85.36, 27.72),
                            INUNDATION_ANIMATION=False))
    assert not tab.flood_dem.isHidden() and not tab.flood_dem_path.isHidden()
    assert not tab.flood_method.isHidden()
    cfg = Config()
    tab.write_to_config(cfg)
    assert cfg.INUNDATION_MAP is True and cfg.INUNDATION_DEM == "file"
    assert cfg.INUNDATION_METHOD == "2d"
    assert cfg.INUNDATION_DEM_PATH == "/data/lidar.tif"
    assert cfg.INUNDATION_AREA == (85.26, 27.63, 85.36, 27.72)
    assert cfg.INUNDATION_ANIMATION is False
    tab.flood_dem.setCurrentIndex(tab.flood_dem.findData("fabdem"))
    assert tab.flood_dem_path.isHidden()
    tab.write_to_config(cfg)
    assert cfg.INUNDATION_DEM == "fabdem"
    tab.flood_area.setText("")
    tab.write_to_config(cfg)
    assert cfg.INUNDATION_AREA is None

    from MRRpy_plugin.processing.alg_router import RoutingAlgorithm
    r = RoutingAlgorithm()
    r.initAlgorithm()
    for name in ("INUNDATION_MAP", "INUNDATION_METHOD", "INUNDATION_AREA"):
        assert r.parameterDefinition(name) is not None

    res = dialog.tab_results
    res.update_results({})
    assert not res.flood_maps_btn.isEnabled() and not res.flood_gif_btn.isEnabled()
    depth = tmp_path / "flood_depth_max.tif"
    depth.write_bytes(b"x")
    summary = tmp_path / "inundation_summary.json"
    summary.write_text('{"method": "hand", "grid": "fabdem 30 m", "flooded_km2": 2.5, '
                       '"max_depth_m": 1.8, "reaches": 10}')
    res.update_results({"flood_depth_max": str(depth), "summary_json": str(summary)})
    assert res.flood_maps_btn.isEnabled() and not res.flood_gif_btn.isEnabled()
    assert "2.50 km² under water" in res.flood_hint.text()
    summary.write_text('{"method": "2d", "grid": "fabdem 30 m (2D)", "flooded_km2": 1.5, '
                       '"max_depth_m": 3.1, "max_speed_m_s": 2.4, '
                       '"water_against_edge": [{"lat": 27.6, "lon": 85.3, "depth_m": 0.8}]}')
    res.update_results({"flood_depth_max": str(depth), "summary_json": str(summary)})
    text = res.flood_hint.text()
    assert "2D flood simulation" in text and "2.4 m/s" in text and "edge of the area" in text


def test_sfincs_settings_roundtrip_and_disclosure(dialog):
    tab = dialog.tab_routing
    tab.apply_config(Config(INUNDATION_MAP=True, INUNDATION_METHOD="2d"))
    assert tab.sfincs_path.isHidden() and tab.sfincs_cell.isHidden()     # only for SFINCS
    tab.apply_config(Config(INUNDATION_MAP=True, INUNDATION_METHOD="sfincs",
                            SFINCS_PATH="/opt/sfincs/bin/sfincs", SFINCS_CELL_SIZE_M=40.0))
    assert not tab.sfincs_path.isHidden() and not tab.sfincs_cell.isHidden()
    cfg = Config()
    tab.write_to_config(cfg)
    assert cfg.INUNDATION_METHOD == "sfincs"
    assert cfg.SFINCS_PATH == "/opt/sfincs/bin/sfincs" and cfg.SFINCS_CELL_SIZE_M == 40.0
    tab.sfincs_cell.setValue(0.0)                                          # "2 map cells"
    tab.sfincs_path.setFilePath("")
    tab.write_to_config(cfg)
    assert cfg.SFINCS_CELL_SIZE_M is None and cfg.SFINCS_PATH is None
    tab.flood_method.setCurrentIndex(tab.flood_method.findData("hand"))
    assert tab.sfincs_path.isHidden()
