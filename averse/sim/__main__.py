"""Report on a sim from its backup file: python3 -m averse.sim FILE.oar"""

import argparse
import base64
import json
import re
import sys
import tarfile
import time
from pathlib import Path

from averse.sim import desktop
from averse.sim.oar import read
from averse.sim.report import analyze

PAGE = Path(__file__).with_name("report.html")
FONT = Path(__file__).parent.parent / "fonts" / "overpass.woff2"
REPORTS = Path("reports")


def page(report):
    """One file that opens anywhere, with nothing to download."""
    data = json.dumps(report, separators=(",", ":")).replace("<", "\\u003c")
    font = base64.b64encode(FONT.read_bytes()).decode()
    html = PAGE.read_text(encoding="utf-8")
    return html.replace("@FONT@", font).replace("@DATA@", data)


def show_progress(count):
    if count % 200 == 0:
        print(f"\rRead {count:,} files", end="", file=sys.stderr, flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="averse.sim", description=__doc__)
    parser.add_argument("backup", type=Path, nargs="?", help="the .oar file")
    parser.add_argument("--choose", action="store_true",
                        help="pick the file in a window, then open the report")
    parser.add_argument("--add-shortcut", action="store_true",
                        help="put Sim report in the start menu")
    parser.add_argument("--zones", choices=("parcels", "squares"),
                        help="default: parcels, or 64 m squares if only one")
    args = parser.parse_args(argv)
    if args.add_shortcut:
        print(f"Added Sim report to the start menu: {desktop.add_shortcut()}")
        return None
    if not args.choose:
        if args.backup is None:
            parser.error("give the .oar file, or use --choose")
        return make_report(args.backup, args.zones)
    backup = args.backup or desktop.choose_file()
    if backup is None:
        return None
    try:
        saved = make_report(backup, args.zones)
    except SystemExit as problem:
        desktop.show_problem(str(problem).strip())
        raise
    except Exception as problem:
        desktop.show_problem(f"The report failed: {problem!r}")
        raise
    desktop.open_report(saved)
    return saved


def make_report(path, zones=None):
    """Read one backup, save its report and say where it is."""
    print(f"Reading {path}. The file is only read, never changed.")
    try:
        backup = read(path, show_progress)
    except (OSError, EOFError, ValueError, tarfile.TarError) as problem:
        sys.exit(f"\nCould not read the backup: {problem}")
    if not backup.things:
        sys.exit("\nNo objects found. Is this a region backup (.oar)?")
    report = analyze(backup, zones)
    totals = report["totals"]
    print(f"\n{report['region']}: {totals['objects']:,} objects, "
          f"{totals['prims']:,} prims, {totals['triangles']:,} triangles, "
          f"{totals['textures'] / 2 ** 20:,.0f} MB of textures, "
          f"{totals['missing']:,} with something missing")
    if report["unreadable"]:
        print(f"Warning: {report['unreadable']} files could not be read.")
    if not backup.has_assets:
        print("Warning: this backup was made without its assets, so meshes "
              "and textures are not counted.")
    name = re.sub(r"[^\w-]+", "-", report["region"]).strip("-") or "sim"
    REPORTS.mkdir(exist_ok=True)
    saved = REPORTS / f"{name}-{time.strftime('%Y%m%d-%H%M%S')}.html"
    saved.write_text(page(report), encoding="utf-8")
    print(f"Report: {saved.resolve()}")
    return saved


if __name__ == "__main__":
    main()
