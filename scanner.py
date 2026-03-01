"""
Music folder scanner: detects duplicates, similar names, naming convention
violations, and audio tag issues. All operations are read-only.
"""

from __future__ import annotations

import os
import re
from collections import defaultdict
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from enum import Enum
from pathlib import Path
from typing import Callable, Optional

try:
    import mutagen
    from mutagen.id3 import ID3, ID3NoHeaderError
    from mutagen.mp3 import MP3
    from mutagen.aiff import AIFF
    from mutagen.flac import FLAC
    from mutagen.oggvorbis import OggVorbis
    from mutagen.wave import WAVE
    from mutagen.mp4 import MP4
    MUTAGEN_AVAILABLE = True
except ImportError:
    MUTAGEN_AVAILABLE = False

AUDIO_EXTENSIONS = {".mp3", ".aiff", ".aif", ".wav", ".flac", ".ogg", ".m4a", ".alac"}

SIMILARITY_THRESHOLD = 0.90

# Strict naming convention patterns:
#   "Artist - Track (Original Mix)"
#   "Artist1, Artist2 - Track (Artist3 Remix)"
#   "Artist - Track (VIP)"
STRICT_PATTERN = re.compile(r"^.+\s-\s.+\s\(.+\)$")
LEADING_TRAILING_SPACE_PATTERN = re.compile(r"^\s+|\s+$")

# How often (in files) to emit a progress update during per-file steps.
_PROGRESS_INTERVAL = 50

# Progress callback type:
#   step       : 1-based step index
#   total_steps: total number of steps (5)
#   files_done : files processed so far in this step
#   total_files: total audio files
#   message    : human-readable step label
ProgressCallback = Callable[[int, int, int, int, str], None]


class IssueKind(Enum):
    DUPLICATE = "Duplikate"
    SIMILAR = "Ähnliche Namen"
    NAMING = "Benennung"
    TAGS = "Tags"
    COVERS = "Covers"


@dataclass
class Issue:
    kind: IssueKind
    files: list[str]
    description: str
    details: list[str] = field(default_factory=list)


@dataclass
class ScanResult:
    folder: str
    total_files: int
    audio_files: int
    issues: list[Issue] = field(default_factory=list)

    @property
    def issue_count(self) -> int:
        return len(self.issues)

    def by_kind(self, kind: IssueKind) -> list[Issue]:
        return [i for i in self.issues if i.kind == kind]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _stem(path: str) -> str:
    return Path(path).stem


def _load_tags(filepath: str) -> Optional[dict]:
    """Return a dict with 'title', 'artist' keys (strings or None)."""
    if not MUTAGEN_AVAILABLE:
        return None
    ext = Path(filepath).suffix.lower()
    try:
        if ext == ".mp3":
            audio = MP3(filepath)
            tags = audio.tags
            if tags is None:
                return {"title": None, "artist": None, "_missing": True}
            title = str(tags.get("TIT2", ""))
            artist = str(tags.get("TPE1", ""))
            return {
                "title": title.strip() or None,
                "artist": artist.strip() or None,
                "raw_title": title,
                "raw_artist": artist,
            }
        elif ext in {".aiff", ".aif"}:
            audio = AIFF(filepath)
            tags = audio.tags
            if tags is None:
                return {"title": None, "artist": None, "_missing": True}
            title = str(tags.get("TIT2", ""))
            artist = str(tags.get("TPE1", ""))
            return {
                "title": title.strip() or None,
                "artist": artist.strip() or None,
                "raw_title": title,
                "raw_artist": artist,
            }
        elif ext == ".wav":
            audio = WAVE(filepath)
            tags = audio.tags
            if tags is None:
                return {"title": None, "artist": None, "_missing": True}
            title = str(tags.get("TIT2", ""))
            artist = str(tags.get("TPE1", ""))
            return {
                "title": title.strip() or None,
                "artist": artist.strip() or None,
                "raw_title": title,
                "raw_artist": artist,
            }
        elif ext == ".flac":
            audio = FLAC(filepath)
            title_list = audio.get("title", [])
            artist_list = audio.get("artist", [])
            title = title_list[0] if title_list else ""
            artist = artist_list[0] if artist_list else ""
            return {
                "title": title.strip() or None,
                "artist": artist.strip() or None,
                "raw_title": title,
                "raw_artist": artist,
            }
        elif ext == ".ogg":
            audio = OggVorbis(filepath)
            title_list = audio.get("title", [])
            artist_list = audio.get("artist", [])
            title = title_list[0] if title_list else ""
            artist = artist_list[0] if artist_list else ""
            return {
                "title": title.strip() or None,
                "artist": artist.strip() or None,
                "raw_title": title,
                "raw_artist": artist,
            }
    except Exception:
        pass
    return None


def _artist_group(stem: str) -> str:
    """Return the artist prefix (before ' - ') for grouping, lowercased."""
    if " - " in stem:
        return stem.split(" - ", 1)[0].lower().strip()
    # Fall back to first 2 characters so ungrouped files stay manageable
    return stem[:2].lower()


# ---------------------------------------------------------------------------
# Individual checks
# ---------------------------------------------------------------------------

def _check_duplicates(
    audio_files: list[str],
    progress: ProgressCallback,
    step: int,
    total_steps: int,
) -> list[Issue]:
    """Group files by lowercased stem. Multiple files with same stem = duplicate."""
    label = "Duplikate prüfen..."
    groups: dict[str, list[str]] = defaultdict(list)
    total = len(audio_files)
    for idx, fp in enumerate(audio_files):
        key = _stem(fp).lower()
        groups[key].append(fp)
        if idx % _PROGRESS_INTERVAL == 0 or idx == total - 1:
            progress(step, total_steps, idx + 1, total, label)

    issues = []
    for stem_key, paths in groups.items():
        if len(paths) > 1:
            exts = [Path(p).suffix.lower() for p in paths]
            issues.append(Issue(
                kind=IssueKind.DUPLICATE,
                files=sorted(paths),
                description=_stem(paths[0]),
                details=[f"Gleicher Name in {len(paths)} Formaten: {', '.join(exts)}"],
            ))
    return issues


def _check_similar_names(
    audio_files: list[str],
    progress: ProgressCallback,
    step: int,
    total_steps: int,
) -> list[Issue]:
    """Find pairs of files with very similar stems.

    Performance: instead of O(n²) brute-force, group by artist prefix so
    comparisons only happen within the same artist group. For a typical music
    collection this reduces 50M comparisons to a few hundred per group.
    """
    label = "Ähnliche Namen prüfen..."
    total = len(audio_files)

    # Build unique-stem map
    stem_to_files: dict[str, list[str]] = {}
    for fp in audio_files:
        key = _stem(fp).lower()
        stem_to_files.setdefault(key, []).append(fp)

    # Bucket unique stems by artist group
    buckets: dict[str, list[tuple[str, list[str]]]] = defaultdict(list)
    for stem, files in stem_to_files.items():
        buckets[_artist_group(stem)].append((stem, files))

    issues = []
    seen_stem_pairs: set[frozenset] = set()
    processed = 0
    all_groups = list(buckets.values())

    for group in all_groups:
        for i, (stem_a, files_a) in enumerate(group):
            for stem_b, files_b in group[i + 1:]:
                if stem_a == stem_b:
                    continue
                pair = frozenset({stem_a, stem_b})
                if pair in seen_stem_pairs:
                    continue
                ratio = SequenceMatcher(None, stem_a, stem_b).ratio()
                if ratio >= SIMILARITY_THRESHOLD:
                    seen_stem_pairs.add(pair)
                    all_f = sorted(files_a + files_b)
                    issues.append(Issue(
                        kind=IssueKind.SIMILAR,
                        files=all_f,
                        description=f"{_stem(files_a[0])}  <->  {_stem(files_b[0])}",
                        details=[f"Ähnlichkeit: {ratio:.0%}"],
                    ))
        processed += len(group)
        if processed % _PROGRESS_INTERVAL == 0 or processed >= total:
            progress(step, total_steps, min(processed, total), total, label)

    return issues


def _check_naming(
    audio_files: list[str],
    progress: ProgressCallback,
    step: int,
    total_steps: int,
) -> list[Issue]:
    """Validate filenames against the strict naming convention."""
    label = "Dateinamen prüfen..."
    issues = []
    total = len(audio_files)
    for idx, fp in enumerate(audio_files):
        stem = Path(fp).stem
        problems = []

        if LEADING_TRAILING_SPACE_PATTERN.search(stem):
            problems.append("Leerzeichen am Anfang oder Ende des Dateinamens")

        clean_stem = stem.strip()

        if " - " not in clean_stem:
            problems.append('Trennzeichen " - " fehlt (erwartet: Artist - Track (Mix))')
        else:
            if not STRICT_PATTERN.match(clean_stem):
                problems.append(
                    "Format nicht erkannt. Erwartet: "
                    '"Artist - Track (Original Mix)" / "(Artist Remix)" / "(VIP)"'
                )

        if problems:
            issues.append(Issue(
                kind=IssueKind.NAMING,
                files=[fp],
                description=stem if stem else Path(fp).name,
                details=problems,
            ))

        if idx % _PROGRESS_INTERVAL == 0 or idx == total - 1:
            progress(step, total_steps, idx + 1, total, label)

    return issues


def _check_tags(
    audio_files: list[str],
    progress: ProgressCallback,
    step: int,
    total_steps: int,
) -> list[Issue]:
    """Check audio tags for missing or whitespace-padded values."""
    label = "Audio-Tags prüfen..."
    issues = []
    total = len(audio_files)
    for idx, fp in enumerate(audio_files):
        ext = Path(fp).suffix.lower()
        if ext in {".mp3", ".aiff", ".aif", ".wav", ".flac", ".ogg"}:
            tags = _load_tags(fp)
            if tags is not None:
                problems = []
                if tags.get("_missing"):
                    problems.append("Keine Tags vorhanden (kein ID3/Metadaten-Header)")
                else:
                    raw_title = tags.get("raw_title", "") or ""
                    raw_artist = tags.get("raw_artist", "") or ""

                    if not tags.get("title"):
                        problems.append("Tag 'Title' fehlt oder ist leer")
                    elif raw_title != raw_title.strip():
                        problems.append(f"Tag 'Title' hat Leerzeichen am Rand: '{raw_title}'")

                    if not tags.get("artist"):
                        problems.append("Tag 'Artist' fehlt oder ist leer")
                    elif raw_artist != raw_artist.strip():
                        problems.append(f"Tag 'Artist' hat Leerzeichen am Rand: '{raw_artist}'")

                if problems:
                    issues.append(Issue(
                        kind=IssueKind.TAGS,
                        files=[fp],
                        description=Path(fp).name,
                        details=problems,
                    ))

        if idx % _PROGRESS_INTERVAL == 0 or idx == total - 1:
            progress(step, total_steps, idx + 1, total, label)

    return issues


def _count_covers(filepath: str) -> int:
    """Return the number of embedded cover images, or -1 if unreadable."""
    if not MUTAGEN_AVAILABLE:
        return -1
    ext = Path(filepath).suffix.lower()
    try:
        if ext == ".mp3":
            audio = MP3(filepath)
            if audio.tags is None:
                return 0
            return len(audio.tags.getall("APIC"))
        elif ext in {".aiff", ".aif"}:
            audio = AIFF(filepath)
            if audio.tags is None:
                return 0
            return len(audio.tags.getall("APIC"))
        elif ext == ".wav":
            audio = WAVE(filepath)
            if audio.tags is None:
                return 0
            return len(audio.tags.getall("APIC"))
        elif ext == ".flac":
            audio = FLAC(filepath)
            return len(audio.pictures)
        elif ext in {".m4a", ".alac"}:
            audio = MP4(filepath)
            if audio.tags is None:
                return 0
            return len(audio.tags.get("covr", []))
    except Exception:
        return -1
    return -1   # format not checked (ogg, etc.)


def _check_covers(
    audio_files: list[str],
    progress: ProgressCallback,
    step: int,
    total_steps: int,
) -> list[Issue]:
    """Report files with no cover art or more than one embedded cover."""
    label = "Cover-Bilder prüfen..."
    issues = []
    total = len(audio_files)
    supported_ext = {".mp3", ".aiff", ".aif", ".wav", ".flac", ".m4a", ".alac"}

    for idx, fp in enumerate(audio_files):
        if Path(fp).suffix.lower() in supported_ext:
            n = _count_covers(fp)
            if n == 0:
                issues.append(Issue(
                    kind=IssueKind.COVERS,
                    files=[fp],
                    description=Path(fp).name,
                    details=["Kein Cover eingebettet"],
                ))
            elif n > 1:
                issues.append(Issue(
                    kind=IssueKind.COVERS,
                    files=[fp],
                    description=Path(fp).name,
                    details=[f"{n} Cover-Bilder eingebettet (erwartet: 1)"],
                ))

        if idx % _PROGRESS_INTERVAL == 0 or idx == total - 1:
            progress(step, total_steps, idx + 1, total, label)

    return issues


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

TOTAL_STEPS = 5


class Scanner:
    """Runs all checks on a folder and emits per-file progress via a callback.

    Callback signature:
        callback(step, total_steps, files_done, total_files, message)
    """

    def __init__(self, progress_callback: ProgressCallback | None = None):
        self._progress: ProgressCallback = progress_callback or (lambda *_: None)

    def scan(self, folder: str) -> ScanResult:
        folder_path = Path(folder)
        all_files = [str(p) for p in folder_path.iterdir() if p.is_file()]
        audio_files = [f for f in all_files if Path(f).suffix.lower() in AUDIO_EXTENSIONS]

        result = ScanResult(
            folder=folder,
            total_files=len(all_files),
            audio_files=len(audio_files),
        )

        if not audio_files:
            self._progress(TOTAL_STEPS, TOTAL_STEPS, 0, 0, "Fertig – keine Audio-Dateien gefunden.")
            return result

        total = len(audio_files)

        # Emit initial state so UI can set its range
        self._progress(0, TOTAL_STEPS, 0, total, "Starte Scan...")

        steps = [
            (1, _check_duplicates),
            (2, _check_similar_names),
            (3, _check_naming),
            (4, _check_tags),
            (5, _check_covers),
        ]
        for step_num, fn in steps:
            result.issues.extend(fn(audio_files, self._progress, step_num, TOTAL_STEPS))

        self._progress(TOTAL_STEPS, TOTAL_STEPS, total, total, "Fertig.")
        return result
