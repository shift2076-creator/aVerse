"""Let one agent guide another to copy a picture: python3 -m averse.picture"""

from pathlib import Path

from averse.picture import game, studio
from averse.talk import __main__ as screen
from averse.talk import model

LONGEST = 2000  # characters in the person's words


class App(screen.App):
    TITLE = "aVerse picture copying"
    COMMENT = "One agent sees a picture and guides another to copy it"
    MODULE, FILE = "averse.picture", "averse-picture-copying"
    ICON = "applications-graphics"
    KIND = "picture"
    PAGE = Path(__file__).with_name("live.html")
    SERVER = studio.Studio
    game = game

    def models(self):
        found = super().models()
        makers = []
        if found["models"]:
            try:
                makers = self.server.makers()
            except model.ModelError as error:
                return {"models": [], "need": "server", "why": str(error)}
        return {**found, "makers": makers}

    def start(self, body):
        words, maker = body.get("words"), body.get("maker")
        if not isinstance(words, str) or not 1 <= len(words.strip()) <= LONGEST:
            raise screen.Refused(f"Describe the person in 1 to {LONGEST:,} characters.")
        tries = body.get("tries")
        if type(tries) is not int or not 1 <= tries <= 20:
            raise screen.Refused("Use 1 to 20 tries.")
        try:
            makers = self.server.makers()
        except model.ModelError as error:
            raise screen.Refused(str(error)) from None
        if maker not in makers:
            raise screen.Refused("Choose a picture maker from the list.")
        return super().start({**body, "chats": 1, "turns": 2})

    def new_record(self, chosen, chats, turns, body):
        if not chosen["sees"]:
            raise screen.Refused("The loaded model can't see pictures. Load one that can.")
        return game.new_record(chosen, body["maker"], body["words"].strip(), body["tries"])

    def picture(self, name, which):
        _, path = self.load(name)
        if not (which.isascii() and which.isdigit() and len(which) < 3):
            raise screen.Refused("No such picture.")
        number = int(which)
        file = "original.png" if not number else f"try-{number}.png"
        return (path.with_suffix("") / file).read_bytes()


if __name__ == "__main__":
    screen.main(screen=App)
