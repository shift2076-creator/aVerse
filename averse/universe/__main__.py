"""Put two copies of a model in a random universe: python3 -m averse.universe"""

from pathlib import Path

from averse.talk import __main__ as screen
from averse.universe import run


class App(screen.App):
    TITLE = "aVerse random universe"
    COMMENT = "Put two copies of a model in a random universe with one clue"
    MODULE, FILE = "averse.universe", "averse-random-universe"
    ICON = "applications-science"
    PORT, KIND = 8767, "universe"
    PAGE = Path(__file__).with_name("live.html")
    game = run

    def new_record(self, chosen, chats, turns, body):
        number = body.get("number")
        if number is not None and (
                type(number) is not int or not 1 <= number <= run.HIGHEST):
            raise screen.Refused(f"Use a universe number from 1 to {run.HIGHEST}.")
        return run.new_record(chosen, chats, turns, number)


if __name__ == "__main__":
    screen.main(screen=App)
