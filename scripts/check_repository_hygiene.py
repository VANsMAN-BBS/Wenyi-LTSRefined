"""Verify the tracked public repository contains only product files and no obvious secrets."""

from __future__ import annotations

import fnmatch
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN_PATHS = (
    ".env",
    ".env.*",
    "*.sqlite3",
    "*.db",
    "*.epub",
    "*.pdf",
    "*.docx",
    "*.fb2",
    "*.pyd",
    "*.dll",
    "node_modules/*",
    "target/*",
    "dist/*",
    "apps/desktop/sidecar/*",
    "maintenance/*",
    ".agents/*",
    "AGENTS.md",
    "*.log",
)
TEXT_SUFFIXES = {
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".mjs",
    ".json",
    ".toml",
    ".yaml",
    ".yml",
    ".md",
    ".rs",
    ".txt",
    ".html",
    ".css",
    ".nsi",
    ".nsh",
    ".ps1",
    ".sh",
    ".xml",
    ".cfg",
}
SECRET_PATTERNS = (
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{30,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{30,}"),
    re.compile(
        r"(?i)(?:api[_-]?key|token|secret|password)\s*[:=]\s*['\"]"
        r"([A-Za-z0-9_\-]{24,})['\"]"
    ),
)
PLACEHOLDER_MARKERS = ("fake", "fixture", "example", "dummy", "not-a-real", "placeholder")
LOCAL_PATH_PATTERN = re.compile(r"[A-Za-z]:\\(?:Users\\van\\|Opencode_project\\|Studio\\)", re.I)


def tracked_files() -> list[str]:
    output = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT)
    return [item for item in output.decode("utf-8").split("\0") if item]


def main() -> int:
    errors: list[str] = []
    for rel in tracked_files():
        path = ROOT / rel
        if any(fnmatch.fnmatch(rel, pattern) for pattern in FORBIDDEN_PATHS):
            errors.append(f"forbidden path: {rel}")
            continue
        if not path.is_file() or path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            if rel.endswith((".png", ".svg", ".ico")):
                continue
            errors.append(f"non-utf8 text: {rel}")
            continue
        for pattern in SECRET_PATTERNS:
            match = pattern.search(text)
            if match:
                value = (match.group(1) if match.groups() else "").lower()
                if any(marker in value for marker in PLACEHOLDER_MARKERS):
                    continue
                errors.append(f"possible secret in {rel}: {match.group(0)[:12]}...")
        if path.suffix.lower() not in {".md", ".json", ".lock"} and LOCAL_PATH_PATTERN.search(text):
            errors.append(f"local absolute path in {rel}")
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print("Repository hygiene checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
