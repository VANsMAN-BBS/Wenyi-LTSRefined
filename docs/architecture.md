# Architecture

Wenyi Personal is a self-contained Windows desktop application. The Tauri shell starts a bundled
Python sidecar on a private loopback port and manages its lifecycle. The WebView frontend talks to
that local HTTP API and native IPC commands; no external daemon is required.

```text
apps/desktop/frontend  ──HTTP/IPC──>  apps/desktop/src (Tauri/Rust)
                                             │
                                             ▼
                                  wenyi_desktop sidecar
                                  (catalog + loopback API)
                                             │
                                             ▼
                 wenyi_backend contracts/services ──> wenyi_core
                                             │
                                             ▼
                              EPUB engine, Review, glossary,
                              SQLite state, project locks
```

## Data ownership

- Application catalog: `catalog.sqlite3` stores project registration, locations, jobs, exports
  and global settings. Credentials store only references/modes, never plaintext keys.
- Per-project state: each project owns `state.sqlite3` with chapters, review artifacts, usage,
  events and pinned glossary snapshots. A project writer holds an OS file lock; different projects
  use independent locks and can run concurrently.
- Shared glossary: `glossary/catalog.sqlite3` stores libraries and project links independent of
  project lifecycles.
- Filesystem: original EPUB copies and exported editions live in project folders; the data root
  is separate from the installation directory.

## Reliability

SQLite state uses WAL, short transactions, integrity guards and atomic artifact writes. A task
pins its glossary at admission; resume reuses that pin and copies task-owned extracted terms as a
separate overlay. Review reads consistent snapshots, produces slim list responses and publishes
Autofix changes only through a recoverable index. Forced termination releases OS locks and rolls
back uncommitted transactions while keeping committed translations.

## Product scope

Only EPUB is supported. The repository intentionally excludes CLI, Web API/server, PostgreSQL,
Redis/Arq, Docker, public SDK publishing, Linux/macOS desktop bundles, standalone non-EPUB
importers/exporters, Anki export, automatic updates and automatic backups. HTML rendering modules
remain where they are shared by EPUB internal markup, CSS, images and layout backfill.
