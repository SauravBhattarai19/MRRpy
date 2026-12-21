# -*- coding: utf-8 -*-
"""
Flood maps by the SFINCS program (INUNDATION_METHOD: sfincs), without the program:

* the subgrid tables, against a pixel-by-pixel reference written here from
  their definitions (van Ormondt et al. 2025) and against cases worked by hand;
* the input files MRRpy writes (cell numbering, mask, faces, settings);
* finding the program and the settings check.

The run with the program itself is in test_inundation.py (skipped where SFINCS
is not installed).
"""
import os
import stat
import sys

import numpy as np
import pytest
from affine import Affine

from MRRpy import Config
from MRRpy.core.inundation import sfincs as S

NL = S.SUBGRID_LEVELS
WIN = sys.platform.startswith("win")


@pytest.fixture(autouse=True)
def _own_mrrpy_home(tmp_path, monkeypatch):
    """No test sees (or changes) a SFINCS the developer installed."""
    monkeypatch.setenv("MRRPY_HOME", str(tmp_path / "mrrpy_home"))


def _script(path, sh, bat):
    """A small program: a shell script, or a .bat file on Windows. Returns its path."""
    if WIN:
        path += ".bat"
        with open(path, "w") as fh:
            fh.write("@echo off\r\n" + bat)
    else:
        with open(path, "w") as fh:
            fh.write("#!/bin/sh\n" + sh)
        os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)
    return path


# ── Cell tables ──────────────────────────────────────────────────────────────
def _volume(z_px, level, area):
    return float(np.sum(np.maximum(level - z_px, 0.0)) * area)


def test_cell_levels_hold_evenly_spaced_volumes():
    """The level of entry q holds volmax·q/(nl−1): checked on random cells."""
    rng = np.random.default_rng(1)
    f, NY, NX, px = 4, 3, 5, 10.0
    z = rng.normal(100, 2, (NY * f, NX * f))
    inside = np.ones_like(z, bool)
    zmin, zmax, volmax, level = S._cell_tables(z, inside, f, NY, NX, px * px, NL)
    for n in range(NY):
        for m in range(NX):
            blk = z[n * f:(n + 1) * f, m * f:(m + 1) * f]
            assert zmin[n, m] == blk.min() and zmax[n, m] == blk.max()
            assert volmax[n, m] == pytest.approx(_volume(blk, blk.max(), px * px))
            for q in range(NL):
                assert _volume(blk, level[n, m, q], px * px) == pytest.approx(
                    volmax[n, m] * q / (NL - 1), rel=1e-9, abs=1e-6)


def test_cell_tables_skip_pixels_outside():
    f = 2
    z = np.array([[1.0, 2.0], [3.0, 50.0]])
    inside = np.array([[True, True], [True, False]])
    zmin, zmax, volmax, _ = S._cell_tables(z, inside, f, 1, 1, 1.0, NL)
    assert (zmin[0, 0], zmax[0, 0]) == (1.0, 3.0)
    assert volmax[0, 0] == pytest.approx(2.0 + 1.0)


# ── Face tables ──────────────────────────────────────────────────────────────
def _face_reference(zb, nb, nl):
    """One face (along, across) from the definitions, pixel by pixel: the halves
    next to the face, zmin = the higher half minimum + HUTHRESH, zmax = the highest
    pixel, and at each level the half with less conveyance sets depth and n."""
    f = zb.shape[0]
    h = f // 2
    halves = [(zb[:f - h], nb[:f - h]), (zb[f - h:], nb[f - h:])]
    zmin = max(a.min() for a, _ in halves) + S.HUTHRESH
    zmax = max(zb.max(), zmin + 0.01)
    havg, nrep = [], []
    for q in range(nl):
        lev = zmin + (zmax - zmin) * q / (nl - 1)
        best = None
        for a, n in halves:
            d = np.maximum(lev - a, 0.0)
            k = np.mean(d ** (5 / 3) / n)
            if best is None or k < best[1]:
                best = (np.mean(d), k)
        havg.append(best[0])
        nrep.append(best[0] ** (5 / 3) / best[1] if best[1] > 0 else np.nan)
    return zmin, zmax, np.array(havg), np.array(nrep)


def test_face_tables_match_the_definitions():
    rng = np.random.default_rng(2)
    F, f = 40, 4
    zb = rng.normal(10, 1, (F, f, f))
    nb = rng.uniform(0.03, 0.15, (F, f, f))
    t = S._face_tables(zb, nb, np.ones_like(zb, bool), NL)
    for i in range(F):
        zmin, zmax, havg, nrep = _face_reference(zb[i], nb[i], NL)
        assert t["zmin"][i] == pytest.approx(zmin)
        assert t["zmax"][i] == pytest.approx(zmax)
        np.testing.assert_allclose(t["havg"][i], havg, rtol=1e-9, atol=1e-12)
        ok = np.isfinite(nrep)
        np.testing.assert_allclose(t["nrep"][i][ok], nrep[ok], rtol=1e-9)


def test_face_on_flat_ground():
    """Flat ground, one n: depth = level − ground, n = n, all wet."""
    zb = np.full((1, 4, 4), 5.0)
    t = S._face_tables(zb, np.full_like(zb, 0.04), np.ones_like(zb, bool), NL)
    lev = t["zmin"][0] + (t["zmax"][0] - t["zmin"][0]) * np.arange(NL) / (NL - 1)
    np.testing.assert_allclose(t["havg"][0], lev - 5.0, atol=1e-12)
    np.testing.assert_allclose(t["nrep"][0][1:], 0.04, rtol=1e-9)
    assert np.all(t["pwet"][0][1:] == 1.0)


def test_face_behind_a_wall_opens_at_its_crest():
    """One cell's half next to the face is all high ground: no water passes
    below the top of it."""
    zb = np.full((1, 4, 4), 1.0)
    zb[0, 2:, :] = 8.0                      # the second cell's half: a wall
    t = S._face_tables(zb, np.full_like(zb, 0.05), np.ones_like(zb, bool), NL)
    assert t["zmin"][0] == pytest.approx(8.0 + S.HUTHRESH)
    assert t["havg"][0][0] == pytest.approx(S.HUTHRESH)     # water starts to pass


def test_face_with_no_water_inside_is_closed():
    zb = np.full((1, 4, 4), 1.0)
    ib = np.ones_like(zb, bool)
    ib[0, 2:, :] = False                    # the other cell is outside the area
    t = S._face_tables(zb, np.full_like(zb, 0.05), ib, NL)
    assert t["zmin"][0] >= S.BLOCKED_Z


def test_deep_water_n_and_fit():
    """Above the highest pixel n tends to the mean n of the pixels (navg);
    ffit makes the formula SFINCS uses pass through the n at the fit level."""
    rng = np.random.default_rng(3)
    zb = rng.normal(10, 1, (1, 4, 4))
    nb = np.where(rng.random((1, 4, 4)) < 0.5, 0.03, 0.12)
    t = S._face_tables(zb, nb, np.ones_like(zb, bool), NL)
    assert t["navg"][0] == pytest.approx(nb.mean())
    d = max(t["zmax"][0] - t["zmin"][0], 0.01)
    top, navg, ff = t["nrep"][0][-1], t["navg"][0], t["ffit"][0]
    n_fit2 = navg ** 2 - (navg ** 2 - top ** 2) / (ff * d + 1.0)
    # the reference: the controlling half's n at zmax + d
    lev = t["zmax"][0] + d
    best = min((np.mean(np.maximum(lev - a, 0) ** (5 / 3) / n), np.mean(np.maximum(lev - a, 0)))
               for a, n in ((zb[0, :2], nb[0, :2]), (zb[0, 2:], nb[0, 2:])))
    n_fit = best[1] ** (5 / 3) / best[0]
    assert np.sqrt(n_fit2) == pytest.approx(n_fit, rel=1e-6)


# ── The input files ──────────────────────────────────────────────────────────
class _Box:
    """The parts of model2d.Box the SFINCS grid reads."""

    def __init__(self, ny=7, nx=9, dx=10.0):
        rng = np.random.default_rng(4)
        self.shape, self.dx = (ny, nx), dx
        self.transform = Affine(dx, 0, 500000.0, 0, -dx, 3000000.0)
        self.inside = np.ones((ny, nx), bool)
        self.inside[0, :3] = False
        self.z = 100 + rng.normal(0, 1, (ny, nx)) + np.arange(ny)[:, None] * -0.5
        self.ground = self.z.copy()
        self.n = np.full((ny, nx), 0.05)
        self.outflow = [(ny - 1, 4, "S", 0.01)]


def _read_inp(path):
    out = {}
    for line in open(path):
        k, v = line.split("=", 1)
        out[k.strip()] = v.strip()
    return out


@pytest.mark.parametrize("f", [1, 2])
def test_model_files(tmp_path, f):
    import netCDF4
    box = _Box()
    sg = S.SfincsGrid(box, f)
    assert (sg.NY, sg.NX) == (-(-7 // f), -(-9 // f))
    assert sg.y0 == pytest.approx(3000000.0 - sg.NY * f * 10.0)
    S.write_model(str(tmp_path), sg, 7200.0, 600.0, np.array([[500015.0, 2999985.0]]),
                  np.array([0.0, 7200.0]), np.array([[1.0], [2.0]]), zsini=90.0)
    ind = np.fromfile(tmp_path / "sfincs.ind", np.int32)
    assert ind[0] == ind.size - 1 and np.all(np.diff(ind[1:]) > 0)
    nm = ind[1:] - 1
    m_, n_ = nm // sg.NY, nm % sg.NY
    msk = np.fromfile(tmp_path / "sfincs.msk", np.int8)
    assert msk.size == nm.size and set(np.unique(msk)) <= {1, 3} and (msk == 3).sum() == 1
    out_n, out_m = n_[msk == 3][0], m_[msk == 3][0]
    assert out_n == 0 and out_m == 4 // f                # the outflow cell: south row
    dep = np.fromfile(tmp_path / "sfincs.dep", np.float32)
    assert dep.size == nm.size
    inp = _read_inp(tmp_path / "sfincs.inp")
    assert int(inp["mmax"]) == sg.NX and int(inp["nmax"]) == sg.NY
    assert float(inp["dx"]) == 10.0 * f and inp["btfilter"] == "-1.0"
    assert inp["tstop"] == "20000101 020000"
    if f == 1:
        assert "manningfile" in inp and "sbgfile" not in inp
        np.testing.assert_allclose(dep, sg.z[n_, m_], rtol=1e-6)
    else:
        assert inp["sbgfile"] == "sfincs_subgrid.nc" and "manningfile" not in inp
        with netCDF4.Dataset(tmp_path / "sfincs_subgrid.nc") as d:
            assert len(d.dimensions["np"]) == nm.size and len(d.dimensions["levels"]) == NL
            act = np.zeros((sg.NY, sg.NX), bool)
            act[n_, m_] = True
            pairs = int((act[:, 1:] & act[:, :-1]).sum() + (act[1:, :] & act[:-1, :]).sum())
            assert len(d.dimensions["npuv"]) == pairs
            np.testing.assert_allclose(d["z_zmin"][:], dep, rtol=1e-6)


def test_maps_and_maxima_start_after_the_spin_up(tmp_path):
    sg = S.SfincsGrid(_Box(), 2)
    S.write_model(str(tmp_path), sg, 7200.0, 600.0, np.array([[500015.0, 2999985.0]]),
                  np.array([0.0, 7200.0]), np.array([[1.0], [2.0]]), zsini=90.0, t_out=3600.0)
    inp = _read_inp(tmp_path / "sfincs.inp")
    assert float(inp["t0out"]) == 3600.0 and float(inp["dtmaxout"]) == 7200.0


@pytest.mark.parametrize("shape", [(8, 2), (2, 9), (2, 2)])
def test_a_grid_one_cell_wide_or_tall(tmp_path, shape):
    """An area at most one SFINCS cell across has faces one way only (or none)."""
    import netCDF4
    box = _Box(*shape)
    box.inside[:] = True
    box.outflow = []
    sg = S.SfincsGrid(box, 2)
    S.write_model(str(tmp_path), sg, 7200.0, 600.0, np.array([[500005.0, 2999995.0]]),
                  np.array([0.0, 7200.0]), np.array([[1.0], [1.0]]), zsini=90.0)
    with netCDF4.Dataset(tmp_path / "sfincs_subgrid.nc") as d:
        assert len(d.dimensions["npuv"]) == max(sg.NY, sg.NX) - 1


def test_where_a_river_enters_stays_a_wall():
    """A SFINCS cell holding a river's entry never lets water out, even when an
    edge pixel in it would (the 2D method keeps entries as walls too)."""
    box = _Box(ny=8, nx=10)
    box.inside[:] = True
    box.outflow = [(7, 4, "S", 0.01), (7, 8, "S", 0.01)]
    box.entry_cells = np.array([7 * 10 + 5])              # beside the first outflow pixel
    sg = S.SfincsGrid(box, 2)
    assert sg.msk[0, 2] == 1 and sg.msk[0, 4] == 3       # the entry's cell / the other one
    del box.entry_cells
    assert S.SfincsGrid(box, 2).msk[0, 2] == 3


def test_water_of_a_flow_between_two_times():
    t = np.array([0.0, 100.0, 200.0, 400.0])
    q = np.array([1.0, 3.0, 3.0, 0.0])
    assert S._inflow(t, q, 0.0, 400.0) == pytest.approx(200.0 + 300.0 + 300.0)
    assert S._inflow(t, q, 50.0, 300.0) == pytest.approx(0.5 * (2 + 3) * 50 + 300 + 0.5 * (3 + 1.5) * 100)
    assert S._inflow(t, q, 300.0, 300.0) == 0.0


def test_cells_back_to_the_map():
    box = _Box()
    sg = S.SfincsGrid(box, 2)
    coarse = np.arange(sg.NY * sg.NX, dtype=float).reshape(sg.NY, sg.NX)
    px = sg.to_pixels(coarse)
    assert px.shape == box.shape
    n_, m_ = sg.coarse_of(np.arange(box.shape[0] * box.shape[1]))
    np.testing.assert_array_equal(px.ravel(), coarse[n_, m_])
    x, y = sg.centre(n_[0], m_[0])                       # the cell over the map's top-left pixel
    assert sg.x0 <= x - 10.0 / 2 and abs(y - (3000000.0 - 10.0)) <= 10.0


def test_stored_water_from_the_tables():
    """The water SFINCS holds at given levels, read from the tables, is the water
    over the map's pixels (whole cells: above a cell's highest pixel SFINCS fills
    the whole cell, also the part of an edge cell outside the map)."""
    box = _Box(ny=8, nx=10)
    box.inside[:] = True
    sg = S.SfincsGrid(box, 2)
    tabs = S.subgrid_tables(sg.z, sg.n, sg.inside, 2, sg.px)
    sg.tabs = tabs
    ground = np.where(box.inside, box.ground, np.nan)
    zs = np.full((sg.NY, sg.NX), 101.0)
    exact = np.nansum(np.maximum(101.0 - ground, 0.0)) * 100.0
    assert S._stored(sg, zs, ground) == pytest.approx(exact, rel=0.02)


# ── The program and the settings ─────────────────────────────────────────────
def _fake_program(folder):
    """A file where the SFINCS program would be (sfincs.exe on Windows); it is
    only looked for, never started."""
    os.makedirs(folder, exist_ok=True)
    p = os.path.join(folder, "sfincs.exe" if WIN else "sfincs")
    with open(p, "w") as fh:
        fh.write("#!/bin/sh\nexit 0\n")
    os.chmod(p, os.stat(p).st_mode | stat.S_IEXEC)
    return p


def test_find_sfincs(tmp_path, monkeypatch):
    monkeypatch.delenv("SFINCS_PATH", raising=False)
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    assert S.find_sfincs() is None
    prog = _fake_program(str(tmp_path / "sf" / "bin"))
    assert S.find_sfincs(prog) == prog
    assert S.find_sfincs(str(tmp_path / "sf")) == prog            # its folder (bin inside)
    monkeypatch.setenv("SFINCS_PATH", str(tmp_path / "sf"))
    assert S.find_sfincs() == prog
    assert S.find_sfincs(str(tmp_path / "nowhere")) is None


def test_settings_check(tmp_path, monkeypatch, tiny_basin):
    monkeypatch.delenv("SFINCS_PATH", raising=False)
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    dem, outlet = tiny_basin
    base = dict(DEM_PATH=dem, OUTPUT_POINT=outlet, OUTPUT_DIR=str(tmp_path / "out"), INUNDATION_MAP=True,
                INUNDATION_DEM="model_grid")
    cfg = Config(INUNDATION_METHOD="sfincs", **base)
    with pytest.raises(ValueError, match="SFINCS program was not found"):
        cfg.validate()
    cfg = Config(INUNDATION_METHOD=2, SFINCS_PATH=_fake_program(str(tmp_path / "p")), **base)
    assert cfg.INUNDATION_METHOD == "sfincs"
    cfg.validate()
    cfg.SFINCS_CELL_SIZE_M = -5
    with pytest.raises(ValueError, match="SFINCS_CELL_SIZE_M"):
        cfg.validate()


def test_error_lines_reach_the_user(tmp_path):
    p = _script(os.path.join(str(tmp_path), "sfincs"),
                "echo 'reading sfincs.inp'\necho 'ERROR: no depth file'\nexit 3\n",
                "echo reading sfincs.inp\r\necho ERROR: no depth file\r\nexit /b 3\r\n")
    with pytest.raises(RuntimeError, match="no depth file"):
        S.run_program(p, str(tmp_path))
    assert os.path.exists(tmp_path / "sfincs_log.txt")


# ── Getting SFINCS (sfincs_install.py) ───────────────────────────────────────
from MRRpy.core.inundation import sfincs_install as SI  # noqa: E402


def test_mrrpy_home_on_each_system(monkeypatch, tmp_path):
    monkeypatch.delenv("MRRPY_HOME")
    monkeypatch.setattr(SI.sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    assert SI.mrrpy_home() == os.path.join(str(tmp_path / "Local"), "MRRpy")
    monkeypatch.setattr(SI.sys, "platform", "darwin")
    assert SI.mrrpy_home().endswith(os.path.join("Library", "Application Support", "MRRpy"))
    monkeypatch.setattr(SI.sys, "platform", "linux")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    assert SI.mrrpy_home() == os.path.join(str(tmp_path / "data"), "MRRpy")
    monkeypatch.setenv("MRRPY_HOME", str(tmp_path / "mine"))
    assert SI.mrrpy_home() == str(tmp_path / "mine")


def test_sfincs_is_built_where_the_path_has_no_space(monkeypatch, tmp_path):
    """The build tools fail on a path with a space, such as macOS's
    'Application Support': SFINCS is then built in ~/.mrrpy/sfincs."""
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))           # Windows' ~
    monkeypatch.setenv("MRRPY_HOME", str(tmp_path / "plain"))
    assert SI.build_folder() == os.path.join(str(tmp_path / "plain"), "sfincs")
    monkeypatch.setenv("MRRPY_HOME", str(tmp_path / "Application Support" / "MRRpy"))
    assert SI.build_folder() == os.path.join(str(home), ".mrrpy", "sfincs")
    assert SI.build_folder(str(tmp_path / "mine")) == str(tmp_path / "mine")
    with pytest.raises(RuntimeError, match="--folder"):
        SI.build_folder(str(tmp_path / "my builds"))


def test_a_remembered_program_is_found(tmp_path, monkeypatch):
    monkeypatch.delenv("SFINCS_PATH", raising=False)
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    assert SI.registered() is None and S.find_sfincs() is None
    prog = _fake_program(str(tmp_path / "built" / "bin"))
    SI._remember(path=prog, version="v9", gpu=False, built_by="test", licence="GPL")
    assert SI.registered()["version"] == "v9"
    assert S.find_sfincs() == prog
    monkeypatch.setattr(S, "program_info", lambda exe: {"path": exe, "gpu": None})   # no ldd
    assert SI.status()[-1] == "  built for the processor"   # as remembered, never 'unknown'
    SI._remember(path=prog, version="v9", gpu=None, built_by="test", licence="GPL")
    assert not any("built for" in line for line in SI.status())
    other = _fake_program(str(tmp_path / "other"))
    monkeypatch.setenv("SFINCS_PATH", other)            # the environment variable comes first
    assert S.find_sfincs() == other
    os.remove(prog)                                      # gone: forgotten, not an error
    monkeypatch.delenv("SFINCS_PATH")
    assert SI.registered() is None and S.find_sfincs() is None


def test_register_a_downloaded_program(tmp_path, monkeypatch):
    """--program: checked (here the check is skipped: no real SFINCS) and remembered."""
    prog = _fake_program(str(tmp_path / "dl"))
    monkeypatch.setattr(SI, "check_program", lambda exe, log=None: True)
    assert SI.install_sfincs(program=prog, log=lambda m: None) == prog
    info = SI.registered()
    assert info["path"] == prog and "Freeware" in info["licence"]
    with pytest.raises(FileNotFoundError):
        SI.install_sfincs(program=str(tmp_path / "nothing"), log=lambda m: None)


def test_windows_points_to_the_deltares_download(monkeypatch):
    """No building on Windows, and never a download of Deltares's program by
    MRRpy: the user is sent to the page where they accept its licence."""
    opened = []
    import webbrowser
    monkeypatch.setattr(webbrowser, "open", lambda url: opened.append(url))
    monkeypatch.setattr(SI.sys, "platform", "win32")
    monkeypatch.setattr(SI, "_download_source", lambda *a: pytest.fail("no download on Windows"))
    with pytest.raises(RuntimeError, match="--program"):
        SI.install_sfincs(log=lambda m: None)
    assert opened == [SI.PORTAL]


def test_no_compilers_and_no_conda_says_what_to_install(monkeypatch):
    monkeypatch.setattr(SI.sys, "platform", "linux")
    monkeypatch.setattr(SI, "_system_tools_ok", lambda: False)
    monkeypatch.setattr(SI, "_conda", lambda: None)
    with pytest.raises(RuntimeError, match="micromamba") as e:
        SI.install_sfincs(log=lambda m: None)
    assert "apt install" in str(e.value) and "brew install" in str(e.value)


def test_graphics_card_build_needs_nvfortran(monkeypatch):
    monkeypatch.setattr(SI.sys, "platform", "linux")
    monkeypatch.setattr(SI.shutil, "which", lambda name: None)
    monkeypatch.delenv("NVHPC", raising=False)
    with pytest.raises(RuntimeError, match="nvfortran"):
        SI.install_sfincs(gpu=True, log=lambda m: None)


def _tarball(path, members):
    import io
    import tarfile
    with tarfile.open(path, "w:gz") as t:
        for name, data in members:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))


class _Resp:
    def __init__(self, path):
        self.fh = open(path, "rb")

    def read(self, *a):
        return self.fh.read(*a)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.fh.close()


def test_source_download_unpacks_and_refuses_odd_archives(tmp_path, monkeypatch):
    good = str(tmp_path / "good.tar.gz")
    _tarball(good, [("SFINCS-v1/LICENSE", b"GPL"), ("SFINCS-v1/source/configure.ac", b"x")])
    monkeypatch.setattr(SI.urllib.request, "urlopen", lambda req, timeout=0: _Resp(good))
    dest = tmp_path / "d1"
    dest.mkdir()
    top = SI._download_source("v1", str(dest), lambda m: None)
    assert os.path.isfile(os.path.join(top, "source", "configure.ac"))
    bad = str(tmp_path / "bad.tar.gz")
    _tarball(bad, [("SFINCS-v1/../../evil.txt", b"no")])
    monkeypatch.setattr(SI.urllib.request, "urlopen", lambda req, timeout=0: _Resp(bad))
    dest = tmp_path / "d2"
    dest.mkdir()
    with pytest.raises(RuntimeError, match="Unexpected entry"):
        SI._download_source("v1", str(dest), lambda m: None)
    assert not (tmp_path / "evil.txt").exists()


def test_archive_links_must_stay_inside(tmp_path):
    import tarfile

    def link(name, target):
        m = tarfile.TarInfo(name)
        m.type, m.linkname = tarfile.SYMTYPE, target
        return m
    assert SI._safe_member(link("SFINCS-v1/source/lib", "../third_party/lib"))
    for target in ("/home/someone", "../../outside", "../.."):
        assert not SI._safe_member(link("SFINCS-v1/lib", target)), target
    hard = tarfile.TarInfo("SFINCS-v1/hard")
    hard.type = tarfile.LNKTYPE
    assert not SI._safe_member(hard)


def test_download_problems_are_plain_messages(tmp_path, monkeypatch, capsys):
    """No internet, a wrong release name: one plain line, no Python traceback."""
    import urllib.error
    from MRRpy.cli.main import main

    def offline(req, timeout=0):
        raise urllib.error.URLError(ConnectionRefusedError(111, "Connection refused"))
    monkeypatch.setattr(SI.urllib.request, "urlopen", offline)
    with pytest.raises(RuntimeError, match="internet connection"):
        SI._download_source("v1", str(tmp_path), lambda m: None)
    with pytest.raises(RuntimeError, match="internet connection"):
        SI._latest_tag()

    def missing(req, timeout=0):
        raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, None)
    monkeypatch.setattr(SI.urllib.request, "urlopen", missing)
    with pytest.raises(RuntimeError, match="--version"):
        SI._download_source("v0_no_such_release", str(tmp_path), lambda m: None)

    monkeypatch.setattr(SI.urllib.request, "urlopen", offline)
    monkeypatch.setattr(SI.sys, "platform", "linux")
    monkeypatch.setattr(SI, "_system_tools_ok", lambda: True)
    assert main(["install-sfincs", "--folder", str(tmp_path / "f")]) == 1
    assert "[ERROR]" in capsys.readouterr().err
    assert main(["install-sfincs", "--program", str(tmp_path / "nothing")]) == 1
    assert "No SFINCS program" in capsys.readouterr().err


def test_graphics_card_build_names_the_missing_tools(monkeypatch):
    monkeypatch.setattr(SI.sys, "platform", "linux")
    monkeypatch.setattr(SI, "_gpu_compiler", lambda: ("/opt/nvhpc/bin/nvfortran", "89"))
    monkeypatch.setattr(SI, "_missing_tools", lambda need=(): ["autoreconf", "NetCDF"])
    monkeypatch.setattr(SI, "_download_source", lambda *a: pytest.fail("checked before"))
    with pytest.raises(RuntimeError, match="autoreconf, NetCDF") as e:
        SI.install_sfincs(gpu=True, log=lambda m: None)
    assert "apt install" in str(e.value) and "--gpu" in str(e.value)


def test_cli_check(capsys, monkeypatch, tmp_path):
    from MRRpy.cli.main import main
    monkeypatch.delenv("SFINCS_PATH", raising=False)
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    assert main(["install-sfincs", "--check"]) == 1          # none found: scripts can tell
    assert "MRRpy install-sfincs" in capsys.readouterr().out
    monkeypatch.setenv("SFINCS_PATH", _fake_program(str(tmp_path / "sf")))
    assert main(["install-sfincs", "--check"]) == 0


_INSTALLED = S.find_sfincs()          # looked up before each test gets its own MRRpy folder


@pytest.mark.skipif(_INSTALLED is None,
                    reason="SFINCS is not installed (MRRpy install-sfincs, or set SFINCS_PATH)")
def test_the_installed_program_passes_the_check():
    assert SI.check_program(_INSTALLED, log=lambda m: None)


def test_skip_negative_sources_after_interpolation_before_grouping():
    t = np.array([0., 100.])
    q = np.array([[-1., 3., 1.], [3., -1., 2.]])
    times, rates = S._positive_inflows(t, q, np.array([0, 0, 1]), 2)
    np.testing.assert_array_equal(times, [0, 25, 75, 100])
    np.testing.assert_allclose(rates, [[3, 1], [2, 1.25], [2, 1.75], [3, 2]])
