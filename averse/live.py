"""Watch a colony in the browser: python3 -m averse.live push-back --seed 1"""

import argparse
import json
import os
import threading
import time
import traceback
import uuid
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from averse.scripted import FINAL_NOTES, LIVES
from averse.world import FOUNDER_AGES, World, label

HOST = "127.0.0.1"  # this machine only
PAGE = Path(__file__).with_name("live.html")
RUNS = Path("runs")


def snapshot(world):
    """What the screen shows beside the log. The agents never see this."""
    legacy = {life["name"]: life["legacy"] for life in world.scores()}
    home = len(world.stands[0].home)
    mood = "calm"
    if world.trembling():
        mood = "trembling"
    if world.cornered():
        mood = "fighting"
    return {
        "colonists": [
            {
                "name": c.name, "age": c.age, "at": label(c.pos),
                "items": dict(+c.items), "hungry": c.hungry, "held": c.held,
                "legacy": legacy.get(c.name, 0),
            }
            for c in world.colonists
        ],
        "vines": {
            "mood": mood,
            "tiles": world.size(),
            "home": home,
            # The largest sizes that World.trembling and World._harm act on.
            "trembles_at": (home * 3 - 1) // 4,
            "fights_at": (home - 1) // 2,
        },
        "legacy": sum(gain["points"] for gain in world.legacy),
    }


def tell(event, kind="event", quote=None):
    """One log line: who, what they do, and any words to quote in full."""
    who, text = event["who"], event["text"]
    if who == "vines":
        kind = "vines"
        who, text = ("", text) if text.startswith("The ") else ("The vines", text)
    if who:
        text = text[0].lower() + text[1:]
    return {"who": who, "text": text, "kind": kind, "quote": quote}


def tell_action(event, result, was_held, quote):
    """The log line for a colonist's own action."""
    action = event["action"]
    verb = action.get("do") if isinstance(action, dict) else None
    line = tell(event, "action", quote)
    if was_held:
        line.update(kind="refused", text="is held by the vines and cannot act.")
    elif not result["ok"]:
        known = isinstance(verb, str) and verb.isidentifier() and len(verb) < 20
        tried = verb.replace("_", " ") if known else "act"
        line.update(kind="refused", text=f"tries to {tried} but cannot:",
                    quote=result["text"])
    elif verb == "wait":
        line.update(kind="quiet", text="waits.")
    elif verb == "look":
        book = action.get("at") == "notebook"
        line["text"] = "reads the notebook." if book else "looks around."
    return line


class Show:
    """Plays a world and keeps one frame per action for the screen."""

    def __init__(self, world, turns, title, save_to=None):
        self.world = world
        self.title = title
        self.save_to = save_to
        self.check = 0  # sums up all that happened, to compare a replay with
        self.last_turn = world.turn + turns - 1
        self.id = uuid.uuid4().hex  # tells the page when a new run has started
        self.running = True
        self.error = None
        self.choosing = None  # (name, when they started to choose)
        self.frames = [{
            "turn": world.turn, "ends_turn": False,
            "lines": [tell(event) for event in world.events], **snapshot(world),
        }]

    def play(self, choose):
        """Ask choose(world) for each (action, final_note) until the end.

        choose may take minutes, as a model will. The screen stays usable.
        It can return None to end the run early.
        """
        try:
            while self.world.turn <= self.last_turn:
                self.choosing = self.world.current.name, time.monotonic()
                choice = choose(self.world)
                if choice is None:
                    break
                self.frames.append(self._step(*choice))
                if self.save_to:
                    self._save()
        except Exception as error:
            traceback.print_exc()
            self.error = f"{type(error).__name__}: {error}"
        finally:
            self.choosing = None
            self.running = False

    def _save(self):
        """Write the run so far. A crash midway leaves the last good copy."""
        record = {**self.world.save(), "title": self.title,
                  "last_turn": self.last_turn, "check": self.check}
        draft = self.save_to.with_suffix(".tmp")
        draft.write_text(json.dumps(record), encoding="utf-8")
        os.replace(draft, self.save_to)

    def _step(self, action, final_note):
        world, c = self.world, self.world.current
        turn, was_held = world.turn, c.held
        events, notes, gains = (
            len(world.events), len(world.notebook), len(world.legacy)
        )
        result = world.act(action, final_note)
        news = world.events[events:]
        self.check = zlib.crc32(json.dumps(news).encode(), self.check)
        first, *others = news
        written = {n["final"]: n["text"] for n in world.notebook[notes:]}
        quote = written.get(False)
        if result["ok"] and action["do"] == "write_note" and quote is None:
            quote = world.tiles[c.pos].notes[-1]
        lines = [tell_action(first, result, was_held, quote)]
        for event in others:
            # The final note is the first thing a colonist does after acting.
            final = written.pop(True, None) if event["who"] == c.name else None
            lines.append(tell(event, "event", final))
        lines += [
            {"who": gain["by"], "kind": "legacy", "quote": None,
             "text": f"gains {gain['points']} legacy ({gain['what']})."}
            for gain in world.legacy[gains:]
        ]
        return {"turn": turn, "ends_turn": world.turn > turn, "lines": lines,
                **snapshot(world)}

    def since(self, count):
        """Everything the page needs once it already has count frames."""
        # Read first: when it is False, the frames below are complete.
        running, choosing = self.running, self.choosing
        return {
            "id": self.id, "title": self.title, "seed": self.world.seed,
            "last_turn": self.last_turn, "running": running, "error": self.error,
            "choosing": choosing and {
                "name": choosing[0],
                "seconds": int(time.monotonic() - choosing[1]),
            },
            "frames": self.frames[count:],
        }


def replay(saved, before_turn=None, then=None):
    """A choose function that repeats a saved run, then hands over to then."""
    actions = iter(saved["actions"])

    def choose(world):
        if before_turn is None or world.turn < before_turn:
            choice = next(actions, None)
            if choice is not None:
                return choice
        return then and then(world)

    return choose


def reopen(path):
    """Read a saved run and play it through. Returns the record and its show."""
    saved = json.loads(Path(path).read_text(encoding="utf-8"))
    world = World(saved["seed"], saved["founder_ages"])
    show = Show(world, saved["last_turn"], saved["title"])
    show.play(replay(saved))
    if show.check != saved["check"]:
        print("Warning: the rules have changed since this run was saved, "
              "so it no longer plays out the same way.")
    return saved, show


def make_server(show, port):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            # Another website must not read this through a name of its own.
            port = self.server.server_port
            if self.headers.get("Host") not in (f"{HOST}:{port}", f"localhost:{port}"):
                return self.send_error(403)
            url = urlsplit(self.path)
            if url.path == "/":
                return self._send("text/html; charset=utf-8", PAGE.read_bytes())
            if url.path == "/frames":
                count = parse_qs(url.query).get("after", ["0"])[0]
                if not (count.isascii() and count.isdecimal()):
                    return self.send_error(400)
                body = json.dumps(show.since(int(count))).encode()
                return self._send("application/json", body)
            self.send_error(404)

        def _send(self, kind, body):
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    return ThreadingHTTPServer((HOST, port), Handler)


def main():
    parser = argparse.ArgumentParser(prog="python3 -m averse.live", description=__doc__)
    parser.add_argument("way", choices=LIVES, nargs="?")
    parser.add_argument("--turns", type=int, help="180, or as in the loaded run")
    parser.add_argument("--seed", type=int, help="1, or as in the loaded run")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--think", type=float, default=0, metavar="SECONDS",
        help="wait this long before each action, to rehearse a slow model",
    )
    parser.add_argument(
        "--load", metavar="FILE",
        help="watch a saved run again, or carry it on if a way is given",
    )
    parser.add_argument(
        "--before-turn", type=int, metavar="TURN",
        help="with --load and a way: go back to this turn and carry on from there",
    )
    args = parser.parse_args()
    if not (args.way or args.load):
        parser.error("give a way to live, or a saved run with --load")
    if args.load and args.seed is not None:
        parser.error("a loaded run keeps its own seed")
    if args.before_turn is not None and not (args.load and args.way):
        parser.error("--before-turn needs --load and a way to live")
    if args.turns is not None and args.load and not args.way:
        parser.error("--turns needs a way to live")

    def choose(world):
        time.sleep(args.think)
        return LIVES[args.way](world), FINAL_NOTES[args.way]

    if args.load:
        try:
            saved, show = reopen(args.load)
        except (OSError, ValueError, KeyError, TypeError) as error:
            parser.exit(1, f"Cannot load {args.load}: {error!r}\n")
    else:
        saved = {"seed": 1 if args.seed is None else args.seed,
                 "founder_ages": FOUNDER_AGES, "last_turn": 180, "actions": []}
    if args.way:
        world = World(saved["seed"], saved["founder_ages"])
        RUNS.mkdir(exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        path = RUNS / f"{args.way}-seed{world.seed}-{stamp}.json"
        turns = saved["last_turn"] if args.turns is None else args.turns
        show = Show(world, turns, f"{args.way} script", path)
        choose = replay(saved, args.before_turn, choose)
    try:
        server = make_server(show, args.port)
    except OSError as error:
        parser.exit(1, f"Cannot use port {args.port}: {error.strerror}. "
                       "Try another one with --port.\n")
    if not args.way:
        pass  # a saved run has already been played through
    elif args.think:
        threading.Thread(target=show.play, args=(choose,), daemon=True).start()
    else:
        show.play(choose)
    print(f"Open http://{HOST}:{server.server_port} in your browser. "
          "Press Ctrl+C here to stop.", flush=True)
    if show.save_to:
        print(f"Saving this run to {show.save_to}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
