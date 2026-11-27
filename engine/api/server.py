"""Launch the engine API (M7, D50, D51).

    python -m engine.api.server                       # the person's Downloads
    python -m engine.api.server --dev-root <tmp> --data <tmp>   # a fixture

The root and the data folder are fixed here, at launch, and never change over
HTTP (D51). `--dev-root` accepts only a temporary folder, the same check the
eval runner uses, so a developer cannot point it at a real folder by mistake.

The token is made here and printed exactly once, in the handshake line
`ready <port> <token>` on stdout, for the app that started this process
(D50 (2)). It is not written anywhere else.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

from engine import safe_root
from engine.api import app as api_app
from engine.api import security


def downloads_folder():
    """The person's Downloads folder: the Windows Known Folder, not a guess."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes
        import uuid

        downloads = uuid.UUID("{374DE290-123F-4565-9164-39C4925E467B}")
        guid = (ctypes.c_byte * 16).from_buffer_copy(downloads.bytes_le)
        path = ctypes.c_wchar_p()
        shell32 = ctypes.windll.shell32
        shell32.SHGetKnownFolderPath.argtypes = [
            ctypes.c_void_p, wintypes.DWORD, wintypes.HANDLE, ctypes.POINTER(ctypes.c_wchar_p)]
        if shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(path)) != 0:
            raise OSError("Windows did not give the Downloads folder")
        try:
            return Path(path.value)
        finally:
            ctypes.windll.ole32.CoTaskMemFree(path)
    return Path.home() / "Downloads"


def default_data_folder():
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    return Path(base) / "Triage"


def parse(argv):
    parser = argparse.ArgumentParser(prog="engine.api.server")
    parser.add_argument("--dev-root", help="a temporary fixture root, for development only")
    parser.add_argument("--data", help="the data folder (default: %%LOCALAPPDATA%%\\Triage)")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse(argv)
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING,
                        format="%(asctime)s %(name)s %(levelname)s %(message)s")
    if args.dev_root:
        root = safe_root.require_temp_root(args.dev_root)
        safe_root.refuse_user_folder(root)
    else:
        root = downloads_folder()
    data_dir = Path(args.data) if args.data else default_data_folder()

    sock = security.bind_loopback()
    port = sock.getsockname()[1]
    token = security.make_token()
    context = api_app.EngineContext(root=Path(root), data_dir=data_dir, deps_factory=None)
    app = api_app.create_app(context, token=token, port=port)

    import uvicorn

    config = uvicorn.Config(
        app, log_level="warning", access_log=False, server_header=False,
        date_header=False, proxy_headers=False, ws="none", http="h11", lifespan="off",
    )
    print(f"ready {port} {token}", flush=True)
    del token
    # uvicorn's own serving loop over the socket bound above; not a shell.
    uvicorn.Server(config).run(sockets=[sock])
    return 0


if __name__ == "__main__":
    sys.exit(main())
