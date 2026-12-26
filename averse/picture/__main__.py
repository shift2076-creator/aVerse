"""Let one agent guide another to copy a picture: python3 -m averse.picture"""

import time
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

    def asks(self):
        return {"/accept": self.accept, "/redraw": self.redraw, "/restart": self.restart}

    def state(self):
        state = super().state()
        if state["now"]:
            state["now"]["waiting"] = self.runner.waiting
            state["now"]["seed"] = self.runner.record["seeds"]["original"]
        return state

    def _choose(self, words):
        if not self.runner or not self.runner.waiting:
            raise screen.Refused("There is no new picture to decide on now.")
        self.runner.choice = (words,)
        return {}

    def accept(self, body):
        return self._choose(None)

    def redraw(self, body):
        return self._choose(self._words(body))

    def restart(self, body):
        """Start over: with the same original, or with new words for another."""
        with self.lock:
            old, path = self.load(body.get("name"))
            if body.get("words") is None:
                if not old["chats"][0]["messages"]:
                    raise screen.Refused("That game has no picture yet.")
                record, original = game.again(old), path.with_suffix("") / "original.png"
            else:
                record = game.new_record(old["model"], old["maker"], self._words(body),
                                         self._tries(body))
                original = None
                room = old["model"]["context"]
                if room and room < game.room_needed(record):
                    raise screen.Refused(
                        f"The model was loaded with room for {room:,} tokens, and this game "
                        f"can need {game.room_needed(record):,}. Use fewer tries.")
            stem, count = f"{self.KIND}-{time.strftime('%Y%m%d-%H%M%S')}", 1
            path = self.folder / f"{stem}.json"
            while path.exists():
                count += 1
                path = self.folder / f"{stem}-{count}.json"
            before = self.runner if self.runner and self.runner.running else None
            following = game.Runner(self.server, record, path, before, original)
            if before:
                before.replaced = before.stopping = True
            self.runner = following
            self.runner.start()
            return {"name": path.stem}

    def _words(self, body):
        words = body.get("words")
        if not isinstance(words, str) or not 1 <= len(words.strip()) <= LONGEST:
            raise screen.Refused(f"Describe the person in 1 to {LONGEST:,} characters.")
        return words.strip()

    def _tries(self, body):
        tries = body.get("tries")
        if type(tries) is not int or not 1 <= tries <= 20:
            raise screen.Refused("Use 1 to 20 tries.")
        return tries

    def start(self, body):
        self._words(body), self._tries(body)
        maker = body.get("maker")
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
