"""Launch the engine API (M7, D50, D51).

    python -m engine.api.server --data <folder>       # the person's Downloads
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
import atexit
import logging
import os
import sys
import threading
import time
import traceback
from pathlib import Path

from engine import cloud, ollama_process, paths, safe_root, setup, store
from engine.api import app as api_app
from engine.api import models
from engine.api import security
from executor import undo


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


# D62's backstop. A clean shutdown takes well under a second; this long after
# the app's pipe closed, the engine is stuck, and it must not outlive the app.
BACKSTOP_GRACE_SECONDS = 15.0
BACKSTOP_EXIT_CODE = 3


def write_stacks(err):
    """Every thread's stack, named, so a stuck shutdown leaves evidence."""
    names = {thread.ident: thread.name for thread in threading.enumerate()}
    for ident, frame in sys._current_frames().items():
        err.write(f"--- thread {names.get(ident, ident)}\n")
        err.write("".join(traceback.format_stack(frame)))
    err.flush()


def watch_stdin(server, stream=None, *, stopping=None, grace=BACKSTOP_GRACE_SECONDS,
                release=None, hard_exit=os._exit, err=None):
    """Wait for standard input to close, then ask the server and any open
    event streams to stop. What comes down the pipe is never looked at: only
    its end means anything.

    The thread is a daemon, so a clean exit never waits for it. If the engine
    is still running `grace` seconds later, it writes every thread's stack to
    standard error, releases any Ollama it started (D54), and exits hard."""
    stream = stream if stream is not None else sys.stdin.buffer
    release = release if release is not None else ollama_process.release_all

    def wait():
        try:
            while stream.read(4096):
                pass
        except (OSError, ValueError):
            pass
        if stopping is not None:
            stopping.set()
        server.should_exit = True
        time.sleep(grace)
        out = err if err is not None else sys.stderr
        out.write(f"engine: did not stop {grace:g} s after the app's pipe closed;"
                  " ending it (D62)\n")
        write_stacks(out)
        release()
        hard_exit(BACKSTOP_EXIT_CODE)

    thread = threading.Thread(target=wait, name="watch-stdin", daemon=True)
    thread.start()
    return thread


def restore_quarantine(root, data_dir):
    """D71: the executor's undo of every quarantine on this root. Prints
    counts only: a file name is data, and the uninstaller shows nothing."""
    conn = store.connect(data_dir)
    try:
        summary = undo.restore_quarantine(conn, root)
    finally:
        conn.close()
    print(f"restored {summary['restored']}, left alone {summary['left_alone']}", flush=True)
    # 0: everything went back. 2: some files were changed or moved since, and
    # were left where they are; the uninstaller says so. (1 is an error.)
    return 2 if summary["left_alone"] else 0


def parse(argv):
    parser = argparse.ArgumentParser(prog="engine.api.server")
    parser.add_argument("--dev-root", help="a temporary fixture root, for development only")
    # Required (D58): the engine never chooses its data folder, so no engine
    # module names a real location (tests/test_store.py). The app passes it.
    parser.add_argument("--data", required=True, help="the data folder")
    # D62: the app holds a pipe on standard input; when it closes (the app
    # exited or crashed), the engine shuts down through its normal exit path.
    parser.add_argument("--watch-stdin", action="store_true",
                        help="exit when standard input closes")
    # D71: the uninstaller's one call. Restore the quarantine and exit; no
    # server, no model, no token.
    parser.add_argument("--restore-quarantine", action="store_true",
                        help="put quarantined files back in Downloads, then exit")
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
    data_dir = Path(args.data)

    if args.restore_quarantine:
        return restore_quarantine(paths.resolve_real(Path(root)), data_dir)

    sock = security.bind_loopback()
    port = sock.getsockname()[1]
    token = security.make_token()
    # D54: a server the engine starts is stopped when its run is done with it,
    # and in any case when the engine exits (on Windows, also if it dies: the
    # server runs in a Job Object that is killed on close).
    atexit.register(ollama_process.release_all)
    command = ollama_process.installed_command()
    # M10 (D75): the store keys the cloud choice on the root's real location.
    cloud_settings = cloud.CloudSettings(data_dir, Path(root))
    factory = models.factory(command, cloud=cloud_settings)
    context = api_app.EngineContext(root=Path(root), data_dir=data_dir, deps_factory=factory,
                                    setup=setup.Setup(command), cloud=cloud_settings)
    app = api_app.create_app(context, token=token, port=port)

    import uvicorn

    config = uvicorn.Config(
        app, log_level="warning", access_log=False, server_header=False,
        date_header=False, proxy_headers=False, ws="none", http="h11", lifespan="off",
        # An open event stream must not hold a shutdown up (D62).
        timeout_graceful_shutdown=3,
    )
    server = uvicorn.Server(config)
    if args.watch_stdin:
        watch_stdin(server, stopping=context.stopping)
    print(f"ready {port} {token}", flush=True)
    del token
    # uvicorn's own serving loop over the socket bound above; not a shell.
    try:
        server.run(sockets=[sock])
    finally:
        ollama_process.release_all()
    return 0


if __name__ == "__main__":
    sys.exit(main())
