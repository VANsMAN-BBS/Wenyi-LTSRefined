# Data directories and safety

A Wenyi Personal data root contains:

| Path | Purpose |
| --- | --- |
| `catalog.sqlite3` | Application catalog: project registration, locations, job/export records, global settings and credential references |
| `glossary/catalog.sqlite3` | Independent shared glossary libraries and project-to-library links |
| `projects/<project-id>/state.sqlite3` | Project translation state, chapters, review artifacts, task pins, usage and events |
| `projects/<project-id>/source-*.epub` | Original uploaded book copy |
| `projects/<project-id>/exports/` | Explicit exported editions |
| `locks/` and project folders | OS writer locks and diagnostic owner files |
| runtime/log folders | Local logs and recovery metadata |

The default data root is `%LOCALAPPDATA%\WenyiPersonal\Desktop`. Pass `--data-dir <folder>` to use another
root. The program installation directory and the data root are independent.

The data root is separate from upstream Wenyi's `%LOCALAPPDATA%\Wenyi\Desktop` directory; the two
products do not share catalogs, projects, credentials or locks.

## Safety invariants

- Each project has one writer at a time enforced by an OS file lock that works across processes.
  Different projects can write concurrently.
- A project's SQLite state supports WAL, integrity checks and recoverable short transactions.
  Forced process termination releases OS locks and preserves committed translations; uncommitted
  transactions roll back.
- Shared glossary libraries are independent of projects. Deleting a project removes only its link
  to a shared library, never the library or its terms.
- A task pins its glossary terms at admission. Editing a library later does not change a running
  task, and resuming uses the original pin.
- No automatic database backups are scheduled. To back up, close Wenyi and copy the data root or a
  project folder manually. Uninstalling keeps user data by default.

Do not place the data root inside the program folder. Old version databases are not silently
migrated; keep an old copy if you want to inspect it with its original version.
