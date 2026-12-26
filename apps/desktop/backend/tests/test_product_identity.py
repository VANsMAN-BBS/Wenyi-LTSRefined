"""Wenyi Personal must keep an installation identity independent from upstream Wenyi."""

from __future__ import annotations

import json
from pathlib import Path

from wenyi_desktop import desktop, local_credentials

ROOT = Path(__file__).resolve().parents[4]


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_tauri_identity_is_personal_and_distinct_from_upstream():
    config = json.loads(_read("apps/desktop/tauri.conf.json"))
    assert config["productName"] == "Wenyi Personal"
    assert config["identifier"] == "org.wenyi.personal"
    assert config["identifier"] != "org.wenyi.desktop"


def test_installer_uses_personal_registry_data_and_directory_page():
    nsi = _read("apps/desktop/installer.nsi")
    assert '!define MANUKEY "Software\\WenyiPersonal"' in nsi
    assert '!define DATA_ROOT "$LOCALAPPDATA\\WenyiPersonal\\Desktop"' in nsi
    assert '!define MANUKEY "Software\\\\wenyi"' not in nsi
    assert "!insertmacro MUI_PAGE_DIRECTORY" in nsi
    assert 'WriteRegStr SHCTX "${UNINSTKEY}" "Publisher" "Wenyi Personal"' in nsi
    nsh = _read("apps/desktop/installer.nsh")
    assert "org.wenyi.personal" in nsh
    assert "org.wenyi.desktop" not in nsh
    assert "%LOCALAPPDATA%\\WenyiPersonal\\Desktop" in nsh
    assert '!insertmacro WenyiDisjoint "$LOCALAPPDATA\\Wenyi"' in nsh
    assert '!insertmacro WenyiDisjoint "$LOCALAPPDATA\\Programs\\Wenyi Desktop"' in nsh


def test_native_and_credential_identity_are_personal():
    assert 'const APP_ID: &str = "org.wenyi.personal"' in _read(
        "apps/desktop/src/notifications/mod.rs"
    )
    assert 'write_string(key, "DisplayName", "Wenyi Personal")' in _read(
        "apps/desktop/src/notifications/windows.rs"
    )
    assert '.set_title("Wenyi Personal")' in _read("apps/desktop/src/main.rs")
    assert local_credentials.SERVICE == "org.wenyi.personal"


def test_default_workspace_uses_the_personal_data_root(tmp_path, monkeypatch):
    monkeypatch.setattr(desktop.sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert desktop.default_workspace() == tmp_path / "WenyiPersonal" / "Desktop"
    assert desktop.default_workspace() != tmp_path / "Wenyi" / "Desktop"
    rust = _read("apps/desktop/src/paths.rs")
    assert '"WenyiPersonal"' in rust
    assert '"Wenyi"' not in rust.split("pub fn default_workspace", 1)[1].split("}", 1)[0]
    uninstall = _read("apps/desktop/src/uninstall.rs")
    assert "default_workspace()" in uninstall
    assert 'join("Wenyi/Desktop")' not in uninstall
