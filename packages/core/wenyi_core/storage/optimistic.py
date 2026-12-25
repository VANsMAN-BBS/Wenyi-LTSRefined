"""Optimistic chapter publication guard.

Public writers serialize through the book lock, and state writes use the short state
lock.  Long-running workflows load a chapter and release the state lock while model
calls run; before writing that chapter image back they verify the persisted chapter
still equals the image they loaded.  A newer committed chapter is never overwritten.
"""

from __future__ import annotations

import hashlib
import json

from ..errors import ChapterWriteConflict
from ..models.document import Chapter
from .protocol import Storage


def chapter_digest(chapter: Chapter) -> str:
    """Return a canonical digest of every persisted chapter field."""
    payload = json.dumps(
        chapter.model_dump(mode="json"),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def save_chapter_if_unchanged(
    store: Storage,
    chapter: Chapter,
    expected_digest: str,
    *,
    status: str | None = None,
) -> str:
    """Save ``chapter`` only when the stored chapter matches ``expected_digest``.

    The check and write share one state transaction on every backend, so a stale
    snapshot raises :class:`ChapterWriteConflict` and leaves the newer chapter intact.
    Returns the saved image digest for the caller's next write.
    """
    error: Exception | None = None
    with store.state_lock():
        current = store.load_chapter(chapter.index)
        if chapter_digest(current) != expected_digest:
            raise ChapterWriteConflict(
                f"Chapter {chapter.index} changed after it was loaded; reload before writing"
            )
        try:
            if status is None:
                store.save_chapter(chapter)
            else:
                store.save_chapter_with_status(chapter, status)
        except Exception as caught:
            # save_chapter owns its commit boundary. If it reported a post-commit
            # failure, keep the committed image and propagate the error after this
            # guard's state transaction exits normally instead of rolling it back.
            error = caught
    if error is not None:
        raise error
    return chapter_digest(chapter)
