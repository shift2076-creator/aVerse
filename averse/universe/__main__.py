"""Put two copies of a model in a random universe: python3 -m averse.universe"""

import json
from pathlib import Path

from averse.talk import __main__ as screen
from averse.universe import run, traits, world


class App(screen.App):
    TITLE = "aVerse random universe"
    COMMENT = "Put two copies of a model in a random universe with one clue"
    MODULE, FILE = "averse.universe", "averse-random-universe"
    ICON = "applications-science"
    KIND = "universe"
    PAGE = Path(__file__).with_name("live.html")
    game = run

    def last_traits(self):
        """The page starts from these. Its address changes, so it can't keep them."""
        for path in sorted(self.folder.glob("universe-*.json"), reverse=True):
            try:
                agents = json.loads(path.read_text(encoding="utf-8"))["agents"]
                return {who: agents[who]["traits"] for who in world.AGENTS}
            except (OSError, ValueError, KeyError, TypeError):
                continue
        return None

    def state(self):
        return {**super().state(), "traits": {
            "last": self.last_traits(),
            "all": traits.TRAITS, "steps": traits.STEPS, "clue": run.CLUE,
            "creativity": traits.CREATIVITY, "temperatures": traits.TEMPERATURES}}

    def new_record(self, chosen, chats, turns, body):
        number = body.get("number")
        if number is not None and (
                type(number) is not int or not 1 <= number <= run.HIGHEST):
            raise screen.Refused(f"Use a universe number from 1 to {run.HIGHEST}.")
        levels = body.get("traits")
        if levels is not None and not (
                isinstance(levels, dict) and set(levels) == set(world.AGENTS)
                and all(map(traits.valid, levels.values()))):
            raise screen.Refused("Each trait needs a level from 1 to 5.")
        return run.new_record(chosen, chats, turns, number, levels)


if __name__ == "__main__":
    screen.main(screen=App)
