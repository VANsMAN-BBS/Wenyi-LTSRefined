"""Build and smoke-test a relocatable PyInstaller onedir desktop engine.

Run with `uv run --no-project python scripts/dev/desktop_sidecar.py`.
The freezer runs in a temporary desktop-only environment, even when invoked
from a workspace development environment. Build dependencies never enter the runtime.
"""

from __future__ import annotations

import io
import json
import os
import queue
import secrets
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from importlib.metadata import version
from importlib.util import find_spec
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DESTINATION = ROOT / "apps/desktop/sidecar"
EXCLUDED_MODULES: tuple[str, ...] = ()


def verify_bundle(directory: Path) -> None:
    internal = directory / "_internal"
    assert internal.is_dir(), "Expected onedir _internal beside the executable"
    cache = internal / "tiktoken_cache"
    assert cache.is_dir() and any(p.is_file() and p.stat().st_size for p in cache.iterdir()), (
        "Missing bundled tiktoken vocabulary"
    )
    resources = ROOT / "packages/core/wenyi_core/i18n/data"
    expected = [p.relative_to(resources) for p in resources.rglob("*") if p.is_file()]
    assert expected
    for resource in expected:
        assert (internal / "wenyi_core/i18n/data" / resource).is_file(), resource
    assert any((internal / "wenyi_core/formats/markup").glob("_epub_native.*")), (
        "Missing bundled EPUB extension"
    )
    assert (internal / "wenyi_core/_licenses/rust-std/COPYRIGHT-library.html").is_file(), (
        "Missing bundled Rust standard library notices"
    )
    for package in ("wenyi-core", "wenyi-backend", "wenyi-desktop"):
        normalized = package.replace("-", "_")
        metadata = list(internal.glob(f"{normalized}-*.dist-info/METADATA"))
        assert len(metadata) == 1, f"Missing {package} metadata"
        assert f"Version: {version(package)}\n" in metadata[0].read_text(encoding="utf-8")
        licenses = metadata[0].parent / "licenses"
        assert (licenses / "LICENSE").read_bytes() == (ROOT / "LICENSE").read_bytes(), package
        if package == "wenyi-core":
            assert (licenses / "THIRD_PARTY_NOTICES.md").read_bytes() == (
                ROOT / "packages/core/THIRD_PARTY_NOTICES.md"
            ).read_bytes(), "Missing or stale Core native license notices"
    for module in EXCLUDED_MODULES:
        assert not (internal / module).exists(), f"Unexpected bundled module: {module}"
        assert not list(internal.glob(f"{module}-*.dist-info")), module


def smoke_test(executable: Path, expected_version: str) -> None:
    # Launch outside the repository and with no Python path or external services.
    with tempfile.TemporaryDirectory(prefix="wenyi-sidecar-") as temporary:
        token = secrets.token_hex(32)
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("PYTHON", "WENYI_", "TIKTOKEN", "DATA_GYM"))
            and not k.lower().endswith(("_proxy", "_api_key"))
        }
        # A refused proxy exposes accidental runtime downloads; local HTTP still works.
        for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
            env[key] = "http://127.0.0.1:1"
        env["NO_PROXY"] = "127.0.0.1,localhost"
        env["WENYI_API_TOKEN"] = token
        env["WENYI_DIAGNOSTICS_PROTOCOL"] = "1"
        env["WENYI_DESKTOP_ENGINE_VERSION"] = expected_version
        # Keep platform-default lookups private too; --data-dir owns all app data.
        profile = Path(temporary) / "profile"
        profile.mkdir()
        env["HOME"] = env["USERPROFILE"] = str(profile)
        env.pop("XDG_DATA_HOME", None)
        smoke_launch(executable, Path(temporary) / "workspace", env)
        # A real filesystem error exercises ASGI startup failure in the frozen
        # engine, without shipping a test-only fault switch or touching user data.
        blocked = Path(temporary) / "fake-private-workspace"
        (blocked / "locks" / ".desktop.lock").mkdir(parents=True)
        smoke_launch(executable, blocked, env, failed_stage="runtime")
        # Keep the release/SCM version and change only the local identity. The
        # frozen runtime must still refuse it over stdout with stderr discarded.
        separator = "." if "+" in expected_version else "+"
        wrong = expected_version + separator + "otherbuild"
        smoke_launch(
            executable,
            Path(temporary) / "version-mismatch",
            {**env, "WENYI_DESKTOP_ENGINE_VERSION": wrong},
            failed_stage="application",
            failure_code="version_mismatch",
        )


def smoke_launch(
    executable: Path,
    workspace: Path,
    env: dict[str, str],
    *,
    failed_stage: str | None = None,
    failure_code: str | None = None,
) -> None:
    token = env["WENYI_API_TOKEN"]
    with subprocess.Popen(
        [str(executable), "--data-dir", str(workspace)],
        cwd=workspace.parent,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        # Match the native parent: diagnosis must work with stderr discarded.
        stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        text=True,
    ) as child:
        lines: queue.Queue[str] = queue.Queue()

        def collect() -> None:
            while True:
                line = child.stdout.readline(16 * 1024 + 1)
                lines.put(line)
                if not line:
                    return

        reader = threading.Thread(target=collect, daemon=True)
        reader.start()
        observations = []
        startup_failures = []
        ready_seen = False
        deadline = time.monotonic() + 60
        try:
            while True:
                line = lines.get(timeout=max(0, deadline - time.monotonic()))
                if not line:
                    break
                assert len(line) <= 16 * 1024, "Oversized sidecar protocol frame"
                assert token not in line and str(workspace) not in line
                if line.startswith("WENYI_DIAGNOSTIC "):
                    observations.append(json.loads(line.removeprefix("WENYI_DIAGNOSTIC ")))
                    continue
                if line.startswith("WENYI_FAILED "):
                    startup_failures.append(json.loads(line.removeprefix("WENYI_FAILED ")))
                    continue
                assert line.startswith("WENYI_READY "), "Unexpected sidecar protocol frame"
                assert failed_stage is None and not ready_seen, "Unexpected ready frame"
                ready = json.loads(line.removeprefix("WENYI_READY "))
                assert ready["protocol"] == 1 and ready["pid"] == child.pid
                ready_seen = True
                base = f"http://127.0.0.1:{ready['port']}"
                http = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                with http.open(f"{base}/health", timeout=10) as response:
                    assert response.status == 200
                smoke_parse(base, token)
                child.stdin.write('{"command":"shutdown"}\n')
                child.stdin.flush()
                deadline = time.monotonic() + 35
            child.wait(timeout=5)
            reader.join(timeout=5)
            assert observations[0]["event"] == "engine_bootstrap"
            assert observations[-1]["event"] == "engine_stopped"
            assert startup_failures == ([] if failure_code is None else [{"code": failure_code}])
            stopped = observations[-1]["attributes"]
            assert stopped["exit_code"] == child.returncode
            failures = [
                row
                for row in observations
                if row["event"] in {"engine_bootstrap_failed", "engine_runtime_failed"}
            ]
            if failed_stage is None:
                assert ready_seen and child.returncode == 0 and not failures
                assert stopped["reason"] == "completed" and stopped["stage"] == "running"
            else:
                assert not ready_seen and child.returncode != 0
                assert len(failures) == 1
                assert failures[0]["attributes"]["stage"] == failed_stage
                if failed_stage == "runtime":
                    assert failures[0]["attributes"]["module"] == "local_runtime"
                if failure_code is not None:
                    assert failures[0]["attributes"]["reason"] == failure_code
                assert failures[0]["attributes"]["line"] > 0
                assert stopped["reason"] == "failed" and stopped["stage"] == "bootstrap"
        except BaseException:
            child.kill()
            child.wait()
            # Do not echo arbitrary process output or its environment.
            raise


def _smoke_epub() -> bytes:
    """Small valid EPUB used to test the packaged parser without external files."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        archive.writestr(
            "META-INF/container.xml",
            '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">'
            '<rootfiles><rootfile full-path="OEBPS/content.opf" '
            'media-type="application/oebps-package+xml"/></rootfiles></container>',
        )
        archive.writestr(
            "OEBPS/content.opf",
            '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid">'
            '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
            '<dc:identifier id="uid">smoke</dc:identifier><dc:title>Offline packaging smoke</dc:title>'
            "<dc:language>en</dc:language></metadata>"
            '<manifest><item id="ch1" href="ch1.xhtml" media-type="application/xhtml+xml"/>'
            '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
            '</manifest><spine><itemref idref="ch1"/></spine></package>',
        )
        archive.writestr(
            "OEBPS/ch1.xhtml",
            '<html xmlns="http://www.w3.org/1999/xhtml" '
            'xmlns:epub="http://www.idpf.org/2007/ops"><head><title>Chapter 1</title></head>'
            "<body><h1>Chapter 1</h1><p>A small synthetic paragraph tests the packaged "
            "tokenizer and EPUB parser.</p></body></html>",
        )
        archive.writestr(
            "OEBPS/nav.xhtml",
            '<html xmlns="http://www.w3.org/1999/xhtml" '
            'xmlns:epub="http://www.idpf.org/2007/ops"><head><title>Contents</title></head>'
            '<body><nav epub:type="toc"><ol><li><a href="ch1.xhtml">Chapter 1</a></li>'
            "</ol></nav></body></html>",
        )
    return buffer.getvalue()


def smoke_parse(base_url: str, token: str) -> None:
    """Upload a synthetic EPUB and wait for the real background parser, without an LLM."""
    boundary = secrets.token_hex(16)
    project = json.dumps(
        {"name": "Offline packaging smoke", "source_lang": "en", "target_lang": "zh"}
    )
    epub = _smoke_epub()
    prefix = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="project"\r\n\r\n'
        f"{project}\r\n--{boundary}\r\n"
        'Content-Disposition: form-data; name="file"; filename="synthetic.epub"\r\n'
        "Content-Type: application/epub+zip\r\n\r\n"
    ).encode()
    payload = prefix + epub + f"\r\n--{boundary}--\r\n".encode()
    # Do not let the invoking shell's proxy affect loopback requests either.
    http = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    headers = {"Authorization": f"Bearer {token}"}
    request = urllib.request.Request(
        f"{base_url}/projects",
        data=payload,
        headers={**headers, "Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    with http.open(request, timeout=10) as response:
        project_id = json.load(response)["id"]
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        request = urllib.request.Request(
            f"{base_url}/projects/{project_id}/preview", headers=headers
        )
        try:
            with http.open(request, timeout=10) as response:
                preview = json.load(response)
            assert preview["fmt"] == "epub"
            assert preview["chapter_count"] > 0 and preview["total_word_count"] > 0
            return
        except urllib.error.HTTPError as error:
            if error.code != 409:
                raise
        with http.open(
            urllib.request.Request(f"{base_url}/projects/{project_id}", headers=headers),
            timeout=10,
        ) as response:
            state = json.load(response)
        assert state["status"] != "error", "Packaged background parse failed"
        time.sleep(0.1)
    raise AssertionError("Packaged background preview did not become ready")


def build() -> None:
    for module in EXCLUDED_MODULES:
        assert find_spec(module) is None, f"Build environment is not isolated: {module}"
    expected_version = os.environ.get("WENYI_BUILD_PYTHON_VERSION")
    if expected_version:
        for package in ("wenyi-core", "wenyi-backend", "wenyi-desktop"):
            assert version(package) == expected_version, f"{package} version drift"
    # Use the isolated build venv, never a developer's already-warm cache.
    cache = Path(sys.prefix) / "share/tiktoken"
    assert not cache.exists(), "Expected a clean build vocabulary cache"
    os.environ["TIKTOKEN_CACHE_DIR"] = str(cache)
    import tiktoken
    from wenyi_core.text.tokens import ENCODING_NAME

    tiktoken.get_encoding(ENCODING_NAME)
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--clean",
            "--onedir",
            "--name",
            "wenyi-engine",
            "--distpath",
            str(DESTINATION),
            "--workpath",
            str(ROOT / ".scratch/desktop-pyinstaller"),
            "--specpath",
            str(ROOT / ".scratch"),
            "--copy-metadata",
            "wenyi-core",
            "--copy-metadata",
            "wenyi-backend",
            "--copy-metadata",
            "wenyi-desktop",
            "--collect-data",
            "wenyi_core",
            "--collect-submodules",
            "wenyi_core.llm.providers",
            # ``from wenyi_core import Translator`` resolves the step when it is first used.
            "--collect-submodules",
            "wenyi_core.steps",
            "--collect-submodules",
            "uvicorn",
            "--collect-submodules",
            "tiktoken_ext",
            "--collect-submodules",
            "keyring.backends",
            # keyring's Windows backend loads win32ctypes through its meta-path
            # redirector; collect both concrete backends for the frozen sidecar.
            "--collect-submodules",
            "win32ctypes",
            "--add-data",
            f"{cache}{os.pathsep}tiktoken_cache",
            *(argument for module in EXCLUDED_MODULES for argument in ("--exclude-module", module)),
            str(ROOT / "scripts/dev/desktop_entry.py"),
        ],
        check=True,
        cwd=ROOT,
    )
    directory = DESTINATION / "wenyi-engine"
    verify_bundle(directory)
    smoke_test(
        directory / ("wenyi-engine.exe" if sys.platform == "win32" else "wenyi-engine"),
        expected_version or version("wenyi-desktop"),
    )
    print(
        "Desktop sidecar: metadata, resources, version handshake, diagnostics, "
        "offline EPUB parse/preview, shutdown and startup failure verified."
    )


def main() -> None:
    if sys.argv[1:] == ["--isolated-build"]:
        build()
        return
    if sys.argv[1:]:
        raise SystemExit("Usage: python scripts/dev/desktop_sidecar.py")
    with tempfile.TemporaryDirectory(prefix="wenyi-desktop-build-") as temporary:
        environment = Path(temporary) / "venv"
        env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
        env["UV_PROJECT_ENVIRONMENT"] = str(environment)
        subprocess.run(
            [
                "uv",
                "sync",
                "--locked",
                "--package",
                "wenyi-desktop",
                "--no-dev",
                "--no-editable",
                # Local wheel cache keys do not include every source/tag change.
                # Always freeze the current workspace, not an earlier cached wheel.
                "--reinstall-package",
                "wenyi-core",
                "--reinstall-package",
                "wenyi-backend",
                "--reinstall-package",
                "wenyi-desktop",
                "--python",
                sys.executable,
            ],
            check=True,
            cwd=ROOT,
            env=env,
        )
        python = environment / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
        subprocess.run(
            ["uv", "pip", "install", "--python", str(python), "pyinstaller==6.19.0"],
            check=True,
            cwd=ROOT,
            env=env,
        )
        subprocess.run(
            [str(python), str(Path(__file__).resolve()), "--isolated-build"],
            check=True,
            cwd=ROOT,
            env=env,
        )


if __name__ == "__main__":
    main()
