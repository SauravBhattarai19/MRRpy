# -*- coding: utf-8 -*-
"""
sfincs_install.py — get the SFINCS program for ``INUNDATION_METHOD: sfincs``
with one command (``MRRpy install-sfincs`` or ``MRRpy.install_sfincs()``).

The licences decide how:

* SFINCS's **source code** is free software (GNU GPL-3.0, Deltares,
  https://github.com/Deltares/SFINCS).  Anyone may download it and compile
  their own copy, so on Linux and macOS MRRpy builds SFINCS from the official
  source on the user's own computer: with the computer's compilers when they
  are there, else with compilers from conda-forge in a private folder (no
  administrator rights needed).  A copy of the licence is kept beside it.
* Deltares's **ready-made programs** (Windows, Docker) come under the Deltares
  SFINCS Freeware licence: each user accepts it when downloading them from
  https://download.deltares.nl/sfincs, and they may not be passed on.  MRRpy
  therefore never downloads or ships them; on Windows it opens that page, and
  ``install_sfincs(program=...)`` then checks and remembers the program the
  user downloaded.

Nothing of SFINCS is part of MRRpy.  The program found is remembered in
``sfincs.json`` in MRRpy's folder (see ``mrrpy_home``), which ``find_sfincs``
reads, so ``SFINCS_PATH`` is not needed afterwards.
"""

import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request

SFINCS_VERSION = "v2.5.0_Hautacam_release"    # the release MRRpy was tested with
SOURCE_URL = "https://github.com/Deltares/SFINCS/archive/refs/tags/{tag}.tar.gz"
LATEST_URL = "https://api.github.com/repos/Deltares/SFINCS/releases/latest"
PORTAL = "https://download.deltares.nl/sfincs"
CONDA_PACKAGES = ("gfortran", "gcc", "make", "autoconf", "automake", "libtool", "m4",
                  "pkg-config", "libnetcdf")
FCFLAGS_CPU = "-fopenmp -O3 -fallow-argument-mismatch -w"


# ── Where MRRpy keeps it ─────────────────────────────────────────────────────
def mrrpy_home():
    """MRRpy's own folder for programs and settings (``MRRPY_HOME`` overrides)."""
    if os.environ.get("MRRPY_HOME"):
        return os.path.expanduser(os.environ["MRRPY_HOME"])
    home = os.path.expanduser("~")
    if sys.platform.startswith("win"):
        base = os.environ.get("LOCALAPPDATA") or os.path.join(home, "AppData", "Local")
    elif sys.platform == "darwin":
        base = os.path.join(home, "Library", "Application Support")
    else:
        base = os.environ.get("XDG_DATA_HOME") or os.path.join(home, ".local", "share")
    return os.path.join(base, "MRRpy")


def build_folder(folder=None):
    """Where SFINCS is built and kept: *folder*, else 'sfincs' in MRRpy's
    folder.  The build tools fail on a path with a space (macOS's 'Application
    Support'), so then ~/.mrrpy/sfincs is used instead."""
    if folder:
        root = os.path.abspath(os.path.expanduser(folder))
    else:
        root = os.path.join(mrrpy_home(), "sfincs")
        if any(ch.isspace() for ch in root):
            root = os.path.join(os.path.expanduser("~"), ".mrrpy", "sfincs")
    if any(ch.isspace() for ch in root):
        raise RuntimeError(f"SFINCS cannot be built in a folder whose path has a space ({root}): "
                           "its build tools do not allow it. Choose another folder with --folder.")
    return root


def _registry():
    return os.path.join(mrrpy_home(), "sfincs.json")


def registered():
    """What ``install_sfincs`` remembered ({'path', 'version', 'gpu', 'licence',
    ...}), or None."""
    try:
        with open(_registry()) as fh:
            info = json.load(fh)
    except (OSError, ValueError):
        return None
    p = info.get("path")
    return info if p and os.path.isfile(p) and os.access(p, os.X_OK) else None


def _remember(**info):
    os.makedirs(mrrpy_home(), exist_ok=True)
    info["saved"] = time.strftime("%Y-%m-%d %H:%M")
    with open(_registry(), "w") as fh:
        json.dump(info, fh, indent=2)


# ── Small helpers ────────────────────────────────────────────────────────────
def _run(cmd, log_path, env=None, cwd=None, what=""):
    with open(log_path, "a") as fh:
        fh.write(f"\n$ {' '.join(cmd)}\n")
        fh.flush()
        code = subprocess.call(cmd, stdout=fh, stderr=subprocess.STDOUT, env=env, cwd=cwd)
    if code != 0:
        with open(log_path, errors="replace") as fh:
            tail = fh.read().splitlines()[-25:]
        raise RuntimeError(f"Building SFINCS failed while {what} (exit code {code}). "
                           f"The last lines of {log_path}:\n    " + "\n    ".join(tail))


def _download_failed(what, exc):
    """A plain RuntimeError for a download that did not work."""
    import urllib.error
    if isinstance(exc, urllib.error.HTTPError) and exc.code == 404:
        return RuntimeError(f"{what}: GitHub has no such file (404). Check the SFINCS release "
                            "name (--version) at https://github.com/Deltares/SFINCS/releases.")
    reason = getattr(exc, "reason", None) or exc
    return RuntimeError(f"{what}: {reason}. Check the internet connection (or the proxy "
                        "settings) and run MRRpy install-sfincs again.")


def _latest_tag():
    req = urllib.request.Request(LATEST_URL, headers={"User-Agent": "MRRpy"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)["tag_name"]
    except (OSError, ValueError, KeyError) as exc:
        raise _download_failed("Could not ask GitHub for the newest SFINCS release", exc) from exc


def _safe_member(m):
    """Plain files, folders and links that stay inside the archive's folder."""
    name = m.name.replace("\\", "/")
    if name.startswith("/") or ".." in name.split("/"):
        return False
    if m.issym():                                     # a link may only point inside too
        link = m.linkname.replace("\\", "/")
        target = os.path.normpath(os.path.join(os.path.dirname(name), link)).replace("\\", "/")
        return not link.startswith("/") and target != ".." and not target.startswith("../")
    return m.isfile() or m.isdir()


def _download_source(tag, dest, log):
    url = SOURCE_URL.format(tag=tag)
    log(f"  Downloading the SFINCS source code ({tag}) from GitHub ...")
    tgz = os.path.join(dest, "source.tar.gz")
    req = urllib.request.Request(url, headers={"User-Agent": "MRRpy"})
    try:
        with urllib.request.urlopen(req, timeout=600) as r, open(tgz, "wb") as fh:
            shutil.copyfileobj(r, fh)
    except OSError as exc:
        raise _download_failed(f"Could not download the SFINCS source code ({url})", exc) from exc
    try:
        t = tarfile.open(tgz)
    except tarfile.TarError as exc:
        raise RuntimeError(f"The SFINCS source code download is not a readable archive ({exc}); "
                           "run MRRpy install-sfincs again.") from exc
    with t:
        top = os.path.commonpath([m.name for m in t.getmembers()])
        for m in t.getmembers():                      # only plain files and folders inside
            if not _safe_member(m):
                raise RuntimeError(f"Unexpected entry in the SFINCS source archive: {m.name}")
        try:
            t.extractall(dest, filter="data")
        except TypeError:                             # Python < 3.12 without filters
            t.extractall(dest)
    os.remove(tgz)
    return os.path.join(dest, top)


def _conda():
    for name in ("micromamba", "mamba", "conda"):
        p = shutil.which(name)
        if p:
            return p
    p = os.environ.get("CONDA_EXE") or os.environ.get("MAMBA_EXE")
    return p if p and os.path.isfile(p) else None


def _missing_tools(need=("gfortran", "gcc", "make", "autoreconf", "pkg-config")):
    """The build tools of *need* this computer lacks (and 'NetCDF' when
    pkg-config does not find the NetCDF library)."""
    missing = [t for t in need if shutil.which(t) is None]
    if shutil.which("pkg-config") and subprocess.call(["pkg-config", "--exists", "netcdf"]) != 0:
        missing.append("NetCDF")
    return missing


def _system_tools_ok():
    return not _missing_tools()


_INSTALL_TOOLS = (
    "    Ubuntu/Debian:  sudo apt install gfortran gcc make autoconf automake libtool "
    "pkg-config libnetcdf-dev\n"
    "    Fedora:         sudo dnf install gcc-gfortran make autoconf automake libtool "
    "pkgconf netcdf-devel\n"
    "    macOS:          brew install gcc make autoconf automake libtool pkg-config netcdf\n")


def _toolchain_help():
    return ("SFINCS is built from its source code with a Fortran compiler and the NetCDF "
            "library. Either install conda or micromamba (no administrator rights needed; "
            "MRRpy then fetches the compilers itself), or install the tools, e.g.:\n"
            + _INSTALL_TOOLS + "and run MRRpy install-sfincs again.")


def _gpu_compiler():
    """(nvfortran path, compute capability e.g. '89') or (None, reason)."""
    nvf = shutil.which("nvfortran")
    if nvf is None and os.environ.get("NVHPC"):
        cand = os.path.join(os.environ["NVHPC"], "compilers", "bin", "nvfortran")
        nvf = cand if os.path.isfile(cand) else None
    if nvf is None:
        return None, ("the graphics-card build needs NVIDIA's HPC compilers (nvfortran, free "
                      "from https://developer.nvidia.com/hpc-sdk): install them, put nvfortran "
                      "on the PATH and run MRRpy install-sfincs --gpu again")
    try:
        cap = subprocess.run(["nvidia-smi", "--query-gpu=compute_cap", "--format=csv,noheader"],
                             capture_output=True, text=True, timeout=30).stdout.split()[0]
        return nvf, cap.replace(".", "")
    except (OSError, IndexError, subprocess.SubprocessError):
        return None, "no NVIDIA graphics card was found (nvidia-smi)"


# ── Checking a program ───────────────────────────────────────────────────────
def check_program(exe, log=print):
    """Run *exe* on a tiny flooded square: True when it works (raises with the
    reason when not)."""
    import numpy as np
    from affine import Affine
    from .sfincs import SfincsGrid, run_program, write_model

    class _Square:                                    # 8 × 8 cells of 10 m, flat
        shape, dx = (8, 8), 10.0
        transform = Affine(10.0, 0, 0.0, 0, -10.0, 80.0)
        inside = np.ones((8, 8), bool)
        z = np.zeros((8, 8))
        n = np.full((8, 8), 0.03)
        outflow = []
    with tempfile.TemporaryDirectory(prefix="mrrpy_sfincs_check_") as d:
        sg = SfincsGrid(_Square(), 2)
        write_model(d, sg, 600.0, 300.0, np.array([[40.0, 40.0]]), np.array([0.0, 600.0]),
                    np.array([[1.0], [1.0]]), zsini=-1.0)
        run_program(exe, d, log=lambda _m: None)
        import netCDF4
        with netCDF4.Dataset(os.path.join(d, "sfincs_map.nc")) as nc:
            zs = np.ma.filled(nc["zsmax"][0], np.nan)
        stored = float(np.nansum(np.maximum(zs, 0.0))) * 400.0
    if not 400.0 < stored < 800.0:                    # 600 m³ went in, none can leave
        raise RuntimeError(f"SFINCS ran but its test held {stored:.0f} m³ of the 600 m³ put in.")
    return True


# ── Installing ───────────────────────────────────────────────────────────────
def install_sfincs(program=None, gpu=False, version=SFINCS_VERSION, folder=None, jobs=None,
                   log=print):
    """Get SFINCS ready for ``INUNDATION_METHOD: sfincs``; returns the program's path.

    program  a SFINCS program you already have (e.g. downloaded from Deltares
             for Windows, or your own build): MRRpy checks it and remembers it.
    gpu      build the graphics-card version (needs NVIDIA's nvfortran).
    version  the SFINCS release to build ('latest' for the newest); by default
             the one MRRpy was tested with.
    folder   where to build and keep it (default: build_folder(), in MRRpy's folder).
    """
    if program:
        from .sfincs import find_sfincs, program_info
        exe = find_sfincs(program)
        if exe is None:
            raise FileNotFoundError(f"No SFINCS program at {program}.")
        log(f"  Checking {exe} ...")
        check_program(exe, log=log)
        info = program_info(exe)
        _remember(path=exe, version="unknown", gpu=info["gpu"], built_by="you",
                  licence="as downloaded (a Deltares program: the Deltares SFINCS Freeware "
                          f"licence, {PORTAL})")
        log(f"  SFINCS works and is remembered: {exe}")
        return exe

    if sys.platform.startswith("win"):
        msg = ("On Windows, SFINCS comes ready-made from Deltares: download it from "
               f"{PORTAL} (you accept Deltares's free licence there), unpack it, then run\n"
               "    MRRpy install-sfincs --program C:\\path\\to\\sfincs.exe")
        try:
            import webbrowser
            webbrowser.open(PORTAL)
        except Exception:
            pass
        raise RuntimeError(msg)

    if gpu:
        nvf, cap = _gpu_compiler()
        if nvf is None:
            raise RuntimeError(f"Cannot build SFINCS for the graphics card: {cap}.")
        missing = _missing_tools(("make", "autoreconf", "pkg-config"))
        if missing:                                   # nvfortran builds with this computer's tools
            raise RuntimeError("Cannot build SFINCS for the graphics card: besides nvfortran it "
                               f"needs build tools this computer lacks ({', '.join(missing)}). "
                               "Install them, e.g.:\n" + _INSTALL_TOOLS
                               + "and run MRRpy install-sfincs --gpu again.")
    tag = _latest_tag() if version == "latest" else version
    root = build_folder(folder)
    kind = "gpu" if gpu else "cpu"
    prefix = os.path.join(root, f"{tag}-{kind}")
    os.makedirs(root, exist_ok=True)
    build_log = os.path.join(root, f"build-{tag}-{kind}.log")
    open(build_log, "w").close()
    jobs = int(jobs or min(os.cpu_count() or 2, 16))

    env = dict(os.environ)
    toolchain = "this computer's compilers"
    if not gpu and not _system_tools_ok():
        conda = _conda()
        if conda is None:
            raise RuntimeError(_toolchain_help())
        tools = os.path.join(root, "toolchain")
        if not os.path.exists(os.path.join(tools, "bin", "gfortran")):
            log("  Fetching a Fortran compiler and NetCDF from conda-forge (once, a few minutes) ...")
            _run([conda, "create", "-y", "-q", "-p", tools, "-c", "conda-forge",
                  "--override-channels", *CONDA_PACKAGES], build_log, what="fetching the compilers")
        lib = os.path.join(tools, "lib")
        env.update(PATH=os.path.join(tools, "bin") + os.pathsep + env.get("PATH", ""),
                   PKG_CONFIG_PATH=os.path.join(lib, "pkgconfig"),
                   CPPFLAGS=f"-I{os.path.join(tools, 'include')}",
                   LDFLAGS=f"-L{lib} -Wl,-rpath,{lib}")
        toolchain = f"compilers from conda-forge in {tools}"

    with tempfile.TemporaryDirectory(prefix="sfincs_build_", dir=root) as tmp:
        src = os.path.join(_download_source(tag, tmp, log), "source")
        log(f"  Building SFINCS {tag} for the {'graphics card' if gpu else 'processor'} with "
            f"{toolchain} ({jobs} jobs; the details go to {build_log}) ...")
        _run(["autoreconf", "-vif"], build_log, env=env, cwd=src, what="preparing the build")
        if gpu:
            lib = os.path.join(os.path.dirname(os.path.dirname(nvf)), "lib")
            env["PATH"] = os.path.dirname(nvf) + os.pathsep + env.get("PATH", "")
            acc = f"-acc -gpu=cc{cap}"
            conf = ["./configure", "FC=nvfortran", "CC=nvc",
                    f"FCFLAGS=-fast -O3 {acc} -DSIZEOF_PTRDIFF_T=999", "FFLAGS=-fast -O3",
                    "CFLAGS=-O2", f"LDFLAGS={acc} -Wl,-rpath,{lib}", "--disable-openmp"]
            make_extra = ['sfincs_LDFLAGS=']
        else:
            conf = ["./configure", "FC=gfortran", "CC=gcc", f"FCFLAGS={FCFLAGS_CPU}",
                    f"FFLAGS={FCFLAGS_CPU}", "--disable-openacc"]
            make_extra = []
        _run(conf + ["--disable-shared", f"--prefix={prefix}"], build_log, env=env, cwd=src,
             what="configuring")
        try:                     # in parallel, then one file at a time for what needs an order
            _run(["make", f"-j{jobs}", *make_extra], build_log, env=env, cwd=src, what="compiling")
        except RuntimeError:
            _run(["make", *make_extra], build_log, env=env, cwd=src, what="compiling")
        _run(["make", "install", *make_extra], build_log, env=env, cwd=src, what="installing")
        lic = os.path.join(os.path.dirname(src), "LICENSE")
        if os.path.exists(lic):
            shutil.copy2(lic, os.path.join(prefix, "LICENSE-SFINCS-GPL-3.0.txt"))
    exe = os.path.join(prefix, "bin", "sfincs")
    log("  Checking the new program on a small test ...")
    check_program(exe, log=log)
    _remember(path=exe, version=tag, gpu=bool(gpu), built_by="MRRpy install-sfincs",
              toolchain=toolchain, source=SOURCE_URL.format(tag=tag),
              licence="GNU GPL-3.0 (built from the SFINCS source code; "
                      f"{os.path.join(prefix, 'LICENSE-SFINCS-GPL-3.0.txt')})")
    log(f"  SFINCS {tag} is ready: {exe}\n"
        "  MRRpy finds it by itself; choose INUNDATION_METHOD: sfincs.")
    return exe


def status():
    """One line per fact about the SFINCS MRRpy would use."""
    from .sfincs import find_sfincs, program_info
    exe = find_sfincs()
    if exe is None:
        return ["SFINCS: not found. Get it with:  MRRpy install-sfincs"]
    info, reg = program_info(exe), registered()
    lines = [f"SFINCS: {exe}"]
    gpu = info["gpu"]
    if reg and reg.get("path") == exe:
        lines.append(f"  version {reg.get('version')}, {reg.get('built_by')}; licence: "
                     f"{reg.get('licence')}")
        if gpu is None:                    # no ldd (macOS, Windows): as it was built or checked
            gpu = reg.get("gpu")
    if gpu is not None:
        lines.append(f"  built for the {'graphics card' if gpu else 'processor'}")
    return lines

