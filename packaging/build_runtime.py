"""Build the packaged engine runtime (M9, D68).

    python packaging/build_runtime.py --out <empty folder> [--offline]

What goes in, and nothing else:
- the uv-managed CPython 3.12 this repository's environment was made from
  (python-build-standalone), copied without the parts the engine never uses
  (Tk, IDLE, the test suite, headers and import libraries);
- the locked wheels for the engine's own dependencies, from `uv.lock` with
  hashes (`uv export --no-dev`: no eval or dev group);
- the `engine`, `executor` and `tools` packages, copied into site-packages.
  The project is not an installable package (pyproject: package = false).

The host starts `python -I -m engine.api.server` from it, so the user's
site-packages and PYTHON* variables are ignored (D68).

It refuses an output folder that exists and is not empty, and it never deletes
or overwrites anything. It writes `BUILD-TRIAGE.txt`, naming the commit, the
lock file's sha256 and the Python version.
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PACKAGES = ("engine", "executor", "tools")

# Parts of the interpreter the engine never imports. Leaving them out keeps
# the installer smaller; nothing the engine needs is in them.
LEFT_OUT = {"tcl", "include", "libs", "Scripts", "test", "idlelib", "tkinter", "turtledemo",
            "__pycache__", "_tkinter.pyd", "tcl86t.dll", "tk86t.dll"}


def run(*argv, **kwargs):
    done = subprocess.run(list(argv), cwd=REPO, capture_output=True, text=True, **kwargs)
    if done.returncode != 0:
        raise SystemExit(f"{argv[0]} failed:\n{done.stdout}\n{done.stderr}")
    return done.stdout


def managed_python():
    """The uv-managed interpreter the repository's environment is based on."""
    venv_python = REPO / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python3")
    if not venv_python.exists():
        run("uv", "sync", "--locked")
    base = run(str(venv_python), "-I", "-c", "import sys; print(sys.base_prefix)").strip()
    managed = run("uv", "python", "dir").strip()
    return check_managed(Path(base), Path(managed))


def check_managed(base, managed_dir):
    """D68 ships uv's own CPython build. A Python uv did not install (a CI
    runner's hostedtoolcache one, or a person's own) is refused, never copied:
    it differs from what was tested and carries its own extras. Set
    UV_PYTHON_PREFERENCE=only-managed and run `uv sync` again."""
    real = base.resolve()
    if not real.is_relative_to(managed_dir.resolve()):
        raise SystemExit(f"{real} is not a uv-managed Python (uv keeps those in "
                         f"{managed_dir}); set UV_PYTHON_PREFERENCE=only-managed, "
                         "remove .venv and run uv sync")
    return real


def runtime_python(runtime):
    return runtime / ("python.exe" if sys.platform == "win32" else "bin/python3")


def ignore(_folder, names):
    # pip too: the runtime is never installed into after the build.
    return [name for name in names
            if name in LEFT_OUT or name == "pip" or (name.startswith("pip-") and
                                                     name.endswith(".dist-info"))]


def copy_package(name, site_packages):
    target = site_packages / name
    if target.exists():
        raise SystemExit(f"{target} already exists; refusing to overwrite it")
    shutil.copytree(REPO / name, target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))


def build(out, offline=False):
    out = Path(out)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"{out} is not empty; give an empty or new folder")
    out.parent.mkdir(parents=True, exist_ok=True)

    base = managed_python()
    # The folder is new or empty (checked above), so nothing in it is replaced.
    shutil.copytree(base, out, ignore=ignore, symlinks=True, dirs_exist_ok=True)
    python = runtime_python(out)

    with tempfile.TemporaryDirectory(prefix="triage-build-") as scratch:
        requirements = Path(scratch) / "requirements.txt"
        run("uv", "export", "--frozen", "--no-dev", "--no-emit-project",
            "--format", "requirements-txt", "--output-file", str(requirements))
        install = ["uv", "pip", "install", "--python", str(python), "--break-system-packages",
                   "--no-deps", "--require-hashes", "--requirements", str(requirements)]
        if offline:
            install.append("--offline")
        run(*install)

    site_packages = Path(run(str(python), "-I", "-c",
                             "import sysconfig; print(sysconfig.get_paths()['purelib'])").strip())
    for name in PACKAGES:
        copy_package(name, site_packages)

    version = run(str(python), "-I", "-c",
                  "import platform; print(platform.python_version())").strip()
    try:
        commit = run("git", "rev-parse", "HEAD").strip()
        if run("git", "status", "--porcelain").strip():
            commit += " (with uncommitted changes)"
    except SystemExit:
        commit = "unknown"
    # Normalized, so a CRLF checkout records the same hash as an LF one.
    lock = hashlib.sha256((REPO / "uv.lock").read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    (out / "BUILD-TRIAGE.txt").write_text(
        f"commit {commit}\nuv.lock sha256 {lock}\npython {version}\n"
        f"packages {' '.join(PACKAGES)}\n", encoding="utf-8")

    # The smoke check: the engine imports from here, isolated.
    run(str(python), "-I", "-c", "import engine.api.server, executor.undo, tools.server")
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(prog="build_runtime")
    parser.add_argument("--out", required=True, help="an empty or new folder")
    parser.add_argument("--offline", action="store_true", help="use only uv's cache")
    args = parser.parse_args(argv)
    out = build(args.out, offline=args.offline)
    print(f"built {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
