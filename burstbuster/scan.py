"""Inventory: walk a folder, group companion files into shots, read EXIF. Read-only."""
import hashlib
import struct
import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import pillow_heif
from PIL import Image

from . import HOLDING_DIR

pillow_heif.register_heif_opener()  # without it HEIC photos get no capture time and never group by time
Image.MAX_IMAGE_PIXELS = 200_000_000  # Pillow refuses over twice this; its default refuses 200 MP phone photos

IMAGE_EXT = {".jpg", ".jpeg", ".heic", ".heif", ".png"}
RAW_EXT = {".dng", ".cr2", ".cr3", ".nef", ".nrw", ".arw", ".raf", ".orf", ".rw2", ".pef", ".srw"}
COMPANION_EXT = {".mov", ".mp4", ".aae", ".xmp"}
ALL_EXT = IMAGE_EXT | RAW_EXT | COMPANION_EXT

# Cloud-only placeholders (OneDrive etc.): reading them would trigger a download.
_CLOUD_ATTRS = 0x1000 | 0x40000 | 0x400000  # OFFLINE | RECALL_ON_OPEN | RECALL_ON_DATA_ACCESS
_DATALESS = 0x40000000  # the same on macOS (iCloud Drive): stat.SF_DATALESS, which needs Python 3.13

# Folders whose files belong to something else: recycle bins (Windows, Synology, QNAP), NAS thumbnails, and photo
# libraries that are folders on disk (moving a file out of one breaks the library)
_MANAGED_DIRS = {HOLDING_DIR.lower(), "$recycle.bin", "#recycle", "@recycle", "@eadir"}
_LIBRARY_EXT = (".photoslibrary", ".photolibrary", ".migratedphotolibrary", ".aplibrary", ".lrdata")


def managed_dir(name):
    return name.lower() in _MANAGED_DIRS or name.lower().endswith(_LIBRARY_EXT)


@dataclass
class Shot:
    """One photo plus every file that belongs with it (RAW pair, Live Photo video, sidecars)."""
    primary: str                      # the file we analyse
    files: list = field(default_factory=list)  # [(path, size, mtime_ns)] for every file in the shot
    time: float | None = None         # capture time, epoch seconds (camera clock, naive)
    camera: str = ""
    exif: dict = field(default_factory=dict)

    @property
    def size(self):
        return sum(s for _, s, _ in self.files)

    @property
    def id(self):
        return self.primary

    @property
    def stat(self):
        """(size, mtime_ns) of the primary file as the walk saw it."""
        return next((sz, mt) for p, sz, mt in self.files if p == self.primary)


def _is_link(entry):
    if entry.is_symlink():
        return True
    # junctions (DirEntry.is_junction needs Python 3.12). Only a "name surrogate" tag points elsewhere: OneDrive
    # folders are reparse points too, and hold real photos
    return entry.is_dir(follow_symlinks=False) and bool(
        getattr(entry.stat(follow_symlinks=False), "st_reparse_tag", 0) & 0x20000000)


def walk(root, recursive=True, skipped=None):
    """Yield (path, stat) for candidate files. Never follows links/junctions; skips the holding folder, hidden
    folders and managed ones (recycle bins, photo libraries).
    Cloud-only placeholders are appended to `skipped` instead of yielded."""
    skipped = [] if skipped is None else skipped
    stack = [str(root)]
    while stack:
        d = stack.pop()
        try:
            entries = list(os.scandir(d))
        except OSError:
            continue
        for e in entries:
            try:  # outside Windows these stat the entry, which a sync app may have removed since the listing
                if _is_link(e):
                    continue
                if e.is_dir(follow_symlinks=False):
                    if recursive and not managed_dir(e.name) and not e.name.startswith("."):
                        stack.append(e.path)
                    continue
                # "._x.jpg" is where macOS keeps the attributes of x.jpg on exFAT and network drives, not a photo
                if Path(e.name).suffix.lower() not in ALL_EXT or e.name.startswith("._"):
                    continue
                st = e.stat(follow_symlinks=False)
            except OSError:
                continue
            if getattr(st, "st_file_attributes", 0) & _CLOUD_ATTRS or getattr(st, "st_flags", 0) & _DATALESS:
                skipped.append(e.path)
                continue
            yield e.path, st


def _key(path):
    """Companion key: folder + stem without any extension ('IMG_1.JPG.xmp' -> 'img_1')."""
    p = Path(path)
    name = p.name.lower()
    while Path(name).suffix.lower() in ALL_EXT:
        name = name[: -len(Path(name).suffix)]
    return (str(p.parent), name)


def _pick_primary(paths):
    for exts in (IMAGE_EXT, RAW_EXT):
        cands = [p for p in paths if Path(p).suffix.lower() in exts]
        if cands:
            # prefer JPEG/HEIC over PNG; stable by name
            return sorted(cands, key=lambda p: (Path(p).suffix.lower() == ".png", p))[0]
    return None


def _apple_burst_id(mn):
    """iPhone burst-mode id (maker note tag 0x000B), or None. Only set when the shutter is held down."""
    if not isinstance(mn, bytes) or not mn.startswith(b"Apple iOS\0") or mn[12:14] != b"MM":
        return None
    try:
        for i in range(struct.unpack(">H", mn[14:16])[0]):
            e = 16 + 12 * i
            tag, typ, cnt, val = struct.unpack(">HHII", mn[e:e + 12])
            if tag == 0x000B and typ == 2:  # ASCII; offsets are from the maker note start
                raw = mn[val:val + cnt] if cnt > 4 else mn[e + 8:e + 8 + cnt]
                return raw.rstrip(b"\0").decode("ascii", "replace") or None
    except struct.error:
        pass
    return None


def epoch(t):
    """Camera clock time as seconds since 1970, with no time zone. Not t.timestamp(): that fails on Windows for dates
    before 1970 (scanned photos) and jumps by an hour at a clock change."""
    return (t - datetime(1970, 1, 1)).total_seconds()


def read_exif(path):
    """Capture time, camera id, stored size, orientation and how many tags. Missing values are simply absent."""
    out = {}
    try:
        if Path(path).suffix.lower() in RAW_EXT:
            return out  # a RAW-only shot gets its time in features.measure(), which opens the file anyway
        with Image.open(path) as im:
            out["dims"] = im.size  # stored pixels (before EXIF rotation); header only, no decode
            e = im.getexif()
            ex = e.get_ifd(0x8769)
            # how much a copy carries: used to keep the best-described of identical pictures
            out["tags"] = len(e) + len(ex) + len(e.get_ifd(0x8825)) + bool(im.info.get("xmp"))
            out["orient"] = e.get(274, 1)
    except Exception:
        return out
    dt = ex.get(36867) or e.get(306)
    if dt:
        try:
            t = datetime.strptime(str(dt).strip()[:19], "%Y:%m:%d %H:%M:%S")
            sub = str(ex.get(37521) or "0").strip() or "0"
            digits = "".join(c for c in sub if c.isdigit())
            out["time"] = epoch(t) + (float("0." + digits) if digits else 0.0)
            if not ex.get(36867):  # the date the file was last saved: a batch export gives many photos one time
                out["saved_time"] = True
        except ValueError:
            pass
    out["camera"] = " ".join(str(x).strip() for x in (e.get(271), e.get(272), ex.get(42033)) if x)
    burst = _apple_burst_id(ex.get(0x927C))
    if burst:
        out["burst"] = burst
    return out


def _no_tick(done=0, total=0):
    """Stand-in for the caller's tick(), which reports progress and may raise to stop a cancelled scan."""


def inventory(root, recursive=True, tick=_no_tick):
    """Return (shots, skipped_cloud_paths)."""
    groups, skipped = {}, []
    for path, st in walk(root, recursive, skipped):
        tick()
        groups.setdefault(_key(path), []).append((path, st.st_size, st.st_mtime_ns))
    cloud = {_key(p) for p in skipped}
    shots = []
    for n, (key, files) in enumerate(groups.items()):
        tick(n, len(groups))
        primary = _pick_primary([f[0] for f in files])
        if primary is None:
            continue  # a video or sidecar on its own is not a photo; leave it alone
        if key in cloud:  # part of this shot is cloud-only: moving the rest would split it up
            skipped.append(primary)
            continue
        # a second picture of the same name (photo.jpg + photo.png, IMG_1.jpg + img_1.jpg on Linux) is a shot
        # of its own, judged like any other, never a passenger that moves with the first
        extra = [f for f in files if f[0] != primary and Path(f[0]).suffix.lower() in IMAGE_EXT]
        sets = []
        for f in extra:  # with the sidecar that names it in full: photo.png.xmp belongs to photo.png
            sets.append((f[0], [f] + [c for c in files if Path(c[0]).suffix.lower() in COMPANION_EXT
                                      and Path(c[0]).stem == Path(f[0]).name]))
        taken = [f for _, own in sets for f in own]
        for p, own in [(primary, [f for f in files if f not in taken])] + sets:
            ex = read_exif(p)
            shots.append(Shot(primary=p, files=sorted(own), time=ex.get("time"), camera=ex.get("camera", ""),
                              exif=ex))
    shots.sort(key=lambda s: (s.time is None, s.time or 0, s.primary))
    return shots, skipped


def file_hash(path, limit=None):
    """SHA-256 of the file, or of its first `limit` bytes."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        if limit:
            h.update(f.read(limit))
        else:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
    return h.hexdigest()


def _same(shots, key):
    """Groups (2 or more) of shots with an equal key(s); a file gone or locked since the walk matches nothing."""
    by = {}
    for s in shots:
        try:
            by.setdefault(key(s), []).append(s)
        except OSError:
            pass
    return [g for g in by.values() if len(g) > 1]


def exact_duplicates(shots, tick=_no_tick):
    """Groups of shots whose primary files are byte-identical. Only same-size files are read, and only those
    whose first 64 KB also match are read in full (uncompressed RAWs from one camera all share one size)."""
    by_size = {}
    for s in shots:
        if s.stat[0]:  # empty files are failed copies of different photos, not copies of each other
            by_size.setdefault(s.stat[0], []).append(s)
    groups = []
    for same in by_size.values():
        if len(same) > 1:
            for cands in _same(same, lambda s: tick() or file_hash(s.primary, 1 << 16)):
                groups += _same(cands, lambda s: tick() or file_hash(s.primary))
    return groups


def pixel_hash(path):
    """Hash of the picture data only, skipping metadata, or None. A rating, tag or date written into a copy
    (Explorer, Lightroom, exiftool) changes the file but not this. Re-encoding changes it.
    JPEG and PNG are read without decoding; HEIC is decoded (slower, so only same size and time are compared).
    shortcut: RAW returns None, add if edited RAW copies show up."""
    h = hashlib.sha256()
    if Path(path).suffix.lower() in {".heic", ".heif"}:
        try:
            with Image.open(path) as im:
                h.update(f"{im.mode} {im.size}".encode())
                h.update(im.tobytes())
            return h.hexdigest()
        except Exception:
            return None
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return None
    if data[:2] == b"\xff\xd8":
        i = 2
        while i + 4 <= len(data):
            if data[i] != 0xFF:
                return None
            m = data[i + 1]
            if m == 0xFF:  # fill byte
                i += 1
                continue
            if m == 0xDA:  # start of scan: the rest is picture data
                h.update(data[i:])
                return h.hexdigest()
            end = i + 2 + int.from_bytes(data[i + 2:i + 4], "big")
            if not (0xE0 <= m <= 0xEF or m == 0xFE):  # keep tables, drop APPn (EXIF, XMP, ICC) and comments
                h.update(data[i:end])
            i = end
        return None
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        i = 8
        while i + 8 <= len(data):
            n = int.from_bytes(data[i:i + 4], "big")
            typ = data[i + 4:i + 8]
            if typ[:1].isupper():  # critical chunks (IHDR, PLTE, IDAT, IEND); text and EXIF chunks are ancillary
                h.update(data[i + 4:i + 8 + n])
            i += 12 + n
        return h.hexdigest()
    return None


def same_pixels(shots, tick=_no_tick):
    """Groups of shots that are the same picture with different metadata (see pixel_hash). Only shots that share
    stored size and a cheap second sign are read in full, so this stays fast on a large library."""
    def key(s):
        tick()
        if Path(s.primary).suffix.lower() not in {".jpg", ".jpeg"}:
            return s.exif["dims"], s.time
        # a JPEG ends with picture data, the same in every copy even when the date taken was changed or removed
        with open(s.primary, "rb") as f:
            f.seek(-min(s.stat[0], 1024), os.SEEK_END)
            return s.exif["dims"], f.read()
    groups = []
    for same in _same([s for s in shots if s.exif.get("dims")], key):
        by_hash = {}
        for s in same:
            tick()
            h = pixel_hash(s.primary)
            if h:  # a different rotation tag shows a different picture, so it is part of the key
                by_hash.setdefault((h, s.exif.get("orient", 1)), []).append(s)
        groups += [g for g in by_hash.values() if len(g) > 1]
    return groups


def look(path):
    """Tiny thumbnails for telling a smaller save of a photo from a different photo without the models:
    {"emb": 16 px brightness pattern plus colour as a unit vector (cosine with the original is about 1.0 for a
    resize and well below 0.97 for a black-and-white or recoloured edit; zeros if unreadable),
    "patch": 64 px grey, zero mean, slightly blurred, for spotting a local edit (None if unreadable)}."""
    import numpy as np
    from PIL import ImageFilter, ImageOps
    try:
        with Image.open(path) as im:
            im.draft("YCbCr", (256, 256))  # a 1/8 draft (64 px) adds noise that hides small local edits
            im = ImageOps.exif_transpose(im).convert("YCbCr")
            t = np.asarray(im.resize((16, 16), Image.Resampling.BOX), np.float32)
            # the blur absorbs the sub-pixel shift between two sizes of a detailed picture
            g = np.asarray(im.getchannel(0).resize((64, 64), Image.Resampling.BOX).filter(ImageFilter.GaussianBlur(1)),
                           np.float32)
    except Exception:
        return {"emb": np.zeros(768, np.float32), "patch": None}
    y = t[..., 0].ravel()
    # brightness is centred (exposure edits still match); colour is not, so a grey edit has none
    a = np.concatenate([y - y.mean(), (t[..., 1:] - 128).ravel()])
    n = float(np.linalg.norm(a))
    return {"emb": a / n if n else a, "patch": g - g.mean()}
