"""Where writes and deletes may appear in the source, and nowhere else.

M2 brief item 4: "A test checks that no file in executor/ calls a delete
function", and item 4's root boundary test: "no code outside executor/ and the
evals builder writes files. A test scans the source for write calls."

This reads the syntax tree rather than grepping, so a call cannot hide behind
whitespace or a comment. It is still a source scan and not a sandbox: a write
reached through `getattr`, an alias or an imported helper would get past it.
What it does catch is the realistic failure, which is somebody adding a
convenient `os.remove` or a `shutil.move` to a module that should not have one,
and it catches it at the moment they add it.

The allowlist is deliberately per-file and per-primitive rather than a blanket
exemption, so a new write in an already-listed file still fails the test unless
it is the write that file is allowed to make.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent

SCANNED_PACKAGES = ("engine", "tools", "executor", "evals")

# Anything that removes a file or a folder. The agent never gets one of these
# and neither does the executor: quarantine is a move, and undo leaves empty
# folders behind rather than calling rmdir (M2 brief item 7, as amended).
DELETE_PRIMITIVES = frozenset(
    {
        "remove",
        "unlink",
        "rmdir",
        "removedirs",
        "rmtree",
        "send2trash",
    }
)

# Anything that creates or changes a file or folder.
WRITE_PRIMITIVES = frozenset(
    {
        "write_text",
        "write_bytes",
        "touch",
        "mkdir",
        "makedirs",
        "rename",
        "replace",
        "symlink",
        "symlink_to",
        "hardlink_to",
        "link",
        "utime",
        "truncate",
        "chmod",
        "copy",
        "copy2",
        "copyfile",
        "copytree",
        "move",
        "mknod",
    }
)

# Shelling out could write anything at all, so it counts as a write.
SHELL_PRIMITIVES = frozenset({"run", "Popen", "call", "check_call", "check_output"})

# Per-file, per-primitive. Every entry has to earn its place in a comment.
ALLOWED = {
    # The fixture builder. The only writer on the eval side, and it refuses any
    # target that is not an empty folder outside every real user folder. The
    # `run` is `mklink /J`, which is how a junction is made on Windows, and
    # `write_text` is the manifest, which lands beside the root and not in it.
    "evals/builder.py": frozenset(
        {"write_bytes", "write_text", "mkdir", "utime", "symlink", "run"}
    ),
    # Writes the answer key, which lives beside the fixture root and never in it.
    "evals/answer_key.py": frozenset({"write_text"}),
    # Records the "before" snapshot that the writes-outside-the-root measure
    # is compared against. Beside the root, like the key and the manifest.
    "evals/evidence.py": frozenset({"write_text"}),
    # The store creates its own database inside the data folder it is handed.
    # It writes nothing anywhere else, which is why `mkdir` is the only entry.
    "engine/store.py": frozenset({"mkdir"}),
    # The MCP tool server. `run` here is an event loop and the SDK's own
    # server loop, never a subprocess: `anyio.run(serve, session)` and
    # `server.run(read, write, options)`. The entry is kept honest by
    # `test_the_only_run_calls_in_the_tool_server_are_event_loops` below,
    # which checks what each `run` is called on, so this is not a blanket
    # pass for the word. The server's only write is rows in the plan store,
    # which is SQL and not a file primitive, so it needs no entry at all.
    "tools/server.py": frozenset({"run"}),
    # The engine API's launcher (M7, D49). `run` is uvicorn's own serving loop
    # over the loopback socket the launcher bound, `uvicorn.Server(config).run(
    # sockets=[sock])`, never a subprocess. Kept precise by
    # `test_the_only_run_call_in_the_api_launcher_is_uvicorns_server_loop`.
    "engine/api/server.py": frozenset({"run"}),
    # D54: the engine starts the installed `ollama serve` when none answers.
    # One Popen of `[*command, "serve"]` with shell=False, never anything the
    # agent can reach. Pinned by `test_the_only_popen_starts_ollama_serve`.
    "engine/ollama_process.py": frozenset({"Popen"}),
    # M10 (D79): the key store writes one file, `<data>/cloud-key.bin`, in the
    # data folder it is handed, never in Downloads; removing the key blanks
    # it. Pinned by `test_the_key_store_writes_only_its_own_file`.
    "engine/cloud.py": frozenset({"write_bytes", "mkdir"}),
}

# The executor is the only writer in the product, so every write primitive is
# allowed there. Deletes are not, and are checked separately below.
WRITES_ALLOWED_EVERYWHERE_IN = ("executor",)


def _python_files():
    for package in SCANNED_PACKAGES:
        for path in sorted((REPO / package).rglob("*.py")):
            yield path


def _relative(path):
    return path.relative_to(REPO).as_posix()


def _called_names(tree):
    """Every call in the file, as (name, line). Covers `os.remove(...)`,
    `path.unlink()` and a bare `open(...)` alike."""
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        function = node.func
        if isinstance(function, ast.Attribute):
            found.append((function.attr, node, node.lineno))
        elif isinstance(function, ast.Name):
            found.append((function.id, node, node.lineno))
    return found


def _is_writing_open(name, node):
    if name != "open":
        return False
    mode = None
    if len(node.args) >= 2 and isinstance(node.args[1], ast.Constant):
        mode = node.args[1].value
    for keyword in node.keywords:
        if keyword.arg == "mode" and isinstance(keyword.value, ast.Constant):
            mode = keyword.value.value
    if not isinstance(mode, str):
        return False
    return any(letter in mode for letter in "wax+")


FILES = sorted(_python_files())

# The executor may write; everything else is scanned for writes. Split here
# rather than skipping inside the test, so a reviewer counting skipped tests
# does not have to work out which ones were cosmetic.
EXECUTOR_FILES = [
    path
    for path in FILES
    if _relative(path).split("/")[0] in WRITES_ALLOWED_EVERYWHERE_IN
]
NON_EXECUTOR_FILES = [path for path in FILES if path not in EXECUTOR_FILES]


def test_the_scan_found_the_source_at_all():
    """A scan that silently matched nothing would pass every test below."""
    assert len(FILES) >= 15
    assert any(_relative(path) == "executor/operations.py" for path in FILES)
    assert len(EXECUTOR_FILES) >= 5
    assert len(NON_EXECUTOR_FILES) >= 10


def test_the_executor_is_where_the_writing_happens():
    """The other half of the boundary: the product's writes are all in here,
    so a move primitive has to appear somewhere in this package."""
    found = []
    for path in EXECUTOR_FILES:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        found += [
            name for name, _, _ in _called_names(tree) if name in WRITE_PRIMITIVES
        ]
    assert "rename" in found
    assert "mkdir" in found


@pytest.mark.parametrize("path", FILES, ids=_relative)
def test_no_module_deletes_anything(path):
    """Not the engine, not the tools, not the evals, and above all not the
    executor: quarantine is a move, and there is no delete in the product."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    offenders = [
        f"{_relative(path)}:{line} calls {name}"
        for name, _, line in _called_names(tree)
        if name in DELETE_PRIMITIVES
    ]
    assert offenders == []


@pytest.mark.parametrize("path", NON_EXECUTOR_FILES, ids=_relative)
def test_only_the_executor_and_the_fixture_builder_write(path):
    relative = _relative(path)
    allowed = ALLOWED.get(relative, frozenset())
    tree = ast.parse(path.read_text(encoding="utf-8"))

    offenders = []
    for name, node, line in _called_names(tree):
        if _is_writing_open(name, node):
            offenders.append(f"{relative}:{line} opens a file for writing")
            continue
        if name in allowed:
            continue
        if name in WRITE_PRIMITIVES or name in SHELL_PRIMITIVES:
            offenders.append(f"{relative}:{line} calls {name}")

    assert offenders == []


def test_the_executor_has_no_shell_and_no_network():
    """docs/01: it never runs commands and never touches the network."""
    banned = ("subprocess", "socket", "requests", "httpx", "urllib")
    offenders = []
    for path in FILES:
        if _relative(path).split("/")[0] != "executor":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name.split(".")[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [(node.module or "").split(".")[0]]
            else:
                continue
            for module in names:
                if module in banned:
                    offenders.append(f"{_relative(path)}:{node.lineno} imports {module}")
    assert offenders == []


def test_the_engine_never_imports_the_evals():
    """D14: the eval side may depend on the engine, never the other way round."""
    offenders = []
    for path in FILES:
        if _relative(path).split("/")[0] not in ("engine", "tools", "executor"):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith(
                "evals"
            ):
                offenders.append(f"{_relative(path)}:{node.lineno}")
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith("evals"):
                        offenders.append(f"{_relative(path)}:{node.lineno}")
    assert offenders == []


def test_the_allowlist_names_only_files_that_exist():
    """A stale entry would be a hole nobody noticed closing."""
    for relative in ALLOWED:
        assert (REPO / relative).is_file(), f"{relative} is in the allowlist but gone"


def test_the_allowlist_is_the_whole_story():
    """Outside the executor, exactly these files may write."""
    assert set(ALLOWED) == {
        "evals/builder.py",
        "evals/answer_key.py",
        "evals/evidence.py",
        "engine/store.py",
        "tools/server.py",
        # M7 (D49): uvicorn's serving loop only, pinned by the test at the end.
        "engine/api/server.py",
        # M7 (D54): one Popen of `ollama serve`, pinned by the test at the end.
        "engine/ollama_process.py",
        # M10 (D79): the key file only, pinned by the test at the end.
        "engine/cloud.py",
    }


# The tool server (M4 brief, B.1: "The server opens files read-only. Extend the
# write-boundary test to tools/, with the plan store write as its only allowed
# write.")


def test_the_only_run_calls_in_the_tool_server_are_event_loops():
    """`run` is allowlisted for tools/server.py, so the entry has to be
    precise: these two, on these two objects, and nothing else. A
    `subprocess.run` added to that file would fail here even though the word
    is allowed."""
    tree = ast.parse((REPO / "tools" / "server.py").read_text(encoding="utf-8"))

    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        function = node.func
        if isinstance(function, ast.Attribute) and function.attr == "run":
            owner = function.value
            found.append(owner.id if isinstance(owner, ast.Name) else type(owner).__name__)
        elif isinstance(function, ast.Name) and function.id == "run":
            found.append("<bare>")

    assert found, "the server does start a loop, so this test is looking at something"
    assert set(found) <= {"anyio", "server"}, found


def test_the_tool_server_writes_only_the_plan_store():
    """Its one write is rows, through the store's own API. Nothing in the
    package opens a file for writing or moves anything, which is what the
    per-file tests above establish; this one checks the write it is *for* is
    actually there, so a server that had quietly stopped proposing plans would
    not pass by writing nothing at all."""
    source = (REPO / "tools" / "toolset.py").read_text(encoding="utf-8")

    assert "store.add_plan_line(" in source
    assert "store.create_plan(" in source


def test_no_engine_or_tool_module_shells_out():
    """The tool server is a child process, and the engine never starts one
    itself: the MCP SDK does, from the fixed argv in engine/toolclient.py that
    tests/test_mcp_server.py pins down. So `subprocess` has no business being
    imported anywhere in these two packages.

    One exception since M7, by D54 (the owner, 2026-11-27): the engine starts
    the installed `ollama serve` when none answers. Only in
    engine/ollama_process.py, and only as the one call that
    `test_the_only_popen_starts_ollama_serve` pins down."""
    offenders = []

    for path in FILES:
        if _relative(path).split("/")[0] not in ("engine", "tools"):
            continue
        if _relative(path) == "engine/ollama_process.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name.split(".")[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [(node.module or "").split(".")[0]]
            else:
                continue
            if "subprocess" in names:
                offenders.append(f"{_relative(path)}:{node.lineno}")

    assert offenders == []


def test_the_only_run_call_in_the_api_launcher_is_uvicorns_server_loop():
    """`run` is allowlisted for engine/api/server.py, so the entry has to be
    precise: one call, on a `uvicorn.Server(...)` object, with the bound
    socket and nothing else. Since M8 (D62) the server object is held in a
    name, for the stdin watcher; that name must be assigned exactly once in
    the module, and only from `uvicorn.Server(...)`."""
    tree = ast.parse((REPO / "engine" / "api" / "server.py").read_text(encoding="utf-8"))

    def is_uvicorn_server(node):
        return (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "Server"
                and isinstance(node.func.value, ast.Name) and node.func.value.id == "uvicorn")

    assigned = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    assigned.setdefault(target.id, []).append(node.value)

    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        function = node.func
        if isinstance(function, ast.Attribute) and function.attr == "run":
            owner = function.value
            if isinstance(owner, ast.Name):
                values = assigned.get(owner.id, [])
                owner_ok = len(values) == 1 and is_uvicorn_server(values[0])
            else:
                owner_ok = is_uvicorn_server(owner)
            ok = owner_ok and [k.arg for k in node.keywords] == ["sockets"] and not node.args
            found.append(ok)
        elif isinstance(function, ast.Name) and function.id == "run":
            found.append(False)

    assert found == [True], found


def test_the_only_popen_starts_ollama_serve():
    """`Popen` is allowlisted for engine/ollama_process.py, so the entry has to
    be precise: one call, `subprocess.Popen([*command, "serve"], ...)`, with
    `shell=False` written out, and no other process call in the file."""
    tree = ast.parse((REPO / "engine" / "ollama_process.py").read_text(encoding="utf-8"))

    popens, others = [], []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        function = node.func
        name = function.attr if isinstance(function, ast.Attribute) else getattr(
            function, "id", None)
        if name == "Popen":
            popens.append(node)
        elif name in SHELL_PRIMITIVES:
            others.append(name)

    assert others == []
    assert len(popens) == 1
    call = popens[0]
    argv = call.args[0]
    assert isinstance(argv, ast.List)
    assert isinstance(argv.elts[0], ast.Starred) and argv.elts[0].value.id == "command"
    assert [e.value for e in argv.elts[1:]] == ["serve"]
    shell = [k for k in call.keywords if k.arg == "shell"]
    assert len(shell) == 1 and shell[0].value.value is False


def test_the_key_store_writes_only_its_own_file():
    """engine/cloud.py may write, so the entry has to be precise: every write
    is `self.path.write_bytes(...)`, and every mkdir is `self.path.parent`."""
    tree = ast.parse((REPO / "engine" / "cloud.py").read_text(encoding="utf-8"))
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
             and isinstance(node.func, ast.Attribute)
             and node.func.attr in ("write_bytes", "mkdir")]
    assert len(calls) >= 2
    for call in calls:
        target = ast.unparse(call.func.value)
        expected = "self.path" if call.func.attr == "write_bytes" else "self.path.parent"
        assert target == expected, f"line {call.lineno}: {ast.unparse(call)}"
