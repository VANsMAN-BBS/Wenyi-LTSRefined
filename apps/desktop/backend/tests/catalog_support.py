"""Synthetic project directories for the catalog recovery and import suites.

The project builder lives here rather than in either collected suite so the two
can share one fixture without importing each other's test module.
"""

import hashlib
import json

from conftest_fixture_epub import epub_chapters
from wenyi_core.models.document import Chapter, Document, Segment
from wenyi_core.storage.sqlite import SqliteStorage
from wenyi_desktop import paths


def orphan(workspace, pid="a" * 16, *, initialized=True, done=False):
    directory = workspace / "projects" / pid
    directory.mkdir(parents=True)
    paths.marker_in(directory).write_text(
        json.dumps({"pid": pid, "schema_version": paths.PROJECT_SCHEMA_VERSION}),
        encoding="utf-8",
    )
    source = directory / f"source-{'b' * 32}.epub"
    source.write_bytes(epub_chapters([("Chapter", "A short original.")], title="Example"))
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    storage = SqliteStorage(str(directory))
    try:
        if initialized:
            storage.init_from_document(
                Document(
                    title="Example",
                    source_path=str(source),
                    fmt="epub",
                    source_lang="en",
                    target_lang="zh",
                    chapters=[
                        Chapter(
                            index=0,
                            title="Chapter",
                            segments=[Segment(index=0, source="A short original.")],
                        )
                    ],
                    meta={"epub_objects": 1},
                )
            )
            if done:
                chapter = storage.load_chapter(0)
                chapter.segments[0].target = "一小段原文。"
                storage.save_chapter_with_status(chapter, "done")
        else:
            storage.write_artifact(
                "preview.json", {"title": "Example", "fmt": "epub", "source_lang": "en"}
            )
            storage.write_artifact("initializing.json", {"source_sha256": digest})
    finally:
        storage.close()
    return directory, source, digest
