"""M8: the app cannot read files on its own (docs/05), statically.

The Rust half (app/src-tauri/src/permission_tests.rs) builds the app on
Tauri's mock runtime and shows the access control refusing the file system,
the shell and the rest. This half reads the configuration and the source and
shows there is nothing to refuse in the first place:

- the capability file grants the app's own commands and nothing else;
- no Tauri plugin that reaches files, a shell, the network, dialogs, an
  opener or processes is a dependency, on either side (D60);
- the page's CSP allows no network, and the asset protocol is off;
- the page calls the host only through app/src/bridge.ts, never `fetch` or a
  socket, and never builds markup from text (D61, D63);
- the host's requests can only be the engine's own endpoints, and the only
  program it starts is the engine (D62).
"""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
APP = REPO / "app"
HOST = APP / "src-tauri"

FORBIDDEN_PLUGINS = ("fs", "shell", "http", "dialog", "opener", "process", "updater",
                     "upload", "websocket", "sql", "store", "stronghold", "persisted-scope",
                     "cli", "global-shortcut", "clipboard-manager", "deep-link", "autostart")


def kebab(name):
    return name.replace("_", "-")


def build_rs_commands():
    source = (HOST / "build.rs").read_text(encoding="utf-8")
    block = source[source.index("const COMMANDS"):source.index("];")]
    return re.findall(r'"([a-z_]+)"', block)


def bridge_commands():
    source = (APP / "src" / "bridge.ts").read_text(encoding="utf-8")
    block = source[source.index("export const COMMANDS"):]
    block = block[:block.index("] as const")]
    return re.findall(r'"([a-z_]+)"', block)


def registered_commands():
    source = (HOST / "src" / "lib.rs").read_text(encoding="utf-8")
    block = source[source.index("generate_handler!["):]
    block = block[:block.index("]")]
    return re.findall(r"commands::([a-z_]+)", block)


def command_functions():
    source = (HOST / "src" / "commands.rs").read_text(encoding="utf-8")
    return re.findall(r"#\[tauri::command\]\s*pub (?:async )?fn ([a-z_]+)", source)


def page_sources():
    return [p for p in (APP / "src").rglob("*") if p.suffix in (".ts", ".tsx")
            and "test" not in p.relative_to(APP / "src").parts]


def test_the_command_lists_agree_everywhere():
    commands = build_rs_commands()
    assert commands, "build.rs declares no commands"
    assert len(set(commands)) == len(commands)
    assert bridge_commands() == commands
    assert registered_commands() == commands
    assert sorted(command_functions()) == sorted(commands)


def test_the_only_capability_grants_the_apps_commands_and_nothing_else():
    files = sorted((HOST / "capabilities").iterdir())
    assert [f.name for f in files] == ["main.json"]
    capability = json.loads(files[0].read_text(encoding="utf-8"))
    assert capability["windows"] == ["main"]
    assert capability.get("local", True) is True
    assert "remote" not in capability, "no remote page may call the host"
    assert sorted(capability["permissions"]) == sorted(
        f"allow-{kebab(c)}" for c in build_rs_commands())
    config = json.loads((HOST / "tauri.conf.json").read_text(encoding="utf-8"))
    assert config["app"]["security"]["capabilities"] == ["main"]


def test_no_plugin_reaches_files_a_shell_or_the_network():
    cargo = tomllib.loads((HOST / "Cargo.toml").read_text(encoding="utf-8"))
    deps = set(cargo["dependencies"])
    assert deps == {"tauri", "tauri-plugin-single-instance", "serde", "serde_json", "ureq"}, deps
    assert set(cargo.get("build-dependencies", {})) == {"tauri-build"}
    assert set(cargo.get("dev-dependencies", {})) == {"tauri"}
    for table in ("dependencies", "dev-dependencies", "build-dependencies"):
        for name in cargo.get(table, {}):
            for plugin in FORBIDDEN_PLUGINS:
                assert name != f"tauri-plugin-{plugin}", name
    ureq = cargo["dependencies"]["ureq"]
    assert ureq["default-features"] is False, "no TLS: the engine is on loopback only"
    tauri_features = set(cargo["dependencies"]["tauri"].get("features", []))
    assert not tauri_features & {"protocol-asset", "devtools", "unstable"}

    package = json.loads((APP / "package.json").read_text(encoding="utf-8"))
    web = set(package.get("dependencies", {})) | set(package.get("devDependencies", {}))
    assert web == {"@tauri-apps/api", "react", "react-dom", "@tauri-apps/cli",
                   "@testing-library/react", "@types/react", "@types/react-dom",
                   "@vitejs/plugin-react", "jsdom", "typescript", "vite", "vitest"}, web
    assert not [name for name in web if name.startswith("@tauri-apps/plugin-")]


def csp_directives(csp):
    directives = {}
    for part in csp.split(";"):
        words = part.split()
        if words:
            directives[words[0]] = words[1:]
    return directives


def test_the_page_has_no_network_and_no_asset_protocol():
    config = json.loads((HOST / "tauri.conf.json").read_text(encoding="utf-8"))
    app = config["app"]
    assert app["withGlobalTauri"] is False
    security = app["security"]
    assert security["assetProtocol"]["enable"] is False
    assert security["freezePrototype"] is True
    assert "dangerousDisableAssetCspModification" not in security
    assert "dangerousRemoteDomainIpcAccess" not in security
    assert "plugins" not in config or not config["plugins"]

    csp = csp_directives(security["csp"])
    assert csp["default-src"] == ["'self'"]
    assert csp["script-src"] == ["'self'"]
    assert csp["connect-src"] == ["ipc:", "http://ipc.localhost"]
    assert csp["object-src"] == ["'none'"]
    assert csp["form-action"] == ["'none'"]
    for name, sources in csp.items():
        for source in sources:
            assert source not in ("*", "http:", "https:", "data:", "blob:", "'unsafe-eval'"), (
                name, source)
            assert not source.startswith(("https://", "ws:", "wss:")), (name, source)

    # The developer CSP adds only Vite's own dev server, on loopback.
    dev = csp_directives(security["devCsp"])
    assert set(dev["connect-src"]) - set(csp["connect-src"]) == {"ws://127.0.0.1:5173"}
    assert config["build"]["devUrl"] == "http://127.0.0.1:5173"


def test_the_page_reaches_the_host_only_through_the_bridge():
    calls_host = []
    for path in page_sources():
        source = path.read_text(encoding="utf-8")
        name = path.relative_to(APP).as_posix()
        if re.search(r"\binvoke\s*\(", source) or "@tauri-apps/api/core" in source:
            calls_host.append(name)
        for pattern in (r"\bfetch\s*\(", r"XMLHttpRequest", r"\bWebSocket\b", r"\bEventSource\b",
                        r"navigator\.sendBeacon", r"window\.open\s*\(", r"\bimport\s*\(",
                        r"@tauri-apps/api/(?!core)", r"@tauri-apps/plugin-"):
            assert not re.search(pattern, source), (name, pattern)
    assert calls_host == ["src/bridge.ts"]


def test_the_page_never_builds_markup_from_text():
    for path in page_sources():
        source = path.read_text(encoding="utf-8")
        name = path.relative_to(APP).as_posix()
        for pattern in (r"dangerouslySetInnerHTML", r"\.innerHTML", r"\.outerHTML",
                        r"insertAdjacentHTML", r"document\.write", r"\beval\s*\(",
                        r"new\s+Function\s*\(", r"<a\s", r"\bhref\s*="):
            assert not re.search(pattern, source), (name, pattern)


def test_every_file_name_on_screen_goes_through_safe_name():
    """`untrusted_name` is only ever handed to SafeName (D63)."""
    for path in page_sources():
        source = path.read_text(encoding="utf-8")
        for match in re.finditer(r"[^\n]*untrusted_name[^\n]*", source):
            text = match.group(0)
            if path.name == "types.ts":
                continue
            assert "SafeName" in text, f"{path.name}: {text.strip()}"


def test_the_host_asks_only_for_the_engines_own_endpoints():
    from engine.api import app as api_app

    source = (HOST / "src" / "endpoints.rs").read_text(encoding="utf-8")
    table = source[source.index("pub const PATHS"):]
    table = set(re.findall(r'"(/[^"]*)"', table[:table.index("];")]))
    engine = api_app.create_app(
        api_app.EngineContext(root=REPO, data_dir=REPO, deps_factory=None), token="t" * 43, port=1)
    routes = {re.sub(r"\{[^}]+\}", "{}", route.path) for route in engine.routes}
    assert table <= routes, table - routes
    assert routes <= table, f"the engine serves something the app cannot ask for: {routes - table}"


def test_the_host_starts_one_program_and_never_a_shell():
    starts = []
    for path in (HOST / "src").rglob("*.rs"):
        source = path.read_text(encoding="utf-8")
        for match in re.finditer(r"Command::new\(([^)]*)\)", source):
            starts.append((path.name, match.group(1)))
        assert "cmd.exe" not in source and '"sh"' not in source and "powershell" not in source.lower()
    assert starts == [("launcher.rs", "&plan.program")], starts
    launcher = (HOST / "src" / "launcher.rs").read_text(encoding="utf-8")
    assert 'program: "uv".into()' in launcher
    assert "--watch-stdin" in launcher


def test_the_token_is_read_only_to_build_the_header():
    uses = []
    for path in (HOST / "src").rglob("*.rs"):
        for number, text in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if ".expose()" in text:
                uses.append((path.name, text.strip()))
    # client.rs: the header and the stream client; handshake.rs and secret.rs: their tests.
    assert sorted(name for name, _ in uses) == ["client.rs", "client.rs", "handshake.rs",
                                                "secret.rs"], uses
    for name, text in uses:
        if name == "client.rs":
            assert "Bearer" in text or "Secret::new" in text, text
    for path in (HOST / "src").rglob("*.rs"):
        source = path.read_text(encoding="utf-8")
        for macro in ("println!", "eprintln!", "dbg!", "log::"):
            assert macro not in source, (path.name, macro)
