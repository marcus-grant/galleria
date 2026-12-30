# src/galleria/models/normpic.py
"""
Records for pics read from a NormPic manifest.

Author: Marcus Grant
Created: 2026-08-17
License: AGPL-3.0-or-later
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

# Values of timestamp_source that do not say when a photo was taken.
GUESSED_SOURCES = ("filesystem", "unknown")

# Stands in for an unknown time in a sort key, where all are equal.
NO_TIME = datetime.max.replace(tzinfo=timezone.utc)


@dataclass
class Pic:
    """A single pic read from a manifest."""

    hash: str
    relative_path: Path
    size_bytes: int
    mtime: datetime
    timestamp: datetime | None = None
    timestamp_source: str | None = None

    @property
    def taken_at(self) -> datetime | None:
        """When the pic was taken, or None when that is not known.

        This is the one statement of what counts as known: a timestamp,
        unless its source is a guess. A timestamp without a source
        counts. The mtime never does.
        """
        return None if self.timestamp_source in GUESSED_SOURCES else self.timestamp


def capture_order(taken_at: datetime | None, key: Path) -> tuple[bool, datetime, Path]:
    """Return the sort key that every ordering of photos uses.

    Known times come first, oldest first, with ties broken on key.
    Everything without a known time follows, ordered by key alone.
    """
    unknown = taken_at is None
    return unknown, NO_TIME if unknown else taken_at, key


@dataclass
class NormpicManifest:
    """A manifest's pics and the collection they belong to."""

    version: str
    collection_name: str
    collection_root: Path
    generated_at: datetime
    pics: list[Pic]
