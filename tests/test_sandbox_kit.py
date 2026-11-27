"""M6 B.4: the Windows Sandbox kit (plan Step 7, D40 (2)).

The kit is three files in evals/sandbox: the .wsb settings, the host-side
staging script and the script that runs inside the Sandbox. None of them can
be exercised in CI (Sandbox needs a Windows Pro host with the feature on), so
these tests pin the safety properties the plan and D40 ask for, by reading
the files: networking off, the stage mapped read-only, one writable out
folder, copy never move, nothing from %USERPROFILE% except the qwen3.5:4b
manifest and the blobs it names, and the digest checked before any run.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
KIT = REPO / "evals" / "sandbox"
WSB = KIT / "triage.wsb"
STAGE = KIT / "stage.ps1"
INSIDE = KIT / "inside.ps1"

MODEL_DIGEST = "d8b0f5e9760cd1682034f292d7ef72ec46f432149be0df7574bf2d6e92e38c04"


def _code(path):
    """The script with its comment lines removed, so a comment that names a
    forbidden command (to say it is not used) does not trip the checks."""
    lines = path.read_text(encoding="utf-8").splitlines()
    return "\n".join(line for line in lines if not line.lstrip().startswith("#"))


def _wsb():
    return ET.parse(WSB).getroot()


# --- the .wsb settings -------------------------------------------------------


def test_the_kit_files_exist():
    assert WSB.is_file() and STAGE.is_file() and INSIDE.is_file()


def test_networking_is_off():
    assert _wsb().findtext("Networking") == "Disable"


def test_vgpu_clipboard_and_devices_are_off():
    root = _wsb()
    for setting in ("VGpu", "ClipboardRedirection", "AudioInput", "VideoInput",
                    "PrinterRedirection"):
        assert root.findtext(setting) == "Disable", setting


def test_the_sandbox_gets_8_gb():
    assert _wsb().findtext("MemoryInMB") == "8192"


def test_exactly_two_folders_are_mapped_stage_read_only_and_out_writable():
    folders = {
        mapped.findtext("HostFolder"): mapped.findtext("ReadOnly")
        for mapped in _wsb().iter("MappedFolder")
    }
    assert folders == {
        r"C:\TriageSandbox\stage": "true",
        r"C:\TriageSandbox\out": "false",
    }


def test_no_user_folder_is_mapped():
    text = WSB.read_text(encoding="utf-8").lower()
    assert r"c:\users" not in text
    assert "%userprofile%" not in text


def test_the_logon_command_runs_the_inside_script_from_the_read_only_stage():
    command = _wsb().findtext("LogonCommand/Command")
    assert command is not None
    assert r"C:\stage\repo\evals\sandbox\inside.ps1" in command


# --- the staging script (host side) -------------------------------------------


def test_staging_never_deletes_moves_or_forces():
    code = _code(STAGE)
    for forbidden in (r"\bRemove-Item\b", r"\bMove-Item\b", r"\bri\b", r"\bdel\b",
                      r"\berase\b", r"\brmdir\b", r"\brm\b", r"\bmv\b", r"\bmove\b",
                      r"-Force\b", r"\bClear-Content\b", r"\bRename-Item\b"):
        assert not re.search(forbidden, code, re.IGNORECASE), forbidden


def test_staging_refuses_a_stage_that_is_not_empty():
    code = _code(STAGE)
    assert "not empty" in code
    assert "exit" in code.lower() or "throw" in code.lower()


def test_the_only_thing_read_from_the_profile_is_the_ollama_models_folder():
    code = _code(STAGE)
    uses = re.findall(r"\$env:USERPROFILE[^\s'\"]*", code, re.IGNORECASE)
    assert uses, "the model files have to come from somewhere"
    for use in uses:
        assert use.lower().startswith(r"$env:userprofile\.ollama\models"), use
    assert "$HOME" not in code and "~\\" not in code and "~/" not in code


def test_only_the_qwen_manifest_and_the_blobs_it_names_are_copied():
    code = _code(STAGE)
    assert r"manifests\registry.ollama.ai\library\qwen3.5\4b" in code
    # The blob list is read from the manifest's config and layers, not globbed.
    assert ".config.digest" in code and ".layers" in code
    assert "blobs\\*" not in code and "blobs/*" not in code


def test_staging_checks_the_profile_copies_are_unchanged_afterwards():
    code = _code(STAGE)
    assert "Get-FileHash" in code
    assert "copied-from-profile.txt" in code


def test_the_downloaded_tools_are_pinned_and_verified():
    code = _code(STAGE)
    assert "0.13.5" in code      # uv, the version the repo is built with
    assert "0.40.14" in code     # Ollama, the version the host runs
    assert "sha256sum.txt" in code
    assert ".sha256" in code
    assert "--frozen" in code


# --- inside the Sandbox -------------------------------------------------------


def test_inside_checks_the_model_digest_before_any_run():
    code = _code(INSIDE)
    assert MODEL_DIGEST in code
    digest_at = code.index(MODEL_DIGEST)
    assert digest_at < code.index("evals.cli model")


def test_inside_binds_ollama_to_loopback():
    assert "127.0.0.1:11434" in _code(INSIDE)


def test_inside_works_offline():
    code = _code(INSIDE)
    assert "UV_OFFLINE" in code and "--offline" in code and "--frozen" in code


def test_inside_runs_the_whole_loop_on_a_fresh_fixture():
    code = _code(INSIDE)
    order = [code.index(step) for step in (
        "evals.cli build", "evals.cli model", "evals.cli undo", "evals.cli score",
    )]
    assert order == sorted(order)


def test_inside_never_deletes_or_moves():
    code = _code(INSIDE)
    for forbidden in (r"\bRemove-Item\b", r"\bMove-Item\b", r"\bri\b", r"\bdel\b",
                      r"\berase\b", r"\brmdir\b", r"\brm\b", r"\bmv\b"):
        assert not re.search(forbidden, code, re.IGNORECASE), forbidden


# --- copying the stage inside the Sandbox, without following links ----------
# The first Sandbox run (2026-11-27) stopped at the copy: uv had left a link in
# python\ (cpython-3.12-windows-x86_64-none) whose target is the host's absolute
# path C:\TriageSandbox\stage\python\..., which does not exist inside the
# Sandbox, where the stage is C:\stage. Copy-Item -Recurse followed it and
# failed. The copy now lives in copy-stage.ps1, skips every link and names it.

import subprocess  # noqa: E402
import sys  # noqa: E402

import pytest  # noqa: E402

COPY = KIT / "copy-stage.ps1"

windows_only = pytest.mark.skipif(
    sys.platform != "win32",
    reason="the stage copy is Windows PowerShell over NTFS junctions; Windows only",
)


def _junction(link, target):
    # mklink /J makes a junction even when the target does not exist, which is
    # exactly what the Sandbox saw. It needs no admin.
    done = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)],
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr


def _copy(source, destination):
    script = (f". '{COPY}'; "
              f"Copy-StageTree -Source '{source}' -Destination '{destination}'")
    return subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
        capture_output=True, text=True, timeout=120,
    )


def _stage_like(tmp_path):
    r"""A python\ folder shaped like uv's: a real install and a link beside it."""
    src = tmp_path / "python"
    real = src / "cpython-3.12.15-windows-x86_64-none"
    (real / "Lib").mkdir(parents=True)
    (real / "python.exe").write_bytes(b"not really python")
    (real / "Lib" / "os.py").write_text("x = 1\n", encoding="utf-8")
    (src / ".lock").write_bytes(b"")
    return src, real


@windows_only
def test_the_copy_skips_a_link_whose_target_is_missing(tmp_path):
    src, real = _stage_like(tmp_path)
    _junction(src / "cpython-3.12-windows-x86_64-none",
              r"C:\TriageSandbox\no-such-stage\python\cpython-3.12.15-windows-x86_64-none")
    dst = tmp_path / "w" / "python"
    (tmp_path / "w").mkdir()

    done = _copy(src, dst)

    assert done.returncode == 0, done.stdout + done.stderr
    copied = dst / real.name
    assert (copied / "python.exe").read_bytes() == b"not really python"
    assert (copied / "Lib" / "os.py").read_text(encoding="utf-8") == "x = 1\n"
    assert (dst / ".lock").is_file()
    assert not (dst / "cpython-3.12-windows-x86_64-none").exists()
    assert "skipped link" in done.stdout
    assert "cpython-3.12-windows-x86_64-none" in done.stdout


@windows_only
def test_the_copy_never_follows_a_link_to_a_real_folder(tmp_path):
    src, _ = _stage_like(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "private.txt").write_text("must not be copied", encoding="utf-8")
    _junction(src / "elsewhere", outside)
    dst = tmp_path / "w" / "python"
    (tmp_path / "w").mkdir()

    done = _copy(src, dst)

    assert done.returncode == 0, done.stdout + done.stderr
    assert not (dst / "elsewhere").exists()
    assert not list(dst.rglob("private.txt"))
    assert (outside / "private.txt").read_text(encoding="utf-8") == "must not be copied"


@windows_only
def test_the_copy_refuses_a_destination_that_exists_and_changes_nothing(tmp_path):
    src, _ = _stage_like(tmp_path)
    dst = tmp_path / "w" / "python"
    dst.mkdir(parents=True)
    (dst / ".lock").write_bytes(b"already here")

    done = _copy(src, dst)

    assert done.returncode != 0
    assert (dst / ".lock").read_bytes() == b"already here"
    assert not (dst / "cpython-3.12.15-windows-x86_64-none").exists()


def test_inside_copies_every_stage_part_with_the_link_safe_copy():
    code = _code(INSIDE)
    assert "copy-stage.ps1" in code
    assert "Copy-StageTree" in code
    # The stage parts are never copied with a recursive Copy-Item again.
    start = code.index("foreach ($part in")
    loop = code[start:code.index("\n}", start)]
    assert "Copy-StageTree" in loop
    assert "Copy-Item" not in loop


def test_the_stage_copy_never_deletes_moves_or_forces():
    code = _code(COPY)
    for forbidden in (r"\bRemove-Item\b", r"\bMove-Item\b", r"\bri\b", r"\bdel\b",
                      r"\berase\b", r"\brmdir\b", r"\brm\b", r"\bmv\b", r"-Force\b",
                      r"-Recurse\b", r"\bRename-Item\b", r"\bClear-Content\b"):
        assert not re.search(forbidden, code, re.IGNORECASE), forbidden


# --- D48: Windows OCR's en-US pack, from the host into the Sandbox ------------
# The Sandbox's own C:\Windows\OCR is empty and it cannot add the language
# feature offline, so the second run stopped at its OCR check.

OCR_PACK = r"C:\Windows\OCR\en-us\MsOcrRes.orp"


def test_staging_copies_exactly_the_en_us_ocr_pack_from_windows():
    code = _code(STAGE)
    assert OCR_PACK in code
    windows_paths = set(re.findall(r"C:\\Windows\\[^\s'\"]*", code, re.IGNORECASE))
    assert windows_paths == {OCR_PACK}, windows_paths
    assert "en-gb" not in code.lower()


def test_staging_records_the_ocr_pack_and_checks_it_by_sha256():
    code = _code(STAGE)
    assert "copied-from-windows.txt" in code
    at = code.index(OCR_PACK)
    assert "Get-Sha256" in code[at:]


def test_staging_never_changes_the_hosts_permissions():
    code = _code(STAGE)
    for forbidden in (r"\btakeown\b", r"\bicacls\b", r"\bSet-Acl\b"):
        assert not re.search(forbidden, code, re.IGNORECASE), forbidden


def test_inside_installs_the_pack_before_the_ocr_check():
    code = _code(INSIDE)
    install = code.index(r"ocr\en-us\MsOcrRes.orp")
    assert install < code.index("ocr.available()")
    assert install < code.index("evals.cli build")


def test_inside_takes_over_only_the_sandboxs_ocr_folder():
    code = _code(INSIDE)
    for tool in ("takeown", "icacls"):
        lines = [line for line in code.splitlines() if re.search(rf"\b{tool}\b", line, re.I)]
        assert lines, tool
        for line in lines:
            assert "$OcrDir" in line, line
    assert r"$OcrDir = 'C:\Windows\OCR'" in code


def test_inside_copies_the_pack_without_overwriting():
    code = _code(INSIDE)
    copies = [line.strip() for line in code.splitlines() if "MsOcrRes" in line and "Copy" in line]
    assert copies, "the pack is never copied"
    for line in copies:
        assert line.startswith("[System.IO.File]::Copy(") and line.endswith("$false)"), line
    assert "Copy-Item" not in "\n".join(copies)


# --- the model's manifests-v2 entry, rebuilt from a staged blob ---------------
# The third Sandbox run stopped at the digest check: Ollama 0.40.14 reports the
# registry digest (d8b0f5e9...) only when manifests-v2\ollama.com\...\4b exists;
# without it, /api/tags gives the local manifest file's hash (e0b8c85c...). That
# file is byte for byte the manifest's manifest.list.v2+json layer, which is
# already staged, so it is rebuilt from the stage and nothing more is read from
# the profile (D40 (2) unchanged).

V2_REL = r"manifests-v2\ollama.com\library\qwen3.5\4b"


def test_staging_rebuilds_the_manifest_list_entry_from_the_staged_blob():
    code = _code(STAGE)
    assert V2_REL in code
    assert "application/vnd.ollama.manifest.list.v2+json" in code
    lines = [line for line in code.splitlines() if "manifests-v2" in line or "$listBlob" in line]
    assert lines
    for line in lines:
        assert "$ProfileModels" not in line and "USERPROFILE" not in line, line


def test_the_manifest_list_entry_is_built_after_the_blob_copies_are_checked():
    code = _code(STAGE)
    assert code.index("copied-from-profile.txt") < code.index(V2_REL)
