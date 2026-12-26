"""Put two copies of a model in a random universe: python3 -m averse.universe"""

from pathlib import Path

from averse.talk import __main__ as screen
from averse.universe import run, traits, world


class App(screen.App):
    TITLE = "aVerse random universe"
    COMMENT = "Put two copies of a model in a random universe with one clue"
    MODULE, FILE = "averse.universe", "averse-random-universe"
    ICON = "applications-science"
    PORT, KIND = 8767, "universe"
    PAGE = Path(__file__).with_name("live.html")
    game = run

    def state(self):
        return {**super().state(), "traits": {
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
