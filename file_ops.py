"""
File operations: rename (add mix suffix), delete to recycle bin, open in Mp3tag.
All destructive actions are confirmed by the caller before calling these functions.
"""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

# Matches a bare "VIP" that is NOT already wrapped in parentheses.
# Handles: "Track VIP", "Track VIP Mix" but not "Track (VIP)".
_VIP_RE = re.compile(r'(?<!\()\bVIP\b(?!\))')

try:
    from send2trash import send2trash
    _HAS_SEND2TRASH = True
except ImportError:
    _HAS_SEND2TRASH = False

try:
    import mutagen
    from mutagen.mp3 import MP3
    from mutagen.id3 import TIT2
    from mutagen.aiff import AIFF
    from mutagen.flac import FLAC
    from mutagen.oggvorbis import OggVorbis
    from mutagen.wave import WAVE
    _HAS_MUTAGEN = True
except ImportError:
    _HAS_MUTAGEN = False

# Common Mp3tag install locations on Windows
_MP3TAG_PATHS = [
    r"C:\Program Files\Mp3tag\Mp3tag.exe",
    r"C:\Program Files (x86)\Mp3tag\Mp3tag.exe",
]


# ---------------------------------------------------------------------------
# Mp3tag
# ---------------------------------------------------------------------------

def find_mp3tag() -> Optional[str]:
    """Return the path to Mp3tag.exe, or None if not found."""
    for p in _MP3TAG_PATHS:
        if Path(p).exists():
            return p
    return None


def open_in_mp3tag(filepath: str) -> tuple[bool, str]:
    """Launch Mp3tag with the given file selected. Returns (ok, error)."""
    exe = find_mp3tag()
    if not exe:
        return False, (
            "Mp3tag wurde nicht gefunden.\n"
            "Erwartete Pfade:\n" + "\n".join(_MP3TAG_PATHS)
        )
    try:
        # Pass the file path directly (same as drag-and-drop onto Mp3tag.exe).
        # This opens only the single file, not the whole folder.
        subprocess.Popen([exe, filepath])
        return True, ""
    except Exception as exc:
        return False, str(exc)


# ---------------------------------------------------------------------------
# Delete to recycle bin
# ---------------------------------------------------------------------------

def delete_file(filepath: str) -> tuple[bool, str]:
    """Move file to the Windows Recycle Bin. Returns (ok, error)."""
    path = Path(filepath)
    if not path.exists():
        return False, f"Datei existiert nicht:\n{filepath}"
    try:
        if _HAS_SEND2TRASH:
            send2trash(str(path))
        else:
            # Fallback: PowerShell Recycle Bin via VisualBasic API
            ps_cmd = (
                "Add-Type -AssemblyName Microsoft.VisualBasic; "
                f"[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile("
                f"'{str(path)}', 'OnlyErrorDialogs', 'SendToRecycleBin')"
            )
            result = subprocess.run(
                ["powershell", "-Command", ps_cmd],
                capture_output=True, text=True
            )
            if result.returncode != 0:
                return False, result.stderr.strip() or "Unbekannter Fehler."
        return True, ""
    except Exception as exc:
        return False, str(exc)


# ---------------------------------------------------------------------------
# Fix tag whitespace (strip leading/trailing spaces from Title and Artist)
# ---------------------------------------------------------------------------

def fix_tag_whitespace(filepath: str) -> tuple[bool, str]:
    """Strip leading/trailing whitespace from Title and Artist tags.
    Returns (ok, error_or_summary).
    """
    if not _HAS_MUTAGEN:
        return False, "mutagen nicht verfügbar."
    ext = Path(filepath).suffix.lower()
    if ext not in {".mp3", ".aiff", ".aif", ".wav", ".flac", ".ogg"}:
        return False, f"Format '{ext}' wird nicht unterstützt."
    try:
        if ext == ".mp3":
            from mutagen.id3 import TPE1
            audio = MP3(filepath)
            if audio.tags is None:
                return False, "Keine Tags vorhanden."
            changed = []
            for frame_id, label in [("TIT2", "Title"), ("TPE1", "Artist")]:
                frame = audio.tags.get(frame_id)
                if frame:
                    old = str(frame)
                    new = old.strip()
                    if old != new:
                        audio.tags[frame_id] = frame.__class__(encoding=3, text=new)
                        changed.append(label)
            if changed:
                audio.save()
                return True, f"Leerzeichen entfernt in: {', '.join(changed)}"
            return False, "Keine Leerzeichen gefunden."

        elif ext in {".aiff", ".aif"}:
            from mutagen.id3 import TPE1
            audio = AIFF(filepath)
            if audio.tags is None:
                return False, "Keine Tags vorhanden."
            changed = []
            for frame_id, label in [("TIT2", "Title"), ("TPE1", "Artist")]:
                frame = audio.tags.get(frame_id)
                if frame:
                    old = str(frame)
                    new = old.strip()
                    if old != new:
                        audio.tags[frame_id] = frame.__class__(encoding=3, text=new)
                        changed.append(label)
            if changed:
                audio.save()
                return True, f"Leerzeichen entfernt in: {', '.join(changed)}"
            return False, "Keine Leerzeichen gefunden."

        elif ext == ".wav":
            audio = WAVE(filepath)
            if audio.tags is None:
                return False, "Keine Tags vorhanden."
            changed = []
            for frame_id, label in [("TIT2", "Title"), ("TPE1", "Artist")]:
                frame = audio.tags.get(frame_id)
                if frame:
                    old = str(frame)
                    new = old.strip()
                    if old != new:
                        audio.tags[frame_id] = frame.__class__(encoding=3, text=new)
                        changed.append(label)
            if changed:
                audio.save()
                return True, f"Leerzeichen entfernt in: {', '.join(changed)}"
            return False, "Keine Leerzeichen gefunden."

        elif ext == ".flac":
            audio = FLAC(filepath)
            changed = []
            for key, label in [("title", "Title"), ("artist", "Artist")]:
                vals = audio.get(key, [])
                new_vals = [v.strip() for v in vals]
                if new_vals != vals:
                    audio[key] = new_vals
                    changed.append(label)
            if changed:
                audio.save()
                return True, f"Leerzeichen entfernt in: {', '.join(changed)}"
            return False, "Keine Leerzeichen gefunden."

        elif ext == ".ogg":
            audio = OggVorbis(filepath)
            changed = []
            for key, label in [("title", "Title"), ("artist", "Artist")]:
                vals = audio.get(key, [])
                new_vals = [v.strip() for v in vals]
                if new_vals != vals:
                    audio[key] = new_vals
                    changed.append(label)
            if changed:
                audio.save()
                return True, f"Leerzeichen entfernt in: {', '.join(changed)}"
            return False, "Keine Leerzeichen gefunden."

    except Exception as exc:
        return False, str(exc)

    return False, "Nicht unterstütztes Format."


# ---------------------------------------------------------------------------
# Add mix suffix to filename + Title tag
# ---------------------------------------------------------------------------

def _update_title_tag(filepath: str, new_title: str) -> Optional[str]:
    """Update the Title tag of an audio file. Returns error string or None on success."""
    if not _HAS_MUTAGEN:
        return "mutagen nicht verfügbar – Tag wurde nicht aktualisiert."
    ext = Path(filepath).suffix.lower()
    try:
        if ext == ".mp3":
            audio = MP3(filepath)
            if audio.tags is None:
                audio.add_tags()
            audio.tags["TIT2"] = TIT2(encoding=3, text=new_title)
            audio.save()
        elif ext in {".aiff", ".aif"}:
            audio = AIFF(filepath)
            if audio.tags is None:
                audio.add_tags()
            audio.tags["TIT2"] = TIT2(encoding=3, text=new_title)
            audio.save()
        elif ext == ".wav":
            audio = WAVE(filepath)
            if audio.tags is None:
                audio.add_tags()
            audio.tags["TIT2"] = TIT2(encoding=3, text=new_title)
            audio.save()
        elif ext == ".flac":
            audio = FLAC(filepath)
            audio["title"] = new_title
            audio.save()
        elif ext == ".ogg":
            audio = OggVorbis(filepath)
            audio["title"] = new_title
            audio.save()
        else:
            return f"Tag-Update für Format '{ext}' nicht unterstützt."
    except Exception as exc:
        return str(exc)
    return None


def add_mix_suffix(filepath: str, suffix: str) -> tuple[bool, str, str]:
    """Append *suffix* (e.g. '(Original Mix)') to the filename stem and Title tag.

    Returns:
        (success, new_filepath, error_message)
        On success, new_filepath is the renamed path; on failure it is ''.
    """
    path = Path(filepath)
    if not path.exists():
        return False, "", f"Datei existiert nicht:\n{filepath}"

    stem = path.stem
    ext = path.suffix

    # Normalise: strip existing trailing whitespace from stem
    clean_stem = stem.rstrip()

    # Check if suffix already present (case-insensitive)
    suffix_lower = suffix.lower()
    if clean_stem.lower().endswith(suffix_lower):
        return False, "", f'"{suffix}" ist bereits im Dateinamen vorhanden.'

    new_stem = f"{clean_stem} {suffix}"
    new_path = path.parent / f"{new_stem}{ext}"

    if new_path.exists():
        return False, "", (
            f"Eine Datei mit diesem Namen existiert bereits:\n{new_path.name}"
        )

    # Determine new Title tag value
    tag_error = None
    if _HAS_MUTAGEN:
        # Read current title, fall back to stem if not set
        current_title = _read_title(filepath) or clean_stem
        if not current_title.lower().endswith(suffix_lower):
            new_title = f"{current_title.rstrip()} {suffix}"
            tag_error = _update_title_tag(filepath, new_title)

    # Rename file
    try:
        path.rename(new_path)
    except Exception as exc:
        return False, "", f"Umbenennen fehlgeschlagen: {exc}"

    if tag_error:
        return True, str(new_path), f"Datei umbenannt, aber Tag-Fehler: {tag_error}"
    return True, str(new_path), ""


def _read_title(filepath: str) -> Optional[str]:
    """Read the current Title tag value, or None if unavailable."""
    if not _HAS_MUTAGEN:
        return None
    ext = Path(filepath).suffix.lower()
    try:
        if ext == ".mp3":
            audio = MP3(filepath)
            if audio.tags:
                return str(audio.tags.get("TIT2", "")) or None
        elif ext in {".aiff", ".aif"}:
            audio = AIFF(filepath)
            if audio.tags:
                return str(audio.tags.get("TIT2", "")) or None
        elif ext == ".wav":
            audio = WAVE(filepath)
            if audio.tags:
                return str(audio.tags.get("TIT2", "")) or None
        elif ext == ".flac":
            audio = FLAC(filepath)
            titles = audio.get("title", [])
            return titles[0] if titles else None
        elif ext == ".ogg":
            audio = OggVorbis(filepath)
            titles = audio.get("title", [])
            return titles[0] if titles else None
    except Exception:
        pass
    return None


# ---------------------------------------------------------------------------
# Fix bare "VIP" → "(VIP)" in filename and Title tag
# ---------------------------------------------------------------------------

def fix_vip_brackets(filepath: str) -> tuple[bool, str, str]:
    """Replace bare 'VIP' with '(VIP)' in the filename stem and Title tag.

    Returns:
        (success, new_filepath, error_or_info)
        new_filepath equals filepath when only the tag was changed (no rename needed).
    """
    path = Path(filepath)
    if not path.exists():
        return False, "", f"Datei existiert nicht:\n{filepath}"

    stem = path.stem
    ext  = path.suffix
    changes = []

    # ── Filename ────────────────────────────────────────────────────
    new_stem, n_renames = _VIP_RE.subn("(VIP)", stem)
    if n_renames == 0:
        return False, "", 'Kein bare "VIP" im Dateinamen gefunden.'

    new_path = path.parent / f"{new_stem}{ext}"
    if new_path != path:
        if new_path.exists():
            return False, "", (
                f"Eine Datei mit diesem Namen existiert bereits:\n{new_path.name}"
            )
        try:
            path.rename(new_path)
            changes.append("Dateiname")
        except Exception as exc:
            return False, "", f"Umbenennen fehlgeschlagen: {exc}"

    # ── Title tag ───────────────────────────────────────────────────
    tag_changed = False
    if _HAS_MUTAGEN:
        current_title = _read_title(str(new_path))
        if current_title:
            new_title, n_tag = _VIP_RE.subn("(VIP)", current_title)
            if n_tag > 0:
                err = _update_title_tag(str(new_path), new_title)
                if err:
                    return True, str(new_path), f"Datei umbenannt, aber Tag-Fehler: {err}"
                changes.append("Title-Tag")
                tag_changed = True

    summary = " und ".join(changes) + " aktualisiert." if changes else "Keine Änderungen."
    return True, str(new_path), summary


# ---------------------------------------------------------------------------
# Cover management
# ---------------------------------------------------------------------------

APIC_TYPE_NAMES: dict[int, str] = {
    0: "Sonstiges",
    1: "Icon (32×32)",
    2: "Anderes Icon",
    3: "Cover (Vorne)",
    4: "Cover (Hinten)",
    5: "Booklet",
    6: "Media (Label)",
    7: "Lead Artist",
    8: "Artist",
    9: "Conductor",
    10: "Band / Orchestra",
    11: "Composer",
    12: "Lyricist",
    13: "Recording Location",
    14: "During Recording",
    15: "During Performance",
    16: "Video Screen Capture",
    17: "A Bright Coloured Fish",
    18: "Illustration",
    19: "Band Logotype",
    20: "Publisher Logotype",
}


@dataclass
class CoverInfo:
    index: int          # position within the file's cover list
    data: bytes         # raw image bytes
    mime: str           # e.g. "image/jpeg"
    type_id: int        # APIC/FLAC picture type code
    type_name: str      # human-readable type

    @property
    def size_kb(self) -> float:
        return len(self.data) / 1024


def get_covers(filepath: str) -> tuple[list[CoverInfo], str]:
    """Read all embedded covers from an audio file.
    Returns (covers, error). Error is '' on success."""
    if not _HAS_MUTAGEN:
        return [], "mutagen nicht verfügbar."
    ext = Path(filepath).suffix.lower()
    covers: list[CoverInfo] = []
    try:
        if ext == ".mp3":
            audio = MP3(filepath)
            if not audio.tags:
                return [], ""
            for i, frame in enumerate(audio.tags.getall("APIC")):
                covers.append(CoverInfo(
                    index=i, data=bytes(frame.data),
                    mime=frame.mime, type_id=frame.type,
                    type_name=APIC_TYPE_NAMES.get(frame.type, f"Typ {frame.type}"),
                ))

        elif ext in {".aiff", ".aif"}:
            audio = AIFF(filepath)
            if not audio.tags:
                return [], ""
            for i, frame in enumerate(audio.tags.getall("APIC")):
                covers.append(CoverInfo(
                    index=i, data=bytes(frame.data),
                    mime=frame.mime, type_id=frame.type,
                    type_name=APIC_TYPE_NAMES.get(frame.type, f"Typ {frame.type}"),
                ))

        elif ext == ".wav":
            audio = WAVE(filepath)
            if not audio.tags:
                return [], ""
            for i, frame in enumerate(audio.tags.getall("APIC")):
                covers.append(CoverInfo(
                    index=i, data=bytes(frame.data),
                    mime=frame.mime, type_id=frame.type,
                    type_name=APIC_TYPE_NAMES.get(frame.type, f"Typ {frame.type}"),
                ))

        elif ext == ".flac":
            audio = FLAC(filepath)
            for i, pic in enumerate(audio.pictures):
                covers.append(CoverInfo(
                    index=i, data=bytes(pic.data),
                    mime=pic.mime, type_id=pic.type,
                    type_name=APIC_TYPE_NAMES.get(pic.type, f"Typ {pic.type}"),
                ))

        elif ext in {".m4a", ".alac"}:
            audio = MP4(filepath)
            if not audio.tags:
                return [], ""
            for i, item in enumerate(audio.tags.get("covr", [])):
                mime = "image/jpeg" if int(item.imageformat) == 13 else "image/png"
                covers.append(CoverInfo(
                    index=i, data=bytes(item),
                    mime=mime, type_id=3,
                    type_name="Cover (Vorne)",
                ))

    except Exception as exc:
        return [], str(exc)

    return covers, ""


def keep_cover(filepath: str, keep_index: int) -> tuple[bool, str]:
    """Remove all embedded covers except the one at keep_index.
    Returns (ok, error)."""
    if not _HAS_MUTAGEN:
        return False, "mutagen nicht verfügbar."
    ext = Path(filepath).suffix.lower()
    try:
        if ext == ".mp3":
            from mutagen.id3 import APIC as _APIC
            audio = MP3(filepath)
            if not audio.tags:
                return False, "Keine Tags vorhanden."
            frames = audio.tags.getall("APIC")
            if keep_index >= len(frames):
                return False, "Ungültiger Index."
            keep = frames[keep_index]
            audio.tags.delall("APIC")
            audio.tags.add(keep)
            audio.save()

        elif ext in {".aiff", ".aif"}:
            audio = AIFF(filepath)
            if not audio.tags:
                return False, "Keine Tags vorhanden."
            frames = audio.tags.getall("APIC")
            if keep_index >= len(frames):
                return False, "Ungültiger Index."
            keep = frames[keep_index]
            audio.tags.delall("APIC")
            audio.tags.add(keep)
            audio.save()

        elif ext == ".wav":
            audio = WAVE(filepath)
            if not audio.tags:
                return False, "Keine Tags vorhanden."
            frames = audio.tags.getall("APIC")
            if keep_index >= len(frames):
                return False, "Ungültiger Index."
            keep = frames[keep_index]
            audio.tags.delall("APIC")
            audio.tags.add(keep)
            audio.save()

        elif ext == ".flac":
            audio = FLAC(filepath)
            pics = list(audio.pictures)
            if keep_index >= len(pics):
                return False, "Ungültiger Index."
            keep = pics[keep_index]
            audio.clear_pictures()
            audio.add_picture(keep)
            audio.save()

        elif ext in {".m4a", ".alac"}:
            audio = MP4(filepath)
            if not audio.tags:
                return False, "Keine Tags vorhanden."
            items = audio.tags.get("covr", [])
            if keep_index >= len(items):
                return False, "Ungültiger Index."
            audio.tags["covr"] = [items[keep_index]]
            audio.save()

        else:
            return False, f"Format '{ext}' wird nicht unterstützt."

    except Exception as exc:
        return False, str(exc)

    return True, ""
