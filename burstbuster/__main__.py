"""CLI. `python -m burstbuster scan <folder>` is read-only; `python -m burstbuster` opens the app."""
import argparse
import json
import os
import sys


def main():
    ap = argparse.ArgumentParser(prog="burstbuster")
    sub = ap.add_subparsers(dest="cmd")
    sc = sub.add_parser("scan", help="analyse a folder and print/save the report (moves nothing)")
    sc.add_argument("folder")
    sc.add_argument("--no-subfolders", action="store_true")
    sc.add_argument("--level", choices=["identical", "pose", "one"], default="pose")
    sc.add_argument("--dupes", action="store_true", help="copies only: no models, no burst picking (fast)")
    sc.add_argument("--report", help="write the JSON report here")
    a = ap.parse_args()
    if a.cmd == "scan":
        if not os.path.isdir(a.folder):
            sc.error(f"no such folder: {a.folder}")
        sys.stdout.reconfigure(errors="replace")  # redirected on Windows: a Japanese file name must not stop it
        from .pipeline import analyze
        rep = analyze(a.folder, not a.no_subfolders, a.level, mode="dupes" if a.dupes else "bursts",
                      progress=lambda st, d, t: print(f"\r{st} {d}/{t}   ", end="", file=sys.stderr))
        print(file=sys.stderr)
        if a.report:
            with open(a.report, "w", encoding="utf-8") as f:
                json.dump(rep, f, indent=1)
        for g in rep["groups"]:
            print(f"\n[{g['type']} {g['id']}] {g['confidence']} {' '.join(g['flags'])}")
            for s in sorted(g["shots"], key=lambda s: s["id"]):
                m = s["metrics"] or {}
                print(f"  {'KEEP ' if s['keep'] else 'aside'} m{s['moment']} {s['id']}  sharp={m.get('sharp')}"
                      f"  smile={m.get('smile')}  | {'; '.join(s['reasons'])}")
        st = rep["stats"]
        print(f"\n{rep['photos']} photos, {st['groups']} groups, {st['set_aside']} set aside "
              f"({st['bytes'] / 1e6:.0f} MB), {len(rep['errors'])} unreadable, {rep['seconds']} s")
    else:
        if sys.stderr is None:  # pythonw (START.bat) has no console: keep a crash's traceback somewhere to find
            from . import APP_DIR
            APP_DIR.mkdir(parents=True, exist_ok=True)
            sys.stdout = sys.stderr = open(APP_DIR / "log.txt", "w", encoding="utf-8", buffering=1)
        from .app import run
        run()


if __name__ == "__main__":
    main()
