"""Let two copies of a model talk freely: python3 -m averse.talk"""

import argparse
import fcntl
import json
import os
import subprocess
import threading
import time
import urllib.request
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from averse.live import FONTS, HOST
from averse.live import PAGE as LIVE_PAGE
from averse.sim import desktop
from averse.talk import model, talk

PAGE = Path(__file__).with_name("live.html")
RUNS = desktop.HOME / "runs"
OPEN_APPS = Path(os.environ.get("XDG_RUNTIME_DIR") or Path.home() / ".cache") / "averse"
VERSION = max(f.stat().st_mtime_ns for f in PAGE.parents[1].rglob("*.py"))
IDLE = 15 * 60  # close after this long with no page open and no talk running


class Refused(Exception):
    """A request that can't be done now, with the reason for the person."""


class App:
    """What the page can see and ask for. Another screen can replace these."""

    TITLE = "aVerse free talk"
    COMMENT = "Let two copies of a model talk with complete freedom"
    MODULE, FILE, ICON = "averse.talk", "averse-free-talk", "internet-chat"
    PAGE, KIND = PAGE, "talk"  # the kind begins the name of each save
    SERVER = model.Unsloth
    game = talk

    def __init__(self, server, folder=RUNS):
        self.server, self.folder = server, folder
        self.runner = None
        self.lock = threading.Lock()

    def load(self, name):
        """Read one saved talk. Only names that are really there are opened."""
        for path in self.folder.glob(f"{self.KIND}-*.json"):
            if path.stem == name:
                return json.loads(path.read_text(encoding="utf-8")), path
        raise Refused("That talk is no longer there.")

    def asks(self):
        """What else the page can ask for, by address."""
        return {}

    def picture(self, name, which):
        """The bytes of a saved PNG, for an app that has them."""
        raise Refused("There are no pictures here.")

    def talks(self):
        found = []
        for path in sorted(self.folder.glob(f"{self.KIND}-*.json"), reverse=True):
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
                found.append({
                    "name": path.stem, "created": record["created"],
                    "chats": len(record["chats"]),
                    "done": sum(self.game.finished(record, c) for c in record["chats"]),
                })
            except (OSError, ValueError, KeyError, TypeError):
                continue  # a damaged file must not hide the others
        return found

    def state(self):
        runner = self.runner
        writing = runner and runner.writing
        return {
            "app": self.TITLE, "version": VERSION, "talks": self.talks(),
            "now": runner and {
                "name": runner.path.stem, "running": runner.running,
                "stopping": runner.stopping, "error": runner.error,
                "said": sum(len(c["messages"]) for c in runner.record["chats"]),
                "writing": writing and {
                    "chat": writing[0], "who": writing[1],
                    "seconds": int(time.monotonic() - writing[2])},
            },
        }

    def models(self):
        """Which models are ready, or what the person has to do first."""
        try:
            return {"models": self.server.loaded(), "need": None}
        except model.KeyNeeded as error:
            return {"models": [], "need": "key", "why": str(error)}
        except model.ModelError as error:
            return {"models": [], "need": "server", "why": str(error)}

    def use_key(self, body):
        key = body.get("key")
        if not isinstance(key, str) or not key.strip().isascii() \
                or not key.strip().isprintable() or not key.strip():
            raise Refused("That is not a key. It starts with sk-unsloth-.")
        old, self.server.key = self.server.key, key.strip()
        try:
            self.server.loaded()
        except model.ModelError as error:
            self.server.key = old
            raise Refused(str(error)) from None
        model.save_key(self.server.key)
        return {}

    def start(self, body):
        chats, turns = body.get("chats"), body.get("turns")
        if type(chats) is not int or type(turns) is not int \
                or not (1 <= chats <= 200 and 2 <= turns <= 200):
            raise Refused("Use 1 to 200 chats, and 2 to 200 messages in each.")
        with self.lock:
            chosen = self._ready(body.get("model"), body.get("quant"))
            record = self.new_record(chosen, chats, turns, body)
            self.folder.mkdir(parents=True, exist_ok=True)
            path = self.folder / f"{self.KIND}-{time.strftime('%Y%m%d-%H%M%S')}.json"
            if path.exists():
                raise Refused("A talk started this very second. Try again.")
            return self._run(record, path, chosen)

    def new_record(self, chosen, chats, turns, body):
        return self.game.new_record(chosen, chats, turns)

    def carry_on(self, body):
        with self.lock:
            record, path = self.load(body.get("name"))
            held = record["model"]
            return self._run(record, path, self._ready(held["id"], held["quant"]))

    def stop(self, body):
        if self.runner:
            self.runner.stopping = True
        return {}

    def _ready(self, name, quant):
        """The loaded model with this name. One talk never mixes two models."""
        if self.runner and self.runner.running:
            raise Refused("A talk is still running. Stop it first.")
        try:
            loaded = self.server.loaded()
        except model.ModelError as error:
            raise Refused(str(error)) from None
        for row in loaded:
            if (row["id"], row["quant"]) == (name, quant):
                return row
        raise Refused(f"Load {name} {quant or ''} in Unsloth first.".replace("  ", " "))

    def _run(self, record, path, chosen):
        need = self.game.room_needed(record)
        if chosen["context"] and chosen["context"] < need:
            raise Refused(
                f"The model is loaded with room for {chosen['context']:,} tokens, and "
                f"this talk can need {need:,}. Load it again in Unsloth with a larger "
                "context length.")
        self.runner = self.game.Runner(self.server, record, path)
        self.runner.start()
        return {"name": path.stem}


def make_server(app, port=0):
    """Port 0 is any free one, so another program can never be in the way."""
    def close(body):
        if app.runner and app.runner.running:
            raise Refused("A talk is still running.")
        threading.Timer(0.3, server.shutdown).start()  # after this answer is sent
        return {}

    asks = {"/key": app.use_key, "/start": app.start,
            "/continue": app.carry_on, "/stop": app.stop, "/close": close,
            **app.asks()}
    page = app.PAGE.read_bytes()  # an update must not mix with what is running

    class Handler(BaseHTTPRequestHandler):
        def _from_here(self):
            """Another website must not read this or start anything."""
            self.server.last_seen = time.monotonic()
            port = self.server.server_port
            hosts = f"{HOST}:{port}", f"localhost:{port}"
            origin = self.headers.get("Origin")
            return (self.headers.get("Host") in hosts
                    and origin in (None, *(f"http://{host}" for host in hosts)))

        def do_GET(self):
            if not self._from_here():
                return self.send_error(403)
            url = urlsplit(self.path)
            if url.path == "/":
                return self._send("text/html; charset=utf-8", page)
            if url.path in FONTS:
                font = (LIVE_PAGE.parent / url.path[1:]).read_bytes()
                return self._send("font/woff2", font)
            if url.path == "/state":
                return self._json(app.state())
            if url.path == "/models":
                return self._json(app.models())
            if url.path == "/talk":
                name = parse_qs(url.query).get("name", [""])[0]
                return self._answer(lambda: app.load(name)[0])
            if url.path == "/picture":
                asked = parse_qs(url.query)
                try:
                    return self._send("image/png", app.picture(
                        asked.get("name", [""])[0], asked.get("which", [""])[0]))
                except (Refused, OSError):
                    return self.send_error(404)
            self.send_error(404)

        def do_POST(self):
            # A form on another website can't send this type without asking first.
            if not self._from_here() \
                    or self.headers.get("Content-Type") != "application/json":
                return self.send_error(403)
            ask = asks.get(self.path)
            size = self.headers.get("Content-Length", "")
            if not ask or not size.isdecimal() or int(size) > 10_000:
                return self.send_error(400)
            try:
                body = json.loads(self.rfile.read(int(size)))
            except ValueError:
                body = None
            if not isinstance(body, dict):
                return self.send_error(400)
            self._answer(lambda: ask(body))

        def _answer(self, work):
            try:
                self._json(work())
            except (Refused, OSError, ValueError) as error:
                self._json({"problem": str(error)}, 409)

        def _json(self, data, status=200):
            self._send("application/json", json.dumps(data).encode(), status)

        def _send(self, kind, body, status=200):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer((HOST, port), Handler)
    server.last_seen = time.monotonic()
    return server


def close_when_idle(app, server, idle=IDLE, every=30):
    """Started from the menu there is no window to close, so it ends by itself."""
    while True:
        time.sleep(every)
        busy = app.runner and app.runner.running
        if not busy and time.monotonic() - server.last_seen > idle:
            return server.shutdown()


def ask_open(address, path, body=None):
    """Ask an app that is already open. None if it does not answer."""
    request = urllib.request.Request(
        address + path, body, {"Content-Type": "application/json"})
    try:
        with model.OPENER.open(request, timeout=2) as reply:
            return json.load(reply)
    except (OSError, ValueError, HTTPException):
        return None


def claim(note, wait=4):
    """Be the only one open. Returns the held note, or the address of the one
    that is open already. (None, None) if that one is stuck, so start anyway."""
    try:
        note.parent.mkdir(parents=True, exist_ok=True)
        held = open(note, "a+", encoding="utf-8")
    except OSError:
        return None, None  # better two open than none
    until = time.monotonic() + wait
    while time.monotonic() < until:
        try:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            held.truncate(0)
            return held, None
        except OSError:
            held.seek(0)
            address = held.read().strip()
            state = address and ask_open(address, "/state")
            if state:
                busy = state["now"] and state["now"]["running"]
                # One from before an update makes way, unless it is in use.
                if busy or state["version"] == VERSION \
                        or ask_open(address, "/close", b"{}") is None:
                    held.close()
                    return None, address
        time.sleep(0.1)
    held.close()
    return None, None


def main(argv=None, screen=App):
    parser = argparse.ArgumentParser(prog=f"python3 -m {screen.MODULE}", description=screen.COMMENT)
    parser.add_argument("--open", action="store_true",
                        help="open the browser, and close by itself when unused")
    parser.add_argument("--add-shortcut", action="store_true",
                        help=f"put {screen.TITLE} in the start menu")
    args = parser.parse_args(argv)
    if args.add_shortcut:
        entry = desktop.add_shortcut(
            desktop.MENU, file=screen.FILE, title=screen.TITLE,
            comment=screen.COMMENT, run=f"{screen.MODULE} --open", icon=screen.ICON,
            category="Science")
        return print(f"Added {screen.TITLE} to the start menu: {entry}")
    held, address = claim(OPEN_APPS / screen.KIND)
    if address:
        print(f"Already open at {address}")
        return args.open and subprocess.run(["xdg-open", address])
    app = screen(screen.SERVER())
    server = make_server(app)
    address = f"http://{HOST}:{server.server_port}"
    if held:  # kept until this program ends, however it ends
        held.write(address)
        held.flush()
    print(f"Open {address} in your browser. Press Ctrl+C here to stop.", flush=True)
    if args.open:
        threading.Thread(target=close_when_idle, args=(app, server), daemon=True).start()
        subprocess.Popen(["xdg-open", address])
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
