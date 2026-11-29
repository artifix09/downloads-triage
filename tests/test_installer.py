"""M9, D69 and D71: the installer's settings and the uninstall hook, checked
statically, like tests/test_app_permissions.py checks the app.

- Per user, no admin prompt (docs/02): NSIS in `currentUser` mode, no MSI.
  WebView2 comes with it, as Microsoft's offline installer, used only when
  WebView2 is missing (D73 (1)).
- The installer ships the packaged runtime and nothing else extra.
- tauri.conf.json keeps the bundle off, so a plain build or `cargo test`
  never needs the runtime; only packaging/build_installer.py turns it on.
- The uninstall hook asks one question before restoring the quarantine; it
  asks nothing and does nothing on an update, a silent or a passive run; it
  runs exactly the restore command, and it checks the app is closed first.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
HOST = REPO / "app" / "src-tauri"
BUNDLE = HOST / "tauri.bundle.conf.json"
HOOKS = HOST / "windows" / "hooks.nsh"


def bundle_config():
    return json.loads(BUNDLE.read_text(encoding="utf-8"))["bundle"]


def test_the_installer_is_nsis_per_user_with_no_admin_prompt():
    bundle = bundle_config()
    assert bundle["active"] is True
    assert bundle["targets"] == ["nsis"]
    nsis = bundle["windows"]["nsis"]
    assert nsis["installMode"] == "currentUser"
    # D73 (1), changed 2026-11-29: Windows Sandbox's clean Windows 11 has no
    # WebView2, and the app could not draw its page. The installer carries
    # Microsoft's offline WebView2 installer, run only when WebView2 is
    # missing, silently and (with no elevation) for this user only.
    assert bundle["windows"]["webviewInstallMode"] == {"type": "offlineInstaller", "silent": True}
    assert "wix" not in bundle["windows"]
    assert nsis["installerHooks"] == "./windows/hooks.nsh"


def test_the_installer_carries_no_resources_of_its_own():
    """build_installer.py adds the runtime it just built; the static file
    names no path, so nothing else can ride along."""
    assert "resources" not in bundle_config()


def test_the_everyday_config_keeps_the_bundle_off():
    conf = json.loads((HOST / "tauri.conf.json").read_text(encoding="utf-8"))
    assert conf["bundle"]["active"] is False
    assert "resources" not in conf["bundle"]


def _hook(name):
    text = HOOKS.read_text(encoding="utf-8")
    match = re.search(rf"!macro {name}\n(.*?)!macroend", text, re.S)
    assert match, f"{name} is not defined"
    return match.group(1)


def test_only_the_pre_uninstall_hook_is_defined():
    text = HOOKS.read_text(encoding="utf-8")
    assert re.findall(r"!macro (\w+)", text) == ["NSIS_HOOK_PREUNINSTALL"]


def test_the_hook_asks_before_it_restores_and_never_on_an_update():
    body = _hook("NSIS_HOOK_PREUNINSTALL")
    lines = [line.strip() for line in body.splitlines()
             if line.strip() and not line.strip().startswith(";")]
    # The guards come first: an update, a silent run or a passive run skip it.
    skip = "triage_restore_done"
    assert f"StrCmp $UpdateMode 1 {skip}" in lines[:3]
    assert f"IfSilent {skip}" in lines[:3]
    assert f"StrCmp $PassiveMode 1 {skip}" in lines[:3]
    ask = next(i for i, line in enumerate(lines) if line.startswith("MessageBox MB_YESNO"))
    run = next(i for i, line in enumerate(lines) if "nsExec::" in line)
    assert ask < run
    assert "IDNO" in lines[ask]


def test_the_hook_runs_exactly_the_restore_command():
    body = _hook("NSIS_HOOK_PREUNINSTALL")
    commands = re.findall(r"nsExec::\w+ '(.*)'", body)
    assert commands == [
        '"$INSTDIR\\engine-runtime\\python.exe" -I -m engine.api.server'
        ' --restore-quarantine --data "$LOCALAPPDATA\\Triage"'
    ]
    for forbidden in ("Delete", "RMDir", "Rename", "CopyFiles", "ExecShell", "Exec "):
        assert forbidden not in body.replace("nsExec::", ""), forbidden


def test_the_hook_checks_the_app_is_closed_first():
    body = _hook("NSIS_HOOK_PREUNINSTALL")
    check = body.index("CheckIfAppIsRunning")
    assert check < body.index("nsExec::")


def test_the_hook_reports_each_exit_code_in_plain_words():
    body = _hook("NSIS_HOOK_PREUNINSTALL")
    assert '"0"' in body and '"2"' in body
    assert "_Quarantine" in body
