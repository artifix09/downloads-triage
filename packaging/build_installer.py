"""Build the Windows installer (M9, D68, D69).

    python packaging/build_installer.py [--offline]

1. Builds a fresh engine runtime (build_runtime.py) into a new folder
   `build/installer-<time>/engine-runtime`; `build/` is ignored by git.
2. Writes `build/installer-<time>/tauri.installer.json`: the static installer
   settings (app/src-tauri/tauri.bundle.conf.json, checked by
   tests/test_installer.py) plus that runtime as the bundle's one resource.
3. Runs `pnpm tauri build --config <that file> --bundles nsis` in app/.
4. Copies the installer next to the runtime and prints its path and sha256.

It builds; it never installs or runs what it built. A release build works on
the real Downloads folder, so it is only ever run inside Windows Sandbox or a
VM (docs/briefs/M9-brief.md). It refuses a folder that already exists and
never deletes or overwrites anything.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_runtime  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
APP = REPO / "app"
HOST = APP / "src-tauri"
STATIC = HOST / "tauri.bundle.conf.json"
BUNDLE_OUT = HOST / "target" / "release" / "bundle" / "nsis"


def merged_config(runtime):
    config = json.loads(STATIC.read_text(encoding="utf-8"))
    bundle = config["bundle"]
    nsis = bundle["windows"]["nsis"]
    nsis["installerHooks"] = str((HOST / nsis["installerHooks"]).resolve())
    bundle["resources"] = {f"{runtime.resolve().as_posix()}/": "engine-runtime/"}
    return config


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(prog="build_installer")
    parser.add_argument("--offline", action="store_true", help="use only uv's cache for wheels")
    args = parser.parse_args(argv)

    stamp = REPO / "build" / time.strftime("installer-%Y%m%d-%H%M%S")
    if stamp.exists():
        raise SystemExit(f"{stamp} exists; wait a second and run again")
    stamp.mkdir(parents=True)
    runtime = build_runtime.build(stamp / "engine-runtime", offline=args.offline)

    config_path = stamp / "tauri.installer.json"
    config_path.write_text(json.dumps(merged_config(runtime), indent=2), encoding="utf-8")

    pnpm = shutil.which("pnpm")
    if pnpm is None:
        raise SystemExit("pnpm is not on PATH")
    started = time.time()
    done = subprocess.run([pnpm, "tauri", "build", "--config", str(config_path),
                           "--bundles", "nsis"], cwd=APP)
    if done.returncode != 0:
        raise SystemExit("the Tauri build failed")

    built = [p for p in BUNDLE_OUT.glob("*.exe") if p.stat().st_mtime >= started]
    if len(built) != 1:
        raise SystemExit(f"expected one new installer in {BUNDLE_OUT}, found {len(built)}")
    installer = stamp / built[0].name
    shutil.copyfile(built[0], installer)
    print(f"installer {installer}")
    print(f"sha256 {sha256(installer)}")
    print(f"size {installer.stat().st_size}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
