# -*- coding: utf-8 -*-
"""
tab_precip.py
=============
Tab 2 — Precipitation Engine.

Methods
-------
  uniform         constant intensity + duration
  thiessen        Voronoi nearest-gauge weighting (CSV gauges)
  idw             Inverse Distance Weighting (CSV gauges)
  imerg_thiessen  NASA GPM IMERG V07 from GEE, Thiessen weighting
  imerg_idw       same IMERG source, IDW weighting
  openmeteo_thiessen  Open-Meteo weather-model rain (forecast or past), Thiessen
  openmeteo_idw       same Open-Meteo source, IDW weighting
  gridded         your own rain maps: NetCDF file(s) or a stack of GeoTIFFs;
                  each cell takes the rain of the pixel(s) it lies in

The IMERG / Open-Meteo event window is derived from the "Event start (UTC)" in
the event section of this tab plus the simulation duration on the Routing tab,
so their panels here only carry the source/weighting/download knobs.
"""

from qgis.PyQt.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QFormLayout, QGroupBox, QComboBox,
    QDoubleSpinBox, QLabel, QCheckBox, QPushButton, QFileDialog,
    QLineEdit, QDateTimeEdit, QSpinBox,
)
from qgis.PyQt.QtCore import QDateTime
from qgis.gui import QgsFileWidget


class TabPrecip(QWidget):
    """Precipitation engine configuration tab."""

    _METHODS = ["uniform", "thiessen", "idw", "imerg_thiessen", "imerg_idw",
                "openmeteo_thiessen", "openmeteo_idw", "gridded"]
    _METHOD_LABELS = [
        "Uniform (constant rate)",
        "Thiessen polygons (gauge CSV)",
        "Inverse Distance Weighting — IDW (gauge CSV)",
        "IMERG V07 satellite — Thiessen (Earth Engine)",
        "IMERG V07 satellite — IDW (Earth Engine)",
        "Open-Meteo weather models, forecast or past — Thiessen (internet)",
        "Open-Meteo weather models, forecast or past — IDW (internet)",
        "Rain maps — your own NetCDF or GeoTIFF files",
    ]
    # Same order as Config's PRECIP_GRID_UNITS / PRECIP_GRID_TIME_STAMP choices.
    _GRID_UNITS = ["auto", "mm", "mm/h", "mm/day", "mm/s", "m", "in", "in/h"]
    _GRID_UNIT_LABELS = [
        "auto — the unit written in the file",
        "mm — the depth that fell in each time step",
        "mm/h — a rain rate",
        "mm/day — a rain rate",
        "mm/s — a rain rate (the same as kg m-2 s-1)",
        "m — the depth that fell in each time step, in metres",
        "in — the depth that fell in each time step, in inches",
        "in/h — a rain rate in inches per hour",
    ]
    _GRID_STAMPS = ["auto", "end", "start"]
    _GRID_STAMP_LABELS = [
        "auto — the file's time bounds, else the end of the step",
        "end — each time is the end of its step",
        "start — each time is the start of its step",
    ]
    _OM_SOURCES = ["auto", "forecast", "historical", "historical_forecast", "single_run"]
    _OM_SOURCE_LABELS = [
        "Automatic from the event date",
        "Forecast (last 3 months … 16 days ahead)",
        "Historical archive (ERA5 …, 1940 → a few days ago)",
        "Historical forecasts (archived model runs, ~2021 →)",
        "One model run as issued (forecast hindcast, 2024 →)",
    ]

    def __init__(self, parent=None):
        super().__init__(parent)
        self._ext_gee_project = False   # set by the dialog from the other tabs
        self._ext_gee_event = False
        self._om = {}                   # Open-Meteo widgets, per method
        self._build_ui()

    # ── UI construction ───────────────────────────────────────────────────────

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)

        # ── Method selector ───────────────────────────────────────────────────
        grp_method = QGroupBox("Precipitation Method")
        form_method = QFormLayout(grp_method)

        self.method_combo = QComboBox()
        self.method_combo.addItems(self._METHOD_LABELS)
        self.method_combo.currentIndexChanged.connect(self._on_method_changed)
        form_method.addRow("Method:", self.method_combo)

        self.exclude_outside = QCheckBox(
            "Exclude gauge/pixel centroids that fall outside the watershed"
        )
        self.exclude_outside.setToolTip(
            "False (default): keep all stations; boundary cells use the nearest\n"
            "outside station.  True: drop outside stations entirely."
        )
        form_method.addRow(self.exclude_outside)

        root.addWidget(grp_method)

        # ── Stacked panel (one per method) ────────────────────────────────────
        # One panel per method (same order as _METHODS); only the selected one
        # is shown, so the tab doesn't reserve space for the largest panel.
        self._panels = [
            self._build_uniform_panel(),
            self._build_gauge_panel("thiessen"),
            self._build_gauge_panel("idw"),
            self._build_imerg_panel("imerg_thiessen"),
            self._build_imerg_panel("imerg_idw"),
            self._build_openmeteo_panel("openmeteo_thiessen"),
            self._build_openmeteo_panel("openmeteo_idw"),
            self._build_gridded_panel(),
        ]
        for w in self._panels:
            root.addWidget(w)

        # ── Rain / snow partition (applies to every method) ───────────────────
        root.addWidget(self._build_snow_group())

        # ── Earth Engine (satellite data) ─────────────────────────────────────
        root.addWidget(self._build_ee_group())
        root.addStretch()
        self._on_method_changed(self.method_combo.currentIndex())

    def _build_ee_group(self):
        """Earth Engine account + event window.

        Only IMERG rainfall (and SERVES soil moisture on the Runoff tab) need
        these; a gauge-only run can leave them blank.  This is the canonical home
        for GEE_PROJECT / EVENT_START_UTC / IMERG_UTC_OFFSET_HOURS — the Runoff
        tab shows a mirror of just the project id.
        """
        grp = self._grp_ee = QGroupBox("Earth Engine")
        form = self._ee_form = QFormLayout(grp)

        self.gee_project = QLineEdit()
        self.gee_project.setPlaceholderText(
            "ee-yourusername  (or leave blank to use the GEE_PROJECT env var)")
        self.gee_project.setToolTip(
            "Google Earth Engine cloud project ID.\n"
            "Required for IMERG rainfall, SERVES deficit, gridded Ksat, and\n"
            "LULC/LCZ downloads.  Authenticate GEE once in the QGIS Python\n"
            "console (import ee; ee.Authenticate()) or place a key.json beside\n"
            "the plugin's serves_gee.py.  Not needed for DEM preprocessing or\n"
            "gauge-based rainfall."
        )
        form.addRow("GEE project:", self.gee_project)

        self.use_event = QCheckBox("Set an event start date (UTC)")
        self.use_event.setToolTip(
            "Required for IMERG rainfall and SERVES soil-moisture deficit.\n"
            "The IMERG download window and the SERVES antecedent-moisture date\n"
            "are both derived from this single timestamp."
        )
        self.use_event.toggled.connect(self._on_use_event_toggled)
        form.addRow(self.use_event)

        self.event_dt = QDateTimeEdit()
        self.event_dt.setDisplayFormat("yyyy-MM-dd HH:mm")
        self.event_dt.setCalendarPopup(True)
        self.event_dt.setDateTime(QDateTime.currentDateTimeUtc())
        self.event_dt.setEnabled(False)
        form.addRow("Event start (UTC):", self.event_dt)

        self.utc_offset = QDoubleSpinBox()
        self.utc_offset.setRange(-12.0, 14.0)
        self.utc_offset.setDecimals(2)
        self.utc_offset.setValue(5.75)   # Nepal Standard Time (UTC+5:45)
        self.utc_offset.setSuffix(" h")
        self.utc_offset.setToolTip(
            "UTC offset for local-time conversion of the IMERG window.\n"
            "Nepal Standard Time = UTC + 5:45 → 5.75.  Use 0 to work in UTC."
        )
        form.addRow("UTC offset:", self.utc_offset)

        return grp

    def _on_use_event_toggled(self, on):
        self.event_dt.setEnabled(on)

    def set_external_gee_needs(self, project: bool, event: bool):
        """Other tabs' Earth Engine needs (runoff / Manning sources)."""
        self._ext_gee_project, self._ext_gee_event = project, event
        self._apply_ee_disclosure()

    def _apply_ee_disclosure(self):
        """Show the Earth Engine fields only when a selected option uses them.

        Open-Meteo needs the event date but no Earth Engine project, so the
        group is retitled and the project row hidden when only the date matters.
        """
        method = self.get_method()
        imerg = method.startswith("imerg")
        need_project = imerg or self._ext_gee_project
        need_event = imerg or method.startswith("openmeteo") or self._ext_gee_event
        # Gridded rain may start at a chosen time, or at the first map (no date).
        optional_event = method == "gridded" and not need_event
        self._grp_ee.setVisible(need_project or need_event or optional_event)
        self._grp_ee.setTitle("Earth Engine" if need_project else "Event")
        # When a date is needed it is simply required — no opt-in checkbox.
        if need_event:
            self.use_event.setChecked(True)
        self.use_event.setText("Start the run at a chosen time (else at the first rain map)"
                               if optional_event else "Set an event start date (UTC)")
        self.use_event.setVisible(optional_event)
        for w, on in ((self.gee_project, need_project),
                      (self.event_dt, need_event or optional_event),
                      (self.utc_offset, imerg)):
            w.setVisible(on)
            lbl = self._ee_form.labelForField(w)
            if lbl is not None:
                lbl.setVisible(on)

    def _build_snow_group(self):
        """Optional rain/snow elevation partition (RAIN_SNOW_ELEV_LOW/HIGH).

        Above the freezing level precipitation falls as snow and does not run
        off during the event.  The rain fraction ramps linearly from 1 at the
        low elevation to 0 at the high one; equal values give a hard cutoff.
        """
        grp = QGroupBox("Rain / Snow Partition by Elevation  (optional)")
        form = QFormLayout(grp)

        self.snow_partition = QCheckBox("Treat high-elevation precipitation as snow (no event runoff)")
        self.snow_partition.setToolTip(
            "Scales precipitation per cell by a rain fraction that ramps from 1\n"
            "(at or below the rain elevation) to 0 (at or above the snow elevation).\n"
            "Set both elevations equal for a single hard freezing level.")
        self.snow_partition.toggled.connect(self._on_snow_toggled)
        form.addRow(self.snow_partition)

        self.snow_low = QDoubleSpinBox()
        self.snow_low.setRange(-500.0, 9000.0); self.snow_low.setDecimals(0)
        self.snow_low.setValue(3000.0); self.snow_low.setSuffix(" m")
        self.snow_low.setToolTip("All precipitation is rain at or below this elevation.")
        form.addRow("All rain below:", self.snow_low)

        self.snow_high = QDoubleSpinBox()
        self.snow_high.setRange(-500.0, 9000.0); self.snow_high.setDecimals(0)
        self.snow_high.setValue(4000.0); self.snow_high.setSuffix(" m")
        self.snow_high.setToolTip("All precipitation is snow (excluded) at or above this elevation.")
        form.addRow("All snow above:", self.snow_high)

        self._snow_form = form
        self._on_snow_toggled(False)
        return grp

    def _on_snow_toggled(self, on):
        for w in (self.snow_low, self.snow_high):
            w.setVisible(on)
            lbl = self._snow_form.labelForField(w)
            if lbl is not None:
                lbl.setVisible(on)

    def _build_uniform_panel(self):
        w = QGroupBox("Uniform Rainfall Parameters")
        form = QFormLayout(w)

        self.intensity_spin = QDoubleSpinBox()
        self.intensity_spin.setRange(0.0, 9999.0)
        self.intensity_spin.setDecimals(2)
        self.intensity_spin.setValue(20.0)
        self.intensity_spin.setSuffix(" mm/hr")
        form.addRow("Rainfall intensity:", self.intensity_spin)

        self.duration_spin = QDoubleSpinBox()
        self.duration_spin.setRange(0.0, 9999.0)
        self.duration_spin.setDecimals(2)
        self.duration_spin.setValue(3.0)
        self.duration_spin.setSuffix(" hours")
        form.addRow("Rainfall duration:", self.duration_spin)

        return w

    def _build_gauge_panel(self, method):
        w = QGroupBox("Gauge-Based Rainfall Parameters")
        form = QFormLayout(w)

        gauge_file = QgsFileWidget()
        gauge_file.setStorageMode(QgsFileWidget.GetFile)
        gauge_file.setFilter("CSV files (*.csv);;All files (*)")
        gauge_file.setDialogTitle("Select gauge metadata CSV (gauge_id, name, easting_m, northing_m)")
        form.addRow("Gauge metadata CSV:", gauge_file)

        ts_file = QgsFileWidget()
        ts_file.setStorageMode(QgsFileWidget.GetFile)
        ts_file.setFilter("CSV files (*.csv);;All files (*)")
        ts_file.setDialogTitle("Select timeseries CSV (time_s, G01, G02, …)")
        form.addRow("Timeseries CSV:", ts_file)

        power_spin = None
        if method == "idw":
            power_spin = QDoubleSpinBox()
            power_spin.setRange(0.1, 10.0)
            power_spin.setDecimals(1)
            power_spin.setValue(2.0)
            power_spin.setToolTip("IDW distance exponent p (standard: 2)")
            form.addRow("IDW power (p):", power_spin)

        if method == "thiessen":
            self._thiessen_gauge = gauge_file
            self._thiessen_ts = ts_file
        else:
            self._idw_gauge = gauge_file
            self._idw_ts = ts_file
            self._idw_power = power_spin

        return w

    def _build_imerg_panel(self, method):
        w = QGroupBox("IMERG Satellite Rainfall (NASA GPM V07 via Earth Engine)")
        form = QFormLayout(w)

        note = QLabel(
            "Downloads IMERG V07 pixels as pseudo-gauges over the watershed.\n"
            "Requires a GEE project + event start date (set in the Earth Engine\n"
            "section below).  The window is EVENT_START_UTC … +simulation-duration."
        )
        note.setWordWrap(True)
        form.addRow(note)

        force = QCheckBox("Force re-download (ignore cached IMERG CSVs)")
        form.addRow(force)

        power_spin = None
        if method == "imerg_idw":
            power_spin = QDoubleSpinBox()
            power_spin.setRange(0.1, 10.0)
            power_spin.setDecimals(1)
            power_spin.setValue(2.0)
            power_spin.setToolTip("IDW distance exponent p (standard: 2)")
            form.addRow("IDW power (p):", power_spin)

        if method == "imerg_thiessen":
            self._imerg_th_force = force
        else:
            self._imerg_idw_force = force
            self._imerg_idw_power = power_spin

        return w

    def _build_openmeteo_panel(self, method):
        w = QGroupBox("Open-Meteo Weather-Model Rainfall (forecast or past weather)")
        form = QFormLayout(w)

        note = QLabel(
            "Downloads weather-model rain (ECMWF, GFS, ICON, ERA5, …) from\n"
            "open-meteo.com — internet only, no account.  Each model cell over\n"
            "the watershed becomes a pseudo-gauge.  The window is the event start\n"
            "(set in the Event section below) … +simulation duration; a start\n"
            "today or in the next days gives the latest forecast (≤ 16 days).\n"
            "Data: Open-Meteo.com, CC BY 4.0."
        )
        note.setWordWrap(True)
        form.addRow(note)

        source = QComboBox()
        source.addItems(self._OM_SOURCE_LABELS)
        source.setToolTip(
            "Which Open-Meteo archive to read.  Automatic: the forecast API for\n"
            "events from the last 3 months on, the historical archive before.")
        form.addRow("Data source:", source)

        model = QLineEdit("best_match")
        model.setToolTip(
            "Open-Meteo model name (see open-meteo.com/en/docs).  best_match is a\n"
            "fixed rule, not a fit to observations: each hour it takes the finest-\n"
            "grid model covering the place.  Others: ecmwf_ifs, gfs_seamless,\n"
            "icon_seamless (forecast); era5, ecmwf_ifs (historical).")
        form.addRow("Weather model:", model)

        run = QLineEdit()
        run.setPlaceholderText("YYYY-MM-DD HH:MM  (blank = event start)")
        run.setToolTip(
            "Only for 'One model run': when the run was issued (UTC), e.g.\n"
            "2024-09-25 00:00.  Not after the event start; the gap is the lead time.\n"
            "Needs a specific model (e.g. ecmwf_ifs), not best_match.")
        form.addRow("Model run (UTC):", run)
        source.currentIndexChanged.connect(
            lambda i, r=run, f=form: self._show_row(f, r, self._OM_SOURCES[i] == "single_run"))
        self._show_row(form, run, False)

        minutely = QCheckBox("15-minute rain (not in the historical archive)")
        minutely.setToolTip(
            "True 15-minute model rain only in Central Europe and North America;\n"
            "elsewhere each hour is spread evenly.")
        form.addRow(minutely)

        spacing = QSpinBox()
        spacing.setRange(100, 100000)
        spacing.setSingleStep(500)
        spacing.setValue(5000)
        spacing.setSuffix(" m")
        spacing.setToolTip(
            "Distance between rain request points.  Points in the same model cell\n"
            "merge, so a spacing below the cell size samples every cell.")
        form.addRow("Sampling distance:", spacing)

        force = QCheckBox("Force re-download (e.g. for the latest forecast)")
        form.addRow(force)

        power_spin = None
        if method == "openmeteo_idw":
            power_spin = QDoubleSpinBox()
            power_spin.setRange(0.1, 10.0)
            power_spin.setDecimals(1)
            power_spin.setValue(2.0)
            power_spin.setToolTip("IDW distance exponent p (standard: 2)")
            form.addRow("IDW power (p):", power_spin)

        self._om[method] = dict(source=source, model=model, run=run, minutely=minutely,
                                spacing=spacing, force=force, power=power_spin)
        return w

    def _build_gridded_panel(self):
        """Rain maps from the user's own NetCDF file(s) or GeoTIFF stack."""
        w = QGroupBox("Rain Maps (your own NetCDF or GeoTIFF files)")
        form = self._grid_form = QFormLayout(w)

        note = QLabel(
            "Each model cell takes the rain of the rain-map pixel it lies in; a cell\n"
            "across a pixel border takes each pixel's rain by its share of the cell.\n"
            "NetCDF: one file or several (e.g. one per day).  GeoTIFF: one file per\n"
            "time step, with the date and time in each file name.")
        note.setWordWrap(True)
        form.addRow(note)

        row = QHBoxLayout()
        self.grid_files = QLineEdit()
        self.grid_files.setPlaceholderText("a file, a folder, or a pattern such as rain/*.tif")
        self.grid_files.setToolTip(
            "A NetCDF file, a folder of rain files, or a pattern such as rain/*.tif.\n"
            "Several entries are joined with ';'.")
        self.grid_files.editingFinished.connect(self._check_grid_files)
        btn_files = QPushButton("Files…")
        btn_files.setToolTip("Choose one or more NetCDF or GeoTIFF files")
        btn_files.clicked.connect(self._browse_grid_files)
        btn_folder = QPushButton("Folder…")
        btn_folder.setToolTip("Choose a folder: every NetCDF or GeoTIFF file in it is read")
        btn_folder.clicked.connect(self._browse_grid_folder)
        row.addWidget(self.grid_files, 1)
        row.addWidget(btn_files)
        row.addWidget(btn_folder)
        form.addRow("Rain files:", row)

        # What was found, in words (not by colour).
        self.grid_files_status = QLabel("")
        self.grid_files_status.setWordWrap(True)
        form.addRow(self.grid_files_status)

        self.grid_variable = QLineEdit()
        self.grid_variable.setPlaceholderText("found automatically")
        self.grid_variable.setToolTip(
            "NetCDF only: the variable that holds the rain.  Leave it empty and it is\n"
            "found (a variable marked as precipitation, or called precipitation, pr, tp,\n"
            "rain …).")
        form.addRow("Rain variable (NetCDF):", self.grid_variable)

        self.grid_units = QComboBox()
        self.grid_units.addItems(self._GRID_UNIT_LABELS)
        self.grid_units.setToolTip(
            "What the numbers in the files mean.  NetCDF files usually say it;\n"
            "GeoTIFFs rarely do, so choose it here.")
        form.addRow("Unit of the values:", self.grid_units)

        self.grid_more = QCheckBox("Show more options")
        self.grid_more.toggled.connect(self._on_grid_more)
        form.addRow(self.grid_more)

        self.grid_stamp = QComboBox()
        self.grid_stamp.addItems(self._GRID_STAMP_LABELS)
        self.grid_stamp.setToolTip(
            "Whether each map's time marks the end of its time step (as in a gauge\n"
            "table) or its start.  The run log says which was used.")
        form.addRow("Time of each map:", self.grid_stamp)

        self.grid_running = QCheckBox("Values are a running total since the first time")
        self.grid_running.setToolTip(
            "As many weather models write it: MRRpy then takes the difference between\n"
            "maps; where the total drops, a new total starts.")
        form.addRow(self.grid_running)

        self.grid_time_format = QLineEdit()
        self.grid_time_format.setPlaceholderText("found automatically")
        self.grid_time_format.setToolTip(
            "How the date is written in each file name: %Y year, %m month, %d day,\n"
            "%H hour, %M minute — e.g. %Y%m%d%H for rain_2024092706.tif.")
        form.addRow("Date pattern in the names:", self.grid_time_format)

        self.grid_crs = QLineEdit()
        self.grid_crs.setPlaceholderText("read from the files")
        self.grid_crs.setToolTip(
            "Only needed when the files do not say it, e.g. EPSG:4326 for latitude\n"
            "and longitude.")
        form.addRow("Projection of the rain grid:", self.grid_crs)

        self._on_grid_more(False)
        return w

    def _on_grid_more(self, on):
        for wdg in (self.grid_stamp, self.grid_running, self.grid_time_format, self.grid_crs):
            self._show_row(self._grid_form, wdg, on)

    def _browse_grid_files(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Choose rain files", "",
            "Rain maps (*.nc *.nc4 *.netcdf *.cdf *.tif *.tiff);;All files (*)")
        if paths:
            self.grid_files.setText("; ".join(paths))
            self._check_grid_files()

    def _browse_grid_folder(self):
        path = QFileDialog.getExistingDirectory(self, "Choose the folder of rain files")
        if path:
            self.grid_files.setText(path)
            self._check_grid_files()

    def _check_grid_files(self):
        """Say in words how many rain files the entry finds, or what is wrong."""
        text = self.grid_files.text().strip()
        if not text:
            self.grid_files_status.setText("")
            return
        try:
            from MRRpy.core.precip.gridded import find_rain_files
            files, kind = find_rain_files(text)
        except ImportError:
            self.grid_files_status.setText("")
            return
        except (ValueError, FileNotFoundError) as exc:
            self.grid_files_status.setText(f"Problem: {exc}")
            return
        name = "NetCDF" if kind == "netcdf" else "GeoTIFF"
        self.grid_files_status.setText(
            f"Found {len(files)} {name} file{'s' if len(files) != 1 else ''}.")

    @staticmethod
    def _show_row(form, widget, on):
        widget.setVisible(on)
        lbl = form.labelForField(widget)
        if lbl is not None:
            lbl.setVisible(on)

    # ── Slot ─────────────────────────────────────────────────────────────────

    def _on_method_changed(self, idx):
        for i, w in enumerate(self._panels):
            w.setVisible(i == idx)
        self._apply_ee_disclosure()
        # "Exclude outside stations" only applies to gauge/pixel-centre methods.
        self.exclude_outside.setVisible(self._METHODS[idx] not in ("uniform", "gridded"))

    # ── Public getters ────────────────────────────────────────────────────────

    def get_method(self) -> str:
        return self._METHODS[self.method_combo.currentIndex()]

    # ── Config I/O ────────────────────────────────────────────────────────────

    def apply_config(self, cfg):
        idx = self._METHODS.index(cfg.PRECIP_METHOD) if cfg.PRECIP_METHOD in self._METHODS else 0
        self.method_combo.setCurrentIndex(idx)
        self.exclude_outside.setChecked(bool(getattr(cfg, "PRECIP_EXCLUDE_OUTSIDE_STATIONS", False)))
        self.intensity_spin.setValue(cfg.RAIN_INTENSITY_MM_HR)
        self.duration_spin.setValue(cfg.RAIN_DURATION_HOURS)
        if cfg.PRECIP_GAUGE_FILE:
            self._thiessen_gauge.setFilePath(cfg.PRECIP_GAUGE_FILE)
            self._idw_gauge.setFilePath(cfg.PRECIP_GAUGE_FILE)
        if cfg.PRECIP_TIMESERIES_FILE:
            self._thiessen_ts.setFilePath(cfg.PRECIP_TIMESERIES_FILE)
            self._idw_ts.setFilePath(cfg.PRECIP_TIMESERIES_FILE)
        self._idw_power.setValue(cfg.PRECIP_IDW_POWER)
        self._imerg_idw_power.setValue(cfg.PRECIP_IDW_POWER)
        force = bool(getattr(cfg, "PRECIP_IMERG_FORCE_DOWNLOAD", False))
        self._imerg_th_force.setChecked(force)
        self._imerg_idw_force.setChecked(force)
        om_source = getattr(cfg, "OPENMETEO_SOURCE", "auto")
        for om in self._om.values():
            om["source"].setCurrentIndex(self._OM_SOURCES.index(om_source)
                                         if om_source in self._OM_SOURCES else 0)
            om["model"].setText(str(getattr(cfg, "OPENMETEO_MODEL", "best_match")))
            om["run"].setText(str(getattr(cfg, "OPENMETEO_RUN", None) or ""))
            om["minutely"].setChecked(bool(getattr(cfg, "OPENMETEO_MINUTELY_15", False)))
            om["spacing"].setValue(int(round(float(
                getattr(cfg, "OPENMETEO_POINT_SPACING_M", 5000.0)))))
            om["force"].setChecked(bool(getattr(cfg, "PRECIP_OPENMETEO_FORCE_DOWNLOAD", False)))
            if om["power"] is not None:
                om["power"].setValue(cfg.PRECIP_IDW_POWER)

        # Rain maps (gridded)
        files = getattr(cfg, "PRECIP_GRID_FILES", "") or ""
        self.grid_files.setText("; ".join(map(str, files)) if isinstance(files, (list, tuple))
                                else str(files))
        self._check_grid_files()
        self.grid_variable.setText(str(getattr(cfg, "PRECIP_GRID_VARIABLE", None) or ""))
        units = getattr(cfg, "PRECIP_GRID_UNITS", "auto")
        self.grid_units.setCurrentIndex(self._GRID_UNITS.index(units)
                                        if units in self._GRID_UNITS else 0)
        stamp = getattr(cfg, "PRECIP_GRID_TIME_STAMP", "auto")
        self.grid_stamp.setCurrentIndex(self._GRID_STAMPS.index(stamp)
                                        if stamp in self._GRID_STAMPS else 0)
        self.grid_running.setChecked(bool(getattr(cfg, "PRECIP_GRID_RUNNING_TOTAL", False)))
        self.grid_time_format.setText(str(getattr(cfg, "PRECIP_GRID_TIME_FORMAT", None) or ""))
        self.grid_crs.setText(str(getattr(cfg, "PRECIP_GRID_CRS", None) or ""))
        self.grid_more.setChecked(
            stamp != "auto" or self.grid_running.isChecked()
            or bool(self.grid_time_format.text()) or bool(self.grid_crs.text()))

        # Earth Engine + event window
        if getattr(cfg, "EVENT_START_UTC", None):
            self.use_event.setChecked(True)
            dt = QDateTime.fromString(str(cfg.EVENT_START_UTC).strip(), "yyyy-MM-dd HH:mm")
            if dt.isValid():
                self.event_dt.setDateTime(dt)
        else:
            self.use_event.setChecked(False)
        self.utc_offset.setValue(float(getattr(cfg, "IMERG_UTC_OFFSET_HOURS", 5.75)))
        if getattr(cfg, "GEE_PROJECT", None):
            self.gee_project.setText(str(cfg.GEE_PROJECT))

        # Rain/snow partition: either bound alone means a hard cutoff there
        # (the router substitutes the missing one), so mirror that here.
        lo = getattr(cfg, "RAIN_SNOW_ELEV_LOW", None)
        hi = getattr(cfg, "RAIN_SNOW_ELEV_HIGH", None)
        self.snow_partition.setChecked(lo is not None or hi is not None)
        if lo is not None or hi is not None:
            self.snow_low.setValue(float(lo if lo is not None else hi))
            self.snow_high.setValue(float(hi if hi is not None else lo))

    def write_to_config(self, cfg):
        method = self.get_method()
        cfg.PRECIP_METHOD = method
        cfg.PRECIP_EXCLUDE_OUTSIDE_STATIONS = self.exclude_outside.isChecked()
        cfg.RAIN_INTENSITY_MM_HR = self.intensity_spin.value()
        cfg.RAIN_DURATION_HOURS = self.duration_spin.value()

        # Earth Engine + event window (canonical home for these settings)
        if self.use_event.isChecked():
            cfg.EVENT_START_UTC = self.event_dt.dateTime().toString("yyyy-MM-dd HH:mm")
        else:
            cfg.EVENT_START_UTC = None
        cfg.IMERG_UTC_OFFSET_HOURS = self.utc_offset.value()
        cfg.GEE_PROJECT = self.gee_project.text().strip() or None

        if self.snow_partition.isChecked():
            cfg.RAIN_SNOW_ELEV_LOW = self.snow_low.value()
            cfg.RAIN_SNOW_ELEV_HIGH = self.snow_high.value()
        else:
            cfg.RAIN_SNOW_ELEV_LOW = None
            cfg.RAIN_SNOW_ELEV_HIGH = None

        if method == "thiessen":
            cfg.PRECIP_GAUGE_FILE = self._thiessen_gauge.filePath()
            cfg.PRECIP_TIMESERIES_FILE = self._thiessen_ts.filePath()
        elif method == "idw":
            cfg.PRECIP_GAUGE_FILE = self._idw_gauge.filePath()
            cfg.PRECIP_TIMESERIES_FILE = self._idw_ts.filePath()
            cfg.PRECIP_IDW_POWER = self._idw_power.value()
        elif method == "imerg_thiessen":
            cfg.PRECIP_IMERG_FORCE_DOWNLOAD = self._imerg_th_force.isChecked()
        elif method == "imerg_idw":
            cfg.PRECIP_IMERG_FORCE_DOWNLOAD = self._imerg_idw_force.isChecked()
            cfg.PRECIP_IDW_POWER = self._imerg_idw_power.value()
        elif method in self._om:
            om = self._om[method]
            cfg.OPENMETEO_SOURCE = self._OM_SOURCES[om["source"].currentIndex()]
            cfg.OPENMETEO_MODEL = om["model"].text().strip() or "best_match"
            cfg.OPENMETEO_RUN = om["run"].text().strip() or None
            cfg.OPENMETEO_MINUTELY_15 = om["minutely"].isChecked()
            cfg.OPENMETEO_POINT_SPACING_M = float(om["spacing"].value())
            cfg.PRECIP_OPENMETEO_FORCE_DOWNLOAD = om["force"].isChecked()
            if om["power"] is not None:
                cfg.PRECIP_IDW_POWER = om["power"].value()
        elif method == "gridded":
            cfg.PRECIP_GRID_FILES = self.grid_files.text().strip()
            cfg.PRECIP_GRID_VARIABLE = self.grid_variable.text().strip() or None
            cfg.PRECIP_GRID_UNITS = self._GRID_UNITS[self.grid_units.currentIndex()]
            cfg.PRECIP_GRID_TIME_STAMP = self._GRID_STAMPS[self.grid_stamp.currentIndex()]
            cfg.PRECIP_GRID_RUNNING_TOTAL = self.grid_running.isChecked()
            cfg.PRECIP_GRID_TIME_FORMAT = self.grid_time_format.text().strip() or None
            cfg.PRECIP_GRID_CRS = self.grid_crs.text().strip() or None
