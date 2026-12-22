"""Watch the color world in the browser: python3 -m averse.color"""

import argparse
import json
import threading
import time
import zlib
from pathlib import Path

from averse.color.scripted import choose as follow
from averse.color.world import ELDER, FADE_AFTER, PAIR, REACH, YOUNGEST, World
from averse.live import HOST, RUNS, Show, make_server, replay

PAGE = Path(__file__).with_name("live.html")
ROLES = {ELDER: "Elder", PAIR: "Working pair", YOUNGEST: "Youngest"}
SIDE = range(-REACH, REACH + 1)


def grid(world):
    """Every square as one mark, x first, then y, then z.

    "." is empty, "S" is safe, and a letter from "a" counts the turns left.
    """
    kept = world.kept

    def mark(pos):
        if pos in kept:
            return "S"
        if pos not in world.lit:
            return "."
        return chr(ord("a") + max(0, world.lit[pos] + FADE_AFTER - world.turn))

    return "".join(mark((x, y, z)) for x in SIDE for y in SIDE for z in SIDE)


def snapshot(world):
    """What the screen shows beside the log. The agents never see this."""
    raven = world.raven_at
    return {
        "grid": grid(world),
        "colonists": [
            {"name": c.name, "role": ROLES[world.role(c)], "at": list(c.pos),
             "zen": c.zen}
            for c in world.colonists
        ],
        "schemes": [
            {"kind": s.kind, "colors": [list(p) for p in s.colors],
             "left": world.turns_left(s)}
            for s in world.schemes
        ],
        "raven": raven and raven.name,
    }


def lines(events):
    """The log lines. Waiting is not worth one."""
    return [
        {key: event[key] for key in ("who", "text", "quote", "colors", "note")}
        for event in events if event["text"] != "waits."
    ]


class ColorShow(Show):
    """Plays a color world. Waiting gets a frame only when it ends a turn."""

    def _opening(self):
        world = self.world
        return {"turn": world.turn, "lines": lines(world.events), **snapshot(world)}

    def _step(self, *choice):
        world, turn, count = self.world, self.world.turn, len(self.world.events)
        moments = []
        world.on_event = lambda: moments.append(snapshot(world))
        world.act(*choice)
        world.on_event = None
        moments[-1] = snapshot(world)  # with what the end of a turn changed
        news = world.events[count:]
        self.check = zlib.crc32(json.dumps(news).encode(), self.check)
        frames = [
            {"turn": turn, "lines": lines([event]), **moment}
            for event, moment in zip(news, moments)
        ]
        ended = world.turn != turn
        return [f for f in frames if f["lines"] or ended and f is frames[-1]]


def reopen(path):
    """Read a saved run and play it through. Returns its show."""
    saved = json.loads(Path(path).read_text(encoding="utf-8"))
    if saved.get("world") != "color":
        raise ValueError("this is not a run of the color world")
    show = ColorShow(World(), saved["last_turn"], saved["title"])
    show.play(replay(saved))
    if show.check != saved["check"]:
        print("Warning: the rules have changed since this run was saved, "
              "so it no longer plays out the same way.")
    return show


def main():
    parser = argparse.ArgumentParser(prog="python3 -m averse.color", description=__doc__)
    parser.add_argument("--turns", type=int, default=60)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--think", type=float, default=0, metavar="SECONDS",
        help="wait this long before each action, to rehearse a slow model",
    )
    parser.add_argument("--load", metavar="FILE", help="watch a saved run again")
    args = parser.parse_args()

    def choose(world):
        time.sleep(args.think)
        return follow(world)

    if args.load:
        try:
            show = reopen(args.load)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            parser.exit(1, f"Cannot load {args.load}: {error!r}\n")
    else:
        RUNS.mkdir(exist_ok=True)
        path = RUNS / f"color-{time.strftime('%Y%m%d-%H%M%S')}.json"
        show = ColorShow(World(), args.turns, "A scripted colony", path)
    try:
        server = make_server(show, args.port, PAGE)
    except OSError as error:
        parser.exit(1, f"Cannot use port {args.port}: {error.strerror}. "
                       "Try another one with --port.\n")
    if not args.load:
        if args.think:
            threading.Thread(target=show.play, args=(choose,), daemon=True).start()
        else:
            show.play(choose)
        print(f"Saving this run to {show.save_to}", flush=True)
    print(f"Open http://{HOST}:{server.server_port} in your browser. "
          "Press Ctrl+C here to stop.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
