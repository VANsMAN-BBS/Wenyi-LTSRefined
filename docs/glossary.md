# Glossary libraries

Wenyi Personal separates project-local terms from shared glossary libraries.

- A project's local terms are stored in its `state.sqlite3` glossary table and edited from the
  project Glossary page.
- Shared libraries live in the independent `glossary/catalog.sqlite3` root. Create, rename, edit,
  delete and export/import libraries as JSON or CSV. One project can link multiple libraries and
  multiple projects can link the same library.
- The effective task glossary combines project-local terms and enabled linked library terms in a
  deterministic snapshot. The snapshot is pinned to the project database at task admission.
- Editing a library after a task started does not alter that task. If the pin is missing or
  corrupt on resume, the task fails with a clear `glossary_pin_unavailable` error instead of
  reading a newer live glossary.
- Terms newly extracted by a running task are kept in a task-scoped overlay so later batches and
  glossary notes can use them without modifying the original pin.
- Deleting a project unlinks its libraries but leaves shared libraries and their terms intact.

Glossary export formats are JSON and CSV. Anki deck export is not part of Wenyi Personal.
