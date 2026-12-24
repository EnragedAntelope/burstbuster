# BurstBuster - agent notes

Local desktop tool (Windows, macOS on Apple Silicon, Linux): detects photo bursts and near-duplicates, keeps the best shot per moment
with plain-English reasons, moves the rest to a holding folder, and sends them to the Recycle Bin on one
approval. User-facing usage lives in README.md; this file is for working on the code.

## Current state

_Last verified: 2026-12-24_

- **Status:** main is v1.1.7 (`burstbuster.__version__`), public on GitHub (one release per version); CI runs
  pytest on Windows, Ubuntu and macOS x Python 3.11-3.14 (`.github/workflows/tests.yml`).
- **Works:** read-only CLI scan; grouping and picking (eval passed on a private local test set at all three
  levels before release); journaled move / restore / recycle with tests; pywebview GUI (start, progress, review with
  compare and keyboard, done); optional local-only VLM second opinion (tested with LM Studio); following one
  person through a multi-person burst (automatic, plus a "Focus on a person" click override in review);
  smaller saves of one capture (exports, shared copies) set aside before burst picking, full size kept, matched
  in both modes (to the frame it looks most like when several share a second; a save that lost its fraction of
  a second still matches) by `scan.look` (tiny brightness + colour thumbnail; the DINOv2 embedding ignores colour, so a
  black-and-white edit would match) plus a 64 px patch check against local edits (`group.local_diff`);
  edited versions (`IMG_E1234`, `-edited`, `-copy(N)`, same folder and second) are a copies set keeping the
  original, shown first (`pipeline.edited_copies`; before, they were judged as burst frames);
  exact copies keep the one with companion files, then more EXIF/XMP, then the name (`pipeline._name_rank`); same
  picture with edited metadata (JPEG/PNG/HEIC `scan.pixel_hash`; a changed date taken in JPEG only) grouped as copies; a copies set whose removed
  copies hold details the keeper lacks, and that "Keep photo details" will not save, is flagged "close";
  a copies keeper that burst picking sets aside takes its copies into that burst card (each photo in one card);
  a photo that crashes a worker is found one at a time and listed as unreadable while the rest are measured
  (cache saved every 50; three crashes in a row with nothing measured stop the scan with an error); DupeDestroyer mode (`mode="dupes"`,
  start-screen toggle, `scan --dupes`): copies only, no models; opt-in
  "Keep photo details" (`merge.py`): at Recycle time, details the keeper lacks go into a new `<file>.xmp` sidecar
  and it takes the oldest copy's mtime; a failed write puts that set's copies back; underexposed frames set aside
  ("Darker", relative to the brightest shot, checked on real dark bursts); a crash at startup under `pythonw`
  is written to `APP_DIR\log.txt` (checked with a forced crash); at start, saved reviews (`APP_DIR\runs`) of runs
  with nothing left in a holding folder are deleted (`Api.init`), and a run whose holding folder was deleted by hand
  is closed, and reopened if the folder comes back (`fileops.reconcile`); photos restored from the Recycle Bin (they land in
  the holding folder) are picked up again at start (`fileops.reconcile`); RAW-only shots are grouped by the capture
  time LibRaw reads, and RAW files without a usable preview are developed at half size (`features._read_raw`,
  checked on real samples of every type in `scan.RAW_EXT` except `.nrw`); a RAW file or video that only a removed
  copy has flags the set "close", as does a sidecar; macOS/Linux support (Trash via
  send2trash, Qt webview on Linux, `start.sh`). Linux checked in WSL Ubuntu: CLI scan with models, window
opens with a working bridge, set-aside then Trash on dummy files. macOS: CI tests only.
- **In progress:** nothing.
- **To do (next pick-ups):**
  - Run the app for real on macOS, and click through a full run on a Linux desktop (WSL checks only so far).
  - Set aside and restore on a real exFAT card on macOS or Linux (the no-hard-link fallback is tested with a
    mocked `os.link` only).
  - Verify the HEIC fix on a real iPhone HEIC (only a generated one was tested).
  - Match copies whose EXIF was stripped (messaging apps) to their original by look alone. Idea:
    require two independent signals (DINOv2 plus the `scan.look` patch), across
    folders, bucketed by aspect ratio. Also check whether the no-time burst rule (DINOv2 alone, within a folder)
    joins different screenshots of one app.
  - Re-tune `group.LOCAL_DIFF` on real exports (set on the public Windows wallpapers with synthetic edits) and
    re-time the README speed figures (copy matching now decodes candidates at 256 px).
  - DupeDestroyer: try it on a real library, check a written sidecar opens in digiKam or darktable.
  - Real drag-and-drop (see gaps).
- **Known gaps:** skipping iCloud-only files on macOS is tested with a faked file flag only. A full run in the live Windows window (scan, keyboard, "Focus on a person", compare, Recycle Bin,
  restore from it, Put back) is checked on generated demo photos only. Drag-and-drop is wired (pywebview DOM drop event) but untested with a real drag.
  Apple BurstUUID grouping is in, but the private test photos have none (taps, not held-shutter bursts).
  Moment threshold retuned to 0.10 from user feedback (near-identical shots were kept as separate
  moments); `testset/labels.json` follows that coarser meaning. The private `testset/` is not present in
  every checkout, so `tools/eval.py` only runs where it exists. Not built: aesthetic score (judged not to
  help near-identical shots), GPU inference, video analysis. Person following is tuned on one
  outdoor burst only (`pick.SAME_PERSON`); two people who look almost the same can be swapped between frames.
  "Nicer pose" is not measured at all.
  The darker-frame limits (`pick.DARKER`, `OTHER_POSE_DARK`) were tuned on four private bursts with little
  margin (a dark frame at 78%, a normal one at 81%). Brightness is a gate, not a rank: of two passing frames
  the sharper wins even if the other is better exposed. Intel Macs are unsupported (no mediapipe wheel).
  Copies that lost their EXIF (messaging apps) are not matched to the original. The worker-crash recovery is
  tested with a fake pool only, not a real native crash. Edited versions are tested on synthetic files (no real
  iPhone `IMG_E` or Takeout export yet). `local_diff` misses small retouches (a 5% sticker or a local blur is
  caught only about two times in three) and flags about one in six strongly brightened exports.
- **Deep docs:** none beyond this file and README.md.

## Private data - never commit

This repo is public. `testset/` (private family photos) and `burst-picking-and-catalog.md` are git-ignored
and must never leave the machine they are on. `.gitignore` also blocks every image/video extension;
`tests/test_safety.py` fails if any of them is ever tracked. Do not send these photos to any web service.

The only tracked images are the README screenshots in `docs/*.png` (named in `test_safety.py`). They show
AI-generated demo photos only: never screenshot a real photo, and never let a real folder path, journal
or settings file show in one (run the app with `LOCALAPPDATA` pointed at an empty folder).
Speed figures in README.md come from a timed `scan` of phone-sized demo JPEGs; re-measure if the pipeline
changes.

## Build, test, run

```
START.bat                                   # first run: venv + install + models; then opens the app
./start.sh                                  # same on macOS/Linux (use .venv/bin/python below there)
.venv\Scripts\python -m burstbuster         # open the app
.venv\Scripts\python -m burstbuster scan <folder> --report out.json   # read-only
.venv\Scripts\python -m burstbuster scan <folder> --dupes             # copies only, no models
.venv\Scripts\python -m pytest tests -q     # synthetic tests only
.venv\Scripts\python tools\eval.py [--level pose|one|identical]       # scores testset/ against labels.json
```

Python 3.11+ venv in `.venv` (onnxruntime, Pillow and rawpy set the floor). Models download to `models/` (git-ignored) from pinned URLs with SHA256 checks
(`burstbuster/models.py`).

## Layout

- `scan.py` - walk (no junctions, skips holding folder and cloud-only files), companions -> one Shot, EXIF
  and stored pixel size (HEIC needs `pillow_heif.register_heif_opener()` at import, or it gets no EXIF).
- `features.py` - per-photo measurements in worker processes: pose -> head crop -> face landmarks
  (blink, smile, yaw/pitch), subject sharpness, clipping, DINOv2 embedding; `persons` (object-detector +
  pose boxes, each with its own crop embedding, sharpness and unfiltered face).
- `group.py` - resized copies (same camera + capture second + shape, fewer pixels), bursts (time gap plus
  embedding similarity) and moments (average-linkage on embedding).
- `pick.py` - filter (hard gates) then rank, with reasons; marks close calls for the VLM. With several
  people, `tracks()` follows each person frame to frame (person-crop embedding) and `subject()` picks whose
  face/body every shot is judged on. Any shot passing the sharpness gate competes on smile.
- `pipeline.py` - orchestrates (copies first: exact, same pixels, resized, edited versions; then bursts unless `mode="dupes"`;
  `_KEEP_RULES` is the ordered keep-a-copy rule list, `_add_copies` merges chained copy groups), caches features in `APP_DIR\cache.sqlite` (`%LOCALAPPDATA%\BurstBuster` on
  Windows, `~/Library/Application Support/BurstBuster` on macOS, `$XDG_DATA_HOME/BurstBuster` on Linux).
- `merge.py` - photo details of a copy (EXIF, embedded XMP, sidecars; XMP read by regex, not an XML parser),
  what the keeper lacks, and writing a new sidecar (`open(..., "x")`, never overwrites). Never edits a photo.
- `fileops.py` - the only code that moves files: journal, set_aside, restore, recycle, reconcile.
- `vlm.py` - OpenAI-compatible client; local/private hosts only, no redirects.
- `app.py` + `ui/` - pywebview window, `js_api` bridge (no HTTP port); page is inlined at startup.

## Conventions and gotchas

- Face detection on the whole image misses full-body shots; always go pose -> head crop -> face landmarker.
- Sharpness is Laplacian variance on the subject crop resized to a fixed size, divided by brightness;
  only meaningful relative within a burst.
- Moving: same-volume `fileops._move` only (rename on Windows; link + unlink on POSIX, where rename would
  silently overwrite; on drives without hard links, exFAT/FAT, check-then-rename), journal row committed before
  each move, never overwrite, all companions or none, in both `set_aside` and `restore`. A move that fails is
  undone file by file; a file that can't be undone keeps the journal state that says where it is. Journal states:
  planned, moved, rolledback, failed, restored, recycled, skipped, conflict, gone (removed from holding by hand).
- Companion grouping (`scan.inventory`) keeps at most one `IMAGE_EXT` file per shot; a second picture with the
  same name is its own shot.
  Recycling uses `IFileOperation` with `FOF_WANTNUKEWARNING` on Windows (send2trash silences that warning)
  and send2trash elsewhere. Never add permanent deletion.
- Worker processes always use the `spawn` start method (Linux defaults to fork, which is unsafe once threaded libraries are loaded, and would differ from Windows).
- The page CSP needs `'unsafe-eval'`: pywebview's `evaluate_js` and its DOM helper wrap every call in `eval`,
  which Qt (Linux) enforces. Linux also needs system `libgles2` for MediaPipe and the usual QtWebEngine
  libraries (libnss3, libxkbcommon-x11-0, libxcb-*); a desktop install normally has the latter.
- pywebview exposes public attributes of the `js_api` object to JS; keep `Api` state in `_underscore` names.
- Install `opencv-contrib-python` (comes with mediapipe) only; adding `opencv-python-headless` breaks cv2.
- Within a burst, sharpness is compared on one basis for every shot (face, else body, else frame;
  `pick._sharp_basis`): face and body scores differ ~100x, and dark shots often lose the face.
- `APP_DIR` moved from `%LOCALAPPDATA%\BurstPhotoBuster` (old name); `__init__.py` migrates it once.
- Bump `FEATURE_VERSION` in `pipeline.py` whenever `features.measure()` output changes (older rows are dropped).
- `Shot.time` is the camera clock as seconds since 1970 with no time zone (`scan.epoch`; `datetime.timestamp()`
  crashes on Windows before 1970). Show it as UTC. Exactly 00:00:00 means a date with no time of day.
- `exif["saved_time"]` marks a time that is only the file's save date (EXIF 306): a batch export gives unrelated
  photos the same second, so `group.bursts` then also asks for a similar look.
- XMP rating 0 means "not rated" (many cameras write it into every photo); `merge` treats it as missing.
- `scan.managed_dir` lists folders that must never be scanned (recycle bins, photo libraries); moving a file out of
  a photo library breaks it.
- START.bat and start.sh copy `requirements.txt` into `.venv` after a complete install and compare it on every
  start, so interrupted setups and changed requirements are installed.
- The review page redraws only the changed set (`redraw` in `app.js`); `set_keep` and `focus` return it as `group`.
- Plain keyboard characters only in code, docs and commits.
