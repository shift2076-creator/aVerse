"""A start menu shortcut for the sim report, for people who don't use a terminal."""

import shutil
import subprocess
import sys
from pathlib import Path

HOME = Path(__file__).resolve().parents[2]  # the folder that holds averse/
MENU = Path.home() / ".local/share/applications"
TITLE = "Sim report"


def add_shortcut(menu=MENU):
    """Write the menu entry, or replace the one that is there."""
    python = "/usr/bin/python3"
    if not Path(python).exists():
        python = sys.executable
    menu.mkdir(parents=True, exist_ok=True)
    entry = menu / "averse-sim-report.desktop"
    entry.write_text(f"""[Desktop Entry]
Type=Application
Name={TITLE}
Comment=Measure a sim from its backup file
Exec="{python}" -m averse.sim --choose
Path={HOME}
Icon=applications-graphics
Terminal=false
Categories=Graphics;
""", encoding="utf-8")
    return entry


def choose_file():
    """Ask for a backup in a window. None if the person cancels."""
    start = Path.home() / "Downloads"
    if shutil.which("kdialog"):
        ask = ["kdialog", "--title", TITLE, "--getopenfilename", str(start),
               "Region backups (*.oar *.tar.gz *.tgz)"]
    elif shutil.which("zenity"):
        ask = ["zenity", "--file-selection", f"--title={TITLE}",
               f"--filename={start}/", "--file-filter=*.oar *.tar.gz *.tgz"]
    else:
        sys.exit("No file window found. Give the file: "
                 "python3 -m averse.sim FILE.oar")
    answer = subprocess.run(ask, capture_output=True, text=True).stdout.strip()
    return Path(answer) if answer else None


def show_problem(message):
    if shutil.which("kdialog"):
        subprocess.run(["kdialog", "--title", TITLE, "--error", message])
    elif shutil.which("zenity"):
        subprocess.run(["zenity", "--error", "--no-markup",
                        f"--title={TITLE}", f"--text={message}"])


def open_report(path):
    subprocess.run(["xdg-open", str(path)])
